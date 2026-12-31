"""Verify poster playback and idle artwork across live window changes."""
import pytest

from duo_viewport import POSES, check_geometry, resize
from test_now_playing_parity import ART, capture, poster_page

expect = pytest.importorskip("playwright.sync_api").expect


@pytest.mark.parametrize("modern", [True, False])
def test_poster_keeps_progress_through_rotation_and_folding(page, app, modern):
    page.add_init_script("Object.defineProperty(navigator, 'standalone', {value: true})")
    movie = dict(id="1", title="Aurora", duration_hours=2, duration_minutes=0)
    state = dict(status="PAUSED", position=1800, duration=7200)
    poster_page(app, page, state, movie, modern)
    page.goto("/poster")
    expect(page.locator("#playback-status")).to_have_text("PAUSED")
    for pose in POSES:
        resize(page, pose)
        art = check_geometry(page, "#poster-image", pose)
        assert art["height"] > 140
        track = check_geometry(page, ".progress-container", pose)
        line = check_geometry(page, "#progress-bar", pose)
        assert line["height"] >= 5 and abs(line["width"] * 4 - track["width"]) <= 3
        for selector in ("#start-time", "#end-time", "#playback-status", "#rotatingInfoItem"):
            check_geometry(page, selector, pose)
        if modern and (pose[3] or pose[0] == 678):
            capture(page, "duo-poster-" + (pose[3] or "landscape"))
    resize(page, POSES[5])
    expect(page.locator(".screen-status span")).to_have_text(["25% played", "1h 30m left"])
    state.update(status="PLAYING", position=3600)
    page.evaluate("fetchPlaybackState()")
    expect(page.locator("#progress-bar")).to_have_attribute("aria-valuenow", "50")
    expect(page.locator("#playback-status")).to_have_text("NOW PLAYING")
    expect(page.locator(".screen-status span")).to_have_text(["50% played", "1h 0m left"])


def test_idle_artwork_and_marquee_follow_the_poster(page, app):
    page.add_init_script("Object.defineProperty(navigator, 'standalone', {value: true})")
    poster_page(app, page, {})
    page.goto("/poster")
    page.evaluate("""poster => events.update_screensaver({
        poster, directors: ['Mina Gray'], tagline: 'A new journey begins.',
        actors: ['Hana Cole', 'Arlo Moss', 'Nora Walsh'], contentRating: 'PG-13',
        videoFormat: '4K HDR', audioFormat: 'Dolby Atmos'
    })""", ART + "?cinema")
    expect(page.locator(".director-name")).to_have_text("Mina Gray")
    for pose in POSES:
        resize(page, pose)
        assert check_geometry(page, "#poster-image", pose)["height"] > 140
        for selector in (".director-name", "#taglineText", "#cinemaCast", "#cinemaTechInfo"):
            check_geometry(page, selector, pose)
        if pose[3]:
            capture(page, "duo-idle-" + pose[3])
    page.evaluate("events.set_default_poster({poster: defaultPosterUrl, custom_text: 'On standby'})")
    expect(page.locator("#custom-text")).to_be_visible()
    resize(page, POSES[5])
    expect(page.locator(".screen-status span")).to_have_text(["Poster", "Standby"])
    for pose in [*POSES, (1147, 893, (0, 0, 0, 0), None), (1440, 2100, (0, 0, 0, 0), None)]:
        resize(page, pose)
        area = check_geometry(page, "#poster-image", pose)
        text = check_geometry(page, "#custom-text", pose)
        # The default 2:3 artwork has a projection screen at x=28..72%, y=23..42%.
        scale = min(area["width"] / 1000, area["height"] / 1500)
        x = area["x"] + (area["width"] - 1000 * scale) / 2
        y = area["y"] + (area["height"] - 1500 * scale) / 2
        logo = check_geometry(page, "#poster-logo", pose)
        for box in (text, logo):
            assert x + 280 * scale - 1 <= box["x"] <= x + 720 * scale - box["width"] + 1
            assert y + 345 * scale - 1 <= box["y"] <= y + 630 * scale - box["height"] + 1
        assert logo["height"] > 100 * scale and logo["y"] + logo["height"] <= text["y"] + 1
        if pose[0] == 678:
            capture(page, "duo-marquee-landscape")
    page.evaluate("events.set_default_poster({poster: defaultPosterUrl, custom_text: ''})")
    page.wait_for_function("document.getElementById('poster-logo').offsetHeight === "
                           "document.getElementById('custom-text-container').clientHeight")
    capture(page, "duo-marquee-logo")
    page.evaluate("events.update_screensaver({poster: defaultPosterUrl})")
    expect(page.locator("#poster-logo")).to_be_hidden()



def test_standalone_poster_has_an_in_app_return(page, app):
    page.add_init_script("Object.defineProperty(navigator, 'standalone', {value: true})")
    poster_page(app, page, {})
    page.goto("/library")
    resize(page, POSES[1])
    link = page.locator('.mr-links a[href="/poster"]')
    tab = link.bounding_box()
    assert link.get_attribute("target") is None
    link.click()
    expect(page.locator("#posterContainer")).to_be_visible()
    resize(page, POSES[1])
    back = page.locator("#posterReturn")
    expect(back).to_have_css("pointer-events", "none")
    page.mouse.click(100, 180)
    expect(back).to_have_css("opacity", "1")
    rect = back.bounding_box()
    assert rect["y"] >= 174 and min(rect["width"], rect["height"]) >= 44
    assert rect["x"] + rect["width"] / 2 == pytest.approx(tab["x"] + tab["width"] / 2, abs=1)
    resize(page, POSES[8])
    check_geometry(page, "#posterReturn", POSES[8])
    resize(page, POSES[1])
    page.mouse.click(100, 180)
    back.click()
    expect(page.locator("#collectionQuery")).to_be_visible()
    assert len(page.context.pages) == 1
