"""Use the real sign-in, setup and settings templates with offline session fixtures."""
import os
from pathlib import Path

from flask import render_template
import pytest

from duo_viewport import check_geometry, check_rail_button, resize as resize_viewport

expect = pytest.importorskip("playwright.sync_api").expect


@pytest.fixture
def duo(page, app):
    @app.get("/login")
    def login_page():
        return render_template("login.html", cinema_mode=True, heroui_theme=False,
                               services=dict(plex=True, jellyfin=True, emby=True),
                               any_service_enabled=True, login_backdrop_enabled=False)

    @app.get("/setup")
    def setup_page():
        return render_template("setup.html", cinema_mode=True, heroui_theme=False)

    @app.get("/settings")
    def settings_page():
        return render_template("settings.html", cinema_mode=True, heroui_theme=False,
                               settings_disabled=False, version="5.5.8")

    @app.get("/disabled")
    def disabled_page():
        return render_template("settings.html", cinema_mode=True, heroui_theme=False,
                               settings_disabled=True, version="5.5.8")

    page.route("**/api/auth/check", lambda r: r.fulfill(json=dict(authenticated=True, is_admin=True)))
    page.route("**/api/user/preferences", lambda r: r.fulfill(json={}))
    page.route("**/api/settings", lambda r: r.fulfill(json=dict(env_overrides={}, settings=dict(
        plex=dict(enabled=True, movie_libraries=["Movies"]), clients=dict(apple_tv=dict(enabled=True)),
        jellyfin={}, emby={}, features=dict(use_filter=True), tracking={}, trakt={}, simkl={},
    ))))
    page.route("**/api/appletv/scan", lambda r: r.fulfill(json=dict(devices=[])))
    page.add_init_script("Object.defineProperty(navigator, 'standalone', {value: true})")
    return page


def resize(page, width, height, *, left=0, right=0, pose=""):
    resize_viewport(page, (width, height, (18, right, 22, left), pose or None))
    page.evaluate("document.fonts.ready")


def capture(page, name):
    folder = os.getenv("MOVIE_ROULETTE_CAPTURES")
    if folder:
        target = Path(folder) / "duo-access"
        target.mkdir(exist_ok=True, parents=True)
        page.screenshot(path=target / f"{name}.png", animations="disabled")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


@pytest.mark.parametrize("route", ("login", "setup"))
def test_signed_out_launch_plays_the_sign(duo, route):
    duo.add_init_script("Object.defineProperty(navigator, 'standalone', {value: true})")
    duo.goto("/" + route)
    expect(duo.locator("#splash-icon")).to_be_visible()
    expect(duo.locator("#splash-overlay")).to_have_count(0, timeout=5000)
    expect(duo.locator("#username")).to_be_visible()


@pytest.mark.parametrize("route", ["login", "setup"])
def test_access_folds_without_losing_edits(duo, route):
    duo.goto("/" + route)
    username = duo.locator("#username")
    username.fill("sample-viewer")
    for width, height, left, right, pose in [
        (382, 580, 0, 0, ""), (466, 678, 0, 64, ""), (678, 466, 54, 0, ""),
        (678, 340, 0, 54, ""), (669, 951, 0, 0, ""), (951, 669, 0, 0, ""),
        (951, 669, 0, 0, "book"), (669, 951, 0, 0, "tabletop"),
    ]:
        resize(duo, width, height, left=left, right=right, pose=pose)
        capture(duo, f"{route}-{width}-{height}-{pose}")
        if min(width, height) >= 600:
            expect(duo.locator(".screen-status span")).to_have_text([
                "Movie Roulette", "Sign in" if route == "login" else "Setup"
            ])
        else:
            expect(duo.locator(".screen-status")).to_have_count(0)
        expect(username).to_be_focused()
        expect(username).to_have_value("sample-viewer")
    if route == "login":
        duo.locator("#media-server-toggle").press("ArrowDown")
        expect(duo.locator("#plex-login-btn")).to_be_focused()
        duo.locator("#jellyfin-login-btn").click()
        resize(duo, 678, 340, right=54)
        capture(duo, "media-dialog")
        duo.locator("#cancel-jellyfin-auth").click()
        expect(duo.locator("#jellyfin-auth-modal")).to_be_hidden()


