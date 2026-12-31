"""The installed app switches its neon sign on once, clear of the fold on every Duo pose."""
import pytest

from duo_viewport import POSES, check_geometry, resize

expect = pytest.importorskip("playwright.sync_api").expect


def install(page):
    # The sign leaves by itself, so remember that it loaded.
    page.add_init_script("""Object.defineProperty(navigator, 'standalone', {value: true});
        document.addEventListener('load', event => {
            if (event.target.id === 'splash-icon') window.signWidth = event.target.naturalWidth;
        }, true)""")
    page.emulate_media(reduced_motion="no-preference")


def test_sign_plays_once_and_leaves_the_page_usable(page):
    install(page)
    page.goto("/")
    icon = page.locator("#splash-icon")
    expect(icon).to_be_visible()
    page.wait_for_function("window.signWidth > 0")
    expect(page.locator("#splash-overlay")).to_have_count(0, timeout=5000)
    page.reload()
    expect(page.locator("#splash-overlay")).to_have_count(0)
    page.evaluate("location.href = '/?from-app'")
    page.wait_for_url("**/?from-app")
    expect(page.locator("#splash-overlay")).to_have_count(0)


def test_reopening_the_app_plays_it_again(page):
    install(page)
    page.goto("/")
    expect(page.locator("#splash-overlay")).to_have_count(0, timeout=5000)
    # iOS can restore the previous session's storage on the next launch.
    assert page.evaluate("sessionStorage.getItem('splashShown')") == "1"
    page.goto("/")
    expect(page.locator("#splash-icon")).to_be_visible()


@pytest.mark.parametrize("pose", POSES, ids=lambda pose: f"{pose[0]}x{pose[1]}-{pose[3] or 'flat'}")
def test_sign_fits_each_display(page, pose):
    install(page)
    # Hold the sign on screen while the display changes shape.
    page.add_init_script("""const later = window.setTimeout;
        window.setTimeout = (run, wait, ...rest) => later(run, [500, 1700, 3500].includes(wait) ? 60000 : wait, ...rest)""")
    page.goto("/")
    resize(page, pose)
    width, height, _, mode = pose
    box = check_geometry(page, "#splash-icon", (width, height, (0, 0, 0, 0), mode))
    assert box["width"] == box["height"] >= 240


def test_browser_tabs_skip_it(page):
    page.goto("/")
    expect(page.locator("#splash-overlay")).to_have_count(0)
    expect(page.locator("link[rel=apple-touch-startup-image]")).to_have_count(0)


def test_safari_gets_the_still_sign_for_the_home_screen(page):
    page.add_init_script("Object.defineProperty(navigator, 'standalone', {value: false})")
    page.goto("/")
    images = page.locator("link[rel=apple-touch-startup-image]")
    expect(images).to_have_count(2)
    sizes = images.evaluate_all("""links => Promise.all(links.map(async link => {
        const image = new Image();
        image.src = link.href;
        await image.decode();
        return [image.naturalWidth, image.naturalHeight];
    }))""")
    short, long = page.evaluate("[screen.width, screen.height].sort((a, b) => a - b).map(side => side * devicePixelRatio)")
    assert sizes == [[short, long], [long, short]]


def test_reduced_motion_shows_a_still_sign(page):
    install(page)
    page.emulate_media(reduced_motion="reduce")
    page.goto("/")
    icon = page.locator("#splash-icon")
    expect(icon).to_be_visible()
    page.wait_for_function("window.signWidth > 0")
    expect(page.locator("#splash-overlay")).to_have_count(0, timeout=5000)
