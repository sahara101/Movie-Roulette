"""Exercise the same installed window through cover, flat and folded layouts."""
import pytest

from duo_viewport import POSES, check_geometry, check_rail_button, resize
from test_cinema_continuity import capture

expect = pytest.importorskip("playwright.sync_api").expect

BOOK = (951, 669, (26, 0, 20, 0), "book")
TABLE = (669, 951, (26, 0, 20, 0), "tabletop")
COVER = (466, 678, (0, 84, 34, 0), None)
LANDSCAPE = (678, 340, (0, 0, 21, 54), None)
EXTRA = [
    # Safari portrait, landscape and side-by-side windows with browser bars shown or collapsed.
    (382, 618, (0, 0, 0, 0), None),
    (382, 678, (0, 0, 34, 0), None),
    (594, 368, (0, 0, 0, 0), None),
    (594, 406, (0, 0, 0, 0), None),
    (669, 867, (0, 0, 0, 0), None),
    (669, 902, (0, 0, 0, 0), None),
    (951, 585, (0, 0, 0, 0), None),
    (951, 620, (0, 0, 0, 0), None),
    (385, 571, (0, 0, 0, 0), None),
    (385, 609, (0, 0, 0, 0), None),
    (466, 678, (0, 0, 34, 84), None),
    (678, 466, (0, 0, 64, 0), None),
    (626, 890, (42, 0, 20, 0), None),
    (890, 626, (18, 30, 18, 0), None),
    (669, 825, (0, 0, 0, 0), "tabletop"),
    (951, 543, (0, 0, 0, 0), "book"),
]


@pytest.fixture
def installed(page):
    page.add_init_script("Object.defineProperty(navigator, 'standalone', {value: true})")
    return page


def check_navigation(page, pose):
    errors = page.evaluate("""() => {
        const all = (q) => [...document.querySelectorAll(q)];
        const nav = document.querySelector('.mr-inner');
        const rect = el => el.getBoundingClientRect();
        const buttons = all('.mr-inner .brand, .mr-links a, .mr-tools .screen-layout, .mr-tools .mr-icon, .mr-tools .mr-search')
            .filter(btn => rect(btn).width && rect(btn).height);
        const errors = [];
        if (document.documentElement.scrollWidth > innerWidth + 1) errors.push('horizontal page scroll');
        if (nav.scrollWidth > nav.clientWidth + 1) errors.push('header overflow');
        for (const [i, btn] of buttons.entries()) {
            const a = rect(btn);
            const name = el => el.id || el.className || el.textContent;
            for (const other of buttons.slice(i + 1)) {
                const b = rect(other);
                if (Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 &&
                    Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1)
                    errors.push(name(btn) + ' overlaps ' + name(other));
            }
        }
        return errors;
    }""")
    assert not errors, (pose, errors)
    if page.locator("html").get_attribute("data-side-nav"):
        check_side_navigation(page, pose)
        return
    if page.locator("html").get_attribute("data-pwa-layout") in {"open", "wide"}:
        # The toolbar consumes the status inset exactly once in either orientation.
        height = page.locator(".mr-top").bounding_box()["height"]
        assert 44 <= height - pose[2][0] <= 48, (pose, height)
        assert page.locator(".mr-inner .brand").bounding_box()["height"] >= 44
    for selector in (".mr-top .brand", ".mr-links a:first-child", ".mr-links a:nth-child(3)",
                     ".mr-links a:last-child", '.mr-tools [aria-label="Settings"]'):
        check_geometry(page, selector, pose)
    if pose[3]:
        check_geometry(page, ".screen-layout", pose)


