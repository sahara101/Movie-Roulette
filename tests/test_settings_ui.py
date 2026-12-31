"""Browser coverage for settings. Every request is fulfilled by a synthetic fixture."""
import os
from pathlib import Path
import shutil
from urllib.parse import urlsplit

from flask import Flask, render_template
import pytest

from utils.appearance import CHOICES

pytestmark = pytest.mark.skipif(os.getenv('RUN_BROWSER_TESTS') != '1',
                                reason='Set RUN_BROWSER_TESTS=1 to run Chromium checks')
pw = pytest.importorskip("playwright.sync_api")
ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "https://movie-roulette.test"


@pytest.fixture(scope="module")
def browser():
    with pw.sync_playwright() as driver:
        chromium = shutil.which("chromium") or driver.chromium.executable_path
        if not Path(chromium).exists():
            pytest.skip("Install Chromium to run settings browser checks")
        browser = driver.chromium.launch(executable_path=chromium)
        yield browser
        browser.close()


class SettingsPage:
    def __init__(self, browser):
        self.page = browser.new_page(viewport={"width": 1366, "height": 900})
        self.page.set_default_timeout(3500)
        self.page.add_init_script("window.open = () => null")
        self.page.route("**/*", self.respond)
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.writes = []
        self.reject = False
        self.settings = {
            "plex": {"enabled": True, "url": "https://plex.test", "token": "***",
                     "movie_libraries": ["Movies", "Classics"]},
            "features": {"heroui_theme": False},
            "auth": {"enabled": True, "passkey_enabled": True},
            "clients": {"apple_tv": {}, "tvs": {"instances": {}}},
            "request_services": {"default": "auto"},
            "seerr": {"enabled": True, "url": "https://seerr.test", "api_key": "***"},
        }
        self.auth = {"username": "Alex", "authenticated": True, "is_admin": True, "service_type": "local"}
        self.env = {}
        self.tracking = {
            "provider": "none", "provider_label": "None", "env_controlled": False,
            "providers": {name: {"configured": True, "connected": False} for name in ("trakt", "simkl", "watchlo")},
        }
        self.prefs = {"show_now_watching_card": False, "show_pick_wheel": True, "pick_wheel_sound": False,
                      "load_movie_on_start": True, "enable_movie_logos": False, "mobile_truncation": False}

    def open(self, fragment="", *, cinema=True, modern=False, disabled=False, no_servers=False):
        app = Flask("fixture", template_folder=str(ROOT / "web"))
        app.secret_key = "synthetic-browser-fixture"
        with app.test_request_context("/settings"):
            self.look = {"theme": "cinema" if cinema else "modern", "movie_backdrop": "cinema"}
            self.pages = {
                (theme, backdrop): render_template(
                    "settings.html", version="test", csrf_token=lambda: "fixture-csrf",
                    cinema_mode=theme == "cinema", movie_backdrop=backdrop, heroui_theme=modern,
                    settings_disabled=disabled, auth_enabled=True, no_services_configured=no_servers,
                )
                for theme in ("cinema", "modern") for backdrop in ("cinema", "faded", "glow")
            }
        self.page.goto(ORIGIN + "/settings" + fragment)
        if not disabled:
            self.page.locator(".settings-tabs .active").wait_for()

    def respond(self, route):
        request = route.request
        url = urlsplit(request.url)
        path = url.path
        if url.netloc != "movie-roulette.test":
            self.errors.append("Unexpected external request to " + url.netloc)
            return route.abort()
        if path == "/settings":
            return route.fulfill(content_type="text/html", body=self.pages[tuple(self.look.values())])
        if path.startswith("/static/"):
            return route.fulfill(path=ROOT / path[1:])
        if request.method != "GET":
            if request.headers.get("x-csrftoken") != "fixture-csrf":
                self.errors.append("Missing CSRF for " + path)
            body = request.post_data_json
            self.writes.append((request.method, path, body))
            if self.reject:
                return route.fulfill(status=400, json={"error": "Rejected by server"})
            if path == "/api/tracking/provider":
                self.tracking.update(provider=body["provider"], provider_label=body["provider"].title())
                return route.fulfill(json={"tracking": self.tracking})
            if path == "/api/user/preferences":
                (key, value), = body.items()
                if key in self.look:
                    self.look[key] = value
                    self.page.context.add_cookies([dict(name=CHOICES[key][0], value=value, url=ORIGIN)])
                else:
                    self.prefs[key] = value
                return route.fulfill(json={"updated": body})
            if path in ("/trakt/authorize", "/simkl/authorize"):
                key = "verification_url" if path.startswith("/trakt") else "verification_uri"
                return route.fulfill(json={key: "https://provider.test/pin", "user_code": "1234AB", "interval": 0.1})
            if path == "/watchlo/connect" and body["token"] != "wlo_valid":
                return route.fulfill(status=400, json={"error": "Watchlo did not accept this token."})
            if path in ("/trakt/poll", "/simkl/poll", "/watchlo/connect"):
                self.tracking["providers"][path.split("/")[1]]["connected"] = True
            return route.fulfill(json={"status": "success"})
        responses = {
            "/api/auth/check": self.auth,
            "/api/user/preferences": self.prefs,
            "/api/settings": {"settings": self.settings, "env_overrides": self.env},
            "/api/tracking/status": self.tracking,
            "/api/auth/users": [],
            "/api/settings/managed_users": {},
            "/api/auth/passkey/list": [],
            "/api/user_cache/stats": {},
        }
        return route.fulfill(json=responses.get(path, {}))


