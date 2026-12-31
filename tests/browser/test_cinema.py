"""Regression coverage for the v5 views and optional integrations."""
import os
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

expect = pytest.importorskip("playwright.sync_api").expect


def capture(page, name):
    folder = os.environ.get("MOVIE_ROULETTE_CAPTURES")
    if folder:
        Path(folder).mkdir(exist_ok=True, parents=True)
        page.evaluate("document.fonts.ready")
        page.screenshot(path=Path(folder) / (name + ".png"), animations="disabled")


def fits(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


@pytest.mark.parametrize("width", [360, 390, 768, 1024, 1407])
def test_device_alignment_and_navigation(page, width):
    page.route("**/clients?*", lambda route: route.fulfill(json=[]))
    page.route("**/api/web_client_info", lambda route: route.fulfill(json={
        "service": "plex", "machineId": "screen", "url": "https://plex.test/"
    }))
    page.set_viewport_size(dict(width=width, height=906))
    page.goto("/")
    expect(page.locator("#welcome")).to_be_visible()
    expect(page.locator(".mr-links a")).to_have_text(["Discover", "Library", "Collections", "Requests", "Poster"])
    capture(page, "discover-" + str(width))
    fits(page)
    page.locator("#btn_get_movie").click()
    expect(page.locator("#title")).to_be_visible()
    page.locator("#btn_watch").click()
    control = page.get_by_role("button", name="Check again")
    expect(control).to_be_visible()
    web = page.get_by_role("link", name="Open in Plex")
    expect(web).to_be_visible()
    assert "/web/index.html#!/server/screen/details?key=/library/metadata/" in web.get_attribute("href")
    capture(page, "player-" + str(width))
    fits(page)
    alignment = control.evaluate("""button => {
        const midY = r => r.y + r.height / 2;
        const midX = r => r.x + r.width / 2;
        const rect = button.getBoundingClientRect();
        const icon = button.querySelector('i').getBoundingClientRect();
        const range = document.createRange();
        range.selectNodeContents(button.lastChild);
        const label = range.getBoundingClientRect();
        return [
            midY(rect) - midY(icon), midY(rect) - midY(label),
            midX(rect) - midX(button.closest('dialog').getBoundingClientRect()),
            midX(rect) - (icon.left + label.right) / 2,
        ];
    }""")
    assert max(map(abs, alignment)) <= 2, alignment
    control.click()
    expect(control).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("dialog[open]")).to_have_count(0)


def test_seerr_search_and_requests(page):
    page.route("**/api/requests/status", lambda route: route.fulfill(json=dict(service="seerr", available=True)))
    history = []

    def store_request(route):
        payload = route.request.post_data_json
        assert payload["movie_id"] == 5 and payload["service"] == "seerr" and payload["scope"]
        history.append(dict(id=5, title=payload["title"], provider="seerr", requested_at=1700000000))
        route.fulfill(json={"success": True})

    page.route("**/api/request_movie", store_request)
    page.route("**/api/requests/recent", lambda route: route.fulfill(json={"movies": history}))
    page.goto("/requests")
    expect(page.locator("#requestProvider")).to_contain_text("Seerr")
    capture(page, "requests")
    page.locator("#requestQuery").fill("mountains")
    page.locator("#requestQuery").press("Enter")
    expect(page.locator("#requestGrid .card-title")).to_have_text(["Aurora", "Evergreen"])
    expect(page.get_by_role("button", name="Watch Aurora")).to_be_visible()
    page.get_by_role("button", name="Request Evergreen").click()
    expect(page.locator("#notice")).to_contain_text("Requested through Seerr")
    expect(page.locator("#requestGrid .action").last).to_be_disabled()
    page.locator("#clearQuery").click()
    expect(page.locator("#requestGrid .poster-card")).to_have_count(0)
    expect(page.locator("#recentGrid .card-title")).to_have_text("Evergreen")
    page.reload()
    expect(page.locator("#recentGrid .card-title")).to_have_text("Evergreen")