def check_side_navigation(page, pose):
    width, height, (top, right, bottom, left), mode = pose
    side = page.locator("html").get_attribute("data-side-nav")
    assert side == ("left" if left >= 64 and left > right else "right")
    expect(page.locator(".mr-links a")).to_have_count(5)
    expect(page.locator(".mr-links a[aria-current]")).to_have_count(1)
    expect(page.locator(".mr-links a > i:visible")).to_have_count(0)
    expect(page.locator(".mr-links a .mr-side-icon:visible")).to_have_count(5)
    expect(page.locator(".mr-top .brand")).to_be_hidden()
    assert page.locator(".mr-top").bounding_box()["height"] == pytest.approx(top, abs=1)
    controls = page.locator('.mr-links a, .mr-tools > :is(.mr-search, .mr-icon, .screen-layout)')
    boxes = controls.evaluate_all("""all => all.filter(el=>el.offsetWidth).map(el=>{
        const b=el.getBoundingClientRect();
        return [b.x + b.width / 2, b.y, b.width, b.height,
                el.contains(document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2))];
    })""")
    assert len(boxes) >= 6
    mid = boxes[0][0]
    assert (mid < 62 if side == "left" else mid > width - max(62, right + 45)), (pose, boxes)
    min_y = 170 if max(left, right) >= 64 else top
    for x, y, w, h, hittable in boxes:
        assert abs(x - mid) <= 1 and w >= 44 and h >= 44 and hittable, (pose, boxes)
        assert 0 <= x - w / 2 < x + w / 2 <= width, (pose, boxes)
        assert min_y <= y < y + h <= height - bottom + 1, (pose, boxes)
    assert [b[1] for b in boxes[:5]] == sorted(b[1] for b in boxes[:5])
    if mode == "book":
        assert mid > width / 2 + 20
        expect(page.locator(".screen-layout")).to_be_visible()


@pytest.mark.parametrize("route, selector", [
    ("/", "#btn_get_movie"), ("/library", "#collectionQuery"), ("/grid_view", "#randomGrid .poster-card"),
    ("/collections", ".franchise-open"), ("/requests", "#requestQuery"),
])
def test_navigation_and_results(installed, franchise, route, selector):
    page = installed
    page.goto(route)
    expect(page.locator(selector).first).to_be_visible()
    page.evaluate("document.fonts.ready")
    expect(page.locator("#splash-overlay")).to_have_count(0)
    for pose in POSES + EXTRA:
        resize(page, pose)
        check_navigation(page, pose)
        if route == "/collections" and pose == POSES[5]:
            # Full-width inner display leaves room for sort alongside filters.
            sort = check_geometry(page, "#sort-collections", pose)
            filters = check_geometry(page, ".franchise-filters", pose)
            assert abs(sort["y"] - filters["y"]) <= 3, (sort["width"], filters["width"])
            assert filters["height"] <= 46
        if pose[3]:
            # Results can scroll vertically inside the second pane.
            box = page.locator(selector).first.bounding_box()
            if pose[3] == "book":
                assert box['x'] >= pose[0] / 2 + 19 or box['x'] + box['width'] <= pose[0] / 2 - 19, (pose, box)
            else:
                assert box['y'] >= pose[1] / 2 + 19 or box['y'] + box['height'] <= pose[1] / 2 - 19, (pose, box)
        if pose in (BOOK, TABLE, LANDSCAPE, COVER):
            capture(page, f"duo-{route[1:] or 'welcome'}-{pose[3] or pose[0]}")


