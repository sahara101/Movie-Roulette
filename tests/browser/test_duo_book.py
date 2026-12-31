"""Discover controls and two-pane filmography across folds and navigation."""

import pytest

from duo_viewport import POSES, check_rail_button, resize

expect = pytest.importorskip("playwright.sync_api").expect
COVER, WIDE, BOOK, TABLETOP = POSES[1], POSES[6], POSES[7], POSES[8]
NARROW = (382, 678, (0, 0, 34, 0), None)


@pytest.fixture
def installed(page):
    page.add_init_script("Object.defineProperty(navigator,'standalone',{value:true})")
    return page


def test_one_filter_and_one_previous_on_each_display(installed):
    page = installed
    page.goto("/")
    page.wait_for_function("document.querySelector('#genreShortcuts').childElementCount")
    filters = page.locator("[data-filter]")
    previous = page.locator("#previousPick")
    expect(filters).to_have_count(1)
    expect(previous).to_be_hidden()
    for pose in (COVER, BOOK, WIDE, TABLETOP):
        resize(page, pose)
        expect(page.locator(".mr-tools #filterButton")).to_be_visible()
        expect(filters).to_have_count(1)
    page.locator("#btn_get_movie").click()
    title = page.locator("#title")
    expect(title).not_to_be_empty()
    first = title.inner_text()
    page.locator("#btn_next_movie").click()
    expect(title).not_to_have_text(first)
    for pose in (BOOK, COVER, NARROW, WIDE, TABLETOP, POSES[2], POSES[9]):
        resize(page, pose)
        expect(filters).to_have_count(1)
        expect(page.get_by_role("button", name="Previous pick", exact=True)).to_have_count(1)
        if pose in (COVER, NARROW, WIDE, BOOK):
            check_rail_button(page, ".mr-tools #previousPick", pose)
        else:
            expect(page.locator(".hero-actions #previousPick")).to_be_visible()
        assert page.evaluate("""() => {
            const actions = [...document.querySelectorAll('.hero-actions button')];
            const boxes = actions.map(n=>n.getBoundingClientRect());
            return boxes.every((b,i) => b.width>=44 && b.height>=44 && b.x>=0 && b.right<=innerWidth+1 &&
                (!i || b.x>=boxes[i-1].right-1 || b.top>=boxes[i-1].bottom-1));
        }"""), pose
    resize(page, BOOK)
    previous.click()
    expect(title).to_have_text(first)
    expect(previous).to_be_hidden()
    page.keyboard.press("f")
    expect(page.locator("#filterDialog")).to_be_visible()
    page.locator('#filters input[value="all"]').check(force=True)
    page.locator("#applyFilter").click()
    expect(page.locator(".mr-filter #filterCount")).to_have_text("1")
    expect(filters).to_have_count(1)


def test_book_biography_movies_and_back(installed):
    page = installed
    requests = []
    page.on("request", lambda req: requests.append(req.url) if "/api/library/person/" in req.url else None)
    page.goto("/?id=2")
    resize(page, BOOK)
    person = page.locator("#credits").get_by_role("button", name="Alex Lane")
    person.click()
    panel = page.locator("dialog.filmography")
    expect(panel.locator(".person-profile")).to_contain_text("A filmmaker.")
    expect(panel.locator(".credit-list .poster-link")).to_have_count(4)
    left = panel.locator(".credit-list")
    right = panel.locator(".credit-detail")
    a, b = left.bounding_box(), right.bounding_box()
    assert a["x"]+a["width"] <= BOOK[0]/2-19 and b["x"] >= BOOK[0]/2+19
    for pane in (left, right):
        assert pane.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    first = left.locator(".poster-link").first
    second = left.locator(".poster-link").nth(1)
    first.click()
    expect(right.locator(".film-detail")).to_contain_text("An unexpected discovery.")
    expect(first).to_have_attribute("aria-current", "true")
    right.get_by_role("button", name="Alex Lane", exact=True).click()
    expect(right.locator(".person-profile")).to_be_visible()
    expect(first).to_be_focused()
    second.click()
    expect(right.locator(".credit-title")).to_have_text(second.get_attribute("title"))
    expect(second).to_have_attribute("aria-current", "true")
    expect(page.locator("dialog[open]")).to_have_count(1)
    expect(right.locator(".film-detail")).to_contain_text("Trakt 79%")
    right.get_by_role("button", name="About Alex Lane").click()
    expect(right.locator(".person-profile")).to_be_visible()
    expect(left.locator("[aria-current]")).to_have_count(0)
    expect(second).to_be_focused()
    page.keyboard.press("Escape")
    expect(panel).to_have_count(0)
    expect(person).to_be_focused()
    assert len(requests) == 1


def test_book_keeps_search_and_open_film_across_folds(installed):
    page = installed
    page.goto("/?id=1")
    resize(page, COVER)
    page.locator("#credits").get_by_text("Alex Lane").click()
    panel = page.locator("dialog.filmography")
    field = panel.get_by_role("searchbox", name="Search filmography")
    field.fill("beacon")
    expect(panel.locator(".card-title")).to_have_text(["Beacon"])
    resize(page, BOOK)
    expect(panel.locator(".person-profile")).to_be_visible()
    panel.locator(".poster-link").click()
    expect(panel.locator(".film-detail")).to_contain_text("An unexpected discovery.")
    for pose in [COVER, TABLETOP, WIDE, BOOK]:
        resize(page, pose)
        expect(panel.locator(".film-detail")).to_be_visible()
        assert panel.locator(".credit-list").is_visible() == (pose in (BOOK, TABLETOP))
        assert panel.evaluate("el=>el.scrollWidth <= el.clientWidth+1")
    expect(field).to_have_value("beacon")
    page.keyboard.press("Escape")
    expect(panel.locator(".person-profile")).to_be_visible()
    resize(page, COVER)
    expect(field).to_have_value("beacon")
    expect(panel.locator(".credit-detail")).to_be_hidden()
    panel.locator(".poster-link").click()
    panel.get_by_role("button", name="Filmography").click()
    expect(panel.locator(".poster-link")).to_be_focused()