def test_unconfigured_requests_have_setup_and_still_search(page):
    page.set_viewport_size(dict(width=360, height=740))
    page.goto("/requests")
    setup = page.get_by_role("link", name="Set up requests")
    expect(setup).to_have_attribute("href", "/settings#requests")
    capture(page, "requests-phone")
    page.locator("#requestQuery").fill("Aurora")
    page.get_by_role("button", name="Search", exact=True).click()
    expect(page.locator("#requestGrid .poster-card")).to_have_count(2)
    expect(page.get_by_role("button", name="Request Evergreen")).to_have_count(0)
    fits(page)


def test_watchlo_details(page, options):
    options.update(tracking_provider="watchlo", tracking_enabled=True)
    page.route("**/api/library/movie/*", lambda route: route.fulfill(json={
        "credits": {"crew": [dict(id=17, name="Alex Lane", job="Director")]},
        "tracking_provider": "watchlo", "tracking_url": "/watchlo/movie/2",
    }))
    page.goto("/?id=2")
    logo = page.locator('#externalLinks [alt="Watchlo"]')
    expect(logo).to_be_visible()
    assert logo.evaluate("image => image.decode().then(() => image.naturalWidth)") == 192
    expect(page.locator('#externalLinks [title="Open on Watchlo"]')).to_have_attribute("href", "/watchlo/movie/2")
    expect(page.locator('#externalLinks [alt="Trakt"]')).to_have_count(0)
    expect(page.locator('a[href="/settings#tracking"]')).to_have_text("Watchlo")


def test_simkl_details(page, options):
    options.update(tracking_provider="simkl", tracking_enabled=True)
    page.route("**/api/library/movie/*", lambda route: route.fulfill(json={
        "credits": {"crew": [dict(id=17, name="Alex Lane", job="Director")]},
        "tracking_provider": "simkl", "tracking_url": "https://api.simkl.com/redirect?tmdb=2",
    }))
    page.goto("/?id=2")
    expect(page.locator('#externalLinks [alt="SIMKL"]')).to_be_visible()
    expect(page.locator('a[href="/settings#tracking"]')).to_have_text("SIMKL")


def test_now_watching_and_detail(page, options):
    options.update(show_now_watching_card=True)
    page.route("**/api/now_playing", lambda route: route.fulfill(json={
        "active": True, "title": "Aurora", "status": "PAUSED", "position_seconds": 300,
        "total_seconds": 1800, "service": "plex", "tmdb_id": 1, "username": "Alex",
    }))
    page.goto("/")
    expect(page.locator("#nw_label")).to_have_text("Paused")
    expect(page.locator("#nw_pct")).to_have_text("17%")
    expect(page.locator("#nw_time_left")).to_have_text("25m left")
    expect(page.locator("#nw_share_btn")).to_be_visible()
    page.locator("#nowPlayingDetails").click()
    expect(page.locator(".detail-layout")).to_contain_text("An unexpected discovery.")
    expect(page.locator(".detail-layout")).not_to_contain_text("Set up requests")


