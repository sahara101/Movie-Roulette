"""User-scoped media libraries, independent of the UI and selection rules."""
import hashlib
import json
import os
import re
import time
from collections import OrderedDict
from concurrent.futures import Future, ThreadPoolExecutor
from threading import Lock
from urllib.parse import quote, urlsplit

import requests

from utils.discovery import Catalog, number

MAX_PAGE_BYTES = 16 * 1024 * 1024
MAX_ART_BYTES = 16 * 1024 * 1024
MAX_PAGES = 200
PAGE_SIZE = 1000


class LibraryUnavailable(Exception):
    pass


class PartnerUnavailable(Exception):
    """Watch Together cannot read someone's movies. The message is safe to show."""


class LibraryBuilding(Exception):
    def __init__(self, cache=None):
        self.failed = getattr(cache, "build_failed", False)
        self.progress = getattr(cache, "progress", (0, 0))


class SnapshotCache:
    """Bound memory and coalesce concurrent loads of the same viewer's data."""

    def __init__(self, capacity=12):
        self.capacity = capacity
        self.entries = OrderedDict()
        self.lock = Lock()
        self.pending = {}

    def get(self, key, revision, ttl, loader):
        with self.lock:
            entry = self.entries.get(key)
            if entry and entry[0] == revision and entry[1] > time.monotonic():
                self.entries.move_to_end(key)
                return entry[2]
            pending = self.pending.get(key)
            loading = pending is not None and pending[0] == revision
            if not loading:
                pending = self.pending[key] = (revision, Future())

        # Slow servers must not block requests for another library.
        future = pending[1]
        if loading:
            return future.result()
        try:
            snapshot = loader()
            with self.lock:
                # A newer revision or a settings change supersedes this load.
                if self.pending.get(key) is pending:
                    self.entries[key] = (revision, time.monotonic() + ttl, snapshot)
                    self.entries.move_to_end(key)
                    while len(self.entries) > self.capacity:
                        self.entries.popitem(last=False)
            future.set_result(snapshot)
            return snapshot
        except BaseException as exc:
            future.set_exception(exc)
            raise
        finally:
            with self.lock:
                if self.pending.get(key) is pending:
                    del self.pending[key]

    def clear(self):
        with self.lock:
            self.entries.clear()
            self.pending.clear()


catalogs = SnapshotCache()
partners = SnapshotCache(capacity=32)


def _file_revision(path):
    try:
        stat = os.stat(path)
        return stat.st_ino, stat.st_mtime_ns, stat.st_size
    except (FileNotFoundError, TypeError):
        return None


def _read_body(response, max_size, deadline):
    if response.status_code != 200 or number(response.headers.get("Content-Length")) > max_size:
        raise LibraryUnavailable()
    body = bytearray()
    for chunk in response.iter_content(64 * 1024):
        if time.monotonic() >= deadline or len(body) + len(chunk) > max_size:
            raise LibraryUnavailable()
        body.extend(chunk)
    if not body:
        raise LibraryUnavailable()
    return bytes(body)


