"""Touch a collection well past the first batch of results in the installed app."""
import pytest

from duo_viewport import POSES, check_geometry, check_rail_button, resize

expect = pytest.importorskip("playwright.sync_api").expect


@pytest.fixture
def browser_context_options(browser):
    # Firefox supports touch events but does not support mobile emulation.
    return {"has_touch": True, "is_mobile": browser.browser_type.name != "firefox"}


def list_position(opener):
    return opener.evaluate("""el => [
        scrollY, el.closest('.pane-results').scrollTop, el.getBoundingClientRect().top
    ]""")


def visual_viewport(page, offset, visible):
    page.evaluate("""async ([top, height]) => {
        Object.defineProperties(visualViewport, {
            offsetTop: {value: top, configurable: true}, height: {value: height, configurable: true}
        });
        visualViewport.dispatchEvent(new Event('resize'));
        await new Promise(requestAnimationFrame);
        await new Promise(requestAnimationFrame);
    }""", [offset, visible])


def check_collection_bounds(page, pose, offset, visible):
    height, (top, _, bottom, _), mode = pose[1:]
    if mode == "tabletop":
        # The transparent dialog surrounds two separately scrollable panes.
        upper = check_geometry(page, "#collection_modal .series-index", pose)
        lower = check_geometry(page, "#collection_modal .series-bottom", pose)
        assert upper["bottom"] <= height / 2 - 19
        assert lower["top"] >= height / 2 + 19
        check_geometry(page, "#collection_modal .collection-movies", pose)
        check_geometry(page, "#collection_modal .action-buttons", pose)
    else:
        upper = lower = check_geometry(page, "#collection_modal", pose)
    assert offset + top <= upper["top"]
    assert lower["bottom"] <= offset + visible - bottom


def test_open_scrolled_series_and_return_to_same_poster(page, franchise):
    page.add_init_script("Object.defineProperty(navigator, 'standalone', {value: true})")
    series = franchise["collections"]
    series.extend(dict(series[0], id=i, name=f"Series {i:02d}") for i in range(20, 84))
    page.goto("/collections")
    page.locator(".franchise-open").first.wait_for()
    resize(page, POSES[5])
    page.locator("#search-collections").fill("Series")
    page.locator("#more-collections").scroll_into_view_if_needed()
    opener = page.locator(".franchise-open").nth(39)
    opener.wait_for()
    card = page.locator("#collection-grid .collection-card").nth(39)
    layout = page.locator("#displayLayout")
    modal = page.locator("#collection_modal")
    for pose in (POSES[5], POSES[6], POSES[7], POSES[8], POSES[1], POSES[2]):
        width, height, insets, mode = pose
        resize(page, (width, height, insets, None))
        if mode:
            layout.select_option("split")
            expect(page.locator("html")).to_have_attribute("data-duo", mode)
        opener.evaluate("el => el.scrollIntoView({block: 'center', behavior: 'instant'})")
        before = list_position(opener)
        assert before[1 if mode else 0] > height
        # The visual viewport can still be offset as Safari retracts the keyboard.
        offset = 84
        visible = height - 146
        visual_viewport(page, offset, visible)
        poster = card.bounding_box()
        page.touchscreen.tap(poster["x"] + 45, poster["y"] + 90)
        expect(modal).to_be_visible()
        expect(modal.locator("h3")).to_have_text(opener.inner_text())
        check_collection_bounds(page, pose, offset, visible)
        if pose in (POSES[1], POSES[6], POSES[7]):
            check_rail_button(page, "#collection_modal_close", pose)
        else:
            check_geometry(page, "#collection_modal_close", pose)
        assert list_position(opener) == pytest.approx(before, abs=1)

        visual_viewport(page, 0, height)
        check_collection_bounds(page, pose, 0, height)
        page.locator("#collection_modal_close").tap()
        expect(modal).not_to_be_visible()
        expect(opener).to_be_focused()
        assert list_position(opener) == pytest.approx(before, abs=1)
        if mode:
            layout.select_option("auto")
