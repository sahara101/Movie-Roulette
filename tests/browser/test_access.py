"""Exercise setup and login in the browser without contacting identity providers."""
import os
from pathlib import Path

from flask import render_template, request
import pytest

from duo_viewport import POSES, resize

expect = pytest.importorskip("playwright.sync_api").expect


@pytest.mark.parametrize("width,cinema", [(390, True), (1407, True), (360, False)])
def test_media_accounts_keyboard_and_login_layout(page, app, width, cinema):
    @app.get("/login")
    def login_page():
        return render_template("login.html", cinema_mode=cinema, heroui_theme=False,
                               services={"plex": True, "jellyfin": True, "emby": True},
                               any_service_enabled=True, login_backdrop_enabled=False)

    app.add_url_rule("/api/auth/check", "identity", lambda: dict(authenticated=False))
    page.set_viewport_size(dict(width=width, height=860))
    page.goto("/login")
    page.evaluate("document.fonts.ready")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not page.evaluate("performance.getEntriesByType('resource').some(entry => entry.name.includes('icon.mp4'))")
    expect(page.locator("#password")).to_have_attribute("autocomplete", "current-password")
    if cinema:
        folder = os.getenv("MOVIE_ROULETTE_CAPTURES")
        if folder:
            Path(folder).mkdir(exist_ok=True, parents=True)
            page.screenshot(path=Path(folder) / f"login-{width}.png", animations="disabled")
        reveal = page.locator('[aria-controls="password"]')
        reveal.click()
        expect(page.locator("#password")).to_have_attribute("type", "text")
        reveal.click()
        expect(page.locator("#password")).to_have_attribute("type", "password")
    picker = page.locator("#media-server-toggle")
    picker.press("ArrowDown")
    expect(page.locator("#plex-login-btn")).to_be_focused()
    expect(page.locator("#media-server-menu .dropdown-item")).to_have_count(3)
    expect(picker).to_have_attribute("aria-expanded", "true")
    page.keyboard.press("Escape")
    expect(picker).to_be_focused()
    expect(picker).to_have_attribute("aria-expanded", "false")
    picker.click()
    page.locator("#jellyfin-login-btn").click()
    expect(page.locator("#jellyfin-auth-modal")).to_be_visible()
    page.locator("#cancel-jellyfin-auth").click()
    expect(page.locator("#jellyfin-auth-modal")).to_be_hidden()


def test_plex_sign_in_leaves_no_token_in_the_browser(page, app):
    app.add_url_rule("/login", "login_page", lambda: render_template(
        "login.html", cinema_mode=True, heroui_theme=False, services={"plex": True},
        any_service_enabled=True, login_backdrop_enabled=False))
    app.add_url_rule("/api/auth/check", "identity", lambda: dict(authenticated=False))
    app.add_url_rule("/plex/auth", "plex", lambda: dict(auth_url="about:blank", pin_id=77))
    app.add_url_rule("/api/auth/plex/check_pin/77", "pin", lambda: dict(status="success", token="synthetic-session"))
    app.add_url_rule("/plex/callback", "callback", lambda: f"<p>{request.args['pinID']} {request.args['token']}</p>")
    page.add_init_script("window.open = () => ({closed: false, location: {}, close() {}})")
    page.goto("/login")
    page.evaluate("localStorage.setItem('plex-auth-token', 'left by an older version')")
    page.reload()
    stored = "JSON.stringify([{...localStorage}, {...sessionStorage}])"
    page.wait_for_function("!localStorage.getItem('plex-auth-token')")
    page.locator("#media-server-toggle").click()
    page.locator("#plex-login-btn").click()
    page.wait_for_url("**/plex/callback?**")
    expect(page.locator("p")).to_have_text("77 synthetic-session")
    assert "synthetic-session" not in page.evaluate(stored) and "plex-auth-token" not in page.evaluate(stored)


def test_create_admin_account(page, app):
    @app.get("/setup")
    def setup_page():
        return render_template("setup.html", cinema_mode=True, heroui_theme=False)

    page.set_viewport_size(dict(width=320, height=700))
    page.goto("/setup")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#password").fill("synthetic-value")
    page.locator("#confirm_password").fill("other-value")
    notice = page.locator("#password-match")
    expect(notice).to_have_text("Passwords do not match")
    page.locator("#confirm_password").fill("synthetic-value")
    expect(notice).to_have_text("Passwords match")
    page.locator('[aria-controls="confirm_password"]').click()
    expect(page.locator("#confirm_password")).to_have_attribute("type", "text")
    expect(page.locator("#password")).to_have_attribute("type", "password")


def cross_into(page, button, menu):
    """Move down in small steps, as a hand does, so a gap below the button counts."""
    if not page.evaluate("matchMedia('(hover: hover)').matches"):
        pytest.skip("This browser reports no mouse")
    box = button.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    expect(menu).to_be_visible()
    target = menu.bounding_box()
    while y < target["y"] + target["height"] / 2:
        y += 2
        page.mouse.move(x, y)
    page.wait_for_timeout(300)
    expect(menu).to_be_visible()
    page.mouse.move(2, 850)
    expect(menu).to_be_hidden()


@pytest.mark.parametrize("cinema", [True, False])
def test_login_services_open_on_hover(page, app, cinema):
    app.add_url_rule("/login", "login_page", lambda: render_template(
        "login.html", cinema_mode=cinema, heroui_theme=not cinema,
        services={"plex": True, "jellyfin": True, "emby": True},
        any_service_enabled=True, login_backdrop_enabled=False))
    app.add_url_rule("/api/auth/check", "identity", lambda: dict(authenticated=False))
    page.set_viewport_size(dict(width=1280, height=860))
    page.goto("/login")
    page.evaluate("document.fonts.ready")
    cross_into(page, page.locator("#media-server-toggle"), page.locator("#media-server-menu"))