@pytest.mark.parametrize("width,cinema", [(390, True), (1407, True), (390, False), (1407, False)])
def test_franchises_with_requests(page, app, options, width, cinema):
    options["cinema_mode"] = cinema
    prefix = "" if cinema else "original-"
    scope = app.test_client().get("/api/discovery?mode=options").get_json()["scope"]
    page.set_viewport_size(dict(width=width, height=906))
    page.route("https://roulette.test/socket.io/*", lambda route: route.abort())
    page.route("**/current_service", lambda route: route.fulfill(json={"service": "plex"}))
    page.route("**/api/auth/check", lambda route: route.fulfill(json={"authenticated": False}))
    page.route("**/api/requests/status", lambda route: route.fulfill(json=dict(service="ombi", available=True)))
    parts = [
        dict(title="Aurora", id=1, release_date="2010-03-01", in_library=True, is_watched=True),
        dict(title="Beacon", id=2, release_date="2014-06-02", in_library=True),
        dict(title="Evergreen", id=5, release_date="2017-09-10", is_watched=True),
        dict(title="Ridge", id=6, release_date="2020-07-12"),
        dict(title="Stream", id=7, release_date="2022-05-04", is_requested=True),
    ]
    page.route("**/api/collections?*", lambda route: route.fulfill(json={
        "scope": scope, "service": "plex",
        "tracking_provider_label": "SIMKL", "tracking_provider": "simkl",
        "collections": [dict(id=1, name="Mountain series", overview="Across five summits.", movies=parts),
                        dict(id=2, name="Lowland", movies=parts[:2])],
    }))
    ids = []

    def requested(route):
        assert route.request.headers["x-csrftoken"] == "fixture-token"
        assert route.request.post_data_json["scope"] == scope
        assert route.request.post_data_json["service"] == "ombi"
        ids.append(route.request.post_data_json["movie_id"])
        route.fulfill(json={"success": True})

    page.route("**/api/request_movie", requested)
    page.goto("/collections")
    expect(page.locator(".collection-card")).to_have_count(2)
    capture(page, prefix + "franchises-" + str(width))
    fits(page)
    page.locator("#search-collections").fill("Evergreen")
    expect(page.locator(".collection-card")).to_have_count(1)
    page.locator("#random-collection-btn").click()
    modal = page.locator("#collection_modal")
    expect(modal).to_contain_text("On SIMKL")
    expect(modal.get_by_role("button", name="Rewatch Aurora")).to_be_visible()
    expect(modal.get_by_role("button", name="Watch Beacon")).to_be_visible()
    request = modal.locator("#request_collection_movies")
    expect(request).to_have_text("Request Missing Movies (2)")
    expect(request).to_be_enabled()
    page.evaluate("document.fonts.ready")
    assert modal.locator(".collection-movie-actions > *").evaluate_all("""controls => controls.every(button => {
        const card = button.closest('.collection-card').getBoundingClientRect();
        const r = button.getBoundingClientRect();
        return r.top >= card.top - 1 && r.bottom <= card.bottom + 1;
    })""")
    capture(page, prefix + "franchise-detail-" + str(width))
    modal.get_by_role("button", name="Watch Beacon").click()
    with page.expect_response("**/play_movie/tv") as playback:
        page.get_by_text("Den player", exact=True).click()
    assert playback.value.ok
    assert playback.value.request.method == "POST"
    assert playback.value.request.post_data_json == dict(scope=scope, movie_id="2")
    request.click()
    page.get_by_role("button", name="Cancel", exact=True).click()
    assert ids == []
    request.click()
    page.get_by_role("button", name="Request Movies", exact=True).click()
    expect(request).to_have_count(0)
    assert ids == [5, 6]
    page.keyboard.press("Escape")
    expect(modal).to_be_hidden()
    fits(page)


@pytest.mark.parametrize("cinema", [True, False])
@pytest.mark.parametrize("width", [390, 1280])
def test_request_and_watch_buttons_line_up(page, options, width, cinema):
    options.update(cinema_mode=cinema)
    page.set_viewport_size(dict(width=width, height=900))
    role = "First character with a long name / Second character (voice)"
    films = [dict(id=i, title=f"Film {i}", release_date=f"{2000 + i}-01-01", character=role if i % 3 == 0 else "Herself")
             for i in range(1, 9)]
    page.route("**/api/requests/status", lambda r: r.fulfill(json=dict(service="seerr", available=True)))
    page.route("**/api/auth/check", lambda r: r.fulfill(json=dict(authenticated=False)))
    page.route("**/api/library/person/*", lambda r: r.fulfill(json=dict(id=17, name="Alex Lane", credits=dict(cast=films))))
    page.route("**/api/library/movie/*", lambda r: r.fulfill(json=dict(
        title="Aurora", credits=dict(cast=[dict(id=17, name="Alex Lane", character="Herself")]))))
    page.goto("/requests")
    page.locator("#requestQuery").fill("Aurora")
    page.keyboard.press("Enter")
    page.locator("#requestGrid .poster-link").first.click()
    page.get_by_role("button", name="Alex Lane").click()
    cards = page.locator(".filmography .poster-card")
    expect(cards.locator(".action")).to_have_count(len(films))
    rows = {}
    for card, button in cards.evaluate_all("""cards => cards.map(card =>
            [card, card.querySelector('.action')].map(el => Math.round(el.getBoundingClientRect().top)))"""):
        rows.setdefault(card, set()).add(button)
    assert len(rows) > 1 and all(len(tops) == 1 for tops in rows.values()), rows

    parts = [dict(id=1, title="Aurora", release_date="2001-01-01", library_id="1"),
             dict(id=5, title="Evergreen", release_date="2005-01-01"),
             dict(id=4, title="Encore", release_date="2006-01-01", library_id="4", watched=True)]
    page.evaluate("""async parts => {
        const films = await import('/static/js/cinema/details.js');
        films.showCollection({name: 'Mountain series', parts}, films.collectionProgress(parts, 1));
    }""", parts)
    buttons = page.locator(".series-parts .action")
    expect(buttons).to_have_text(["Watch", "Request", "Rewatch"])
    edges = buttons.evaluate_all("els => els.map(el => el.getBoundingClientRect()).map(r => [r.left, r.right].map(Math.round))")
    assert edges == [edges[0]] * 3, edges


