"""Both themes, including read-only embedded Homepage on a synthetic server."""
from urllib.parse import urlsplit

import pytest
from flask import render_template

expect = pytest.importorskip("playwright.sync_api").expect


def test_theme_defaults_and_old_cookies(app, monkeypatch):
    from routes.cinema import in_cinema

    for default in ("true", "false"):
        monkeypatch.setenv("CINEMA_MODE", default)
        for choice in ("", "unknown", "original", "modern", "cinema"):
            with app.test_request_context("/", headers={"Cookie": "movie_roulette_view=" + choice}):
                expected = {"original": False, "modern": False, "cinema": True}.get(choice, default == "true")
                assert in_cinema() is expected


def test_theme_shortcuts_with_settings_disabled(page, app, options, movies):
    from routes.cinema import in_cinema

    options.update(settings_disabled=True, use_filter=False)
    responses = {
        "/available_services": ["plex"], "/current_service": {"service": "plex"},
        "/api/auth/check": {"authenticated": False}, "/devices": [],
        "/random_movie": {"movie": dict(movies[0], tmdb_id=None, poster="/static/icons/icon-192x192.png")},
    }

    def serve(route):
        url = urlsplit(route.request.url)
        if url.hostname != "roulette.test":
            return route.abort()
        if url.path.endswith("/socket.io.min.js"):
            return route.fulfill(content_type="text/javascript", body="window.io=()=>({on(){},once(){}})")
        if url.path in ("/", "/library"):
            cookies = "; ".join(c["name"] + "=" + c["value"] for c in page.context.cookies(route.request.url))
            with app.test_request_context(url.path, headers={"Cookie": cookies}):
                options["cinema_mode"] = in_cinema()
                if not options["cinema_mode"] and url.path == "/":
                    return route.fulfill(content_type="text/html", body=render_template("index.html", **options))
        if options["cinema_mode"] or url.path.startswith(("/static/", "/library", "/api/discovery", "/api/user/")):
            return route.fallback()
        route.fulfill(json=responses.get(url.path, {}))

    page.route("**/*", serve)
    page.goto("/")
    # Let the normal startup requests finish before navigating again. WebKit
    # otherwise reports cancelled fixture requests as cross-origin failures.
    page.wait_for_load_state("networkidle")
    with page.expect_response("**/api/tracking/sync"):
        page.get_by_role("button", name="Modern theme", exact=True).click()
    expect(page.locator("body.heroui-main")).to_be_visible()
    with page.expect_response("**/api/tracking/sync"):
        page.reload()
    expect(page.locator("body.heroui-main")).to_be_visible()
    page.set_viewport_size(dict(width=375, height=800))
    menu = page.get_by_role("button", name="Movies", exact=True)
    menu.press("Enter")
    expect(menu).to_have_attribute("aria-expanded", "true")
    expect(page.locator("#movieMenu .dropdown-item")).to_have_text(["Library", "Requests", "Collections"])
    expect(page.locator("[data-change-view]")).to_have_count(0)
    page.get_by_role("link", name="Library", exact=True).press("Enter")
    # Without Settings, the page footer is the only way back to Cinema.
    page.get_by_role("button", name="Cinema theme", exact=True).click()
    expect(page.locator("html.cinema-mode")).to_have_count(1)
    expect(page.get_by_role("button", name="Modern theme", exact=True)).to_be_visible()
    page.wait_for_load_state("networkidle")


def modern_api(page, answers=()):
    """Answer the Modern main page's startup requests from the fixture."""
    responses = {
        "/available_services": ["plex"], "/current_service": {"service": "plex"},
        "/api/auth/check": {"authenticated": True, "username": "viewer"},
        "/get_genres": [], "/get_years": [], "/get_pg_ratings": [], "/filtered_movie_count": {"count": 0},
        "/random_movie": {}, "/debug_service": {}, **dict(answers),
    }

    def serve(route):
        url = urlsplit(route.request.url)
        if url.path.endswith("/socket.io.min.js"):
            return route.fulfill(content_type="text/javascript", body="window.io=()=>({on(){},once(){}})")
        if url.path in responses:
            return route.fulfill(json=responses[url.path])
        route.fallback()

    page.route("**/*", serve)


def test_library_and_requests_stay_in_modern(page, options):
    options.update(cinema_mode=False, auth_enabled=True)
    modern_api(page, {"/api/movie_details/2": {}, "/api/collection_status/2": {}, "/api/youtube_trailer": {}})
    for path, name in (("/library", "Library"), ("/requests", "Requests")):
        page.goto(path)
        expect(page.locator("body.heroui-theme")).to_be_visible()
        expect(page.locator(".mr-top, [data-change-view]")).to_have_count(0)
        menu = page.get_by_role("button", name=name, exact=True)
        menu.click()
        expect(page.locator("#movieMenu a")).to_have_text(
            [label for label in ("Library", "Requests", "Movies", "Collections") if label != name])
        page.keyboard.press("Escape")

    page.goto("/library")
    expect(page.locator("#openGrid")).to_have_attribute("href", "/grid_view")
    page.locator("#collectionGrid .poster-link").first.wait_for()
    page.keyboard.press("/")
    expect(page.locator("#collectionQuery")).to_be_focused()
    page.locator("#collectionQuery").fill("Bea")
    expect(page.locator("#collectionGrid .card-title")).to_have_text(["Beacon"])
    page.locator("#collectionShuffle").click()
    expect(page.locator("body.heroui-main #title")).to_have_text("Beacon")
    assert urlsplit(page.url)[2:4] == ("/discover", "")
    page.wait_for_load_state("networkidle")