def test_discover_devices_search_and_filter_stay_open(installed):
    page = installed
    calls = []
    page.on("request", lambda r: calls.append(r.url) if "mode=spin" in r.url or r.method == "POST" else None)
    page.goto("/")
    resize(page, COVER)
    page.locator("#btn_get_movie").click()
    expect(page.locator("#title")).not_to_be_empty()
    title = page.locator("#title").inner_text()
    for pose in [COVER, LANDSCAPE, BOOK, TABLE, POSES[5], POSES[6]]:
        resize(page, pose)
        check_navigation(page, pose)
        expect(page.locator("#title")).to_have_text(title)
        check_geometry(page, "#title", pose)
        poster = check_geometry(page, "#cover", pose)
        watch = check_geometry(page, "#btn_watch", pose)
        if pose == COVER or pose == BOOK:
            assert poster['height'] + poster['y'] < watch['y'], (pose, poster, watch)
        check_geometry(page, "#btn_next_movie", pose)
        capture(page, f"duo-pick-{pose[3] or pose[0]}")
    page.locator("#btn_watch").click()
    expect(page.get_by_text("Den player", exact=True)).to_be_visible()
    for pose in [COVER, BOOK, TABLE, LANDSCAPE]:
        resize(page, pose)
        check_geometry(page, "dialog[open]", pose)
    page.keyboard.press("Escape")
    page.locator("#searchButton").click()
    search = page.locator("#movie_search")
    search.fill("Bea")
    expect(page.locator("#search_results")).to_contain_text("Beacon")
    for pose in [COVER, LANDSCAPE, BOOK, TABLE]:
        resize(page, pose)
        expect(search).to_have_value("Bea")
        expect(search).to_be_focused()
        check_geometry(page, "#searchDialog", pose)
        check_geometry(page, "#movie_search", pose)
    page.get_by_role("button", name="Close search").click()
    page.locator(".mr-filter").click()
    for pose in [BOOK, TABLE, LANDSCAPE, COVER]:
        resize(page, pose)
        check_geometry(page, "#filterDialog", pose)
        check_geometry(page, "#applyFilter", pose)
    page.keyboard.press("Escape")
    expect(page.locator("#title")).to_have_text(title)
    assert len(calls) == 1, calls


def test_manual_split_survives_reload_and_defers_to_cover(installed):
    page = installed
    page.goto("/library")
    resize(page, POSES[6])
    selector = page.locator("#displayLayout")
    selector.select_option("split")
    expect(page.locator("html")).to_have_attribute("data-duo", "book")
    page.locator("#collectionGenre").select_option("Drama")
    page.locator("#collectionQuery").fill("Bea")
    cards = page.locator("#collectionGrid .card-title")
    expect(cards).to_have_text(["Beacon"])
    resize(page, COVER)
    expect(selector).to_be_hidden()
    expect(cards).to_have_text(["Beacon"])
    page.set_viewport_size(dict(width=669, height=951))
    expect(page.locator("html")).to_have_attribute("data-duo", "tabletop")
    expect(cards).to_have_text(["Beacon"])
    page.reload()
    expect(selector).to_have_value("split")
    expect(page.locator("html")).to_have_attribute("data-duo", "tabletop")
    resize(page, BOOK)
    selector.select_option("flat")
    expect(page.locator("html")).not_to_have_attribute("data-duo", "book")
    selector.select_option("auto")
    expect(page.locator("html")).to_have_attribute("data-duo", "book")
    resize(page, POSES[5])
    expect(selector).to_have_value("auto")


def test_nested_dialogs_keep_their_place(installed, franchise):
    page = installed
    page.goto("/collections")
    resize(page, BOOK)
    page.locator(".franchise-open").click()
    poster = page.get_by_role("button", name="Details for Aurora")
    poster.click()
    expect(page.locator(".film-detail")).to_contain_text("SIMKL 74%")
    for pose in [BOOK, TABLE, LANDSCAPE, COVER, BOOK]:
        resize(page, pose)
        check_geometry(page, "#collection_modal", pose)
        check_geometry(page, "dialog.panel[open]", pose)
        expect(page.locator(".film-detail")).to_contain_text("SIMKL 74%")
    page.keyboard.press("Escape")
    expect(poster).to_be_focused()
    page.keyboard.press("Escape")
    expect(page.locator(".franchise-open")).to_be_focused()


