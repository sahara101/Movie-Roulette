"""Discover features retained from the original picker, with synthetic titles."""
from pathlib import Path
import os

import pytest

expect = pytest.importorskip("playwright.sync_api").expect


def capture(page, name):
    dest = os.getenv("MOVIE_ROULETTE_CAPTURES")
    if dest:
        page.evaluate("document.fonts.ready")
        page.screenshot(path=Path(dest) / (name + ".png"), animations="disabled")


@pytest.mark.parametrize("width", [320, 390, 1147])
def test_search_watch_and_more_results(page, movies, width):
    movies.extend(dict(movies[0], id=str(n), tmdb_id=n, title=f"River {n}") for n in range(10, 40))
    page.set_viewport_size(dict(width=width, height=893))
    page.goto("/")
    page.locator("#searchButton").click()
    field = page.locator("#movie_search")
    expect(field).to_be_focused()
    shell = page.locator("#searchDialog .input-shell")
    expect(shell).to_have_css("outline-offset", "-2px")
    expect(shell).to_have_css("outline-width", "2px")
    capture(page, f"search-{width}")
    field.fill("river")
    rows = page.locator("#search_results .movie-row")
    expect(rows).to_have_count(24)
    capture(page, f"search-options-{width}")
    page.get_by_role("button", name="Load more results").click()
    expect(rows).to_have_count(30)
    expect(page.get_by_role("button", name="Load more results")).to_have_count(0)
    page.get_by_role("button", name="Watch River 39", exact=True).click()
    player = page.get_by_role("dialog", name="Watch on a device")
    expect(player).to_contain_text("River 39")
    with page.expect_response("**/play_movie/tv") as response:
        player.get_by_role("button", name="Den player").click()
    assert response.value.request.post_data_json["movie_id"] == "39"
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_watch_status_updates_genres_years_and_ratings(page, movies):
    movies[-1].update(contentRating="R", genres=["Mystery"])
    page.goto("/")
    expect(page.locator("#genreShortcuts")).to_be_visible()
    page.keyboard.press("f")
    expect(page.locator("#genreSelect label")).to_have_text(["Comedy", "Drama"])
    page.locator("#genreSelect").get_by_text("Drama").click()
    page.locator("#filters").get_by_text("Watched", exact=True).click()
    expect(page.locator("#genreSelect label")).to_have_text(["Mystery"])
    expect(page.locator("#yearSelect label")).to_have_text(["2004"])
    expect(page.locator("#pgRatingSelect label")).to_have_text(["R"])
    expect(page.locator("#applyFilter")).to_have_text("Show 1 movie")
    page.locator("#clearFilter").click()
    expect(page.locator("#pgRatingSelect label")).to_have_text(["PG"])
    expect(page.locator("#genreSelect label")).to_have_text(["Comedy", "Drama"])


def test_shuffle_reset_and_no_direct_watch_when_disabled(page, options):
    options.update(use_watch_button=False)
    page.goto("/?id=1")
    title = page.locator("#title")
    expect(title).to_have_text("Aurora")
    seen = [title.inner_text()]
    for i in range(3):
        page.locator("#btn_next_movie").click()
        expect(title).not_to_have_text(seen[-1])
        seen.append(title.inner_text())
    assert len(set(seen[:3])) == 3
    expect(page.locator("#notice")).to_contain_text("Shuffling again")
    page.keyboard.press("/")
    page.locator("#movie_search").fill("aurora")
    expect(page.locator("#search_results .movie-row")).to_have_count(1)
    expect(page.locator("#search_results .action")).to_have_count(0)


@pytest.mark.parametrize("style", ["cinema", "faded", "glow"])
def test_backdrop_selection_on_discover(page, options, movies, style):
    movies[0]["background"] = True
    movies[0]["description"] = "At dawn a distant signal breaks the silence of a mountain valley."
    options["movie_backdrop"] = style
    page.route("**/api/library/art/**/background*", lambda route: route.fulfill(
        path=Path(__file__).resolve().parents[2] / "static/images/projector.webp"))
    page.goto("/?id=1")
    expect(page.locator("#collectionButton")).to_be_visible()
    background = page.locator("#artwork img")
    expect(background).to_have_count(1)
    expect(background).to_have_css("opacity", "0.22" if style == "faded" else "1")
    assert ("blur" in background.evaluate("img => getComputedStyle(img).filter")) == (style == "glow")
    capture(page, "discover-" + style)
    other = {"cinema": "glow", "glow": "faded", "faded": "cinema"}[style]
    page.context.add_cookies([dict(name="movie_roulette_backdrop", value=other, url="https://roulette.test")])
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    expect(page.locator("html")).to_have_attribute("data-movie-backdrop", other)