def test_changing_films_cancels_pending_details_and_closes_once(installed):
    page = installed
    page.goto("/?id=1")
    resize(page, COVER)
    page.locator("#credits").get_by_text("Alex Lane").click()
    panel = page.locator("dialog.filmography")
    panel.get_by_role("button", name="About Alex Lane").click()
    expect(panel.locator(".person-profile")).to_be_visible()
    resize(page, BOOK)
    page.evaluate("""() => {
        const request = window.fetch;
        window.fetch = (url, options) => {
            if (!String(url).includes('/api/library/movie/')) return request(url, options);
            window.fetch = request;
            window.firstFilmSignal = options.signal;
            return new Promise(resolve => {
                window.finishFilm = () => resolve(Response.json({overview: 'Late response'}));
            });
        };
    }""")
    films = panel.locator(".poster-link")
    films.first.click()
    expect(panel.locator(".credit-body")).to_contain_text("Loading")
    films.nth(1).click()
    expect(panel.locator(".film-detail")).to_contain_text("An unexpected discovery.")
    assert page.evaluate("window.firstFilmSignal.aborted")
    page.evaluate("window.finishFilm()")
    expect(panel.locator(".credit-title")).to_have_text(films.nth(1).get_attribute("title"))
    expect(panel.locator(".film-detail")).to_contain_text("An unexpected discovery.")
    page.keyboard.press("Escape")
    expect(panel.locator(".person-profile")).to_be_visible()
    page.keyboard.press("Escape")
    expect(panel).to_have_count(0)


def test_long_filmography_keeps_scroll_and_role_across_folds(installed):
    page = installed
    films = [dict(id=i, title=f"Film {i:02}", job="Director", library_id="1") for i in range(1, 43)]
    profile = dict(id=17, name="Alex Lane", biography="Long biography. " * 250, birthday="1980-04-09",
                   credits=dict(crew=[*films, dict(id=43, title="Paper", job="Writer")],
                                cast=[dict(id=44, title="Forest", character="Collector")]))
    page.route("**/api/library/person/17*", lambda route: route.fulfill(json=profile))
    page.goto("/?id=1")
    resize(page, BOOK)
    page.locator("#credits").get_by_text("Alex Lane").click()
    panel = page.locator("dialog.filmography")
    left = panel.locator(".credit-list")
    right = panel.locator(".credit-body")
    expect(right).to_contain_text("1980")
    expect(left.locator(".poster-link")).to_have_count(30)
    right.evaluate("el => el.scrollTop = 320")
    left.get_by_role("button", name="Show more").click()
    expect(left.locator(".poster-link")).to_have_count(42)
    assert right.evaluate("el => el.scrollTop") == 320
    item = left.locator('.poster-link[title="Film 37"]')
    item.click()
    expect(right.locator(".film-detail")).to_be_visible()
    assert right.evaluate("el => el.scrollTop") == 0
    offset = left.evaluate("el => el.scrollTop")
    assert offset > 700
    resize(page, COVER)
    expect(panel.locator(".film-detail")).to_be_visible()
    resize(page, BOOK)
    expect(item).to_be_in_viewport()
    assert abs(left.evaluate("el => el.scrollTop") - offset) <= 10
    middle = left.locator('.poster-link[title="Film 21"]')
    middle.click()
    for pose in (TABLETOP, BOOK):
        resize(page, pose)
        expect(middle).to_be_in_viewport(ratio=.4)
        expect(middle).to_have_attribute("aria-current", "true")
        expect(right.locator(".film-detail")).to_be_visible()
    item.click()
    resize(page, COVER)
    panel.get_by_role("button", name="Filmography").click()
    expect(item).to_be_in_viewport()
    expect(item).to_be_focused()
    resize(page, BOOK)
    left.get_by_role("combobox", name="Role").select_option("writer")
    expect(left.locator(".card-title")).to_have_text(["Paper"])
    left.locator(".poster-link").click()
    expect(right.locator(".film-detail")).to_be_visible()
    left.get_by_role("combobox", name="Role").select_option("actor")
    expect(left.locator(".card-title")).to_have_text(["Forest"])
    expect(right.locator(".person-profile")).to_be_visible()
    left.get_by_role("searchbox").fill("collector")
    expect(left.locator(".poster-link")).to_have_count(1)


@pytest.mark.parametrize("route, grid", [("/grid_view", "#randomGrid"), ("/requests", "#requestGrid")])
def test_book_movie_opens_across_from_results(installed, route, grid):
    page = installed
    page.goto(route)
    resize(page, BOOK)
    if route == "/requests":
        page.locator("#requestQuery").fill("mountains")
        page.locator("#requestQuery").press("Enter")
    poster = page.locator(grid + " .poster-link").first
    poster.click()
    detail = page.locator("dialog.movie-panel")
    expect(detail.locator(".film-detail")).to_be_visible()
    assert poster.bounding_box()["x"] >= BOOK[0] / 2 + 19
    box = detail.bounding_box()
    assert box["x"] + box["width"] <= BOOK[0] / 2 - 19
    resize(page, TABLETOP)
    expect(detail.locator(".film-detail")).to_be_visible()
    assert poster.bounding_box()["y"] >= TABLETOP[1] / 2 + 19
    box = detail.bounding_box()
    assert box["y"] + box["height"] <= TABLETOP[1] / 2 - 19
    page.keyboard.press("Escape")
    expect(poster).to_be_focused()
