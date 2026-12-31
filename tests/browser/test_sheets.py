"""Windows on a phone: a sheet on the bottom edge that a finger can pull away."""
import pytest

from duo_viewport import POSES, resize
from test_duo_collection_scroll import browser_context_options

expect = pytest.importorskip("playwright.sync_api").expect


def swipe(target, distance, step=12, pause=0):
    """Send the touch events of one finger moving straight down."""
    target.evaluate("""async (node, [distance, step, pause]) => {
        const box = node.getBoundingClientRect();
        const x = box.left + box.width / 2, y = box.top + Math.min(20, box.height / 2);
        const send = (type, offset) => {
            const touch = new Touch({identifier: 1, target: node, clientX: x, clientY: y + offset});
            const event = new TouchEvent(type, {bubbles: true, cancelable: true, changedTouches: [touch],
                touches: type === 'touchend' ? [] : [touch]});
            node.dispatchEvent(event);
            return event.defaultPrevented;
        };
        send('touchstart', 0);
        for (let offset = step; offset <= distance; offset += step) {
            await new Promise(resolve => setTimeout(resolve, pause));
            send('touchmove', offset);
        }
        send('touchend', distance);
    }""", [distance, step, pause])


@pytest.fixture
def phone(page, browser):
    if browser.browser_type.name != "chromium":
        pytest.skip("Only Chromium lets a test construct touches")
    page.set_viewport_size(dict(width=390, height=844))
    return page


def test_filmography_is_a_sheet_with_films_first(phone):
    phone.goto("/?id=2")
    opener = phone.locator("#credits button").first
    opener.click()
    sheet = phone.locator("dialog.filmography")
    films = sheet.locator(".poster-link")
    expect(films).to_have_count(4)
    box = sheet.bounding_box()
    assert (box["x"], box["width"], box["y"] + box["height"]) == (0, 390, 844)
    assert films.first.bounding_box()["y"] < 300
    expect(sheet.get_by_label("Sort filmography")).to_be_hidden()
    sheet.locator(".credit-filters").click()
    expect(sheet.get_by_label("Sort filmography")).to_be_visible()

    swipe(sheet.locator(".panel-head"), 60, pause=50)  # Too short and too slow to count.
    expect(sheet).to_be_visible()
    expect(sheet).to_have_css("transform", "none")
    sheet.evaluate("node => { node.scrollTop = 200; }")
    swipe(films.nth(1), 420)
    expect(sheet).to_be_visible()
    sheet.evaluate("node => { node.scrollTop = 0; }")
    swipe(sheet.locator(".panel-head"), 420)
    expect(sheet).to_have_count(0)
    expect(phone.locator("#title")).to_have_text("Beacon")


@pytest.mark.parametrize("cinema", [True, False])
def test_sheet_controls_stay_clear_of_the_camera(phone, options, cinema):
    options["cinema_mode"] = cinema
    phone.route("**/api/auth/check", lambda route: route.fulfill(json={"authenticated": False}))
    phone.add_init_script("Object.defineProperty(navigator, 'standalone', {value: true})")
    phone.goto("/library")
    phone.locator("#collectionGrid .poster-link").first.wait_for()
    phone.evaluate("import('/static/js/cinema/library.js').then(ui => ui.panel('Sample window'))")
    for pose in [pose for pose in POSES if pose[0] < 499]:
        resize(phone, pose)
        width, height, (top, right, _, left), _ = pose
        close = phone.locator("dialog[open] .icon-btn").bounding_box()
        assert close["y"] >= top and close["x"] >= left
        if not phone.locator("html[data-side-nav]").count():
            assert close["x"] + close["width"] <= width - right
            box = phone.locator("dialog[open]").bounding_box()
            assert (box["x"], box["width"], box["y"] + box["height"]) == (0, width, height)


def test_every_window_can_be_pulled_away_and_opened_again(phone, franchise):
    phone.emulate_media(reduced_motion="no-preference")
    phone.goto("/?id=2")
    for opener, name in [("#searchButton", "#searchDialog"), ("#filterButton", "#filterDialog")]:
        for _ in range(2):
            phone.locator(opener).click()
            window = phone.locator(name)
            expect(window).to_be_visible()
            swipe(window.locator(".panel-head"), 700)
            expect(window).to_be_hidden()
    phone.goto("/collections")
    for _ in range(2):
        phone.get_by_role("button", name="Mountain series").click()
        window = phone.locator("#collection_modal")
        expect(window).to_be_visible()
        swipe(window.locator(".collection-info-header"), 700)
        expect(window).to_be_hidden()
