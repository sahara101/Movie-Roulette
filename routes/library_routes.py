"""Library discovery, artwork and saved picks for the active media server."""
import logging
import re
import sqlite3
from pathlib import Path

import requests
from flask import Blueprint, Response, current_app, g, jsonify, request, session

from utils.auth import auth_manager
from utils.discovery import Filters, ShuffleSessions, draw, draw_grid, number
from utils.library import (
    LibraryBuilding, LibraryUnavailable, MediaLibrary, PartnerUnavailable, partner_library, shared_watchlists,
)
from utils.saved_movies import saved_ids, set_saved
from utils.settings import settings

logger = logging.getLogger(__name__)
library_bp = Blueprint("library", __name__)
shuffle_sessions = ShuffleSessions()
MAX_PARTNERS = 10


@library_bp.before_request
def remember_viewer():
    # require_auth replaces the app's g.user without the managed account ID.
    g.library_viewer = getattr(g, "user", None) or {}


def _viewer():
    user = getattr(g, "user", None) or {}
    context = getattr(g, "library_viewer", {})
    if context.get("internal_username") == user.get("internal_username"):
        return {**context, **user}
    return user


def _account():
    if not auth_manager.auth_enabled:
        return "local"
    user = _viewer()
    account = user.get("service_type", "local")
    if account == "plex" and user.get("user_type") == "plex_managed":
        # Older managed sessions used the service name "plex".
        return "plex_managed"
    return account


def available_services():
    user = getattr(g, "user", None) or {}
    if auth_manager.auth_enabled and not user.get("internal_username"):
        return []
    configured = [name for name in ("plex", "jellyfin", "emby")
                  if current_app.config.get(f"{name.upper()}_SERVICE") is not None]
    account = _account()
    if account == "local":
        if not auth_manager.auth_enabled:
            return configured
        record = auth_manager.db.get_user(user["internal_username"]) or {}
        if user.get("is_admin") and record.get("is_admin") and record.get("service_type", "local") == "local":
            return configured
        return []
    if account == "plex_managed":
        account = "plex"
    return [account] if account in configured else []


def active_service():
    services = available_services()
    if not services:
        raise LibraryUnavailable()
    if session.get("current_service") not in services:
        session["current_service"] = services[0]
    return session["current_service"]


def _plex_cache(service, account, username):
    shared = current_app.config.get("GLOBAL_CACHE_MANAGER")
    cache = shared if account == "local" else getattr(g, "cache_manager", None)
    if not getattr(cache, "plex_service", None):
        raise LibraryUnavailable()
    viewer_service = cache.plex_service
    if (viewer_service.PLEX_URL != service.PLEX_URL or viewer_service.PLEX_TOKEN != service.PLEX_TOKEN
            or viewer_service.PLEX_MOVIE_LIBRARIES != service.PLEX_MOVIE_LIBRARIES):
        raise LibraryUnavailable()
    if account != "local":
        display = username[5:] if username.startswith("plex_") else username
        if (not shared or cache is shared or viewer_service is service or cache.username != username
                or cache.user_type != account or viewer_service.username != display):
            raise LibraryUnavailable()
        connection = viewer_service._managed_user_server
        if account == "plex_managed":
            managed = auth_manager.db.get_managed_user_by_username(username) or {}
            managed_id = cache.plex_user_id
            session_id = _viewer().get("plex_user_id")
            if (not str(managed_id).isdecimal() or str(managed_id) != str(managed.get("plex_user_id"))
                    or connection is None or str(viewer_service.plex_account_id) != str(managed_id)
                    or (session_id is not None and str(managed_id) != str(session_id))):
                raise LibraryUnavailable()
            directory = f"plex_managed_{managed_id}"
        else:
            record = auth_manager.db.get_user(username) or {}
            # PlexService falls back to the owner on a failed switchUser.
            if record.get("service_type") != "plex" or (connection is None and not record.get("is_plex_owner")):
                raise LibraryUnavailable()
            directory = f"plex_{display}"
        # A failed directory creation can silently select the global paths.
        root = Path(shared.all_movies_cache_path).resolve().parent / "user_data"
        if Path(directory).name != directory:
            raise LibraryUnavailable()
        for field, filename in (("cache_file_path", "plex_unwatched_movies.json"),
                                ("all_movies_cache_path", "plex_all_movies.json")):
            path = getattr(cache, field, None)
            if not path or Path(path).resolve() != root / directory / filename:
                raise LibraryUnavailable()
    return cache


