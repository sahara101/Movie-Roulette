"""Cinema integration against isolated v5-style auth, services, and cache files."""
import hashlib
import importlib.util
import json
import sqlite3
import sys
from contextlib import closing
from functools import wraps
from io import BytesIO
from pathlib import Path
from threading import RLock
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import requests
from flask import Flask, g, session

from utils.library import LibraryUnavailable, MediaLibrary, catalogs, partners


def manager(folder, username=None, managed_id=None):
    folder.mkdir(parents=True, exist_ok=True)
    full, pending = folder / "plex_all_movies.json", folder / "plex_unwatched_movies.json"
    rows = [
        dict(id="1", title="First", year=2000, watched=True, genres=["Drama"], contentRating="R",
             duration_minutes=70, poster="https://plex.invalid/?X-Plex-Token=secret", tmdb_id=10,
             actors_enriched=[{"name": "A", "thumb": "http://plex.invalid/?token=secret"}],
             imdb_url="https://plex.invalid/?token=secret", trakt_url="https://trakt.tv/movies/first"),
        dict(id="2", title="Second", year=2020, watched=False, genres=["Comedy"], contentRating="PG",
             duration_minutes=50, poster="/library/metadata/2/thumb", tmdb_id="20", plex_guid="plex://movie/b"),
        dict(id="3", title="Third", year=2010, watched=False, genres=["Comedy"], contentRating="G",
             duration_minutes=40, tmdb_id=30, plex_guid="plex://movie/c"),
    ]
    full.write_text(json.dumps(rows))
    pending.write_text(json.dumps(rows[1:]))
    service = SimpleNamespace(
        PLEX_URL="https://plex.invalid", PLEX_TOKEN="secret", PLEX_MOVIE_LIBRARIES=["Movies"],
        username=username.removeprefix("plex_") if username else None, plex_account_id=managed_id,
        _managed_user_server=SimpleNamespace(_baseurl="https://user.invalid", _token="user-token") if username else None,
    )
    return SimpleNamespace(
        username=username, user_type="plex_managed" if managed_id else "plex", plex_user_id=managed_id,
        plex_service=service, cache_file_path=pending, all_movies_cache_path=full,
        _cache_lock=RLock(), _initializing=False, get_cached_movies=Mock(return_value=rows[1:]),
    )


