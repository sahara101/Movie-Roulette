"""Use the same links, settings, and movie during live changes of the PWA window."""
import pytest

from duo_viewport import POSES, check_geometry, check_rail_button, resize

expect = pytest.importorskip("playwright.sync_api").expect
COVER, WIDE, BOOK, TABLETOP = POSES[1], POSES[6], POSES[7], POSES[8]


@pytest.fixture
def installed(page):
    page.add_init_script("Object.defineProperty(navigator,'standalone',{value:true})")
    return page


def test_placement_matches_pose_without_reloading(installed):
    page = installed
    page.goto("/library")
    query = page.locator("#collectionQuery")
    query.fill("Beacon")
    expect(page.locator("#collectionCount")).to_have_text("1 movie")
    html = page.locator("html")
    page.evaluate("window.originalTabs = document.querySelector('.mr-links')")
    for pose, edge in [
        (COVER, "right"), (POSES[2], None), (WIDE, "right"), (BOOK, "right"),
        (POSES[8], None), (POSES[5], None), ((466, 678, (0, 0, 34, 84), None), "left"),
        ((951, 669, (0, 84, 20, 0), None), "right"), ((390, 844, (59, 0, 34, 0), None), None),
        ((466, 510, (0, 84, 34, 0), None), None), ((382, 580, (0, 0, 0, 0), None), "right"),
        ((382, 678, (0, 0, 34, 0), None), "right"), ((414, 736, (20, 0, 0, 0), None), None),
    ]:
        resize(page, pose)
        assert html.get_attribute("data-side-nav") == edge, pose
        assert page.evaluate("window.originalTabs === document.querySelector('.mr-links')")
        expect(query).to_have_value("Beacon")
        expect(page.get_by_role("link", name="Library", exact=True)).to_have_attribute("aria-current", "page")
        expect(page.locator(".mr-links a")).to_have_text(["Discover", "Library", "Collections", "Requests", "Poster"])
        if edge:
            rail = page.locator(".mr-inner").bounding_box()
            content = page.locator("#collectionGrid").bounding_box()
            if edge == "right":
                assert content["x"] + content["width"] < rail["x"]
            else:
                assert content["x"] > rail["x"] + rail["width"]


def test_page_search_and_tab_positions(installed, franchise):
    page = installed
    for pose in (COVER, BOOK):
        baseline = None
        for route, field in [("/library", "#movie_search"), ("/collections", "#search-collections"),
                             ("/requests", "#requestQuery"), ("/", "#movie_search")]:
            page.goto(route)
            resize(page, pose)
            buttons = page.locator(".mr-links a")
            positions = buttons.evaluate_all("nodes => nodes.map(n=>n.getBoundingClientRect().y)")
            if baseline is None:
                baseline = positions
            assert positions == baseline
            expect(page.locator('.mr-links a[aria-current]')).to_have_attribute('href', route)
            page.locator("#searchButton, #sideFind").click()
            expect(page.locator(field)).to_be_focused()
            page.locator(field).fill("Beacon")
            resize(page, POSES[5])
            expect(page.locator(field)).to_have_value("Beacon")


def test_more_actions_shortcuts_and_orientation(installed):
    page = installed
    page.goto("/?id=1")
    expect(page.locator("#title")).to_have_text("Aurora")
    resize(page, COVER)
    more = page.get_by_role("button", name="More actions")
    popup = page.locator("#extraActions")
    more.click()
    expect(popup).to_be_visible()
    expect(popup.get_by_role("link", name="Settings")).to_be_visible()
    page.locator("#recentButton").click()
    expect(page.get_by_role("dialog", name="Recent picks")).to_be_visible()
    expect(popup).to_be_hidden()
    page.keyboard.press("Escape")
    expect(more).to_be_focused()
    more.click()
    page.locator("#btn_power").click()
    expect(page.get_by_role("dialog", name="Power on a device")).to_be_visible()
    expect(popup).to_be_hidden()
    page.keyboard.press("Escape")
    expect(more).to_be_focused()
    page.keyboard.press("h")
    expect(page.get_by_role("dialog", name="Recent picks")).to_be_visible()
    page.keyboard.press("Escape")
    more.click()
    resize(page, POSES[5])
    expect(more).to_be_hidden()
    expect(page.locator("#recentButton")).to_be_visible()
    resize(page, WIDE)
    expect(popup).to_be_hidden()
    more.click()
    page.keyboard.press("Escape")
    expect(popup).to_be_hidden()
    expect(page.locator("#title")).to_have_text("Aurora")


def test_hidden_search_keeps_tabs_in_place(installed, options, franchise):
    page = installed
    options.update(use_filter=False)
    page.goto("/library")
    resize(page, COVER)
    expect(page.locator("#searchButton, #sideFind")).to_have_count(0)
    tabs = page.locator(".mr-links")
    anchor = tabs.bounding_box()
    page.goto("/collections")
    resize(page, COVER)
    expect(page.locator("#sideFind")).to_be_visible()
    assert tabs.bounding_box() == anchor


def test_account_and_password_dialog_in_more(installed, options):
    page = installed
    options.update(auth_enabled=True, settings_disabled=True)
    account = dict(username="LongName" * 8, authenticated=True, service_type="local")
    page.route("**/api/auth/check", lambda r: r.fulfill(json=account))
    page.goto("/?id=1")
    resize(page, COVER)
    more = page.locator("#moreActions")
    more.click()
    page.locator(".user-menu-trigger").click()
    expect(page.locator("a[href='/settings']")).to_have_count(0)
    page.locator("#local-user-change-password-link").click()
    expect(page.locator("#current-password")).to_be_focused()
    for pose in (COVER, BOOK, TABLETOP, COVER):
        resize(page, pose)
        check_geometry(page, ".change-password-content", pose)
        if pose != TABLETOP:
            check_rail_button(page, "#change-password-close", pose)
    page.keyboard.press("Escape")
    expect(more).to_be_focused()
    expect(page.locator("#extraActions")).to_be_hidden()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    more.click()
    page.locator(".user-menu-trigger").click()
    page.locator("#local-user-change-password-link").click()
    page.locator("#change-password-close").click()
    expect(more).to_be_focused()


def test_uninstalled_windows_keep_horizontal_tabs(page):
    page.goto("/library")
    for pose in (COVER, WIDE, BOOK):
        resize(page, pose)
        assert page.locator("html").get_attribute("data-side-nav") is None
        expect(page.locator("#moreActions")).to_be_hidden()
        expect(page.locator("#recentButton")).to_be_visible()