def _own_tracker(username, managed):
    # The existing tracker maps these names to a shared or managed folder.
    return (username not in {"global", ".", ".."} and Path(username).name == username
            and (managed or not auth_manager.db.get_managed_user_by_username(username)))


def current_library(name=None):
    if name is None:
        name = active_service()
    elif name not in available_services():
        raise LibraryUnavailable()
    service = current_app.config.get(f"{name.upper()}_SERVICE")
    if service is None:
        raise LibraryUnavailable()
    account = _account()
    username = g.user["internal_username"] if auth_manager.auth_enabled else "admin"
    owner = [account, username] if auth_manager.auth_enabled else ["shared"]
    tracking_user = username if auth_manager.auth_enabled else "global"
    if auth_manager.auth_enabled and not _own_tracker(username, account == "plex_managed"):
        tracking_user = None
    if name == "plex":
        cache = _plex_cache(service, account, username)
        return MediaLibrary(name, cache.plex_service, owner, cache=cache,
                            user_id=cache.plex_user_id, tracking_user=tracking_user)

    if account == name:
        creds = auth_manager.db.get_user(username) or {}
        if creds.get("service_type") != name:
            raise LibraryUnavailable()
        if name == "jellyfin":
            user_id, api_key = creds.get("jellyfin_user_id"), creds.get("jellyfin_token")
        else:
            user_id, api_key = creds.get("service_user_id"), creds.get("service_token")
        if not user_id or not api_key:
            raise LibraryUnavailable()
    elif name == "jellyfin":
        user_id, api_key = service.admin_user_id, service.admin_api_key
    else:
        user_id, api_key = service.user_id, service.api_key
    return MediaLibrary(name, service, owner, user_id=user_id, api_key=api_key,
                        tracking_user=tracking_user)


@library_bp.after_request
def private_response(response):
    if request.endpoint != "library.artwork" or response.status_code != 200:
        response.headers["Cache-Control"] = "private, no-store"
    return response


@library_bp.errorhandler(LibraryBuilding)
def building(error):
    if request.endpoint == "library.resolve_movie":
        return jsonify(error="Plex is indexing your library. Try playing again shortly."), 503, {"Retry-After": "3"}
    if request.method == "POST":
        # A save has not been queued. The user must retry once the index is ready.
        return jsonify(error="Plex is indexing your library. Try saving again shortly."), 503, {"Retry-After": "3"}
    current, total = error.progress
    return jsonify(loading_in_progress=True, service="plex", failed=error.failed,
                   completed_sections=current, total_sections=total), 202, {"Retry-After": "3"}


@library_bp.errorhandler(PartnerUnavailable)
def partner_unavailable(error):
    logger.warning("Watch Together: %s", error)
    return jsonify(error=str(error)), 503


@library_bp.errorhandler(LibraryUnavailable)
@library_bp.errorhandler(requests.RequestException)
@library_bp.errorhandler(OSError)
def unavailable(error):
    # Requests exceptions may contain a private media server URL.
    logger.warning("Cannot read media library (%s)", type(error).__name__)
    return jsonify(error="Couldn’t reach your library. Check the connection and try again."), 503


@library_bp.errorhandler(sqlite3.Error)
def database_error(error):
    logger.warning("Cannot access saved movies (%s)", type(error).__name__)
    return jsonify(error="Couldn’t access saved movies. Check the data folder."), 503


def _saved_path():
    return current_app.config.get("SAVED_MOVIES_DB", "/app/data/saved_movies.sqlite3")