def _load_module(monkeypatch, name):
    path = Path(__file__).resolve().parents[1] / (name.replace(".", "/") + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setattr(requests.sessions.Session, "request",
                        lambda *a, **k: pytest.fail("unexpected network request"))
    for key in ("TRACKING_PROVIDER", "TRAKT_ACCESS_TOKEN", "SIMKL_ACCESS_TOKEN", "WATCHLO_API_TOKEN"):
        monkeypatch.delenv(key, raising=False)
    users = {"admin": {"is_admin": True, "service_type": "local"}}
    managed = {"kid": {"plex_user_id": "77"}}
    db = SimpleNamespace(users=users, get_user=users.get, get_users=lambda: users,
                         get_managed_user_by_username=managed.get, get_all_managed_users=lambda: managed)
    auth = SimpleNamespace(auth_enabled=True, db=db)

    def require_auth(fn):
        @wraps(fn)
        def verify(*args, **kwargs):
            if auth.auth_enabled:
                if not g.user:
                    return "login", 401
                # The actual decorator drops user_type and plex_user_id.
                g.user = {key: value for key, value in g.user.items() if key not in {"user_type", "plex_user_id"}}
            return fn(*args, **kwargs)
        return verify

    auth.require_auth = require_auth
    settings = {"plex": {"watch_together_enabled": True}}
    monkeypatch.setitem(sys.modules, "utils.auth", SimpleNamespace(auth_manager=auth))
    monkeypatch.setitem(sys.modules, "utils.auth.manager", SimpleNamespace(auth_manager=auth))
    monkeypatch.setitem(sys.modules, "utils.settings", SimpleNamespace(settings=settings))
    trakt, simkl = Mock(return_value=[20]), Mock(return_value=["30"])
    monkeypatch.setitem(sys.modules, "utils.trakt_service", SimpleNamespace(get_local_watched_movies=trakt))
    monkeypatch.setitem(sys.modules, "utils.simkl_service", SimpleNamespace(get_local_watched_movies=simkl))
    _load_module(monkeypatch, "utils.tracking_service")
    routes = _load_module(monkeypatch, "routes.library_routes")
    watchlists = _load_module(monkeypatch, "routes.watchlist_routes")
    app = Flask(__name__)
    cache = manager(tmp_path)
    app.config.update(
        TESTING=True, SECRET_KEY="testing", SAVED_MOVIES_DB=tmp_path / "saved_movies.sqlite3",
        GLOBAL_CACHE_MANAGER=cache, PLEX_SERVICE=cache.plex_service,
        JELLYFIN_SERVICE=SimpleNamespace(server_url="https://jelly.invalid", admin_user_id="root",
                                         admin_api_key="global"),
        EMBY_SERVICE=SimpleNamespace(server_url="https://emby.invalid", user_id="root", api_key="global"),
    )
    app.register_blueprint(routes.library_bp)
    app.register_blueprint(watchlists.watchlist_bp)
    state = SimpleNamespace(app=app, routes=routes, watchlists=watchlists, client=app.test_client(), auth=auth, cache=cache,
                            users=users, managed=managed, settings=settings, trakt=trakt, simkl=simkl,
                            user=dict(internal_username="admin", service_type="local", is_admin=True))

    @app.before_request
    def load_user():
        g.user = state.user
        g.cache_manager = state.cache

    catalogs.clear()
    partners.clear()
    yield state
    catalogs.clear()
    partners.clear()


def test_only_new_routes_registered_and_all_require_auth(site):
    paths = {rule.rule for rule in site.app.url_map.iter_rules() if rule.endpoint != "static"}
    assert paths == {"/api/discovery", "/api/library/art/<scope>/<movie_id>/<kind>",
                     "/api/library/resolve/<int:tmdb_id>", "/api/library/saved",
                     "/api/plex/app_users", "/api/plex/watch_partners"}
    site.user = None
    assert site.client.get("/api/plex/watch_partners").status_code == 401
    assert site.client.get("/api/discovery").status_code == 401
    assert site.client.get("/api/library/art/scope/id/poster").status_code == 401
    assert site.client.get("/api/library/resolve/10?scope=expired").status_code == 401
    assert site.client.post("/api/library/saved", json={}).status_code == 401


def test_edition_lookup_checks_scope_and_never_returns_credentials(site):
    scope = site.client.get("/api/discovery?mode=options").json["scope"]
    endpoint = "/api/library/resolve/10"
    assert site.client.get(endpoint).status_code == 409
    assert site.client.get(endpoint + "?scope=stale").status_code == 409
    result = site.client.get(endpoint + "?scope=" + scope)
    assert result.json == {"movie_id": "1", "web_id": "1"}
    assert "no-store" in result.headers["Cache-Control"]
    assert site.client.get("/api/library/resolve/9999?scope=" + scope).status_code == 404
    site.auth.auth_enabled = False
    site.user = None
    assert site.client.get(endpoint + "?scope=" + scope).status_code == 409


def test_admin_guest_and_demoted_user(site):
    get = lambda: site.client.get("/api/discovery?mode=options")
    admin = get().json
    assert admin["services"] == ["plex", "jellyfin", "emby"]
    assert admin["total"] == 3 and admin["count"] == admin["unwatched"] == 2
    assert admin["facets"]["genre_counts"] == {"Drama": 1, "Comedy": 2}
    site.users["admin"]["is_admin"] = False
    assert get().status_code == 503
    site.auth.auth_enabled = False
    site.user = None
    guest = get().json
    assert guest["services"] == admin["services"] and guest["scope"] != admin["scope"]
    assert site.client.post("/api/library/saved", json={"id": 2, "saved": True, "scope": guest["scope"]}).status_code == 200
    assert site.app.test_client().get("/api/discovery?mode=browse&saved=1").json["count"] == 1


@pytest.mark.parametrize("kind", ["plex", "plex_managed", "legacy"])
def test_plex_users_require_their_own_cache_and_server_connection(site, tmp_path, kind):
    managed = kind != "plex"
    user = "kid" if managed else "plex_viewer"
    folder = "plex_managed_77" if managed else user
    site.users["plex_viewer"] = {"service_type": "plex"}
    site.user = dict(internal_username=user, service_type="plex" if kind == "legacy" else kind,
                     user_type="plex_managed" if managed else "plex")
    get = lambda: site.client.get("/api/discovery?mode=options")
    assert get().status_code == 503
    with site.client.session_transaction() as browser:
        browser["current_service"] = "emby"
    cache = site.cache = manager(tmp_path / "user_data" / folder, user, 77 if managed else None)
    data = get().json
    assert data["service"] == "plex" and data["services"] == ["plex"]
    if managed:
        site.user["plex_user_id"] = "78"
        assert get().status_code == 503
        site.user["plex_user_id"] = "77"
        cache.plex_user_id = 78
        assert get().status_code == 503
        cache.plex_user_id = 77
        cache.plex_service.plex_account_id = 78
        assert get().status_code == 503
        cache.plex_service.plex_account_id = 77
    cache.username = "other"
    assert get().status_code == 503
    cache.username = user
    cache.plex_service.PLEX_URL = "https://old.invalid"
    assert get().status_code == 503
    cache.plex_service.PLEX_URL = "https://plex.invalid"
    cache.plex_service._managed_user_server = None
    assert get().status_code == 503
    if not managed:
        site.users[user]["is_plex_owner"] = True
        assert get().status_code == 200
        cache.cache_file_path = site.app.config["GLOBAL_CACHE_MANAGER"].cache_file_path
        assert get().status_code == 503


@pytest.mark.parametrize("service", ["jellyfin", "emby"])
def test_remote_user_credentials_are_mandatory(site, service):
    with site.app.test_request_context():
        g.user = dict(internal_username="viewer", service_type=service, is_admin=False)
        session["current_service"] = "plex"
        assert site.routes.available_services() == [service]
        with pytest.raises(LibraryUnavailable):
            site.routes.current_library()
        creds = dict(service_user_id="a", service_token="token") if service == "emby" else dict(
            jellyfin_user_id="a", jellyfin_token="token")
        site.users["viewer"] = dict(creds, service_type=service)
        library = site.routes.current_library()
        assert library.name == service and library.api_key == "token" and library.user_id == "a"
        assert site.app.config["EMBY_SERVICE"].api_key == "global"
        with pytest.raises(LibraryUnavailable):
            site.routes.current_library("plex")
        site.users["viewer"]["service_type"] = "local"
        with pytest.raises(LibraryUnavailable):
            site.routes.current_library()


def test_counts_filters_recent_search_and_explicit_movie_selection(site):
    get = site.client.get
    query = "genres=Comedy&watch_status=all&max_runtime=45"
    assert get("/api/discovery?mode=count&" + query).json == {"count": 1}
    response = get("/api/discovery?" + query)
    assert response.json["movie"]["id"] == "3" and response.json["suggestions"] == []
    assert "no-store" in response.headers["Cache-Control"]
    assert get("/api/discovery?mode=browse&" + query).json["results"][0]["id"] == "3"
    assert get("/api/discovery?mode=search&query=FiRsT").json["results"][0]["id"] == "1"
    assert get("/api/discovery?recent=2").json["movie"]["id"] == "3"
    assert get("/api/discovery?genres=Other").json["movie"] is None
    assert get("/api/discovery?id=removed").status_code == 404
    assert get("/api/discovery?mode=search").status_code == 400
    assert get("/api/discovery?watch_status=other").status_code == 400
    assert get("/api/discovery?max_runtime=-2").status_code == 400
    assert get("/api/discovery?mode=unknown").status_code == 400


def test_provider_switch_is_immediate_does_not_mutate_plex_or_leak_to_other_users(site):
    watched = lambda: [m["id"] for m in site.client.get("/api/discovery?mode=browse&watch_status=watched").json["results"]]
    assert watched() == ["1"]
    site.users["admin"]["tracking_provider"] = "trakt"
    assert watched() == ["1", "2"]
    site.trakt.assert_called_once_with("admin")
    site.users["admin"]["tracking_provider"] = "simkl"
    assert watched() == ["1", "3"]
    site.simkl.assert_called_once_with("admin")
    assert site.client.get("/api/discovery?mode=count").json == {"count": 1}
    site.users["another"] = {"is_admin": True, "service_type": "local"}
    site.user["internal_username"] = "another"
    assert watched() == ["1"]
    assert all(not m["watched"] for m in site.cache.get_cached_movies())


def test_random_grid_returns_bounded_unwatched_cards_and_avoids_the_last_screen(site):
    rows = [dict(id=str(n), title=f"Movie {n:03}", year=2000 + n % 5, watched=n < 10,
                 genres=["Drama"], contentRating="PG") for n in range(120)]
    site.cache.all_movies_cache_path.write_text(json.dumps(rows))
    site.cache.get_cached_movies.return_value = rows[10:]
    get = site.client.get
    path = "/api/discovery?mode=grid&limit=100"
    first = get(path).json
    ids = {item["id"] for item in first["results"]}
    assert len(ids) == len(first["results"]) == 48
    assert all(int(key) >= 10 for key in ids) and first["count"] == 110
    after = get(path + "".join("&recent=" + key for key in ids)).json
    assert len(after["results"]) == 48 and ids.isdisjoint(item["id"] for item in after["results"])
    filtered = get(path + "&genres=Drama&years=2001&pg_ratings=PG&watch_status=watched").json
    assert {m["id"] for m in filtered["results"]} == {"1", "6"}
    assert get(path + "&scope=older").status_code == 409
    assert get(path + "&years=unknown").status_code == 400
    assert get(path + "&genres=Thriller").json["results"] == []


def test_browse_limits_sort_anchor_and_history_order(site):
    rows = [dict(id=str(n), title=f"Movie {n:03}", year=1900+n, watched=n < 10) for n in range(75)]
    site.cache.all_movies_cache_path.write_text(json.dumps(rows))
    site.cache.get_cached_movies.return_value = rows[10:]
    get = site.client.get
    path = "/api/discovery?mode=browse&sort=year&query=movie"
    assert len(get(path + "&limit=100").json["results"]) == 50
    assert len(get(path + "&limit=50&offset=50").json["results"]) == 25
    assert get(path + "&anchor=gone").json["offset"] == 0
    page = get(path + "&watch_status=unwatched&anchor=14").json
    assert page["offset"] == 48 and page["count"] == 65
    assert [row["id"] for row in page["results"]] == [str(i) for i in range(26, 9, -1)]
    history = get("/api/discovery?mode=browse&ids=4&ids=1&ids=4&ids=2&ids=gone").json
    assert [row["id"] for row in history["results"]] == ["4", "1", "2"]


def test_prior_saved_database_reads_and_writes_only_current_viewer_and_server(site):
    owner = hashlib.sha256(b'[["local", "admin"], "plex", "https://plex.invalid", null]').hexdigest()
    with closing(sqlite3.connect(site.app.config["SAVED_MOVIES_DB"])) as db, db:
        db.execute("CREATE TABLE saved (owner TEXT NOT NULL, movie TEXT NOT NULL, UNIQUE(owner, movie))")
        db.executemany("INSERT INTO saved VALUES (?, ?)", [(owner, "1"), (owner, "gone"), ("other", "2")])
    get = site.client.get
    data = get("/api/discovery?mode=browse&saved=1").json
    assert data["scope"] == owner[:16] and data["saved_count"] == data["count"] == 1
    assert data["results"][0]["id"] == "1" and data["results"][0]["saved"]
    body = {"id": "2", "saved": True, "scope": data["scope"]}
    save = lambda **changes: site.client.post("/api/library/saved", json={**body, **changes})
    assert save(saved="yes").status_code == 400
    assert save(id="gone").status_code == 404
    assert save().json["saved_count"] == save().json["saved_count"] == 2
    assert get("/api/discovery?mode=count&saved=1").json == {"count": 1}
    assert save(saved=False).json["saved_count"] == 1
    with site.client.session_transaction() as browser:
        browser["current_service"] = "emby"
    assert save().status_code == 409
    with site.client.session_transaction() as browser:
        browser["current_service"] = "plex"
    site.users["another"] = {"service_type": "local", "is_admin": True}
    site.user["internal_username"] = "another"
    assert get("/api/discovery?mode=browse&saved=1").json["count"] == 0
    assert get("/api/discovery?scope=" + data["scope"]).status_code == 409
    assert save().status_code == 409


def test_building_never_claims_a_save_and_failures_hide_urls(site):
    scope = site.client.get("/api/discovery?mode=options").json["scope"]
    site.cache.get_cached_movies.return_value = []
    site.cache.all_movies_cache_path = site.cache.all_movies_cache_path.with_name("absent-all")
    site.cache.cache_file_path = site.cache.cache_file_path.with_name("absent-unwatched")
    site.cache._initializing = True
    pending = site.client.get("/api/discovery")
    assert pending.status_code == 202 and pending.headers["Retry-After"] == "3" and pending.json["loading_in_progress"]
    failed = site.client.post("/api/library/saved", json={"id": 1, "scope": scope, "saved": True})
    assert failed.status_code == 503 and failed.headers["Retry-After"] == "3"
    assert not site.app.config["SAVED_MOVIES_DB"].exists()
    site.cache.get_cached_movies.side_effect = requests.Timeout("https://private.invalid/?token=secret")
    error = site.client.get("/api/discovery")
    assert error.status_code == 503 and b"private.invalid" not in error.data and b"secret" not in error.data


def test_media_urls_and_credentials_are_never_returned_or_reused_across_accounts(site, tmp_path, monkeypatch):
    site.user = dict(internal_username="kid", service_type="plex_managed", plex_user_id="77")
    site.cache = manager(tmp_path / "user_data" / "plex_managed_77", "kid", 77)
    get = site.client.get
    selected = get("/api/discovery?id=1")
    assert b"secret" not in selected.data and b".invalid" not in selected.data and b"user-token" not in selected.data
    movie = selected.json["movie"]
    assert movie["actors_enriched"] == [{"name": "A"}] and movie["trakt_url"] == "https://trakt.tv/movies/first"
    assert "imdb_url" not in movie
    url = movie["poster"]
    fetched = requests.Response()
    fetched.status_code = 200
    fetched.raw = BytesIO(b"art")
    fetched.headers["Content-Type"] = "image/jpeg"
    fetch = Mock(return_value=fetched)
    monkeypatch.setattr(requests, "get", fetch)
    response = get(url)
    assert response.data == b"art" and "Cookie" in response.headers["Vary"]
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert fetch.call_args.args[0] == "https://user.invalid/library/metadata/1/thumb"
    assert fetch.call_args.kwargs["headers"] == {"X-Plex-Token": "user-token"}
    assert get(url.replace("/1/", "/99/")).status_code == 404
    site.user = dict(internal_username="admin", service_type="local", is_admin=True)
    assert get(url).status_code == 404 and fetch.call_count == 1


def test_watch_together_status_applies_to_both_and_cannot_import_partner_movies(site, tmp_path):
    site.users["plex_partner"] = dict(service_type="plex")
    partner = manager(tmp_path / "user_data" / "plex_partner", "plex_partner")
    partner.all_movies_cache_path.write_text(json.dumps([
        {"id": "1", "watched": True}, {"id": "2", "watched": True},
        {"id": "3", "watched": False}, {"id": "4", "watched": False, "title": "Private"},
    ]))
    get = site.client.get
    url = "/api/discovery?partner_mode=library&partner_username=plex_partner"
    assert get(url + "&mode=count").json == {"count": 1, "shared": 1, "empty_watchlists": []}
    assert get(url).json["movie"]["id"] == "3"
    assert get(url + "&watch_status=watched").json["movie"]["id"] == "1"
    assert get(url + "&watch_status=all&mode=count").json["count"] == 3
    assert get(url + "&mode=count&genres=Drama").json == {"count": 0, "shared": 1, "empty_watchlists": []}
    assert get(url + "&mode=count&max_runtime=39").json["count"] == 0
    partner.all_movies_cache_path.write_text("[]")
    assert get(url + "&mode=count").json["shared"] == 0
    assert get(url + "/../../other").status_code == 400
    site.settings["plex"]["watch_together_enabled"] = False
    assert get(url).status_code == 400


def test_watchlists_are_cached_per_login_and_filter_library_by_guid(site, monkeypatch):
    token = Mock(return_value="same-key-one")
    monkeypatch.setattr(site.watchlists, "_get_requester_plex_token", token)
    service = site.cache.plex_service
    own = service._get_requester_watchlist_guids = Mock(
        side_effect=[{"plex://movie/b", "other"}, {"plex://movie/c"}, set()])
    friend = service._get_friend_watchlist_guids = Mock(
        side_effect=lambda person, token: {} if person == "empty" else {"plex://movie/b", "plex://movie/c", "other"})
    url = "/api/discovery?partner_mode=watchlist&partner_username=abc-123"
    count = lambda query="": site.client.get(url + "&mode=count" + query).json
    assert count() == {"count": 1, "shared": 1, "empty_watchlists": []}
    assert site.client.get(url).json["movie"]["id"] == "2"
    friend.assert_called_once_with("abc-123", "same-key-one")
    assert count("&partner_username=empty") == {"count": 0, "shared": 0, "empty_watchlists": ["empty"]}
    assert own.call_count == 1 and friend.call_count == 2
    token.return_value = "same-key-two"
    assert site.client.get(url).json["movie"]["id"] == "3"
    token.return_value = "third"
    assert count("&partner_username=empty")["empty_watchlists"] == ["me", "empty"]
    token.return_value = "offline"
    friend.side_effect = requests.ConnectionError("https://plex.invalid/?token=secret")
    own.side_effect = None
    failed = site.client.get(url + "&mode=count")
    assert failed.status_code == 503 and "watchlists from Plex" in failed.json["error"]
    assert "secret" not in failed.get_data(as_text=True)


def together(site, tmp_path):
    """The admin with a Plex user, the server owner and a managed profile."""
    site.users["plex_ari"] = dict(service_type="plex")
    site.users["plex_owner"] = dict(service_type="plex", is_plex_owner=True)
    folder = tmp_path / "user_data"
    ari, owner = manager(folder / "plex_ari", "plex_ari"), manager(folder / "plex_owner", "plex_owner")
    kid = manager(folder / "plex_managed_77", "kid", "77")
    kid.all_movies_cache_path.write_text(json.dumps([
        {"id": "1", "watched": False}, {"id": "2", "watched": True, "tmdb_id": 20},
        {"id": "3", "watched": False, "tmdb_id": 30}]))
    return ari, owner, kid


def test_group_needs_a_movie_nobody_has_seen(site, tmp_path):
    together(site, tmp_path)
    url = "/api/discovery?partner_mode=library&mode=count&partner_username="
    count = lambda *people, query="": site.client.get(url + "&partner_username=".join(people) + query).json["count"]
    assert count("plex_ari") == 2
    assert count("plex_managed_77") == 1
    assert count("plex_ari", "plex_managed_77") == 1
    assert count("plex_ari", "plex_managed_77", query="&watch_status=all") == 3
    assert count("plex_ari", "plex_managed_77", query="&watch_status=watched") == 0
    # One unknown person must not silently widen the choice for the others.
    assert site.client.get(url + "plex_ari&partner_username=plex_gone").status_code == 400
    people = "&partner_username=".join(f"plex_{n}" for n in range(11))
    assert site.client.get(url + people).json["error"] == "Choose up to 10 people."


def test_group_counts_what_partners_watched_through_their_tracker(site, tmp_path, monkeypatch):
    together(site, tmp_path)
    history = {"plex_ari": [30], "kid": []}
    monkeypatch.setitem(sys.modules, "utils.tracking_service",
                        SimpleNamespace(get_local_watched_movies=lambda user: history.get(user, [])))
    url = "/api/discovery?partner_mode=library&partner_username=plex_ari"
    assert site.client.get(url).json["movie"]["id"] == "2"
    history["plex_ari"] = []
    assert site.client.get(url + "&mode=count").json["count"] == 2
    # A login that shares a managed profile's name would read that profile's history.
    site.managed["plex_ari"] = {"plex_user_id": "78"}
    history["plex_ari"] = [20, 30]
    assert site.client.get(url + "&mode=count").json["count"] == 2


def test_partner_list_follows_accounts(site, tmp_path, monkeypatch):
    together(site, tmp_path)
    manager(tmp_path / "user_data" / "plex_deleted", "plex_deleted")
    site.users["plex_new"] = dict(service_type="plex")
    site.users["jellyfin_robin"] = dict(service_type="jellyfin")
    friends = Mock(return_value=[{"id": "105", "username": "ari"}, {"id": "106", "username": "Bea"},
                                 {"id": "107", "username": None}])
    monkeypatch.setattr(site.watchlists, "_fetch_plex_friends", friends)
    site.settings["plex"]["token"] = "owner-token"
    names = lambda: {row["display_name"]: (row["library_id"], row["watchlist_id"]) for row in listed()["partners"]}
    listed = lambda: site.client.get("/api/plex/watch_partners").json
    # The admin sees the owner's history already, and a deleted account leaves only a folder.
    assert names() == {"ari": ("plex_ari", "105"), "Bea": (None, "106"), "kid": ("plex_managed_77", None)}
    assert listed()["friends_unavailable"] is False
    friends.assert_called_with("owner-token")
    site.user = dict(internal_username="kid", service_type="plex", user_type="plex_managed", plex_user_id="77")
    assert set(names()) == {"ari", "Bea", "owner"}
    site.user = dict(internal_username="plex_ari", service_type="plex", user_type="plex")
    assert names() == {"Bea": (None, "106"), "kid": ("plex_managed_77", None), "owner": ("plex_owner", None)}
    friends.return_value = [{"id": "108", "username": "kid"}]
    assert [(row["library_id"], row["watchlist_id"]) for row in listed()["partners"] if row["display_name"] == "kid"] == [
        ("plex_managed_77", None), (None, "108")]
    friends.side_effect = requests.ConnectionError("https://plex.invalid/?token=secret")
    assert listed()["friends_unavailable"] is True and set(names()) == {"kid", "owner"}


def test_profile_plex_refuses_is_never_matched_with_the_owners_history(site, tmp_path):
    _, owner, kid = together(site, tmp_path)
    url = "/api/discovery?partner_mode=library&mode=count&partner_username=plex_managed_77"
    site.app.config["user_cache_managers"] = {"kid": kid}
    assert site.client.get(url).status_code == 200
    kid.plex_service._managed_user_server = None
    assert site.client.get(url).status_code == 400
    # The owner needs no separate connection.
    owner.plex_service._managed_user_server = None
    site.app.config["user_cache_managers"]["plex_owner"] = owner
    site.user = dict(internal_username="plex_ari", service_type="plex", user_type="plex")
    site.cache = manager(tmp_path / "user_data" / "plex_ari", "plex_ari")
    assert site.client.get(url.replace("managed_77", "owner")).status_code == 200