def _movie_summary(item):
    hours, minutes = divmod(number(item.get("RunTimeTicks")) // 600_000_000, 60)
    user_data = item.get("UserData")
    provider_ids = item.get("ProviderIds")
    tags = item.get("ImageTags")
    return {
        "id": item.get("Id"), "title": item.get("Name"), "year": item.get("ProductionYear"),
        "contentRating": item.get("OfficialRating"), "genres": item.get("Genres"),
        "watched": bool(user_data.get("Played")) if isinstance(user_data, dict) else False,
        "duration_hours": hours, "duration_minutes": minutes,
        "tmdb_id": provider_ids.get("Tmdb") if isinstance(provider_ids, dict) else None,
        "emby_internal_id": str(item["InternalId"]) if item.get("InternalId") else None,
        "rating": item.get("CommunityRating"),
        "poster": bool(tags.get("Primary")) if isinstance(tags, dict) else True,
        "background": bool(item.get("BackdropImageTags")),
    }


def _load_plex_file(path):
    # CacheManager.get_all_plex_movies is an LRU keyed by the manager alone.
    # That result can outlive an atomic replacement of the actual file.
    try:
        with open(path, "rb") as handle:
            movies = json.load(handle)
    except (ValueError, FileNotFoundError) as exc:
        raise LibraryUnavailable() from exc
    if not isinstance(movies, list):
        raise LibraryUnavailable()
    return movies


def tracked_movies(user):
    """TMDb IDs in the local history of the one tracker this account uses."""
    # Never perform a network sync or fetch a rating for every title while browsing.
    from utils.tracking_service import get_local_watched_movies
    return frozenset(str(item) for item in get_local_watched_movies(user) if str(item).isdecimal())


def partner_library(path, account, status):
    """IDs from a validated partner's index that match the status, including their tracker's history."""
    revision = _file_revision(path)
    if not revision:
        raise PartnerUnavailable("One of these people has no movies indexed yet. Try again shortly.")
    rows = partners.get(path, revision, 300, lambda: [
        (str(row["id"]), bool(row.get("watched")), str(row.get("tmdb_id")))
        for row in _load_plex_file(path) if isinstance(row, dict) and row.get("id") is not None
    ])
    if status == "all":
        return {key for key, _, _ in rows}
    tracked = tracked_movies(account)
    return {key for key, seen, tmdb_id in rows if (seen or tmdb_id in tracked) == (status == "watched")}


def shared_watchlists(service, token, people):
    """Return the movies on everyone's Plex watchlist, and who has nothing on theirs."""
    account = hashlib.sha256(token.encode()).digest()

    def fetch(person):
        # A watchlist holds no watched flags, so viewers with the same Plex login can share it.
        return partners.get((account, person), None, 300, lambda: frozenset(
            service._get_friend_watchlist_guids(person, token) if person
            else service._get_requester_watchlist_guids(token)))

    everyone = [None, *people]
    try:
        with ThreadPoolExecutor(max_workers=4) as workers:
            lists = list(workers.map(fetch, everyone))
    except Exception as exc:
        raise PartnerUnavailable("Couldn’t load the watchlists from Plex. Try again shortly.") from exc
    return frozenset.intersection(*lists), [person or "me" for person, items in zip(everyone, lists) if not items]


class MediaLibrary:
    """The service, credentials, cache and saved-list owner for one request."""

    def __init__(self, name, service, owner, cache=None, user_id=None, api_key=None, tracking_user=None):
        self.name = name
        self.service = service
        self.cache = cache
        self.user_id = user_id
        self.api_key = api_key
        self.tracking_user = tracking_user
        if name == "plex":
            server = service.PLEX_URL
            # A managed Home account can require its own .plex.direct resource
            # and token. Keep its saved list bound to the configured server.
            connection = getattr(service, "_managed_user_server", None)
            if connection is not None:
                self.api_key = getattr(connection, "_token", None)
                self.art_server = getattr(connection, "_baseurl", None)
                if not self.art_server:
                    raise LibraryUnavailable()
            else:
                self.api_key = service.PLEX_TOKEN
                self.art_server = server
        else:
            server = service.server_url
            self.art_server = server
            if not user_id or not re.fullmatch(r"[a-zA-Z0-9_-]+", str(user_id)):
                raise LibraryUnavailable()
        if not server or not self.api_key:
            raise LibraryUnavailable()
        self.server = server.rstrip("/")
        self.art_server = self.art_server.rstrip("/")
        # Never put credentials or usernames in URLs, client storage or saved lists.
        namespace = json.dumps([owner, name, self.server, user_id])
        self.scope = hashlib.sha256(namespace.encode()).hexdigest()
        self.key = (self.scope, hashlib.sha256(str(self.api_key).encode()).digest())

    def catalog(self, *, include_tracking=True):
        if self.name == "plex":
            base = self._plex_catalog()
        else:
            # A server index refresh also invalidates the viewer's short-lived
            # list. Read only the file revision, never another viewer's rows.
            revision = _file_revision(getattr(self.service, "cache_path", None))
            base = catalogs.get(self.key, revision, 90, lambda: Catalog(self._remote_movies()))
        if not include_tracking or not self.tracking_user:
            return base
        watched = tracked_movies(self.tracking_user)
        if watched.isdisjoint(base.by_tmdb_id):
            return base
        return catalogs.get((self.key, "tracked"), (base, watched), 300,
                            lambda: Catalog(base.by_id.values(), watched))

    def _plex_catalog(self):
        manager = self.cache
        movies = manager.get_cached_movies()
        pending = getattr(manager, "pending_indexes", ())
        all_file = None if manager.all_movies_cache_path in pending else _file_revision(manager.all_movies_cache_path)
        unwatched_file = None if manager.cache_file_path in pending else _file_revision(manager.cache_file_path)
        if not movies and not all_file and not unwatched_file:
            if not manager._initializing and not getattr(manager, "_building_all_cache", False):
                # The original page calls /start_loading. Cinema may be opened
                # directly. The manager guards duplicate starts under its lock.
                manager.socketio.start_background_task(manager.start_cache_build)
            raise LibraryBuilding(manager)
        revision = (id(manager), id(movies), len(movies), all_file, unwatched_file)
        return catalogs.get(self.key, revision, 300,
                            lambda: Catalog(self._plex_movies(movies, all_file, unwatched_file)))

    def _plex_movies(self, unwatched, all_file, unwatched_file):
        # A full rebuild can change both membership and watch status. Between
        # rebuilds the unwatched list (including an empty one) is authoritative.
        if (not all_file and self.cache.all_movies_cache_path and unwatched_file
                and not getattr(self.cache, "_initializing", False)
                and not getattr(self.cache, "_building_all_cache", False)):
            # A previous build may have stopped after writing just the pending
            # list. Queue one asynchronous rebuild while keeping it usable.
            self.cache.cache_all_plex_movies()
        movies = _load_plex_file(self.cache.all_movies_cache_path) if all_file else []
        if all_file and (not unwatched_file or all_file[1] > unwatched_file[1]):
            yield from movies
            return
        # An update can replace the list or append to it in place.
        with self.cache._cache_lock:
            unwatched = tuple(unwatched)
        pending = set()
        for movie in unwatched:
            if isinstance(movie, dict):
                pending.add(str(movie.get("id")))
                yield dict(movie, watched=False) if movie.get("watched") else movie
        for movie in movies:
            if not isinstance(movie, dict) or str(movie.get("id")) in pending:
                continue
            yield dict(movie, watched=True) if not movie.get("watched") else movie

    def _remote_headers(self):
        if self.name == "jellyfin":
            from utils.jellyfin_service import token_auth_header
            return {"Authorization": token_auth_header(self.api_key)}
        return {"X-Emby-Token": self.api_key}

    def _remote_json(self, suffix, params, deadline):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise LibraryUnavailable()
        url = f"{self.server}/Users/{self.user_id}/Items{suffix}"
        with requests.get(url, headers=self._remote_headers(), params=params,
                          timeout=(min(3, remaining), min(12, remaining)),
                          stream=True, allow_redirects=False) as response:
            try:
                payload = json.loads(_read_body(response, MAX_PAGE_BYTES, deadline))
            except ValueError as exc:
                raise LibraryUnavailable() from exc
        if not isinstance(payload, dict):
            raise LibraryUnavailable()
        return payload

    def _remote_movies(self):
        """Fetch compact, paginated rows. Only the selected movie needs full credits."""
        params = {
            "IncludeItemTypes": "Movie", "Recursive": "true", "SortBy": "SortName",
            "Fields": "Genres,ProviderIds,UserData,OfficialRating,RunTimeTicks,ProductionYear",
            "EnableUserData": "true", "EnableTotalRecordCount": "true",
            "Limit": PAGE_SIZE, "StartIndex": 0,
        }
        seen = set()
        deadline = time.monotonic() + 20
        for _ in range(MAX_PAGES):
            page = self._remote_json("", params.copy(), deadline)
            items = page.get("Items")
            if not isinstance(items, list) or len(items) > PAGE_SIZE:
                raise LibraryUnavailable()
            total = page.get("TotalRecordCount")
            if total is not None:
                if not str(total).isdecimal() or len(str(total)) > 10:
                    raise LibraryUnavailable()
                total = int(total)
                if total > PAGE_SIZE * MAX_PAGES:
                    raise LibraryUnavailable()
            if not items:
                if total is None or params["StartIndex"] >= total:
                    return
                break
            previous = len(seen)
            for item in items:
                if not isinstance(item, dict):
                    continue
                key = str(item.get("Id", ""))
                if item.get("Id") is not None and key not in seen:
                    seen.add(key)
                    yield _movie_summary(item)
            if len(seen) == previous:
                break
            params["StartIndex"] += len(items)
            if total is None and len(items) < PAGE_SIZE:
                return
            if total is not None and params["StartIndex"] >= total:
                return
        # Do not publish a partial library when a server ignores pagination.
        raise LibraryUnavailable()

    def card(self, movie, saved):
        key = str(movie["id"])
        art = f"/api/library/art/{self.scope[:16]}/{quote(key, safe='')}"
        card = {field: movie.get(field) for field in (
            "title", "year", "duration_hours", "duration_minutes", "contentRating",
            "genres", "tmdb_id", "watched", "rating",
        )}
        card.update(id=key, saved=key in saved,
                    poster=f"{art}/poster" if movie.get("poster") else None)
        if self.name == "emby" and movie.get("emby_internal_id"):
            card["emby_internal_id"] = movie["emby_internal_id"]
        return card

    def details(self, movie, saved):
        key = str(movie["id"])
        data = movie
        if self.name != "plex":
            # The service constructors start global cache writers. Fetch with
            # the viewer's credentials and only reuse their pure formatters.
            fields = ("Overview,People,Genres,RunTimeTicks,ProviderIds,OfficialRating,Taglines,"
                      "MediaSources,MediaStreams,ProductionYear")
            item = self._remote_json("/" + quote(key, safe=""), {"Fields": fields}, time.monotonic() + 15)
            if str(item.get("Id")) != key:
                raise LibraryUnavailable()
            try:
                data = self.service.get_movie_data(item)
            except (TypeError, KeyError, ValueError, AttributeError) as exc:
                raise LibraryUnavailable() from exc
        if not data or str(data.get("id")) != key:
            raise LibraryUnavailable()
        result = self.card(movie, saved)
        for field in ("tmdb_id", "description", "tagline", "videoFormat", "audioFormat",
                      "actors", "directors", "writers", "emby_internal_id"):
            if field in data and (field != "emby_internal_id" or data[field]):
                result[field] = data[field]
        for field in ("actors_enriched", "directors_enriched", "writers_enriched"):
            # Plex stores raw, sometimes token-bearing "thumb" URLs in credits.
            if isinstance(data.get(field), list):
                result[field] = [
                    {key: row[key] for key in ("name", "id", "type", "department", "character", "role", "job")
                     if key in row} for row in data[field] if isinstance(row, dict)
                ]
        for field, site in (("imdb_url", "imdb.com"), ("tmdb_url", "themoviedb.org"), ("trakt_url", "trakt.tv")):
            link = data.get(field)
            if isinstance(link, str) and re.fullmatch(r"https://(?:www\.)?" + re.escape(site) + r"/[\w/-]+", link):
                result[field] = link
        if movie.get("background"):
            result["background"] = f"/api/library/art/{self.scope[:16]}/{quote(key, safe='')}/background"
        return result

    def artwork(self, movie, kind, small):
        """Fetch only a known library item's artwork, with server-side credentials."""
        key = str(movie["id"])
        if kind not in {"poster", "background"} or not re.fullmatch(r"[a-zA-Z0-9_-]+", key):
            raise LibraryUnavailable()
        headers = {}
        params = {}
        if self.name == "plex":
            part = "thumb" if kind == "poster" else "art"
            path = f"/library/metadata/{key}/{part}"
            try:
                cached_path = urlsplit(str(movie.get(kind) or "")).path
            except ValueError:
                cached_path = ""
            if re.fullmatch(re.escape(path) + r"/\d+", cached_path):
                path = cached_path
            headers["X-Plex-Token"] = self.api_key
            if small or kind == "background":
                # Let Plex downsize multi-megabyte 4K artwork before it leaves
                # the server. Keep the original URL as a compatibility fallback.
                width, height = (360, 540) if kind == "poster" else ((960, 540) if small else (1920, 1080))
                params = {"width": width, "height": height, "minSize": 1, "url": path}
                path = "/photo/:/transcode"
        else:
            part = "Primary" if kind == "poster" else "Backdrop"
            path = f"/Items/{key}/Images/{part}"
            headers = self._remote_headers()
            params["maxWidth"] = (360 if small else 780) if kind == "poster" else (960 if small else 1920)
        deadline = time.monotonic() + 15
        candidates = [(path, params)]
        if path == "/photo/:/transcode":
            candidates.append((params["url"], {}))
        for path, query in candidates:
            with requests.get(self.art_server + path, params=query, headers=headers,
                              allow_redirects=False, stream=True, timeout=(3, 10)) as response:
                if path == "/photo/:/transcode" and response.status_code in (400, 404, 415, 500, 501):
                    continue
                mime = response.headers.get("Content-Type", "").split(";")[0].strip().lower()
                if mime not in {"image/jpeg", "image/png", "image/webp", "image/avif", "image/gif"}:
                    raise LibraryUnavailable()
                return _read_body(response, MAX_ART_BYTES, deadline), mime
        raise LibraryUnavailable()