def test_account_menu_stays_open_on_the_way_to_settings(page, options):
    options.update(auth_enabled=True)
    page.route("**/api/auth/check", lambda route: route.fulfill(json=dict(authenticated=True, username="alex")))
    page.set_viewport_size(dict(width=1280, height=860))
    page.goto("/library")
    page.evaluate("document.fonts.ready")
    cross_into(page, page.locator(".mr-top .user-menu-trigger"), page.locator(".mr-top .user-dropdown"))


@pytest.fixture
def signed_in(page, app, options):
    """Every Cinema page for an account with a name too long for the bar."""
    name = "maximiliana.featherstonehaugh@example.test"
    options.update(auth_enabled=True)
    app.add_url_rule("/settings", "settings", lambda: render_template(
        "settings.html", settings_disabled=False, version="6.0.0", **{
            key: options[key] for key in ("auth_enabled", "cinema_mode")}))
    page.route("**/api/auth/check", lambda route: route.fulfill(json=dict(
        authenticated=True, username=name, service_type="plex", is_admin=False)))
    page.route("**/api/settings", lambda route: route.fulfill(json=dict(env_overrides={}, settings={})))
    page.route("**/api/user/preferences", lambda route: route.fulfill(json={}))
    page.route("**/current_service", lambda route: route.fulfill(json=dict(service="plex")))
    page.route("**/api/collections?*", lambda route: route.fulfill(json=dict(collections=[])))
    return name


@pytest.mark.parametrize("width", [767, 768, 961, 1024, 1147, 1440])
def test_account_name_fits_beside_the_icon(page, signed_in, width):
    page.set_viewport_size(dict(width=width, height=800))
    for path in ("/discover", "/library", "/grid_view", "/collections", "/requests", "/settings"):
        page.goto(path)
        page.evaluate("document.fonts.ready")
        name, menu = page.locator(".mr-top .user-name"), page.locator(".mr-top .signed-in")
        expect(page.locator(".mr-top .account-name")).to_have_text(signed_in)
        trigger = page.locator(".mr-top .user-menu-trigger")
        trigger.click()
        expect(page.locator(".mr-top .user-dropdown")).to_be_visible()
        if width < 768:
            expect(name).to_be_hidden()
            expect(menu).to_be_visible()
        else:
            expect(menu).to_be_hidden()
            assert 40 <= name.bounding_box()["width"] <= 160, path
        edges = page.locator(".mr-top :is(.brand, .mr-links a, .mr-tools button):visible").evaluate_all(
            "els => els.map(el => el.getBoundingClientRect()).filter(r => r.y < 60).map(r => [r.left, r.right])")
        assert all(left[1] <= right[0] + .5 for left, right in zip(edges, edges[1:])), (path, edges)
        assert edges[-1][1] <= width and page.evaluate("document.documentElement.scrollWidth <= innerWidth"), path
        page.wait_for_load_state("networkidle")


@pytest.mark.parametrize("installed", [False, True])
@pytest.mark.parametrize("pose", POSES, ids=str)
def test_folded_and_installed_app_name_the_account(page, signed_in, pose, installed):
    if installed:
        page.add_init_script("Object.defineProperty(navigator, 'standalone', {value: true})")
    page.goto("/library")
    resize(page, pose)
    more = page.locator("#moreActions")
    if more.is_visible():
        more.click()
    page.locator(".mr-top .user-menu-trigger").click()
    shown = page.locator(".mr-top :is(.user-dropdown, .user-menu-trigger) :is(.user-name, .account-name)").evaluate_all(
        "els => els.map(el => el.getBoundingClientRect()).filter(r => r.width > 30).map(r => [r.left, r.right])")
    assert len(shown) == 1 and 0 <= shown[0][0] and shown[0][1] <= pose[0], shown
    folder = os.getenv("MOVIE_ROULETTE_CAPTURES")
    if folder:
        page.screenshot(path=Path(folder) / f"account-{POSES.index(pose)}-{installed}.png", animations="disabled")


@pytest.mark.parametrize("cinema", [True, False])
def test_login_backdrops_fade_over_each_other(page, app, cinema):
    app.add_url_rule("/login", "login_page", lambda: render_template(
        "login.html", cinema_mode=cinema, heroui_theme=not cinema, services={"plex": True},
        any_service_enabled=True, login_backdrop_enabled=True))
    app.add_url_rule("/api/auth/check", "identity", lambda: dict(authenticated=False))
    app.add_url_rule("/api/random_backdrops", "backdrops", lambda: [
        "/static/images/default_poster.png", "/static/images/no_poster.jpg"])
    page.add_init_script("""
        const every = window.setInterval;
        window.setInterval = (run, wait, ...rest) => every(run, wait === 10000 ? 2600 : wait, ...rest);
        window.fades = [];
        document.addEventListener('DOMContentLoaded', () => {
            const root = document.getElementById('backdrop-container');
            (function sample() {
                window.fades.push(Array.from(root.children, img => Number(getComputedStyle(img).opacity)));
                requestAnimationFrame(sample);
            })();
        });
    """)
    page.emulate_media(reduced_motion="no-preference")
    page.goto("/login")
    page.wait_for_function("window.fades.some(layers => layers.length === 2)")
    page.wait_for_function("window.fades.at(-1).length === 1")
    frames = [layers for layers in page.evaluate("window.fades") if len(layers) == 2]
    # The old picture stays solid below, so the page never dips to black.
    assert all(below == 1 for below, _ in frames)
    fading = [above for _, above in frames]
    assert fading == sorted(fading)
    assert any(.05 < value < .95 for value in fading)
    expect(page.locator("#backdrop-container img")).to_have_attribute("src", "/static/images/no_poster.jpg")
