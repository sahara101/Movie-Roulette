"""Use real touch input on the standalone navigation and nested dialog controls."""
import base64

import pytest

from duo_viewport import POSES, check_geometry, check_rail_button, resize
from test_duo_access import duo
from test_duo_book import installed
from test_duo_collection_scroll import browser_context_options

expect = pytest.importorskip("playwright.sync_api").expect
COVER, WIDE, BOOK, TABLETOP = POSES[1], POSES[6], POSES[7], POSES[8]
RESERVED = (382, 678, (0, 0, 34, 0), None)
MIRRORED = (466, 678, (0, 0, 34, 84), None)
UPRIGHT = (669, 951, (49, 0, 20, 0), "book")
SIDE_STATUS = (951, 669, (0, 84, 34, 0), "book")


@pytest.mark.parametrize("origin, route", [
    ("discover", "/?id=2"), ("grid", "/grid_view"), ("requests", "/requests"),
    ("collection", "/collections"), ("filmography", "/?id=2"),
])
def test_full_cast_opens_across_from_the_movie_in_book_mode(installed, franchise, origin, route):
    page = installed
    cast = [dict(id=i, name=f"Performer {i}", character=f"Hiker {i}") for i in range(1, 9)]
    crew = [dict(id=17, name="Alex Lane", department="Directing", job="Director")]
    page.route("**/api/library/movie/*", lambda r: r.fulfill(json=dict(credits=dict(cast=cast, crew=crew))))
    page.goto(route)
    resize(page, SIDE_STATUS)
    movie = page.locator("dialog.movie-panel")
    if origin == "discover":
        movie = page.locator("#movieContent")
    elif origin == "collection":
        page.locator(".franchise-open").tap()
        page.get_by_role("button", name="Details for Beacon").tap()
    elif origin == "grid":
        page.locator("#randomGrid .poster-link").first.tap()
    elif origin == "requests":
        page.locator("#requestQuery").fill("mountains")
        page.locator("#requestQuery").press("Enter")
        page.locator("#requestGrid .poster-link").first.tap()
    elif origin == "filmography":
        page.locator("#credits").get_by_role("button", name="Alex Lane").tap()
        page.locator(".credit-list .poster-link").first.tap()
        movie = page.locator(".credit-detail")
    more = movie.get_by_role("button", name="View all cast")
    expect(more).to_have_text("+5" if origin == "discover" else "+3")
    more.tap()
    panel = page.get_by_role("dialog", name="Cast", exact=True)
    field = panel.get_by_role("searchbox")
    field.fill("Hiker 7")
    expect(panel.locator(".movie-row strong")).to_have_text(["Performer 7"])
    for pose in (SIDE_STATUS, COVER, BOOK):
        resize(page, pose)
        expect(field).to_have_value("Hiker 7")
        if pose == COVER:
            continue
        film = movie.bounding_box()
        people = check_geometry(page, "dialog.people-panel", pose)
        if origin in ("collection", "filmography"):
            assert people["right"] <= film["x"]
        else:
            assert people["left"] >= film["x"] + film["width"]
    panel.get_by_role("button", name="Close", exact=True).tap()
    expect(more).to_be_focused()
    expect(more).to_be_in_viewport()