def _saved(library, catalog):
    return [key for key in saved_ids(_saved_path(), library.scope) if key in catalog.by_id]


def _together(library, catalog, people, mode, watch_status):
    """Movies in the viewer's own library that suit the whole group, and whose watchlist is empty."""
    if library.name != "plex" or not settings.get("plex", {}).get("watch_together_enabled"):
        raise ValueError("Watch Together is unavailable for this library.")
    if len(people) > MAX_PARTNERS:
        raise ValueError(f"Choose up to {MAX_PARTNERS} people.")
    from routes.watchlist_routes import _get_requester_plex_token, library_partners
    if mode == "watchlist" and all(re.fullmatch(r"[\w-]{1,128}", person) for person in people):
        token = _get_requester_plex_token()
        if not token:
            raise PartnerUnavailable("Connect Plex to compare watchlists.")
        guids, empty = shared_watchlists(library.service, token, people)
        return {key for key, row in catalog.by_id.items() if row.get("plex_guid") in guids}, empty

    allowed = library_partners() if mode == "library" else {}
    if any(person not in allowed for person in people):
        raise ValueError("Choose a valid watch partner.")
    keys = set(catalog.by_id)
    for person in people:
        account = allowed[person]["account"]
        tracker = account if _own_tracker(account, person.startswith("plex_managed_")) else None
        keys &= partner_library(allowed[person]["path"], tracker, watch_status)
    return keys, []


@library_bp.get("/api/library/resolve/<int:tmdb_id>")
@auth_manager.require_auth
def resolve_movie(tmdb_id):
    """Resolve the current viewer's playable edition, including Emby's web ID."""
    library = current_library()
    if request.args.get("scope") != library.scope[:16]:
        return jsonify(error="Your active library changed. Refresh the page."), 409
    movie = library.catalog(include_tracking=False).by_tmdb_id.get(str(tmdb_id))
    if not movie:
        return jsonify(error="This movie isn’t in your active library."), 404
    return jsonify(movie_id=str(movie["id"]), web_id=str(movie.get("emby_internal_id") or movie["id"]))


@library_bp.route("/api/library/art/<scope>/<movie_id>/<kind>")
@auth_manager.require_auth
def artwork(scope, movie_id, kind):
    library = current_library()
    if scope != library.scope[:16] or kind not in {"poster", "background"}:
        return "", 404
    movie = library.catalog(include_tracking=False).by_id.get(movie_id)
    if not movie or not movie.get(kind):
        return "", 404
    try:
        body, mime = library.artwork(movie, kind, request.args.get("size") == "small")
    except (LibraryUnavailable, requests.RequestException):
        return "", 404
    return Response(body, mimetype=mime, headers={
        "Cache-Control": "private, max-age=3600", "Vary": "Cookie", "X-Content-Type-Options": "nosniff",
    })


@library_bp.route("/api/library/saved", methods=["POST"])
@auth_manager.require_auth
def save_movie():
    data = request.get_json(silent=True)
    if (not isinstance(data, dict) or not isinstance(data.get("saved"), bool)
            or type(data.get("id")) not in (int, str)):
        return jsonify(error="Specify a movie and whether to save it."), 400
    library = current_library()
    if data.get("scope") != library.scope[:16]:
        return jsonify(error="The active library changed. Refresh and try again."), 409
    key = str(data.get("id", ""))
    catalog = library.catalog(include_tracking=False)
    if key not in catalog.by_id:
        return jsonify(error="This movie is no longer in the library."), 404
    saved = set_saved(_saved_path(), library.scope, key, data["saved"])
    return jsonify(id=key, saved=data["saved"], saved_count=sum(item in catalog.by_id for item in saved))