@pytest.fixture
def settings(browser):
    fixture = SettingsPage(browser)
    yield fixture
    fixture.page.close()
    assert not fixture.errors


@pytest.mark.parametrize("provider", ["trakt", "simkl"])
def test_account_flow_stays_on_tracking(settings, provider):
    settings.open("#tracking", no_servers=True)
    page = settings.page
    page.locator(".tracking-provider-option", has_text=provider).click()
    page.locator(".trakt-connect-button").click()
    pw.expect(page.locator(".dialog-content a")).to_have_attribute("href", "https://provider.test/pin")
    pw.expect(page.locator(".tracking-provider-state.is-connected")).to_have_text("Active")
    assert page.url.endswith("#tracking")
    assert [path for _, path, _ in settings.writes] == [
        "/api/tracking/provider", f"/{provider}/authorize", f"/{provider}/poll"
    ]


def test_watchlo_token_can_be_corrected_in_the_dialog(settings):
    settings.open("#tracking", no_servers=True)
    page = settings.page
    page.locator(".tracking-provider-option", has_text="Watchlo").click()
    page.get_by_role("button", name="Connect Watchlo Account").click()
    dialog = page.get_by_role("dialog", name="Connect to Watchlo")
    pw.expect(dialog.get_by_role("link")).to_have_attribute("href", "https://watchlo.tv/settings?modal=api-tokens")
    field = dialog.get_by_label("API token")
    pw.expect(field).to_be_focused()
    pw.expect(field).to_have_attribute("type", "password")
    field.fill("wlo_old")
    field.press("Enter")
    pw.expect(dialog.get_by_role("alert")).to_have_text("Watchlo did not accept this token.")
    pw.expect(field).to_have_value("wlo_old")
    field.fill(" wlo_valid ")
    dialog.get_by_role("button", name="Connect", exact=True).click()
    pw.expect(dialog).to_have_count(0)
    pw.expect(page.locator(".tracking-provider-state.is-connected")).to_have_text("Active")
    pw.expect(page.get_by_role("button", name="Disconnect from Watchlo")).to_be_visible()
    assert settings.writes == [
        ("PUT", "/api/tracking/provider", {"provider": "watchlo"}),
        ("POST", "/watchlo/connect", {"token": "wlo_old"}),
        ("POST", "/watchlo/connect", {"token": "wlo_valid"}),
    ]


def test_request_settings_and_error_feedback(settings):
    settings.open("#requests")
    page = settings.page
    assert page.locator(".settings-content h2").all_text_contents() == ["Seerr", "Ombi", "Request Services"]
    page.get_by_label("Plex Service Override").select_option("ombi")
    notice = page.locator("#settingsNotice")
    pw.expect(notice).to_have_text("Plex Service Override saved")
    assert notice.bounding_box()["height"] < 65
    assert settings.writes[-1] == ("POST", "/api/settings/request_services", {"plex_override": "ombi"})
    settings.reject = True
    switch = page.get_by_role("switch", name="Enable Ombi")
    switch.press("Space")
    pw.expect(page.locator("#settingsError")).to_contain_text("Rejected by server")
    pw.expect(switch).to_have_attribute("aria-checked", "false")
    page.get_by_label("Dismiss error").click()
    pw.expect(page.locator("#settingsError")).not_to_be_visible()