def test_collection_controls_follow_the_active_dialog(installed, franchise):
    page = installed
    page.goto("/collections")
    resize(page, COVER)
    page.locator(".franchise-open").tap()
    close = "#collection_modal_close"
    check_rail_button(page, close, COVER)
    expect(page.locator(".dismiss-button")).to_be_hidden()
    page.get_by_role("button", name="Details for Beacon").tap()
    next_film = ".series-pager button:last-child"
    previous = ".series-pager button:first-child"
    expect(page.locator(previous)).to_be_disabled()
    page.locator(next_film).tap()
    movie = page.locator("dialog.series-movie")
    expect(movie).to_have_attribute("aria-label", "Crosswind")
    for pose in (COVER, RESERVED, MIRRORED, WIDE, BOOK, SIDE_STATUS, BOOK):
        resize(page, pose)
        movie.evaluate("el => el.scrollTop = el.scrollHeight")
        expect(page.locator(close)).to_be_hidden()
        expect(page.locator(".mr-links")).to_be_hidden()
        check_geometry(page, "dialog.series-movie", pose)
        buttons = [check_rail_button(page, selector, pose) for selector in (
            ".series-movie .panel-head > .icon-btn", previous, next_film)]
        assert buttons[0]["bottom"] < buttons[1]["top"] < buttons[1]["bottom"] < buttons[2]["top"]
        expect(movie.locator(".series-pager")).to_contain_text("2 / 6")
    page.locator(previous).tap()
    expect(movie).to_have_attribute("aria-label", "Beacon")
    page.locator(".series-movie .panel-head > .icon-btn").tap()
    expect(page.get_by_role("button", name="Details for Beacon")).to_be_focused()
    check_rail_button(page, close, BOOK)
    page.locator(close).tap()
    expect(page.locator(".franchise-open")).to_be_focused()
    expect(page.locator(".mr-links")).to_be_visible()
    resize(page, COVER)
    page.locator(".franchise-open").tap()
    page.get_by_role("button", name="Details for Beacon").tap()
    for position in range(2, 7):
        page.locator(next_film).tap()
        expect(movie.locator(".series-pager")).to_contain_text(f"{position} / 6")
    expect(page.locator(next_film)).to_be_disabled()
    page.locator(".series-movie .panel-head > .icon-btn").tap()
    last = page.get_by_role("button", name="Details for Ridge")
    expect(last).to_be_focused()
    expect(last).to_be_in_viewport(ratio=.5)


def test_scrolled_movie_keeps_close_and_arrows_outside_the_clipped_panel(installed, franchise):
    page = installed
    page.route("**/api/library/movie/5", lambda route: route.fulfill(json=dict(
        id=5, title="Evergreen", release_date="2005-05-05", runtime=86,
        overview="A long journey through the mountains and a return home. " * 22)))
    page.goto("/collections")
    resize(page, SIDE_STATUS)
    # Force the panel's clipping boundary even on engines that normally let
    # fixed children escape. A nonempty button rectangle alone isn't sufficient.
    page.add_style_tag(content="dialog[open] { clip-path: inset(0 round 18px); }")
    page.locator(".franchise-open").tap()
    check_rail_button(page, "#collection_modal_close", SIDE_STATUS)
    poster = page.get_by_role("button", name="Details for Evergreen")
    poster.tap()
    movie = page.locator("dialog.series-movie")
    expect(movie.get_by_role("button", name="Request", exact=True)).to_be_visible()
    movie.evaluate("el => el.scrollTop = el.scrollHeight")
    assert movie.evaluate("el => el.scrollTop > 0")
    close = ".series-movie .panel-head > .icon-btn"
    previous = ".series-pager button:first-child"
    following = ".series-pager button:last-child"
    boxes = [check_rail_button(page, selector, SIDE_STATUS) for selector in (close, previous, following)]
    # Inspect the rendered icons, excluding the outlines, backgrounds and counter.
    shot = base64.b64encode(page.screenshot(scale="css")).decode()
    painted = page.evaluate("""async ([png, boxes]) => {
        const image = new Image();
        image.src = 'data:image/png;base64,' + png;
        await image.decode();
        const ctx = document.createElement('canvas').getContext('2d');
        return boxes.map(({x, y, width, height}) => {
            ctx.drawImage(image, x + width / 2 - 11, y + height / 2 - 11, 22, 22, 0, 0, 22, 22);
            const pixels = ctx.getImageData(0, 0, 22, 22).data;
            return pixels.some((channel, i) => i % 4 === 0 && channel > 170 && pixels[i + 1] > 120);
        });
    }""", [shot, boxes])
    assert painted == [True, True, True]
    page.locator(following).tap()
    expect(movie).to_have_attribute("aria-label", "Aurora")
    page.locator(previous).tap()
    expect(movie).to_have_attribute("aria-label", "Evergreen")
    page.locator(close).tap()
    expect(poster).to_be_focused()
    page.locator("#collection_modal_close").tap()
    expect(page.locator("dialog[open], :popover-open")).to_have_count(0)


