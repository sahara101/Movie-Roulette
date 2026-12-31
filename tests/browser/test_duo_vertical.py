"""Stacked Book keeps the movie header and collection list visible above the fold."""
import sys

import pytest

from duo_viewport import POSES, check_geometry, resize
from test_duo_book import installed
from test_duo_collection_scroll import browser_context_options

expect = pytest.importorskip("playwright.sync_api").expect
COVER, BOOK = POSES[1], POSES[7]
VERTICAL = (669, 951, (49, 0, 20, 0), "tabletop")


def check_lower(page, selector):
    box = check_geometry(page, selector, VERTICAL)
    assert box["top"] >= VERTICAL[1] / 2 + 19
    expect(page.locator(selector)).to_be_in_viewport()
    return box


def test_movie_header_stays_put_while_reading_and_revisiting_picks(installed):
    page = installed
    page.goto("/?id=2")
    resize(page, VERTICAL)
    expect(page.locator("#collectionButton")).to_be_visible()
    title = page.locator("#title")
    expect(title).to_have_text("Beacon")
    for selector in ("#cover", "#title", "#year_duration", "#genres"):
        assert check_geometry(page, selector, VERTICAL)["bottom"] <= VERTICAL[1] / 2 - 19
    for selector in ("#collectionButton", "#btn_watch", "#btn_next_movie", "#trailer_link", "#saveButton", "#description"):
        check_lower(page, selector)
    header = title.bounding_box()
    page.locator("#moreDescription").tap()
    expect(page.locator("#moreDescription")).to_have_attribute("aria-expanded", "true")
    page.locator("#credits").scroll_into_view_if_needed()
    check_lower(page, "#credits")
    assert page.locator("#morePicks").evaluate("el => el.scrollTop > 0")
    assert title.bounding_box() == header
    page.locator("#suggestions .poster-link").first.tap()
    expect(title).not_to_have_text("Beacon")
    expect(page.locator("#previousPick")).to_be_visible()
    assert page.locator("#morePicks").evaluate("el => el.scrollTop == 0")
    page.locator("#previousPick").tap()
    expect(title).to_have_text("Beacon")
    page.locator("#saveButton").tap()
    for pose in (BOOK, COVER, VERTICAL):
        resize(page, pose)
        expect(page.locator("#saveButton")).to_have_attribute("aria-pressed", "true")
        expect(page.locator(".hero-actions")).to_have_count(1)
        host = "#morePicks" if pose == VERTICAL else "#movieContent"
        expect(page.locator(host + " #btn_watch")).to_be_visible()


def test_stacked_header_leaves_room_for_now_playing(installed, options, movies):
    from test_now_playing_parity import ART, fake_socket

    options.update(show_now_watching_card=True, use_next_button=False)
    movies[1]["title"] = "A Very Long Movie Title Across the Mountains and Out to Sea"
    page = installed
    fake_socket(page)
    page.route("**/api/now_playing", lambda route: route.fulfill(json=dict(
        active=True, title="Aurora", service="plex", tmdb_id=1, year=2021, poster_proxy=ART,
        username="Alex", status="PAUSED", position_seconds=1800, total_seconds=5400)))
    page.goto("/?id=2")
    resize(page, VERTICAL)
    expect(page.locator("#nw_pct")).to_have_text("33%")
    expect(page.locator("#collectionButton")).to_be_visible()
    now = check_geometry(page, "#now_watching_card", VERTICAL)
    poster = check_geometry(page, "#cover", VERTICAL)
    assert now["bottom"] <= poster["top"] < poster["bottom"] <= VERTICAL[1] / 2 - 19
    assert check_geometry(page, "#title", VERTICAL)["top"] >= now["bottom"]
    check_lower(page, "#btn_watch")
    expect(page.locator("#btn_next_movie")).to_have_count(0)
    expect(page.locator("#suggestions")).to_be_hidden()


@pytest.mark.parametrize("warning", [False, True])
def test_collection_overview_and_selected_movie_share_the_lower_pane(installed, franchise, warning):
    page = installed
    collection = franchise["collections"][0]
    collection.update(overview="A journey over six summits. " * 22, poster_path="/summit.jpg")
    sys.modules["routes.cinema"].tmdb_service.get_collection_details = lambda key: dict(
        collection, parts=collection["movies"])
    page.goto("/?id=2" if warning else "/collections")
    resize(page, VERTICAL)
    trigger = page.locator("#collectionButton" if warning else ".franchise-open")
    trigger.tap()
    upper = ".series-parts" if warning else ".series-index"
    expect(page.locator(upper)).to_be_visible()
    assert check_geometry(page, upper, VERTICAL)["bottom"] <= VERTICAL[1] / 2 - 19
    check_lower(page, ".series-bottom")
    check_lower(page, ".series-overview")
    overview = page.locator(".series-overview")
    expect(overview).to_contain_text("2002–2007")
    expect(overview).to_contain_text("A journey over six summits.")
    expect(overview.locator("progress")).to_have_attribute("max", "6")
    if not warning:
        expect(overview.locator("progress")).to_have_attribute("value", "1")
    check_lower(page, "#request_collection_movies")
    overview.evaluate("el => el.scrollTop = el.scrollHeight")
    assert overview.evaluate("el => el.scrollTop > 0")
    check_lower(page, "#request_collection_movies")
    selected = page.locator(".series-parts .movie-row" if warning else ".modal-movie-card .card_left").nth(1)
    selected.tap()
    expect(page.locator(".series-movie")).to_have_attribute("aria-label", "Crosswind")
    expect(overview).to_be_hidden()
    check_lower(page, ".series-movie")
    page.locator(".series-movie .panel-head > .icon-btn").tap()
    expect(selected).to_be_focused()
    expect(overview).to_be_visible()
    resize(page, BOOK)
    expect(overview).to_be_hidden()
    resize(page, VERTICAL)
    check_lower(page, ".series-bottom")
    page.locator(".collection-panel .panel-head > .icon-btn" if warning else "#collection_modal_close").tap()
    expect(trigger).to_be_focused()