def test_selecting_search_text_does_not_close_the_window(page):
    page.goto("/")
    page.locator("#searchButton").click()
    dialog, field = page.locator("#searchDialog"), page.locator("#movie_search")
    field.fill("Aurora")
    box = field.bounding_box()
    middle = box["y"] + box["height"] / 2
    page.mouse.move(box["x"] + 60, middle)
    page.mouse.down()
    page.mouse.move(20, middle, steps=5)
    page.mouse.up()
    expect(dialog).to_be_visible()
    page.mouse.click(20, middle)
    expect(dialog).to_be_hidden()


def test_search_keeps_results_and_follows_the_arrow_keys(page):
    held = []
    page.route("**/api/discovery?*query=au*", lambda route: held.append(route))
    page.goto("/")
    page.locator("#searchButton").click()
    field, rows = page.locator("#movie_search"), page.locator("#search_results .movie-row")
    field.fill("a")
    expect(rows).to_have_count(3)
    field.press("ArrowDown")
    expect(rows.nth(0)).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(rows.nth(1)).to_be_focused()
    page.keyboard.press("ArrowUp")
    page.keyboard.press("ArrowUp")
    expect(field).to_be_focused()

    with page.expect_request("**/api/discovery?*query=au*"):
        field.fill("au")
    expect(rows).to_have_count(3)
    field.press("Enter")  # These rows answer the previous search.
    expect(page.locator("#searchDialog")).to_be_visible()
    held[0].fallback()
    expect(rows).to_have_count(1)
    field.press("Enter")
    expect(page.locator("#title")).to_have_text("Aurora")


def test_notice_waits_for_the_pointer_and_undoes(page):
    page.goto("/?id=2")
    save, notice = page.locator("#saveButton"), page.locator("#notice")
    save.click()
    expect(notice).to_have_text("Saved to Library")
    notice.hover()
    page.wait_for_timeout(3600)
    expect(notice).to_be_visible()
    notice.click()
    expect(notice).to_be_hidden()
    save.click()
    expect(save).to_have_attribute("aria-pressed", "false")
    notice.get_by_role("button", name="Undo").click()
    expect(save).to_have_attribute("aria-pressed", "true")
    expect(notice).to_have_text("Saved to Library")
    page.mouse.move(5, 5)
    expect(notice).to_be_hidden()


def test_cleared_recent_picks_can_return(page):
    page.goto("/?id=2")
    page.locator("#searchButton").click()
    page.locator("#movie_search").fill("Aurora")
    page.locator("#search_results .movie-row").click()
    expect(page.locator("#title")).to_have_text("Aurora")
    page.locator("#recentButton").click()
    page.get_by_role("button", name="Clear recent picks").click()
    expect(page.locator("#previousPick")).to_be_hidden()
    page.locator("#notice").get_by_role("button", name="Undo").click()
    page.locator("#previousPick").click()
    expect(page.locator("#title")).to_have_text("Beacon")
    page.locator("#recentButton").click()
    expect(page.locator("dialog[open] .movie-row")).to_have_count(2)
