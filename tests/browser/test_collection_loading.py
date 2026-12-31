"""Only wait on real collection builds, including after a web app is suspended."""
import pytest

from duo_viewport import POSES, check_geometry, resize

expect = pytest.importorskip("playwright.sync_api").expect


def fake_socket(page):
    page.route("**/static/vendor/socket.io/socket.io.min.js", lambda route: route.fulfill(
        content_type="application/javascript",
        body="window.events = {}; window.io = () => ({on(name, callback) {events[name] = callback}})"))


def test_changing_layout_uses_current_collection_list(page, franchise):
    page.add_init_script("Object.defineProperty(navigator, 'standalone', {value: true})")
    calls = []
    page.on("request", lambda r: calls.append(r.url) if "/api/collections" in r.url else None)
    fake_socket(page)
    page.goto("/collections")
    expect(page.locator(".franchise-open")).to_have_count(1)
    resize(page, POSES[6])
    page.locator("#search-collections").fill("Mountain")
    for mode in ("split", "flat", "auto"):
        page.locator("#displayLayout").select_option(mode)
        page.evaluate("window.events.collections_cache_progress({progress: 0, service: 'plex'})")
        page.evaluate("window.events.collections_cache_complete({service: 'plex'})")
        expect(page.locator("#loading-overlay")).to_be_hidden()
        expect(page.locator("#search-collections")).to_have_value("Mountain")
        expect(page.locator(".franchise-open")).to_have_count(1)
    assert len(calls) == 1 and "/build_cache" not in calls[0]


def test_progress_without_socket_survives_splitting_and_rotation(page, franchise):
    # The current scan began before this tab opened. Polling should be enough.
    page.add_init_script("Object.defineProperty(navigator, 'standalone', {value: true})")
    page.route("**/static/vendor/socket.io/socket.io.min.js", lambda r: r.fulfill(
        content_type="application/javascript", body=""))
    polls = []
    responses = [
        dict(phase="movies", completed=2, total=1000, progress=0),
        dict(phase="movies", completed=540, total=1000, progress=37),
    ]

    def progress(route):
        polls.append(route.request.url)
        if responses:
            route.fulfill(status=202, json=dict(status="building_cache", **responses.pop(0)))
        else:
            route.fulfill(json=franchise)

    page.route("**/api/collections?*", progress)
    page.goto("/collections")
    bar = page.get_by_role("progressbar")
    expect(bar).to_be_visible()
    expect(page.locator(".loading-count")).to_be_empty()
    expect(page.locator(".loading-status")).to_contain_text("2 of 1,000")
    for pose in POSES[7:9]:
        resize(page, pose)
        check_geometry(page, "#loading-content", pose)
    status = page.locator(".screen-status span")
    expect(status).to_have_text(["Collections", "Preparing…"])
    expect(bar).to_have_attribute("aria-valuenow", "37")
    expect(status).to_have_text(["Collections", "37% ready"])
    expect(page.locator(".loading-status")).to_contain_text("540 of 1,000")
    expect(page.locator("#loading-overlay")).to_be_hidden(timeout=6500)
    expect(page.locator(".franchise-open")).to_have_text("Mountain series")
    expect(status).to_have_text(["1 collection", "6 movies"])
    assert len(polls) == 3 and all("wait=1" in url for url in polls[1:])


def test_progress_is_scoped_and_never_moves_backwards(page, franchise):
    fake_socket(page)
    page.route("**/api/collections?*", lambda r: r.fulfill(
        status=202, json=dict(status="building_cache", phase="movies", progress=22, completed=32, total=100)),
        times=1)
    page.goto("/collections")
    bar = page.get_by_role("progressbar")
    expect(bar).to_have_attribute("aria-valuenow", "22")
    page.evaluate("events.collections_cache_progress({service:'emby', progress:80})")
    page.evaluate("events.collections_cache_complete({service:'emby'})")
    page.evaluate("events.collections_cache_progress({service:'plex', progress:11})")
    expect(bar).to_have_attribute("aria-valuenow", "22")
    page.evaluate("events.collections_cache_complete({service:'plex'})")
    expect(bar).to_be_hidden()


def test_retry_network_error_does_not_force_rebuild(page, franchise):
    page.add_init_script("Object.defineProperty(navigator, 'standalone', {value: true})")
    calls = []
    page.on("request", lambda r: calls.append(r.method) if "/api/collections" in r.url else None)
    page.route("**/api/collections?*", lambda r: r.abort(), times=1)
    page.goto("/collections")
    resize(page, POSES[5])
    expect(page.locator(".screen-status span")).to_have_text(["Collections", "Unavailable"])
    page.get_by_role("button", name="Try again").click()
    expect(page.locator(".franchise-open")).to_have_count(1)
    expect(page.locator(".screen-status span")).to_have_text(["1 collection", "6 movies"])
    assert calls == ["GET", "GET"]


def test_retry_failed_build_joins_running_job(page, franchise):
    page.route("**/api/collections?*", lambda r: r.fulfill(
        status=503, json=dict(error="Build failed", retry_build=True)), times=1)
    page.route("**/api/collections/build_cache", lambda r: r.fulfill(
        status=409, json=dict(status="cache build already in progress", progress=62)))
    page.goto("/collections")
    page.get_by_role("button", name="Try again").click()
    expect(page.get_by_role("progressbar")).to_have_attribute("aria-valuenow", "62")
    expect(page.locator(".franchise-open")).to_have_count(1)
    expect(page.locator("#loading-overlay")).to_be_hidden()