@pytest.mark.parametrize("pose, visible, offset", [
    (COVER, 360, 12), (LANDSCAPE, 179, 0), (TABLE, 550, 20), (BOOK, 385, 0),
])
def test_search_with_keyboard(installed, pose, visible, offset):
    page = installed
    page.goto("/")
    resize(page, pose)
    page.locator("#searchButton").click()
    search = page.locator("#movie_search")
    search.fill("Bea")
    expect(page.locator("#search_results")).to_contain_text("Beacon")
    page.evaluate("""([height, top]) => {
        Object.defineProperties(visualViewport, {
            height: {value: height, configurable: true}, offsetTop: {value: top, configurable: true}
        });
        visualViewport.dispatchEvent(new Event('resize'));
    }""", [visible, offset])
    expect(page.locator("html[data-keyboard]")).to_have_count(1)
    expect(search).to_be_focused()
    box = check_geometry(page, "#movie_search", pose)
    assert offset <= box["y"] and box["y"] + box["height"] <= visible + offset + 1
    check_close = check_rail_button if pose in (BOOK, COVER) else check_geometry
    close = check_close(page, "#searchDialog [data-close]", pose)
    assert close["y"] >= offset
    capture(page, f"duo-keyboard-{pose[3] or pose[0]}")
    page.evaluate("""() => {
        delete visualViewport.height;
        delete visualViewport.offsetTop;
        visualViewport.dispatchEvent(new Event('resize'));
    }""")
    expect(page.locator("html[data-keyboard]")).to_have_count(0)
    expect(search).to_have_value("Bea")
    check_geometry(page, "#searchDialog", pose)


def test_asymmetric_fold_and_posture_updates_without_reload(installed):
    page = installed
    page.add_init_script("""Object.defineProperty(navigator, 'devicePosture',
        {value: Object.assign(new EventTarget(), {type: 'continuous'})})""")
    page.set_viewport_size(dict(width=951, height=669))
    page.goto("/library")
    page.locator("#collectionQuery").fill("Bea")
    page.evaluate("""() => {
        navigator.devicePosture.type = 'folded';
        navigator.devicePosture.dispatchEvent(new Event('change'));
    }""")
    root = page.locator("html")
    expect(root).to_have_attribute("data-duo", "book")
    page.evaluate("""() => {
        Object.defineProperty(window, 'viewport', {value: {segments: [
            new DOMRect(453, 0, 498, 669), new DOMRect(0, 0, 425, 669)
        ]}});
        window.dispatchEvent(new Event('resize'));
    }""")
    expect(root).to_have_css("--duo-start", "405px")
    expect(root).to_have_css("--duo-end", "473px")
    expect(page.locator("#collectionGrid .card-title")).to_have_text(["Beacon"])
    box = page.locator("#collectionQuery").bounding_box()
    assert box["x"] + box["width"] <= 405
    assert page.locator("#collectionGrid").bounding_box()["x"] >= 473


def test_playback_card_and_progress_survive_folding(installed, options):
    from test_now_playing_parity import ART, fake_socket

    options.update(show_now_watching_card=True)
    page = installed
    fake_socket(page)
    payload = dict(active=True, title="Aurora", service="plex", tmdb_id=1, year=2021, poster_proxy=ART,
                   username="Alex", status="PAUSED", position_seconds=1800, total_seconds=5400)
    page.route("**/api/now_playing", lambda route: route.fulfill(json=payload))
    page.goto("/")
    expect(page.locator("#now_watching_card")).to_be_visible()
    for pose in [COVER, TABLE, BOOK, LANDSCAPE, POSES[5]]:
        resize(page, pose)
        expect(page.locator("#nw_pct")).to_have_text("33%")
        check_geometry(page, "#nw_share_btn", pose)
        bar = check_geometry(page, "#nw_progress_fill", pose)
        assert bar["width"] > 40
        assert page.locator("#now_watching_card").evaluate("el => el.scrollHeight <= el.clientHeight + 1")
        for label in ("#nw_pct", "#nw_time_left"):
            check_geometry(page, label, pose)
        capture(page, f"duo-playing-{pose[3] or pose[0]}")