def test_emby_browser_and_device_have_different_ids(page):
    page.route("**/api/discovery?*", lambda route: route.fulfill(json={
        "service": "emby", "total": 1, "unwatched": 1, "scope": "test", "count": 1, "suggestions": [],
        "movie": {"id": "external", "title": "Clouds", "genres": [], "emby_internal_id": "9731"},
    }))
    page.route("**/api/web_client_info*", lambda route: route.fulfill(json={
        "service": "emby", "systemId": "server", "url": "https://emby.test/",
    }))
    page.route("**/clients?*", lambda route: route.fulfill(json=[{"id": "box", "title": "Living room"}]))
    page.route("**/play_movie/box", lambda route: route.fulfill(json={"status": "playing"}))
    page.goto("/?id=external")
    page.locator("#btn_watch").click()
    player = page.get_by_role("link", name="Open in Emby")
    expect(player).to_be_visible()
    assert "item?id=9731&serverId=server" in player.get_attribute("href")
    with page.expect_response("**/play_movie/box") as response:
        page.get_by_role("button", name="Living room").click()
    assert response.value.request.post_data_json["movie_id"] == "external"


@pytest.mark.parametrize("width", [320, 1147])
def test_apple_tv_start_shows_each_step_and_keeps_errors_visible(page, width):
    page.set_viewport_size(dict(width=width, height=800))
    held = []
    page.route("**/clients?*", lambda route: route.fulfill(json=[{"id": "apple_tv", "title": "Living room"}]))
    page.route("**/api/play_status", lambda route: route.fulfill(json={"progress": "Waking the Apple TV…"}))
    page.route("**/play_movie/apple_tv", lambda route: held.append(route))
    page.goto("/?id=1")
    page.locator("#btn_watch").click()
    panel = page.get_by_role("dialog", name="Watch on a device")
    player = panel.get_by_role("button", name="Living room")
    player.click()
    status = panel.get_by_role("status")
    expect(status).to_contain_text("Starting on Living room…")
    expect(player).to_be_hidden()
    expect(status).to_contain_text("Waking the Apple TV…")
    assert panel.evaluate("d => d.scrollWidth <= d.clientWidth")
    capture(page, f"apple-tv-start-{width}")
    held.pop().fulfill(json={"error": "The movie didn’t start."})
    expect(panel.get_by_role("alert")).to_have_text("The movie didn’t start.")
    expect(player).to_be_focused()
    capture(page, f"apple-tv-start-error-{width}")
    player.click()
    expect(panel.get_by_role("alert")).to_be_hidden()
    page.wait_for_timeout(100)
    held.pop().fulfill(json={"status": "playing"})
    expect(panel).to_have_count(0)
    expect(page.locator("#notice")).to_have_text("Playing on Living room")


def test_modern_player_list_shows_apple_tv_progress(page, options):
    options.update(cinema_mode=False, heroui_theme=True)
    held, alerts = [], []
    responses = {"/available_services": ["plex"], "/current_service": {"service": "plex"},
                 "/api/auth/check": {"authenticated": False}, "/all_movies_grid": {"movies": []}, "/debug_service": {}}
    for path, body in responses.items():
        page.route("**" + path + "*", lambda route, request, body=body: route.fulfill(json=body))
    page.route("**/socket.io.min.js", lambda route: route.fulfill(
        content_type="text/javascript", body="window.io=()=>({on(){},once(){}})"))
    page.on("dialog", lambda dialog: (alerts.append(dialog.message), dialog.accept()))
    page.route("**/clients", lambda route: route.fulfill(json=[{"id": "apple_tv", "title": "Living <room>"}]))
    page.route("**/api/play_status", lambda route: route.fulfill(json={"progress": "Waking the Apple TV…"}))
    page.route("**/play_movie/apple_tv?*", lambda route: held.append(route))
    page.goto("/grid_view")
    prompt = page.locator("#client_prompt")
    status = prompt.get_by_role("status")
    for answer in ({"status": "playing"}, {"error": "The movie didn’t start."}):
        page.evaluate("showClientsForSelected({id: '1'})")
        prompt.locator(".client", has_text="Living <room>").click()
        expect(status).to_have_text("Starting on Living <room>…")
        expect(status).to_have_text("Waking the Apple TV…")
        capture(page, "apple-tv-start-modern")
        held.pop().fulfill(json=answer)
        expect(prompt).to_be_hidden()
    assert alerts == ["Failed to play movie: The movie didn’t start."]