@pytest.mark.parametrize("role", ["plex", "plex_managed", "jellyfin", "emby", "local"])
def test_user_preferences_and_restricted_search(settings, role):
    settings.auth.update(is_admin=False, service_type=role)
    settings.open("#requests")
    page = settings.page
    tabs = page.locator(".settings-tabs")
    assert tabs.locator('[href="#requests"]').count() == 0
    assert tabs.locator('[href="#clients"]').count() == int(role == "local")
    assert page.locator('[data-setting="seerr.api_key"]').count() == 0
    page.keyboard.press("/")
    query = page.locator("#settingQuery")
    query.fill("seerr")
    pw.expect(page.locator("#settingTotal")).to_have_text("No matching settings")
    query.fill("now watching")
    query.press("Enter")
    switch = page.get_by_role("switch", name="Now Watching Card")
    pw.expect(switch).to_be_focused()
    switch.press("Enter")
    pw.expect(page.locator("#settingsNotice")).to_have_text("Now Watching Card on")
    assert settings.writes == [("PUT", "/api/user/preferences", {"show_now_watching_card": True})]
    assert page.locator("[data-setting='features.heroui_theme']").count() == 0


@pytest.mark.parametrize("cinema", [True, False])
@pytest.mark.parametrize("role", ["admin", "plex", "plex_managed"])
def test_start_logos_and_truncation_are_personal(settings, role, cinema):
    settings.auth.update(is_admin=role == "admin", service_type="local" if role == "admin" else role)
    # The shared value is the opposite. The account's own choice wins.
    settings.settings["features"].update(load_movie_on_start=False, enable_movie_logos=True, mobile_truncation=True)
    settings.env["features"] = {"mobile_truncation": True}
    settings.open("#features", cinema=cinema, modern=not cinema)
    page = settings.page
    for name, on in (("Load Movie on Page Start", True), ("Movie Title Logos", False)):
        switch = page.get_by_role("switch", name=name)
        pw.expect(switch).to_have_attribute("aria-checked", str(on).lower())
        switch.click()
        pw.expect(page.locator("#settingsNotice")).to_have_text(f"{name} {'off' if on else 'on'}")
    pw.expect(page.get_by_role("switch", name="Mobile Description Truncation")).to_be_disabled()
    assert settings.writes == [("PUT", "/api/user/preferences", {"load_movie_on_start": False}),
                               ("PUT", "/api/user/preferences", {"enable_movie_logos": True})]


@pytest.mark.parametrize("admin", [True, False])
def test_poster_wheel_is_a_personal_cinema_choice(settings, admin):
    settings.auth["is_admin"] = admin
    page = settings.page
    settings.open("#features")
    wheel = page.get_by_role("switch", name="Poster Wheel")
    pw.expect(wheel).to_have_attribute("aria-checked", "true")
    wheel.click()
    pw.expect(page.locator("#settingsNotice")).to_have_text("Poster Wheel off")
    pw.expect(wheel).to_have_attribute("aria-checked", "false")
    sound = page.get_by_role("switch", name="Wheel Sound")
    pw.expect(sound).to_have_attribute("aria-checked", "false")
    sound.click()
    pw.expect(page.locator("#settingsNotice")).to_have_text("Wheel Sound on")
    assert settings.writes == [("PUT", "/api/user/preferences", {"show_pick_wheel": False}),
                               ("PUT", "/api/user/preferences", {"pick_wheel_sound": True})]
    settings.open("#features", cinema=False, modern=True)
    page.reload()
    pw.expect(page.get_by_role("switch", name="Now Watching Card")).to_be_visible()
    assert wheel.count() == 0 and sound.count() == 0


@pytest.mark.parametrize("admin,width", [(True, 1180), (False, 320)])
def test_theme_choice_is_personal_and_restores_focus(settings, admin, width):
    settings.auth["is_admin"] = admin
    page = settings.page
    page.set_viewport_size(dict(width=width, height=780))
    settings.open("#features")
    group = page.get_by_role("group", name="Theme", exact=True)
    pw.expect(group.get_by_role("button")).to_have_count(2)
    assert not page.locator('[data-setting="features.heroui_theme"], [data-setting="appearance.cinema"]').count()
    pw.expect(page.get_by_role("switch", name="Homepage Mode")).to_have_count(int(admin))
    preview = page.get_by_role("link", name="Preview widget")
    pw.expect(preview).to_have_count(int(admin))
    if admin:
        pw.expect(preview).to_have_attribute("href", "/?preview=homepage")
    for theme, body in [("Modern", "heroui-theme"), ("Cinema", "cinema-mode")]:
        button = group.get_by_role("button", name=theme)
        pw.expect(button).to_have_attribute("aria-pressed", "false")
        button.press("Enter")
        pw.expect(page.locator("body." + body)).to_be_visible()
        pw.expect(button).to_have_attribute("aria-pressed", "true")
        pw.expect(button).to_be_focused()
        assert page.url.endswith("/settings#features")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert settings.writes.pop() == ("PUT", "/api/user/preferences", {"theme": theme.lower()})
        assert not settings.writes