def test_library_keeps_visible_movie_after_screen_changes(installed, movies):
    page = installed
    movies.extend(dict(movies[0], id=str(key), tmdb_id=key, title=f"Film {key:02d}") for key in range(5, 65))
    page.goto("/library")
    resize(page, COVER)
    cards = page.locator("#collectionGrid .poster-card")
    expect(cards.nth(19)).to_be_visible()
    middle = cards.nth(12)
    middle.evaluate("el => el.scrollIntoView({block:'start'})")
    page.evaluate("() => new Promise(requestAnimationFrame)")
    name = middle.locator(".card-title").inner_text()
    # A browser can round the restored offset on a later frame before the
    # fold is reported. The card can be in the middle of the wider row.
    resize(page, POSES[6])
    page.evaluate("window.scrollBy({top:1, behavior:'instant'})")
    page.evaluate("() => new Promise(requestAnimationFrame)")
    for pose in [BOOK, TABLE, POSES[6], COVER]:
        resize(page, pose)
        expect(middle.locator(".card-title")).to_have_text(name)
        expect(middle).to_be_in_viewport(ratio=0.45)
    later = cards.nth(18)
    later.evaluate("el => el.scrollIntoView({block:'start', behavior:'instant'})")
    page.evaluate("() => new Promise(requestAnimationFrame)")
    resize(page, TABLE)
    expect(later).to_be_in_viewport(ratio=0.75)
    resize(page, COVER)
    # A new filter should forget the old selection.
    page.evaluate("window.scrollTo(0,0)")
    page.locator("#collectionQuery").fill("Beacon")
    expect(cards).to_have_count(1)
    resize(page, BOOK)
    expect(cards.first).to_be_in_viewport(ratio=0.9)


def test_step_through_collection_and_play_trailer(installed, franchise):
    page = installed
    page.route("**/api/youtube_trailer?*", lambda r: r.fulfill(body="https://video.test/embed/abc12345678"))
    page.route("https://www.youtube-nocookie.com/**", lambda r: r.fulfill(
        content_type="text/html", body="<title>Trailer</title><p>Sample trailer</p>"))
    page.goto("/collections")
    resize(page, BOOK)
    page.locator(".franchise-open").click()
    page.get_by_role("button", name="Details for Beacon").click()
    previous = page.get_by_role("button", name="Previous film in collection")
    forward = page.get_by_role("button", name="Next film in collection")
    expect(previous).to_be_disabled()
    forward.click()
    expect(page.locator(".series-movie")).to_have_attribute("aria-label", "Crosswind")
    expect(page.locator(".series-pager")).to_contain_text("2 / 6")
    expect(page.locator(".previewing")).to_contain_text("Crosswind")
    expect(page.locator(".previewing")).to_be_in_viewport(ratio=0.45)
    resize(page, TABLE)
    check_geometry(page, ".series-pager", TABLE)
    previous.click()
    expect(page.locator(".series-movie")).to_have_attribute("aria-label", "Beacon")
    page.get_by_role("button", name="Trailer", exact=True).click()
    video = page.locator("dialog.video iframe")
    expect(video).to_be_visible()
    for pose in [TABLE, BOOK, LANDSCAPE, COVER]:
        resize(page, pose)
        check_geometry(page, "dialog.video", pose)
        check_geometry(page, "dialog.video iframe", pose)
        expect(video).to_have_attribute("title", "Beacon trailer")
    page.locator("dialog.video [aria-label=Close]").click()
    check_rail_button(page, ".series-pager button:last-child", COVER)
    resize(page, LANDSCAPE)
    expect(page.locator(".series-pager")).to_be_hidden()
    resize(page, BOOK)
    expect(page.locator(".series-pager")).to_be_visible()
    page.locator(".series-movie .action").first.click()
    expect(page.get_by_text("Den player", exact=True)).to_be_visible()
    resize(page, TABLE)
    check_geometry(page, "dialog.panel[open]:last-of-type", TABLE)
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    expect(page.locator(".previewing")).to_have_count(0)
    expect(page.get_by_role("button", name="Details for Beacon")).to_be_focused()
