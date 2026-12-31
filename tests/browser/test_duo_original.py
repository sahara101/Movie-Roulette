"""Modern remains usable for both values of the retired server-side theme flag."""
from urllib.parse import urlsplit

import pytest
from flask import render_template

from duo_viewport import POSES, check_geometry, resize

expect = pytest.importorskip("playwright.sync_api").expect


@pytest.mark.parametrize("theme", [False, True])
def test_original_controls_after_rotation(page, app, options, movies, theme):
    options.update(heroui_theme=theme, cinema_mode=False, load_movie_on_start=True)
    playback = dict(active=True, title="Aurora", status="PAUSED", position_seconds=1800, total_seconds=5400)
    playback_requests = []
    responses = {
        "/available_services": ["plex"], "/current_service": {"service": "plex"},
        "/api/auth/check": {"authenticated": False}, "/devices": [],
        "/all_movies_grid": {"movies": [dict(movies[0], id=i, tmdb_id=i,
                            title=f"Film {i}", poster="/static/icons/icon-192x192.png") for i in range(1, 41)]},
        "/api/collections": dict(service="plex", scope="fixture", collections=[
            dict(id=14, name="Mountain series", movies=[
                dict(id=1, title="Aurora", in_library=True), dict(id=2, title="Beacon")])]),
    }

    def serve(route):
        url = urlsplit(route.request.url)
        if url.hostname != "roulette.test":
            return route.abort()
        if url.path.endswith("/socket.io.min.js"):
            return route.fulfill(content_type="text/javascript", body="window.io=()=>({on(){},once(){}})")
        if url.path.startswith("/static/"):
            return route.fallback()
        if url.path == "/api/now_playing":
            playback_requests.append(url.path)
            return route.fulfill(json=playback)
        if url.path in ("/", "/grid_view", "/collections"):
            template = (url.path[1:] or "index") + ".html"
            with app.test_request_context(url.path):
                return route.fulfill(content_type="text/html", body=render_template(template, **options))
        route.fulfill(json=responses.get(url.path, {}))

    page.route("**/*", serve)
    page.add_init_script("Object.defineProperty(navigator,'standalone',{value:true})")
    page.goto("/grid_view")
    expect(page.locator("body.heroui-theme")).to_be_visible()
    first = page.locator("#movie-grid .movie-card").first
    expect(first).to_be_visible()
    movie_id = first.get_attribute("data-movie-id")
    for pose in (POSES[1], POSES[3], POSES[4], POSES[5], POSES[6], POSES[0]):
        resize(page, pose)
        expect(first).to_have_attribute("data-movie-id", movie_id)
        for selector in ("#genre-filter", "#rating-filter", "#refresh-btn", ".movie-card:first-child .watch-button"):
            check_geometry(page, selector, pose)
        expect(first.locator(".movie-card-hover")).to_have_css("opacity", "1")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.goto("/collections")
    expect(page.locator("body.heroui-theme")).to_be_visible()
    card = page.locator("#collection-grid .collection-card").first
    expect(card).to_be_visible()
    for pose in (POSES[1], POSES[3], POSES[5], POSES[6]):
        resize(page, pose)
        for selector in ("#search-collections", "#random-collection-btn"):
            check_geometry(page, selector, pose)
    card.click()
    for pose in (POSES[3], POSES[1], POSES[6]):
        resize(page, pose)
        check_geometry(page, "#collection_modal_close", pose)
    page.locator("#collection_modal_close").click()
    expect(page.locator("#collection_modal")).to_be_hidden()
    assert not playback_requests

    # Of these Modern pages, only the home page polls for Now Watching.
    options.update(load_movie_on_start=False, show_now_watching_card=True)
    with page.expect_response("**/api/now_playing"):
        page.goto("/")
    expect(page.locator("body.heroui-main .movie-hero-card")).to_have_count(1)
    expect(page.locator("#nw_title")).to_have_text("Aurora")
    expect(page.locator("#nw_pct")).to_have_text("33%")
    playback.update(position_seconds=2700)
    expect(page.locator("#nw_pct")).to_have_text("50%", timeout=8000)