def test_blocked_theme_cookie_leaves_current_theme_selected(settings):
    settings.page.add_init_script("Object.defineProperty(document, 'cookie', {get: () => '', set() {}})")
    settings.open("#features")
    group = settings.page.get_by_role("group", name="Theme", exact=True)
    group.get_by_role("button", name="Modern").click()
    pw.expect(settings.page.locator("#themeError")).to_contain_text("Allow cookies")
    pw.expect(group.get_by_role("button", name="Cinema")).to_have_attribute("aria-pressed", "true")


def test_refused_look_keeps_the_saved_one(settings):
    settings.open("#features")
    settings.reject = True
    page = settings.page
    page.get_by_role("group", name="Theme", exact=True).get_by_role("button", name="Modern").click()
    pw.expect(page.locator("#themeError")).to_have_text("Couldn’t change the theme. Rejected by server")
    options = page.get_by_role("radiogroup", name="Movie backdrop")
    options.get_by_text("Faded", exact=True).click()
    pw.expect(page.get_by_text("Couldn’t save Movie backdrop. Rejected by server")).to_be_visible()
    pw.expect(options.get_by_role("radio", name="Cinema")).to_be_checked()
    pw.expect(page.locator("html")).to_have_attribute("data-movie-backdrop", "cinema")


@pytest.mark.parametrize("cinema, modern", [(True, False), (False, False), (False, True)])
def test_keyboard_find_and_history(settings, cinema, modern):
    settings.open("#tracking", cinema=cinema, modern=modern)
    page = settings.page
    page.keyboard.press("/")
    query = page.locator("#settingQuery")
    query.fill("watch together")
    query.press("Enter")
    switch = page.get_by_role("switch", name="Watch Together")
    pw.expect(switch).to_be_focused()
    switch.click()
    pw.expect(page.locator("#settingsNotice")).to_have_text("Watch Together on")
    assert settings.writes == [("POST", "/api/settings/plex", {"watch_together_enabled": True})]
    page.go_back()
    pw.expect(page.locator(".settings-tabs .active")).to_have_attribute("href", "#tracking")
    page.locator(".settings-tabs [href='#integrations']").click()
    pw.expect(page.locator(".settings-content h2")).to_have_text(["System", "TMDB"])
    page.locator(".settings-tabs [href='#requests']").click()
    pw.expect(page.locator(".settings-content h2")).to_have_text(["Seerr", "Ombi", "Request Services"])
    page.locator(".settings-tabs [href='#tracking']").click()
    pw.expect(page.locator(".settings-content h2")).to_have_text(["Watch Tracking"])


@pytest.mark.parametrize("width", [320, 390, 768, 1366])
def test_settings_fit_viewport(settings, width):
    page = settings.page
    page.set_viewport_size({"width": width, "height": 780})
    settings.open()
    for tab in ["media", "features", "tracking", "requests", "clients", "integrations", "auth", "cache"]:
        page.locator(f".settings-tabs [href='#{tab}']").click()
        pw.expect(page.locator(".settings-tabs .active")).to_have_attribute("href", "#" + tab)
        assert page.evaluate("document.documentElement.scrollWidth") == width, tab
        assert page.locator(".settings-tabs").evaluate("el => el.scrollWidth <= el.clientWidth"), tab


@pytest.mark.parametrize("width", [320, 390, 1147])
def test_smart_tv_spacing_and_backdrop_preference(settings, width):
    page = settings.page
    page.set_viewport_size(dict(width=width, height=893))
    settings.settings['clients']['apple_tv']['enabled'] = True
    settings.open("#clients")
    page.evaluate("document.fonts.ready")
    buttons = page.locator(".smart-tv-section .tv-controls button")
    pw.expect(buttons).to_have_count(2)
    a, b = [buttons.nth(i).bounding_box() for i in range(2)]
    assert b["x"] >= a["x"] + a["width"] + 8 or b["y"] >= a["y"] + a["height"] + 8
    assert page.locator(".no-tvs").bounding_box()["y"] >= b["y"] + b["height"] + 12
    output = os.getenv("MOVIE_ROULETTE_CAPTURES")
    if output:
        page.screenshot(path=Path(output) / f"clients-{width}.png", animations="disabled")
    page.locator('.settings-tabs [href="#features"]').click()
    options = page.get_by_role('radiogroup', name="Movie backdrop")
    pw.expect(options.get_by_role("radio", name="Cinema")).to_be_checked()
    options.get_by_text("Faded", exact=True).click()
    pw.expect(page.locator("html")).to_have_attribute("data-movie-backdrop", "faded")
    page.reload()
    pw.expect(options.get_by_role("radio", name="Faded")).to_be_checked()
    options.evaluate("group => group.scrollIntoView({block: 'center'})")
    if output:
        page.screenshot(path=Path(output) / f"backdrop-settings-{width}.png", animations="disabled")
    options.get_by_text("Soft glow", exact=True).click()
    pw.expect(page.locator('html')).to_have_attribute("data-movie-backdrop", "glow")
    pw.expect(page.locator("#settingsNotice")).to_have_text("Movie backdrop saved")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert settings.writes == [("PUT", "/api/user/preferences", {"movie_backdrop": value}) for value in ("faded", "glow")]