def test_settings_and_search_across_orientations(duo):
    duo.goto("/settings#clients")
    expect(duo.locator(".settings-content")).to_have_attribute("data-tab", "clients")
    for width, height, left, right, pose in [
        (382, 580, 0, 0, ""), (466, 678, 0, 64, ""), (678, 466, 54, 0, ""),
        (678, 340, 0, 54, ""), (669, 951, 0, 0, ""), (951, 669, 0, 0, ""),
        (951, 669, 0, 0, "book"), (669, 951, 0, 0, "tabletop"),
    ]:
        resize(duo, width, height, left=left, right=right, pose=pose)
        if pose:
            window = (width, height, (18, right, 22, left), pose)
            for selector in (".settings-tabs", ".settings-content", ".version-label"):
                check_geometry(duo, selector, window)
            if pose == "book":
                check_rail_button(duo, "#sideFind", window)
                expect(duo.locator("#findSetting")).to_be_hidden()
            else:
                check_geometry(duo, "#findSetting", window)
            assert duo.evaluate("document.documentElement.scrollHeight <= innerHeight + 1")
        capture(duo, f"clients-{width}-{height}-{pose}")
    status = duo.locator(".screen-status span")
    expect(status).to_have_text(["Settings", "Clients"])
    duo.locator('.settings-tabs [data-tab="tracking"]').click()
    expect(status).to_have_text(["Settings", "Watch Tracking"])
    duo.locator('.settings-tabs [data-tab="clients"]').click()
    duo.locator("#findSetting").click()
    search = duo.locator("#settingQuery")
    search.fill("Apple TV")
    expect(status).to_have_text(["Settings", "Clients"])
    resize(duo, 678, 340, right=54)
    expect(search).to_be_focused()
    capture(duo, "finder-landscape")
    duo.get_by_role("button", name="Close search").click()
    duo.get_by_role("button", name="Configure Apple TV").click()
    capture(duo, "client-dialog-landscape")
    duo.keyboard.press("Escape")
    expect(duo.locator(".apple-tv-panel")).to_have_count(0)
    duo.goto("/disabled")
    resize(duo, 669, 951)
    expect(duo.locator(".screen-status span")).to_have_text(["Settings", "Disabled"])


@pytest.mark.parametrize("width,height", [(466, 678), (951, 669)])
def test_settings_fill_the_space_beside_the_rail(duo, width, height):
    duo.goto("/settings#features")
    resize(duo, width, height, right=84)
    header = duo.locator(".settings-header").bounding_box()
    section = duo.locator(".settings-section").first.bounding_box()
    assert header["x"] <= 34
    assert 0 <= width - 84 - (section["x"] + section["width"]) <= 12
    assert header["x"] + header["width"] >= section["x"] + section["width"]


def test_sign_in_columns_meet_at_the_center_of_the_open_screen(duo):
    duo.goto("/login")
    resize(duo, 951, 669, right=84)
    left = duo.locator("#media-server-toggle").bounding_box()
    right = duo.locator("#username").bounding_box()
    assert abs(left["x"] + left["width"] + right["x"] - 951) <= 2
    assert abs(left["width"] - right["width"]) <= 1
    expect(duo.locator(".separator")).to_be_hidden()
    resize(duo, 669, 951)
    assert abs(duo.locator("#media-server-toggle").bounding_box()["x"] - duo.locator("#username").bounding_box()["x"]) <= 1
    expect(duo.locator(".separator")).to_be_visible()


@pytest.mark.parametrize("pose", [(466, 678, 84), (678, 340, 54), (951, 669, 84)])
def test_settings_update_keeps_its_buttons_in_view(duo, pose):
    duo.route("**/api/check_version*", lambda route: route.fulfill(json=dict(
        update_available=True, show_popup=True, current_version="6.0.0", latest_version="6.1.0",
        changelog="### Added\n" + "- **Library** uses `/library`\n" * 30, download_url="https://github.com/")))
    duo.goto("/settings#integrations")
    resize(duo, pose[0], pose[1], right=pose[2])
    duo.get_by_role("button", name="Check for Updates").click()
    dialog = duo.locator(".trakt-confirm-dialog")
    expect(dialog.locator("li strong").first).to_have_text("Library")
    expect(dialog.locator("li code").first).to_have_text("/library")
    for name in ("Dismiss", "View Release"):
        check_geometry(duo, f".dialog-buttons :text-is('{name}')", (pose[0], pose[1], (18, pose[2], 22, 0), None))


def test_rail_menu_lists_the_account_choices(duo, options):
    options.update(auth_enabled=True)
    duo.goto("/")
    resize(duo, 466, 678, right=84)
    duo.locator("#moreActions").click()
    duo.locator(".user-menu-trigger").click()
    for name in ("Settings", "Sign out"):
        choice = duo.locator(".user-dropdown").get_by_role("link", name=name)
        assert choice.bounding_box()["width"] > 180
        choice.click(trial=True)


def test_side_navigation_is_a_local_reversible_setting(duo):
    duo.goto("/settings#features")
    resize(duo, 951, 669, pose="book")
    switch = duo.locator('[data-setting="appearance.side_navigation"] [role=switch]')
    html = duo.locator("html")
    calls = []
    duo.on("request", lambda r: calls.append(r.url) if r.method != "GET" else None)
    expect(switch).to_have_attribute("aria-checked", "true")
    expect(html).to_have_attribute("data-side-nav", "right")
    duo.locator("#sideFind").click()
    expect(duo.locator("#settingQuery")).to_be_focused()
    duo.keyboard.press("Escape")
    switch.click()
    expect(switch).to_have_attribute("aria-checked", "false")
    assert html.get_attribute("data-side-nav") is None
    duo.reload()
    resize(duo, 466, 678, right=84)
    expect(switch).to_have_attribute("aria-checked", "false")
    assert html.get_attribute("data-side-nav") is None
    switch.click()
    expect(html).to_have_attribute("data-side-nav", "right")
    assert not calls
