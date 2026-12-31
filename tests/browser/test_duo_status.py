"""Only unfolded Home Screen windows can use the center of the system inset."""
import pytest

from duo_viewport import POSES, resize

expect = pytest.importorskip("playwright.sync_api").expect

OPEN, WIDE, BOOK, TABLETOP = POSES[5:9]


def assert_status(page, pose, label, value):
    width, _, (top, right, _, left), mode = pose
    status = page.locator(".screen-status")
    expect(status).to_have_attribute("aria-hidden", "true")
    expect(status.locator("span")).to_have_text([label, value])
    assert status.evaluate("""el => {
        const box = el.getBoundingClientRect();
        return getComputedStyle(el).pointerEvents === 'none' &&
            el.querySelectorAll('button,a,input,[tabindex]').length === 0 &&
            [...el.children].every(span => span.scrollWidth <= span.clientWidth + 1) &&
            document.elementFromPoint(box.width/2, box.height/2)?.closest('.screen-status') == null;
    }""")
    a, b = status.locator("span").evaluate_all("spans => spans.map(s => s.getBoundingClientRect().toJSON())")
    assert a["left"] >= left + 116 and b["right"] <= width - right - 116, (a, b, pose)
    for box in (a, b):
        assert 0 <= box["top"] < box["bottom"] <= top, (box, pose)
    if mode == "book":
        assert a["right"] <= width / 2 - 19 and b["left"] >= width / 2 + 19
    else:
        assert abs(a["left"] + b["right"] - width) <= 2
    toolbar = 0 if page.locator("html").get_attribute("data-side-nav") else 48
    assert page.locator(".mr-top").bounding_box()["height"] == pytest.approx(top + toolbar, abs=1)


@pytest.fixture
def installed(page):
    page.add_init_script("Object.defineProperty(navigator,'standalone',{value:true})")
    return page


def test_status_follows_filter_across_rotation_and_folding(installed):
    page = installed
    page.goto("/library")
    expect(page.locator("#collectionCount")).to_have_text("4 movies")
    resize(page, OPEN)
    assert_status(page, OPEN, "Library", "4 movies")
    page.locator('[data-shelf="unwatched"]').click()
    assert_status(page, OPEN, "Unwatched", "3 movies")
    page.locator("#collectionQuery").fill("Beacon")
    assert_status(page, OPEN, "Unwatched", "1 movie")
    calls = []
    page.on("request", lambda request: calls.append(request.url) if "/api/discovery" in request.url else None)
    for pose in (WIDE, BOOK, TABLETOP, POSES[1], POSES[2], OPEN,
                 (669, 951, (49, 0, 20, 0), None), (951, 669, (49, 0, 20, 0), "book"),
                 (678, 466, (0, 84, 21, 0), None), (669, 951, (0, 0, 22, 0), None),
                 (669, 951, (16, 0, 22, 0), None), (870, 630, (20, 34, 18, 8), None)):
        resize(page, pose)
        if pose[0] == 466 or pose[1] == 466 or pose[2][0] < 18:
            expect(page.locator(".screen-status")).to_have_count(0)
        else:
            assert_status(page, pose, "Unwatched", "1 movie")
        expect(page.locator("#collectionQuery")).to_have_value("Beacon")
    assert not calls


def test_status_stays_in_system_row_while_library_scrolls(installed, movies):
    movies.extend(dict(movies[0], id=str(n), tmdb_id=n, title=f"Summit {n}") for n in range(10, 106))
    page = installed
    page.goto("/library")
    expect(page.locator("#collectionGrid .poster-card")).to_have_count(24)
    resize(page, OPEN)
    page.evaluate("window.scrollTo({top: 690, behavior: 'instant'})")
    page.wait_for_function("window.scrollY > 500")
    assert_status(page, OPEN, "Library", "100 movies")


def test_collections_status_tracks_results_without_showing_search_terms(installed, franchise):
    page = installed
    series = franchise["collections"]
    series.append(dict(series[0], name="Woodland", id=15, movies=[dict(id=11, title="Fern")]))
    page.goto("/collections")
    resize(page, OPEN)
    assert_status(page, OPEN, "2 collections", "7 movies")
    page.locator("#search-collections").fill("Fern")
    assert_status(page, OPEN, "1 of 2 collections", "1 movie")
    resize(page, BOOK)
    assert_status(page, BOOK, "1 of 2 collections", "1 movie")


def test_grid_requests_and_discover(installed, franchise):
    page = installed
    page.goto("/grid_view")
    resize(page, TABLETOP)
    expect(page.locator("#randomGrid .poster-card").first).to_be_visible()
    assert_status(page, TABLETOP, "Random grid", page.locator("#gridCount").inner_text())
    page.goto("/requests")
    resize(page, BOOK)
    assert_status(page, BOOK, "Requests", "Seerr")
    page.goto("/")
    resize(page, OPEN)
    expect(page.locator(".screen-status")).to_have_count(0)


def test_browser_tab_keeps_its_own_status_area(page):
    page.goto("/library")
    resize(page, OPEN)
    expect(page.locator("#collectionCount")).to_have_text("4 movies")
    expect(page.locator(".screen-status")).to_have_count(0)