@library_bp.route("/api/discovery")
@auth_manager.require_auth
def discover():
    """Use one snapshot and one predicate for counts, browsing and shuffling."""
    args = request.args
    mode = args.get("mode", "spin")
    if mode not in {"spin", "count", "browse", "grid", "search", "options", "genres", "years", "pg_ratings"}:
        return jsonify(error="Unknown library operation."), 400
    query = args.get("query", "").strip()
    if mode == "search" and not query:
        return jsonify(error="Enter a movie title."), 400
    if len(query) > 160:
        return jsonify(error="Search is limited to 160 characters."), 400
    try:
        filters = Filters.parse(args, "all" if mode in {"browse", "search"} else "unwatched", csv=False)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    library = current_library()
    if args.get("scope") and args["scope"] != library.scope[:16]:
        return jsonify(error="The active library changed. Refresh and try again."), 409
    catalog = library.catalog()
    if mode in catalog.facets:
        return jsonify(catalog.facet(mode, args.get("watch_status", "all")))
    saved = _saved(library, catalog) if mode != "count" or args.get("saved") == "1" else []
    saved_set = set(saved)
    subset = saved if args.get("saved") == "1" else None
    if "ids" in args:
        subset = [key for key in args.getlist("ids")[:60] if subset is None or key in saved_set]
    people = list(dict.fromkeys(filter(None, args.getlist("partner_username"))))
    if people:
        try:
            shared, empty = _together(library, catalog, people, args.get("partner_mode", "watchlist"),
                                      filters.watch_status)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        subset = [key for key in (catalog.by_id if subset is None else subset) if key in shared]
    sort = None
    if mode in {"browse", "search"}:
        default = "relevance" if query else ("title" if "ids" not in args and args.get("saved") != "1" else None)
        sort = args.get("sort", default)
    keys = catalog.matching(filters, query, subset, sort=sort)
    if mode == "count":
        # With no match, the group needs to know whether it's them or the other filters.
        together = {"shared": len(shared), "empty_watchlists": empty} if people else {}
        return jsonify(count=len(keys), **together)

    result = {
        "service": library.name, "scope": library.scope[:16],
        "count": len(keys), "total": len(catalog.by_id),
        "unwatched": catalog.unwatched, "saved_count": len(saved),
    }
    if mode == "options" or args.get("facets") == "1":
        result.update(facets={**catalog.facets, "by_status": catalog.filter_options}, services=available_services())

    def cards(ids):
        return [library.card(catalog.by_id[key], saved_set) for key in ids]

    if mode in {"browse", "search"}:
        offset = number(args.get("offset"))
        size = min(number(args.get("limit")) or 24, 50)
        if mode == "browse":
            # Back navigation can jump straight to a title in the current sort
            # order, even after another device has changed the library.
            if anchor := args.get("anchor"):
                try:
                    offset = keys.index(anchor) // size * size
                except ValueError:
                    offset = 0
            result["offset"] = offset
        page = keys[offset:offset + size]
        result["results"] = cards(page)
    elif mode == "grid":
        # Return one screen plus a small resize buffer, never the entire catalog.
        size = min(number(args.get("limit")) or 48, 48)
        result["results"] = cards(draw_grid(keys, args.getlist("recent")[:48], size))
    elif mode == "spin":
        recent = args.getlist("recent")[:60]
        selected = args.get("id")
        if selected and selected not in catalog.by_id:
            return jsonify(error="This movie is no longer in your library."), 404
        token = args.get("shuffle", "")
        cycle = (library.scope, token) if re.fullmatch(r"[a-f0-9]{32}", token) else None
        if cycle:
            picks, reset = shuffle_sessions.choose(cycle, keys, recent[0] if recent else None, selected)
            selected = picks.pop(0) if picks else None
            result["pool_reset"] = reset
        else:
            picks = draw(keys, [selected] + recent if selected else recent, 9)
            if not selected and picks:
                selected = picks.pop(0)
        result["movie"] = library.details(catalog.by_id[selected], saved_set) if selected else None
        if cycle and result["movie"]:
            shuffle_sessions.record(cycle, selected, keys if reset else ())
        result["suggestions"] = cards([key for key in picks if key != selected][:8])
    return jsonify(result)