@pytest.mark.parametrize("wanted,stored,shown", [
    (True, None, "/found.png"), (True, "https://image.tmdb.org/t/p/w500/stored.png", "/stored.png"), (False, None, None),
])
def test_modern_finds_a_logo_that_was_not_stored(page, options, movies, wanted, stored, shown):
    options.update(cinema_mode=False, load_movie_on_start=True, enable_movie_logos=wanted)
    movie = dict(movies[1], id="2", tmdb_id=2, _enriched=True, logo_url=stored, credits=dict(cast=[], crew=[]))
    modern_api(page, {"/random_movie": {"service": "plex", "movie": movie}, "/api/collection_status/2": {}})
    lookups = []

    def details(route):
        lookups.append(route.request.url)
        route.fulfill(json=dict(logo="/found.png"))

    page.route("**/api/library/movie/2", details)
    page.route("https://image.tmdb.org/**", lambda route: route.fulfill(path="static/icons/icon-192x192.png"))
    page.goto("/discover")
    expect(page.locator("#title")).to_contain_text("Beacon")
    page.wait_for_load_state("networkidle")
    logo = page.locator("#movie-logo-img")
    if shown:
        expect(logo).to_be_visible()
        assert logo.get_attribute("src") == "https://image.tmdb.org/t/p/w500" + shown
    else:
        expect(logo).to_be_hidden()
    assert len(lookups) == int(wanted and not stored)


@pytest.mark.parametrize("width", [390, 1280])
def test_modern_menu_stays_on_one_line(page, options, franchise, width):
    options.update(cinema_mode=False, auth_enabled=True)
    modern_api(page, {"/all_movies_grid": {"movies": []}})
    page.set_viewport_size(dict(width=width, height=800))
    for path in ("/discover", "/collections", "/grid_view", "/library", "/requests"):
        page.goto(path)
        expect(page.locator(".user-menu-trigger")).to_be_visible()
        bar, items = page.locator(".main-nav").evaluate("""nav => {
            const middle = el => { const r = el.getBoundingClientRect(); return r.y + r.height / 2; };
            return [nav.getBoundingClientRect().height, [...nav.querySelectorAll('.nav-links > *')].map(middle)];
        }""")
        assert max(items) - min(items) <= 1, (path, items)
        assert bar <= 62, (path, bar)
        page.wait_for_load_state("networkidle")


def test_homepage_embeds_modern_card_and_recovers_while_loading(page, app, options, movies):
    options.update(homepage_mode=True, cinema_mode=False, heroui_theme=False,
                   load_movie_on_start=False, mobile_truncation=True)
    seen = []

    @app.get("/dashboard")
    def dashboard():
        return '<iframe title="Movie" src="/widget" style="border:0;width:100%;height:100%"></iframe>'

    @app.get("/widget")
    def widget():
        return render_template("index.html", **options)

    @app.get("/random_movie")
    def movie():
        seen.append("pick")
        if len(seen) == 1:
            return {"loading_in_progress": True}, 202
        return {"movie": dict(movies[0], title="One <Last> Trip",
                              poster="/static/icons/icon-192x192.png", background="/static/images/projector.webp",
                              credits={"cast": [{"name": "A <Test> Actor"}]})}

    requests = []
    page.on("request", lambda r: requests.append((r.method, urlsplit(r.url).path)))
    page.context.add_cookies([dict(name="movie_roulette_view", value="cinema", url="https://roulette.test")])
    page.goto("/dashboard")
    frame = page.frame_locator("iframe")
    expect(frame.get_by_role("status")).to_contain_text("Preparing")
    expect(frame.locator("body.heroui-main.homepage-mode .movie-hero-card")).to_be_visible()
    expect(frame.locator("#title")).to_have_text("One <Last> Trip")
    expect(frame.locator("#actors")).to_contain_text("A <Test> Actor")
    expect(frame.locator("#description")).to_have_text(movies[0]["description"].strip())
    expect(frame.locator(".aurora-container")).to_be_visible()
    assert not frame.locator("button, a, nav, input, select, iframe, .clickable-person, #now_watching_card").count()
    for width in (1140, 620, 390, 320):
        page.set_viewport_size(dict(width=width, height=595))
        assert frame.locator("#description").evaluate("""el =>
            el.scrollHeight <= el.clientHeight + 1 &&
            el.ownerDocument.documentElement.scrollWidth <= el.ownerDocument.documentElement.clientWidth""")
    assert seen == ["pick", "pick"]
    assert all(method == "GET" and (path.startswith("/static/") or path in ("/dashboard", "/widget", "/random_movie"))
               for method, path in requests), requests
    assert page.context.cookies()[0]["value"] == "cinema"


@pytest.mark.parametrize("status,expected", [(404, "No unwatched movies"), (401, "Sign in")])
def test_read_only_widget_empty_states(page, app, options, status, expected):
    options.update(homepage_mode=True, cinema_mode=False)
    app.add_url_rule("/widget", "widget", lambda: render_template("index.html", **options))
    page.route("**/random_movie?*", lambda route: route.fulfill(status=status, json={}))
    page.goto("/widget")
    expect(page.get_by_role("status")).to_contain_text(expected)
    expect(page.locator("#movieContent")).to_be_hidden()
    assert not page.locator("button, a, input, select").count()
