"""A pick lands on a wheel of posters, and nobody has to wait for it."""
import pytest

from duo_viewport import POSES, check_geometry, resize

expect = pytest.importorskip("playwright.sync_api").expect
# Leaves time to act during a spin. Shorter animations keep their speed.
SLOW = """Element.prototype.animate = (run => function (frames, options) {
    return run.call(this, frames, {...options, duration: options.duration > 800 ? 30000 : options.duration});
})(Element.prototype.animate)"""


@pytest.fixture
def moving(page):
    page.emulate_media(reduced_motion="no-preference")
    return page


def test_pick_and_shuffle_land_on_the_movie(moving):
    moving.goto("/")
    moving.locator("#btn_get_movie").click()
    wheel = moving.locator(".wheel")
    expect(wheel).to_be_visible()
    expect(wheel).to_have_attribute("aria-hidden", "true")
    title = moving.locator("#title").text_content()
    winner = moving.locator(".wheel-card.landed")
    winner.wait_for(state="attached")
    assert winner.locator(".art-fallback").count() == 0 or title in winner.text_content()
    expect(wheel).to_have_count(0, timeout=8000)
    expect(moving.locator("#cover")).to_be_visible()
    expect(moving.locator("#cover")).to_have_count(1)
    moving.locator("#btn_next_movie").click()
    expect(wheel).to_be_visible()
    expect(wheel).to_have_count(0, timeout=8000)
    assert moving.locator("#title").text_content() != title


def test_page_does_not_give_the_pick_away(moving):
    moving.goto("/")
    moving.evaluate("""() => {
        window.seen = {};
        new MutationObserver(() => {
            const style = query => getComputedStyle(document.querySelector(query));
            if (document.querySelector('.wheel-winner')) window.seen.cover ??= style('#cover').visibility;
            else if (document.querySelector('.wheel')) window.seen.backdrop ??= style('.wheel-scene').opacity;
        }).observe(document.body, {childList: true, subtree: true});
    }""")
    moving.locator("#btn_get_movie").click()
    moving.wait_for_selector(".wheel-winner", state="attached")
    moving.wait_for_selector(".wheel", state="detached")
    assert moving.evaluate("window.seen") == {"backdrop": "1", "cover": "hidden"}


@pytest.mark.parametrize("skip", ["click", "Enter", "n"])
def test_spin_can_be_skipped(moving, skip):
    moving.add_init_script(SLOW)
    moving.goto("/")
    moving.locator("#btn_get_movie").click()
    wheel = moving.locator(".wheel:not([style*='none'])")
    expect(wheel).to_be_visible()
    title = moving.locator("#title").text_content()
    if skip == "click":
        # The movie's own buttons lie under the wheel and must not react.
        moving.mouse.click(700, 520)
    else:
        moving.locator("#btn_next_movie").focus()
        moving.keyboard.press(skip)
    if skip == "n":
        # The shortcut still works: it leaves this wheel and spins the next one.
        expect(moving.locator("#title")).not_to_have_text(title)
        expect(wheel).to_have_count(1)
    else:
        expect(wheel).to_have_count(0)
        expect(moving.locator("#title")).to_have_text(title)
    assert moving.locator("dialog[open]").count() == 0


def test_only_drawn_movies_spin(moving, options):
    moving.goto("/")
    moving.evaluate("""() => new MutationObserver(changes => {
        if (changes.some(c => [...c.addedNodes].some(n => n.className === 'wheel'))) window.spun = true;
    }).observe(document.body, {childList: true})""")
    moving.locator("#searchButton").click()
    moving.locator("#movie_search").fill("Aurora")
    moving.locator("#search_results .movie-row").first.click()
    expect(moving.locator("#title")).to_have_text("Aurora")
    assert not moving.evaluate("window.spun")
    options.update(load_movie_on_start=True)
    moving.goto("/")
    expect(moving.locator("#movieContent")).to_be_visible()
    assert moving.locator(".wheel").count() == 0


LISTEN = """
    window.ticks = [];
    window.contexts = [];
    window.AudioContext = class extends AudioContext {
        constructor() { super(); window.contexts.push(this); }
        // Some test computers have no sound device, and their context never starts.
        resume() { return Promise.race([super.resume(), new Promise(done => setTimeout(done, 50))]); }
    };
    AudioBufferSourceNode.prototype.start = (start => function (when) {
        const wave = this.buffer.getChannelData(0);
        window.ticks.push({when, pitch: this.playbackRate.value, peak: Math.max(...wave.map(Math.abs))});
        return start.call(this, when);
    })(AudioBufferSourceNode.prototype.start);
    AudioNode.prototype.disconnect = (disconnect => function () {
        window.silenced = true;
        return disconnect.call(this);
    })(AudioNode.prototype.disconnect);
"""


