"""Exercise the deployed templates with only synthetic playback and Socket.IO events."""
import os
from pathlib import Path

import pytest
from flask import render_template

expect = pytest.importorskip("playwright.sync_api").expect

ART = "/static/images/default_poster.png"
SOCKET = """
window.events = {};
window.io = () => ({
    connected: true,
    on(name, fn) { window.events[name] = fn; },
    connect() { this.connected = true; },
    disconnect() { this.connected = false; }
});
"""


def capture(page, name):
    folder = os.getenv("MOVIE_ROULETTE_CAPTURES")
    if folder:
        Path(folder).mkdir(exist_ok=True, parents=True)
        page.evaluate("document.fonts.ready")
        page.screenshot(path=Path(folder) / (name + ".png"), animations="disabled")


def fake_socket(page):
    page.route("**/static/vendor/socket.io/socket.io.min.js",
               lambda route: route.fulfill(content_type="text/javascript", body=SOCKET))


@pytest.mark.parametrize("width", [320, 390, 1407])
def test_refresh_card_from_current_viewer_only(page, options, width):
    options.update(show_now_watching_card=True)
    page.set_viewport_size(dict(width=width, height=906))
    fake_socket(page)
    data = {"active": False}
    page.route("**/api/now_playing", lambda route: route.fulfill(json=data))
    with page.expect_response("**/api/now_playing"):
        page.goto("/")
    card = page.locator("#now_watching_card")
    expect(card).to_be_hidden()
    data.update(active=True, title="Aurora", service="plex", tmdb_id=1, year=2021, poster_proxy=ART,
                username="Alex", status="PAUSED", position_seconds=1800, total_seconds=5400)
    page.evaluate("events.now_playing_update({active:true, title:'Other viewer'})")
    expect(card).to_be_visible()
    expect(card).to_contain_text("Aurora (2021)")
    expect(card).not_to_contain_text("Other viewer")
    expect(page.locator("#nw_pct")).to_have_text("33%")
    expect(page.locator("#nw_time_left")).to_have_text("1h 0m left")
    expect(page.locator("#nw_share_btn")).to_be_enabled()
    assert page.locator("#nw_progress_fill").bounding_box()["width"] > 30
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    capture(page, "now-watching-" + str(width))

    page.route("**/api/now_playing", lambda route: route.fulfill(status=503, json={"error": "Busy"}), times=1)
    with page.expect_response("**/api/now_playing"):
        page.evaluate("events.now_playing_update({})")
    expect(card).to_be_visible()
    data.update(status="ENDING", position_seconds=5130)
    page.evaluate("events.now_playing_update({})")
    expect(page.locator("#nw_label")).to_have_text("Ending")
    expect(page.locator("#nw_pct")).to_have_text("95%")
    data.update(active=False, card_enabled=False)
    page.evaluate("events.now_playing_update({})")
    expect(card).to_be_hidden()
    assert page.evaluate("window.nowWatchingData") is None


def poster_page(app, page, state, movie=None, modern=True):
    fake_socket(page)
    @app.get("/poster")
    def poster():
        return render_template(
            "poster.html", current_poster=ART, movie=movie, start_time="2026-03-20T14:00:00+00:00",
            resume_position=1800, custom_text="On standby", heroui_theme=modern,
            features=dict(poster_mode="default" if movie else "screensaver", screensaver_interval=300,
                          poster_cinema_overlay=True),
        )
    page.route("**/poster_settings", lambda route: route.fulfill(json={"timezone": "UTC"}))
    page.route("**/playback_state/*", lambda route: route.fulfill(json=state))


@pytest.mark.parametrize("width,height,modern", [(390, 844, True), (1147, 893, False), (1440, 2100, True)])
def test_resumed_poster_progress_and_pause(page, app, width, height, modern):
    page.set_viewport_size(dict(width=width, height=height))
    # A fallback image still needs an active bar. The server has the full duration.
    movie = dict(id="1", title="Aurora", duration_hours=1, duration_minutes=0)
    state = dict(status="PAUSED", position=2700, duration=5400, session_type="STOP")
    poster_page(app, page, state, movie, modern)
    page.goto("/poster")
    bar = page.get_by_role("progressbar", name="Playback progress")
    expect(bar).to_have_attribute("aria-valuenow", "50")
    expect(page.locator("#playback-status")).to_have_text("PAUSED")
    expect(page.locator("#start-time")).to_have_text("2:00 PM")
    line = bar.bounding_box()
    track = page.locator(".progress-container").bounding_box()
    assert line["height"] >= 5 and abs(line["width"] * 2 - track["width"]) <= 1
    assert line["y"] > 0 and line["y"] + line["height"] < height
    assert page.locator("#bottomInfoContainer").bounding_box()["y"] < height
    capture(page, "poster-progress-" + str(width))
    # Updating idle preferences during a movie must not hide its progress.
    page.evaluate("events.settings_updated({poster_mode: 'screensaver', timezone: 'UTC'})")
    expect(bar).to_be_visible()
    state.update(status="ENDING", position=5490)
    page.evaluate("fetchPlaybackState()")
    expect(bar).to_have_attribute("aria-valuenow", "100")
    expect(page.locator("#playback-status")).to_have_text("ENDING")
    page.evaluate("events.set_default_poster({poster: defaultPosterUrl, custom_text: 'On standby'})")
    expect(bar).to_be_hidden()
    expect(page.locator("#custom-text")).to_be_visible()


def test_start_during_screensaver_fade_and_reject_late_response(page, app):
    page.clock.install()
    state = dict(status="PLAYING", position=3600, duration=7200)
    poster_page(app, page, state)
    page.goto("/poster")
    bar = page.get_by_role("progressbar")
    expect(bar).to_be_hidden()
    pending = []
    page.route("**/playback_state/1", lambda route: pending.append(route))
    with page.expect_request("**/playback_state/1"):
        page.evaluate("""() => {
            events.update_screensaver({poster: defaultPosterUrl + '?idle', actors: ['Actor']});
            events.movie_changed({movie:{id:'1', title:'Aurora', poster:defaultPosterUrl + '?first'},
                                duration_hours:2, start_time:'2026-03-20T14:00:00Z', resume_position:1800});
        }""")
    expect(bar).to_have_attribute("aria-valuenow", "25")
    page.evaluate("""events.movie_changed({movie:{id:'2', title:'Beacon', poster:defaultPosterUrl + '?second'},
                     duration_hours:2, start_time:'2026-03-20T14:00:00Z'})""")
    expect(bar).to_have_attribute("aria-valuenow", "50")
    pending.pop().fulfill(json=dict(status="PAUSED", position=0, duration=3600))
    page.clock.fast_forward(900)
    expect(bar).to_be_visible()
    expect(bar).to_have_attribute("aria-valuenow", "50")
    expect(page.locator("#poster-image")).to_have_attribute("src", ART + "?second")
    expect(page.locator("#playback-status")).to_have_text("NOW PLAYING")
    expect(page.locator("#custom-text")).to_be_hidden()