def test_movie_falls_back_to_inline_controls_if_promotion_is_canceled(installed, franchise):
    page = installed
    page.goto("/collections")
    resize(page, SIDE_STATUS)
    page.evaluate("""() => document.addEventListener('beforetoggle', event => {
        if (event.target.matches('.series-pager')) event.preventDefault();
    }, true)""")
    page.locator(".franchise-open").tap()
    page.get_by_role("button", name="Details for Beacon").tap()
    expect(page.locator(".series-movie [popover]")).to_have_count(0)
    close = ".series-movie .panel-head > .icon-btn"
    check_geometry(page, close, SIDE_STATUS)
    page.locator(".series-pager button:last-child").tap()
    expect(page.locator(".series-movie")).to_have_attribute("aria-label", "Crosswind")
    page.locator(close).tap()
    check_rail_button(page, "#collection_modal_close", SIDE_STATUS)
    page.locator("#collection_modal_close").tap()
    expect(page.locator("dialog[open], :popover-open")).to_have_count(0)


def test_discover_series_navigation_uses_the_same_rail(installed):
    page = installed
    page.goto("/?id=2")
    resize(page, COVER)
    page.locator("#collectionButton").tap()
    expect(page.locator(".collection-dismiss")).to_be_hidden()
    first = page.locator(".collection-panel .movie-row").first
    first.tap()
    movie = page.locator("dialog.series-movie")
    expect(movie).to_have_attribute("aria-label", "Aurora")
    check_rail_button(page, ".series-pager button:last-child", COVER)
    page.locator(".series-pager button:last-child").tap()
    expect(movie).to_have_attribute("aria-label", "Beacon")
    resize(page, TABLETOP)
    upper = check_geometry(page, ".collection-panel", TABLETOP)
    lower = check_geometry(page, ".series-movie", TABLETOP)
    assert upper["bottom"] < lower["top"]
    resize(page, BOOK)
    page.locator(".series-pager button:first-child").tap()
    expect(movie).to_have_attribute("aria-label", "Aurora")
    page.locator(".series-movie .panel-head > .icon-btn").tap()
    expect(first).to_be_focused()
    check_rail_button(page, ".collection-panel .panel-head > .icon-btn", BOOK)
    page.locator(".collection-panel .panel-head > .icon-btn").tap()
    expect(page.locator("dialog[open]")).to_have_count(0)


def test_person_panes_and_back_survive_rotation(installed):
    page = installed
    page.goto("/?id=2")
    resize(page, TABLETOP)
    page.locator("#credits").get_by_role("button", name="Alex Lane").tap()
    panel = page.locator(".credit-browser")
    person = panel.locator(".person-profile")
    expect(person).to_be_visible()
    for pose in (TABLETOP, UPRIGHT):
        resize(page, pose)
        a = check_geometry(page, ".credit-list", pose)
        b = check_geometry(page, ".credit-detail", pose)
        assert a["bottom"] < b["top"] if pose == TABLETOP else a["right"] < b["left"]
        toggle = panel.locator(".credit-filters")
        expect(toggle).to_have_attribute("aria-expanded", "false")
        toggle.tap()
        filters = panel.locator(".browse-tools select")
        expect(filters).to_have_count(4)
        for control in filters.all():
            expect(control).to_be_visible()
            assert control.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        toggle.tap()
    field = panel.locator("input[type=search]")
    field.fill("beacon")
    field.blur()
    poster = panel.locator(".poster-link")
    poster.tap()
    expect(panel.locator(".film-detail")).to_be_visible()
    for pose in (TABLETOP, BOOK, COVER, BOOK):
        resize(page, pose)
        assert panel.locator(".credit-list").is_visible() == bool(pose[3])
        expect(field).to_have_value("beacon")
        expect(panel.locator(".film-detail")).to_be_visible()
        if pose != TABLETOP:
            back = check_rail_button(page, ".credit-head button", pose)
            center = panel.locator(".credit-head button i").bounding_box()
            assert abs(center["x"] + center["width"] / 2 - back["x"] - back["width"] / 2) <= 1
            check_rail_button(page, ".credit-browser .panel-head .icon-btn", pose)
    panel.locator(".credit-head button").tap()
    expect(poster).to_be_focused()
    expect(person).to_be_visible()
    expect(panel.locator(".credit-head button")).to_be_hidden()


