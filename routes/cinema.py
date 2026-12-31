"""Additional views and metadata for the active viewer's library."""
from datetime import date

import requests
from flask import Blueprint, g, jsonify, redirect, render_template, request

from routes.library_routes import (
    LibraryBuilding, LibraryUnavailable, available_services, current_library,
)
from utils.appearance import current_choices, remember_choices
from utils.auth import auth_manager
from utils.settings import settings
from utils.tmdb_service import tmdb_service
from utils.tracking_service import (
    get_local_watched_movies, get_tracking_provider, get_tracking_url, is_tracking_enabled,
)

cinema_bp = Blueprint("cinema", __name__)


def _signed_in():
    return auth_manager.auth_enabled and (getattr(g, "user", None) or {}).get("internal_username")


def _appearance():
    username = _signed_in()
    return current_choices((lambda key: auth_manager.db.get_user_preference(username, key)) if username else None)


def in_cinema():
    """Choose the full app's theme."""
    return _appearance()["theme"] == "cinema"


@cinema_bp.app_context_processor
def view_preferences():
    choices = _appearance()
    return {"cinema_mode": choices["theme"] == "cinema", "movie_backdrop": choices["movie_backdrop"]}


@cinema_bp.after_app_request
def keep_for_sign_in_page(response):
    if response.mimetype == "text/html" and _signed_in():
        remember_choices(response, _appearance())
    return response


def render_cinema(template):
    features = settings.get("features", {})
    services = available_services()
    if not services and not auth_manager.auth_enabled:
        return redirect("/settings")
    try:
        library = current_library()
        service, scope = library.name, library.scope[:16]
    except LibraryUnavailable:
        # Keep the page accessible while a viewer's Plex cache is connecting.
        service, scope = next(iter(services), None), None
    return render_template(
        template, library_service=service, library_scope=scope, library_services=services,
        auth_enabled=auth_manager.auth_enabled, homepage_mode=False,
        use_links=features.get("use_links", True), use_filter=features.get("use_filter", True),
        use_grid_view=features.get("use_grid_view", True),
        use_watch_button=features.get("use_watch_button", True),
        use_next_button=features.get("use_next_button", True),
        **auth_manager.preferences((getattr(g, "user", None) or {}).get("internal_username")),
        plex_watch_together="plex" in services and settings.get("plex", {}).get("watch_together_enabled", False),
        tracking_provider=get_tracking_provider(), tracking_enabled=is_tracking_enabled(),
        settings_disabled=settings.get("system", {}).get("disable_settings", False),
        can_configure=not auth_manager.auth_enabled or bool((getattr(g, "user", None) or {}).get("is_admin")),
    )


@cinema_bp.get("/library")
@auth_manager.require_auth
def library():
    return render_cinema("library.html")


@cinema_bp.get("/requests")
@auth_manager.require_auth
def requests_page():
    return render_cinema("requests.html")


def check_scope(playback=False):
    """Reject stale tabs before performing an action on a different server."""
    if request.headers.get("Sec-Fetch-Site") == "cross-site":
        return jsonify(error="Open Movie Roulette to perform this action."), 403
    if request.method == "POST":
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or not data.get("scope"):
            return jsonify(error="Reload the page to select a library."), 400
    else:
        data = request.args
        if "scope" not in data and "X-Library-Scope" not in request.headers:
            return None  # The original player and device controls use GET.
    try:
        active = current_library()
        if data.get("scope", request.headers.get("X-Library-Scope")) != active.scope[:16]:
            return jsonify(error="Your active library changed. Refresh the page."), 409
        if playback:
            movie_id = str(data.get("movie_id") or "")
            if movie_id not in active.catalog(include_tracking=False).by_id:
                return jsonify(error="This movie isn’t in your active library."), 404
    except (LibraryUnavailable, LibraryBuilding, OSError, requests.RequestException):
        return jsonify(error="Your media server isn’t ready. Try again shortly."), 503
    return None


@cinema_bp.before_request
def validate_context():
    if request.path.startswith("/api/") and request.headers.get("X-Library-Scope"):
        return check_scope()


@cinema_bp.errorhandler(LibraryBuilding)
def waiting(error):
    return jsonify(error="Plex is indexing your library. Try again shortly."), 503, {"Retry-After": "3"}


@cinema_bp.errorhandler(requests.RequestException)
@cinema_bp.errorhandler(OSError)
@cinema_bp.errorhandler(LibraryUnavailable)
def unavailable(error):
    return jsonify(error="Couldn’t reach your library. Check the media server and try again."), 503