@pytest.mark.parametrize("cinema, modern", [(True, False), (False, True)])
def test_update_notes_are_readable_and_dismissible(settings, cinema, modern):
    page = settings.page
    page.route("**/api/check_version*", lambda route: route.fulfill(json=dict(
        update_available=True, show_popup=True, current_version="6.0.0", latest_version="6.1.0",
        changelog="## What's new\n\n### Added\n\n- **Library** at `/library`\n- <img src=x>\n" + "- Fix\n" * 40,
        download_url="https://github.com/sahara101/Movie-Roulette/releases/tag/v6.1.0")))
    settings.open("#integrations", cinema=cinema, modern=modern)
    page.get_by_role("button", name="Check for Updates").click()
    dialog = page.locator(".trakt-confirm-dialog")
    pw.expect(dialog).to_contain_text("Version 6.1.0 is now available (you have 6.0.0)")
    notes = dialog.locator(".changelog-content")
    pw.expect(notes.locator("strong")).to_have_text("Library")
    pw.expect(notes.locator("code")).to_have_text("/library")
    assert "###" not in notes.inner_text() and "<img src=x>" in notes.inner_text()
    assert notes.locator("img").count() == 0
    pw.expect(dialog.get_by_text("View Release", exact=True)).to_be_in_viewport(ratio=1)
    if output := os.getenv("MOVIE_ROULETTE_CAPTURES"):
        page.wait_for_timeout(400)
        page.screenshot(path=Path(output) / f"update-{'cinema' if cinema else 'modern'}.png", animations="disabled")
    dialog.get_by_text("Dismiss", exact=True).click()
    pw.expect(dialog).to_have_count(0)
    assert ("POST", "/api/dismiss_update", {"version": "6.1.0"}) in settings.writes


@pytest.mark.parametrize("width", [390, 1147])
def test_cache_status_and_partial_refresh(settings, width):
    page = settings.page
    page.set_viewport_size(dict(width=width, height=893))
    stats = dict(configured=True, cache_exists=True, unwatched_count=27, all_count=92, updated_at=1798114967)
    page.route("**/api/user_cache/stats", lambda route: route.fulfill(json={
        "global_cache": {"stats": {"plex": stats, "emby": stats,
                                   "jellyfin": {"configured": False, "cache_exists": False}}}
    }))
    triggered = []

    def refresh(route):
        name = route.request.post_data_json["service"]
        triggered.append(name)
        route.fulfill(json={"success": name != "emby"}, status=500 if name == "emby" else 200)

    page.route("**/api/refresh_global_cache", refresh)
    settings.open("#cache")
    pw.expect(page.get_by_text("Last file update")).to_have_count(2)
    pw.expect(page.locator(".cache-service-card")).to_have_count(2)
    pw.expect(page.get_by_text("Cinema and Modern share the same Plex movie files", exact=False)).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    if output := os.getenv("MOVIE_ROULETTE_CAPTURES"):
        page.screenshot(path=Path(output) / f"cache-{width}.png", animations="disabled")
    page.get_by_role("button", name="Refresh All").click()
    pw.expect(page.locator("#settingsError")).to_contain_text("Could not start a refresh for emby")
    assert sorted(triggered) == ["emby", "plex"]
    pw.expect(page.locator("#settingsNotice")).to_be_empty()


def test_environment_and_disabled_settings(settings):
    settings.tracking["env_controlled"] = True
    settings.env = {"plex": {"url": True, "token": True, "movie_libraries": True}}
    settings.open("#tracking")
    assert settings.page.locator(".tracking-provider-option:disabled").count() == 4
    settings.page.locator(".settings-tabs [href='#media']").click()
    pw.expect(settings.page.get_by_role("switch", name="Enable Plex")).to_be_disabled()
    settings.open(disabled=True)
    pw.expect(settings.page.locator(".settings-disabled")).to_be_visible()
    assert settings.page.locator(".settings-tabs").count() == 0
    assert not settings.writes