def test_grid_back_returns_to_filtered_library(installed):
    page = installed
    page.goto("/library")
    resize(page, COVER)
    page.locator("#collectionQuery").fill("Bea")
    expect(page.locator("#collectionGrid .card-title")).to_have_text(["Beacon"])
    page.locator("#openGrid").tap()
    expect(page.locator("#randomGrid .poster-card").first).to_be_visible()
    for pose in (COVER, TABLETOP, BOOK):
        resize(page, pose)
        expect(page.locator(".grid-back")).to_have_count(1)
        if pose == TABLETOP:
            expect(page.locator(".random-picks .grid-back")).to_be_visible()
        else:
            check_rail_button(page, ".mr-tools .grid-back", pose)
    page.locator(".grid-back").tap()
    expect(page.locator("#collectionGrid .card-title")).to_have_text(["Beacon"])
    expect(page.locator("#collectionQuery")).to_have_value("Bea")


@pytest.mark.parametrize("admin", [True, False])
def test_cover_picker_matches_access_and_keeps_search(duo, admin):
    page = duo
    page.route("**/api/user_cache/stats", lambda route: route.fulfill(json={}))
    if not admin:
        page.route("**/api/auth/check", lambda r: r.fulfill(json=dict(
            authenticated=True, is_admin=False, service_type="plex_managed")))
    page.goto("/settings#clients")
    resize(page, COVER)
    picker = page.locator("#settingsCategory")
    expect(picker).to_be_visible()
    choices = picker.locator("option").evaluate_all("nodes => nodes.map(n => n.value)")
    actual = page.locator(".settings-tabs a").evaluate_all("links => links.map(a => a.dataset.tab)")
    assert choices == actual
    assert ("clients" in choices and "media" in choices) if admin else not ({"clients", "media", "auth"} & set(choices))
    for pose in (COVER, RESERVED, POSES[2]):
        resize(page, pose)
        expect(page.locator(".settings-tabs")).to_be_hidden()
        check_geometry(page, "#settingsCategory", pose)
        if pose != POSES[2]:
            check_rail_button(page, ".mr-tools .mr-return", pose)
            check_rail_button(page, "#sideFind", pose)
            expect(page.locator("#findSetting")).to_be_hidden()
        for value in choices:
            picker.select_option(value)
            expect(page.locator(".settings-content")).to_have_attribute("data-tab", value)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
            assert page.locator(".settings-content").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    resize(page, BOOK)
    expect(picker).to_be_hidden()
    expect(page.locator(".settings-tabs .active")).to_have_attribute("data-tab", choices[-1])
    resize(page, COVER)
    expect(picker).to_have_value(choices[-1])
    page.locator("#sideFind").tap()
    expect(page.locator("#settingQuery")).to_be_focused()
    check_rail_button(page, "#settingsSearch .finder-bar button", COVER)
    page.locator("#settingsSearch .finder-bar button").tap()
    expect(page.locator("#settingsSearch")).not_to_be_visible()