def _records(data, key):
    rows = data.get(key) if isinstance(data, dict) else None
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


@cinema_bp.get("/api/library/movie/<int:movie_id>")
@auth_manager.require_auth
def movie_info(movie_id):
    """External metadata is optional and never blocks the initial library selection."""
    movie = tmdb_service.get_feature(movie_id)
    if not isinstance(movie, dict) or not movie:
        return jsonify(error="Additional details aren’t available right now."), 404
    trailers = [video for video in _records(movie.get("videos"), "results")
                if video.get("site") == "YouTube" and video.get("type") == "Trailer" and video.get("key")]
    trailer = next((video for video in trailers if video.get("official")), next(iter(trailers), {}))
    logos = [logo for logo in _records(movie.get("images"), "logos") if logo.get("file_path")]
    logo = next((item for item in logos if item.get("iso_639_1") == "en"), next(iter(logos), {}))
    ratings = _records(movie.get("release_dates"), "results")
    certification = next((release["certification"] for country in ratings if country.get("iso_3166_1") == "US"
                          for release in _records(country, "release_dates") if release.get("certification")), None)
    result = {key: movie.get(key) for key in (
        "title", "overview", "vote_average", "release_date", "runtime", "genres", "credits",
        "poster_path", "backdrop_path", "imdb_id", "belongs_to_collection",
    )}
    trakt_url = f"https://trakt.tv/search/tmdb/{movie_id}?id_type=movie"
    result.update(trailer=trailer.get("key"), logo=logo.get("file_path"), certification=certification,
                  tracking_provider=get_tracking_provider(), tracking_url=get_tracking_url(movie_id, trakt_url))
    return jsonify(result)


def _annotate():
    """Build the availability index once. Never modify TMDb's shared records."""
    library = current_library()
    catalog = library.catalog(include_tracking=False)
    watched = ({str(item) for item in get_local_watched_movies(library.tracking_user)}
               if library.tracking_user else set())
    today = date.today().isoformat()

    def annotate(rows):
        for row in rows:
            key = str(row.get("id"))
            if not key.isdecimal() or not row.get("title") or row.get("media_type", "movie") != "movie":
                continue
            local = catalog.by_tmdb_id.get(key) or {}
            release = row.get("release_date") or ""
            yield dict(row, library_id=local.get("id"), web_id=local.get("emby_internal_id"),
                       tracking_watched=key in watched,
                       watched=bool(local.get("watched") or key in watched),
                       released=bool(release and release <= today))

    return annotate


@cinema_bp.get("/api/library/collection/<int:collection_id>")
@auth_manager.require_auth
def collection_info(collection_id):
    data = tmdb_service.get_collection_details(collection_id)
    if not isinstance(data, dict) or not data:
        return jsonify(error="This collection isn’t available right now."), 404
    parts = sorted(_annotate()(_records(data, "parts")), key=lambda m: m.get("release_date") or "9999")
    return jsonify(name=data.get("name"), parts=parts, overview=data.get("overview"),
                   poster_path=data.get("poster_path"))


@cinema_bp.get("/api/library/person/<int:person_id>")
@auth_manager.require_auth
def person_info(person_id):
    data = tmdb_service.get_person_details_with_credits(person_id)
    if not data:
        return jsonify(error="This filmography isn’t available right now."), 404
    annotate = _annotate()
    result = {key: data.get(key) for key in (
        "id", "name", "known_for_department", "birthday", "biography", "place_of_birth", "imdb_id", "profile_path",
    )}
    result["credits"] = {role: list(annotate(_records(data.get("credits"), role))) for role in ("cast", "crew")}
    return jsonify(result)


@cinema_bp.get("/api/requests/search")
@auth_manager.require_auth
def search_titles():
    query = request.args.get("query", "").strip()
    if not 1 <= len(query) <= 160:
        return jsonify(error="Enter a movie title of up to 160 characters."), 400
    page = request.args.get("page", 1, type=int)
    if not 1 <= page <= 500:
        return jsonify(error="Invalid results page."), 400
    data = tmdb_service._make_request("search/movie", {"query": query, "page": page, "include_adult": "false"})
    if not data or not isinstance(data.get("results"), list):
        return jsonify(error="TMDb search is unavailable. Try again in a moment."), 502
    movies = list(_annotate()(_records(data, "results")))
    return jsonify(movies=movies, page=page, total_pages=min(data.get("total_pages", 1), 500),
                   total_results=data.get("total_results", len(movies)))
