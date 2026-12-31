"""Drive the real templates, assets and discovery blueprint entirely in process."""

import importlib.util
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
import requests
from flask import Flask, jsonify, render_template, request

from utils.appearance import remember_choices
from utils.discovery import Catalog
from utils.library import MediaLibrary


ROOT = Path(__file__).resolve().parents[2]
ORIGIN = "https://roulette.test"


def movie(key, title, minutes, genre, watched=False):
    return {
        "id": str(key), "tmdb_id": key, "title": title, "year": 2000 + key,
        "contentRating": "PG", "genres": [genre], "watched": watched,
        "duration_hours": minutes // 60, "duration_minutes": minutes % 60,
        "description": "A journey through the mountains. " * 22,
        "directors": ["Local director"],
    }


@pytest.fixture
def movies():
    return [
        movie(1, "Aurora", 89, "Drama"),
        movie(2, "Beacon", 109, "Drama"),
        movie(3, "Crosswind", 125, "Comedy"),
        movie(4, "Déjà Vu <Encore>", 90, "Comedy", watched=True),
    ]


@pytest.fixture
def options():
    return dict(
        homepage_mode=False, load_movie_on_start=False, enable_movie_logos=False,
        use_links=True, use_filter=True, use_watch_button=True, use_next_button=True,
        mobile_truncation=False, auth_enabled=False, settings_disabled=False, cinema_mode=True,
        tracking_provider='none', tracking_enabled=False, use_grid_view=True, can_configure=True,
        show_now_watching_card=False, show_pick_wheel=True, pick_wheel_sound=False, plex_watch_together=False, library_services=['plex'],
    )


def load_discovery(app, monkeypatch, library, metadata):
    # These imports normally start application services or open the production DB.
    # Keep the mock modules scoped to this test. Never import movie_selector.
    auth = SimpleNamespace(auth_enabled=False, require_auth=lambda view: view)
    monkeypatch.setitem(sys.modules, "utils.auth", SimpleNamespace(auth_manager=auth))
    monkeypatch.setitem(sys.modules, "utils.emby_service", SimpleNamespace(EmbyService=None))
    monkeypatch.setitem(sys.modules, "utils.tmdb_service", SimpleNamespace(tmdb_service=metadata))
    monkeypatch.setitem(sys.modules, "utils.tracking_service", SimpleNamespace(
        get_tracking_provider=lambda: "none", is_tracking_enabled=lambda: False,
        get_local_watched_movies=lambda user: [], get_tracking_url=lambda *args: None,
    ))
    monkeypatch.setitem(sys.modules, "utils.settings", SimpleNamespace(settings={}))

    def load(name):
        spec = importlib.util.spec_from_file_location("routes." + name, ROOT / "routes" / (name + ".py"))
        routes = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, spec.name, routes)
        spec.loader.exec_module(routes)
        routes.current_library = lambda: library
        routes.available_services = lambda: ["plex"]
        return routes

    routes = load("library_routes")
    app.register_blueprint(routes.library_bp)
    cinema = load("cinema")
    cinema.render_cinema = lambda template: app.view_functions["home"]()
    app.register_blueprint(cinema.cinema_bp)


@pytest.fixture
def app(monkeypatch, tmp_path, movies, options):
    monkeypatch.setattr(requests.sessions.Session, "request",
                        lambda *args, **kwargs: pytest.fail("unexpected network request"))
    app = Flask(__name__, template_folder=str(ROOT / "web"), static_folder=str(ROOT / "static"))
    app.config.update(TESTING=True, SAVED_MOVIES_DB=tmp_path / "saved.sqlite3")
    app.jinja_env.globals["csrf_token"] = lambda: "fixture-token"
    server = SimpleNamespace(PLEX_URL="https://plex.test", PLEX_TOKEN="fixture")
    library = MediaLibrary("plex", server, ["fixture"])
    library.catalog = lambda **kwargs: Catalog(movies)
    artwork = ROOT / "static/icons/icon-192x192.png"
    library.artwork = lambda movie, kind, small: (artwork.read_bytes(), "image/png")
    parts = [{"title": item["title"], "id": item["tmdb_id"], "release_date": f"{item['year']}-01-01"}
             for item in movies]
    missing = dict(title="Evergreen", id=5, release_date="2005-01-01")
    director = dict(id=17, name="Alex Lane", department="Directing", job="Director")
    metadata = SimpleNamespace(
        get_feature=lambda key: dict(
            overview="An unexpected discovery.", vote_average=8.1, credits=dict(crew=[director]),
            belongs_to_collection=dict(id=5), videos=dict(results=[]),
        ),
        get_collection_details=lambda key: dict(name="Mountain series", parts=[*parts, missing]),
    )
    metadata.get_person_details_with_credits = lambda key: dict(
        id=key, name=director["name"], biography="A filmmaker.", credits=dict(crew=[
            dict(film, department="Directing", job="Director") for film in parts
        ]))
    metadata._make_request = lambda endpoint, params: dict(
        results=[parts[0], missing], total_results=2, total_pages=1)
    load_discovery(app, monkeypatch, library, metadata)

    @app.before_request
    def check_token():
        if request.method == "POST":
            token = request.headers.get("X-CSRFToken") or request.form.get("csrf_token")
            assert token == "fixture-token"

    @app.get("/")
    @app.get("/discover")
    @app.get("/collections")
    @app.get("/grid_view")
    def home():
        template = {"/library": "library.html", "/collections": "collections.html",
                    "/grid_view": "grid_cinema.html" if options['cinema_mode'] else "grid_view.html",
                    "/discover": "cinema.html" if options['cinema_mode'] else "index.html",
                    "/requests": "requests.html"}.get(request.path, "cinema.html")
        return render_template(template, library_service="plex", library_scope=library.scope[:16], **options)

    @app.get("/clients")
    def clients():
        assert request.args["scope"] == library.scope[:16]
        return [dict(id="tv", title="Den player")]

    @app.post("/play_movie/<client>")
    def play(client):
        assert client == "tv" and request.json["scope"] == library.scope[:16]
        assert request.json["movie_id"] in library.catalog().by_id
        return dict(status="playing")

    @app.post("/api/request_movie")
    def request_movie():
        assert request.json == {"movie_id": missing["id"], "title": missing["title"],
                                "scope": library.scope[:16], "service": "seerr"}
        return dict(success=True)

    @app.put("/api/user/preferences")
    def preference():
        assert request.headers["X-CSRFToken"] == "fixture-token"
        response = jsonify(updated=request.json)
        remember_choices(response, request.json)
        return response

    app.add_url_rule("/devices", "devices", lambda: [dict(name="den", displayName="Den TV")])

    @app.post("/turn_on_device/den")
    def power():
        assert request.json["scope"] == library.scope[:16]
        return dict(status="success")

    app.add_url_rule("/api/requests/recent", "recent", lambda: dict(movies=[]))
    app.add_url_rule("/api/requests/status", "requests", lambda: dict(available=False))
    app.add_url_rule("/api/requests/media/<int:key>", "requested", lambda key: {})
    app.add_url_rule("/api/movie_ratings/<int:key>", "rating", lambda key: dict(tracking_rating=79, tracking_rating_label="Trakt"))
    app.add_url_rule("/api/check_version", "version", lambda: dict(update_available=False))
    app.add_url_rule("/api/web_client_info", "web_info", lambda: {})
    app.add_url_rule("/api/now_playing", "playing", lambda: dict(active=False))
    app.add_url_rule("/api/tracking/status", "tracking", lambda: dict(enabled=False))
    app.add_url_rule("/api/auth/passkey/status", "passkey", lambda: {})
    app.add_url_rule("/api/tracking/sync", "sync", lambda: {}, methods=["POST"])
    return app