def test_every_poster_ticks_once_and_the_pick_last(moving, options):
    options.update(pick_wheel_sound=True)
    moving.add_init_script(LISTEN)
    moving.goto("/")
    assert moving.evaluate("window.contexts.length") == 0
    for control, posters, length in (("#btn_get_movie", 22, 2.5), ("#btn_next_movie", 13, 1.5)):
        moving.evaluate("window.ticks = []")
        moving.locator(control).click()
        expect(moving.locator(".wheel")).to_be_visible()
        expect(moving.locator(".wheel")).to_have_count(0, timeout=8000)
        ticks = moving.evaluate("window.ticks")
        # The first posters can pass while the sound is still waking up.
        assert posters - 4 <= len(ticks) <= posters
        times = [tick["when"] for tick in ticks]
        gaps = [after - before for before, after in zip(times, times[1:])]
        assert 0 < gaps[0] < .08 and gaps[-1] == max(gaps) == pytest.approx({22: .43, 13: .36}[posters], abs=.03)
        assert times[-1] - times[0] < length
        assert [tick["pitch"] for tick in ticks] == sorted(tick["pitch"] for tick in ticks)
        assert all(.3 < tick["peak"] * .4 < 1 for tick in ticks)
    assert moving.evaluate("window.contexts.length") == 1
    if moving.context.browser.browser_type.name != "firefox":
        assert moving.evaluate("window.contexts[0].state") == "running"


def test_skipping_the_wheel_stops_the_ticks(moving, options):
    options.update(pick_wheel_sound=True)
    moving.add_init_script(LISTEN + SLOW)
    moving.goto("/")
    moving.locator("#btn_get_movie").click()
    moving.wait_for_function("window.ticks.length > 0")
    assert not moving.evaluate("window.silenced")
    moving.keyboard.press("Escape")
    assert moving.evaluate("window.silenced")


def test_wheel_is_silent_until_sound_is_turned_on(moving):
    moving.add_init_script(LISTEN)
    moving.goto("/")
    moving.locator("#btn_get_movie").click()
    expect(moving.locator(".wheel")).to_be_visible()
    expect(moving.locator(".wheel")).to_have_count(0, timeout=8000)
    assert moving.evaluate("[window.contexts.length, window.ticks.length]") == [0, 0]


@pytest.mark.parametrize("why", ["preference", "reduced motion"])
def test_wheel_can_stay_off(moving, options, why):
    if why == "preference":
        options.update(show_pick_wheel=False)
    else:
        moving.emulate_media(reduced_motion="reduce")
    moving.goto("/")
    moving.locator("#btn_get_movie").click()
    expect(moving.locator("#movieContent")).to_be_visible()
    assert moving.locator(".wheel").count() == 0


@pytest.mark.parametrize("pose", POSES, ids=lambda pose: f"{pose[0]}x{pose[1]}-{pose[3] or 'flat'}")
def test_winner_stays_clear_of_bars_and_fold(moving, pose):
    moving.add_init_script("Object.defineProperty(navigator, 'standalone', {value: true})")
    moving.goto("/")
    expect(moving.locator("#splash-overlay")).to_have_count(0, timeout=5000)
    resize(moving, pose)
    moving.locator("#btn_get_movie").click()
    # Hold the wheel at the moment it stops.
    moving.wait_for_selector(".wheel-card", state="attached")
    moving.evaluate("""() => {
        const ring = document.querySelector('.wheel-ring');
        const [spin] = ring.getAnimations();
        spin.pause();
        spin.currentTime = spin.effect.getComputedTiming().endTime - 1;
    }""")
    card = check_geometry(moving, ".wheel-card:first-child", pose)
    pointer = check_geometry(moving, ".wheel-pointer", pose)
    assert pointer["bottom"] <= card["top"] and card["width"] >= 100
    for box in (card, pointer):
        for x, y in ((box["left"] + 2, box["top"] + 2), (box["right"] - 2, box["bottom"] - 2)):
            assert moving.evaluate("([x, y]) => !!document.elementFromPoint(x, y)?.closest('.wheel')", [x, y]), (pose, box)