# Leave the Python thread free of Playwright’s event loop for backend tests.
@pytest.fixture(scope="module", params=os.getenv("MOVIE_ROULETTE_BROWSERS", "chromium").split(","))
def browser(request):
    if os.getenv("RUN_BROWSER_TESTS") != "1":
        pytest.skip("Set RUN_BROWSER_TESTS=1 to run the browser checks")
    from playwright.sync_api import sync_playwright

    with sync_playwright() as runtime:
        browser = getattr(runtime, request.param.strip()).launch()
        yield browser
        browser.close()


@pytest.fixture
def browser_context_options():
    """Additional device simulation for tests that exercise native touch input."""
    return {}


@pytest.fixture
def page(browser, app, browser_context_options):
    client = app.test_client()
    errors = []

    def serve(route):
        req = route.request
        url = urlsplit(req.url)
        if url.scheme == "blob":  # Only WebKit routes pictures made in the page.
            route.continue_()
            return
        if url.hostname != "roulette.test":
            route.abort()
            return
        response = client.open(
            url.path, base_url=ORIGIN, query_string=url.query, method=req.method,
            headers=req.headers, data=req.post_data_buffer,
        )
        with response:
            if response.status_code >= 400:
                errors.append(f"{req.method} {url.path} returned {response.status_code}")
            route.fulfill(status=response.status_code, headers=dict(response.headers), body=response.data)

    context = browser.new_context(base_url=ORIGIN, reduced_motion="reduce", service_workers="block",
                                  **browser_context_options)
    context.route("**/*", serve)
    # Omit connect_to_server() so test sockets never leave the browser. Closing
    # from the routing callback re-enters Socket.IO's reconnect loop.
    context.route_web_socket("**/*", lambda socket: None)
    page = context.new_page()
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_default_timeout(12000)
    yield page
    context.close()
    assert not errors


@pytest.fixture
def franchise(page, app, movies):
    """Keep local playback IDs distinct from the metadata and request IDs."""
    movies[0]["id"] = "local-1"
    scope = app.test_client().get("/api/discovery?mode=options").get_json()["scope"]
    parts = [
        dict(title="Beacon", id=2, release_date="2002-02-02", in_library=True),
        dict(title="Crosswind", id=3, release_date="2003-03-03", in_library=True),
        dict(title="Stream", id=7, release_date="2004-04-04", is_requested=True),
        dict(title="Evergreen", id=5, release_date="2005-05-05"),
        dict(title="Aurora", id=1, release_date="2006-06-06", in_library=True, is_watched=True),
        dict(title="Ridge", id=6, release_date="2007-07-07"),
    ]
    payload = dict(scope=scope, service="plex", tracking_provider_label="SIMKL", collections=[
        dict(id=14, name="Mountain series", overview="Across six summits.", movies=parts),
    ])
    page.route("**/current_service", lambda route: route.fulfill(json={"service": "plex"}))
    page.route("**/api/collections?*", lambda route: route.fulfill(json=payload))
    page.route("**/api/requests/status", lambda route: route.fulfill(json=dict(service="seerr", available=True)))
    page.route("**/api/movie_ratings/1", lambda route: route.fulfill(json=dict(
        tracking_provider="simkl", tracking_rating=74)))
    page.route("**/api/web_client_info", lambda route: route.fulfill(json=dict(
        url="https://plex.test", machineId="home", service="plex")))
    page.route("**/api/youtube_trailer?*", lambda route: route.fulfill(body=""))
    return payload
