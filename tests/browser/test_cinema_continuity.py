"""Cinema navigation, shared movie actions and the one-screen picker with offline fixtures."""
import os
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from test_themes import modern_api

expect = pytest.importorskip("playwright.sync_api").expect


def capture(page, name):
    folder = os.getenv("MOVIE_ROULETTE_CAPTURES")
    if folder:
        page.evaluate("document.fonts.ready")
        page.screenshot(path=Path(folder) / (name + ".png"), animations="disabled")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


@pytest.mark.parametrize("width", [320, 390, 768, 1147, 1728])
def test_library_grid_screen_and_reshuffle(page, movies, width):
    movies.extend(dict(movies[0], id=str(n), tmdb_id=n, title=f"Summit {n}") for n in range(10, 124))
    page.set_viewport_size(dict(width=width, height=893))
    page.goto("/library")
    link = page.get_by_role("link", name="Random grid")
    expect(link).to_be_visible()
    expect(page.locator("#collectionGrid .poster-card")).to_have_count(24)
    assert link.bounding_box()["height"] == page.locator("#collectionShuffle").bounding_box()["height"]
    capture(page, f"library-{width}")
    link.click()
    expect(page.locator(".mr-links [aria-current]")).to_have_text("Library")
    expect(page.locator("#gridCount")).to_contain_text("of 117 movies")
    expect(page.locator("script[src='/static/js/grid_view.js']")).to_have_count(0)
    grid = page.locator("#randomGrid")
    cards = grid.locator(".poster-card")
    page.evaluate("document.fonts.ready")
    capture(page, f"random-grid-{width}")
    assert grid.evaluate("""g => {
        const nav = document.querySelector('.mr-links');
        const edge = getComputedStyle(nav).position === 'fixed' ? nav.getBoundingClientRect().top : innerHeight;
        const cols = getComputedStyle(g).gridTemplateColumns.split(' ').length;
        return g.children.length % cols === 0 && g.getBoundingClientRect().bottom <= edge;
    }""")
    before = set(cards.locator(".card-title").all_text_contents())
    assert len(before) == cards.count() and len(before) >= 2
    with page.expect_response("**/api/discovery?mode=grid*"):
        page.locator("#shuffleGrid").click()
    expect(grid).not_to_have_attribute("aria-busy", "true")
    assert before.isdisjoint(cards.locator(".card-title").all_text_contents())
    page.get_by_label("Filter by year").select_option("2003")
    expect(page.locator("#gridCount")).to_have_text("1 movie")
    expect(cards.locator(".card-title")).to_have_text("Crosswind")
    expect(page.locator("#shuffleGrid")).to_be_disabled()
    page.get_by_label("Filter by genre").select_option("Drama")
    expect(page.locator("#gridMessage")).to_contain_text("No matching movies")
    page.locator("#resetGrid").click()
    expect(page.locator("#gridCount")).to_contain_text("of 117 movies")
    page.get_by_label("Watch status", exact=True).select_option("watched")
    expect(page.locator("#gridCount")).to_have_text("1 movie")
    expect(cards.locator(".card-title")).to_have_text("Déjà Vu <Encore>")
    page.get_by_role("link", name="Library", exact=True).last.click()
    expect(page.locator("#collectionGrid .poster-card")).to_have_count(24)


def test_random_grid_details_save_play_and_local_movie(page, movies):
    movies[0]["tmdb_id"] = None
    page.goto("/grid_view")
    page.get_by_role("button", name="Details for Aurora").click()
    view = page.get_by_role("dialog", name="Aurora", exact=True)
    expect(view.locator(".film-detail")).to_contain_text("A journey through the mountains")
    expect(view.get_by_role("button", name="Trailer")).to_be_visible()
    view.get_by_role("button", name="Watch", exact=True).click()
    expect(page.get_by_text("Den player")).to_be_visible()
    page.keyboard.press("Escape")
    expect(view).to_be_visible()
    page.keyboard.press("Escape")
    expect(view).to_have_count(0)
    page.get_by_role("button", name="Save movie · Aurora").click()
    expect(page.get_by_role("button", name="Remove from saved · Aurora")).to_be_visible()
    page.get_by_role("button", name="Watch Beacon", exact=True).focus()
    page.keyboard.press("Enter")
    with page.expect_response("**/play_movie/tv") as response:
        page.get_by_text("Den player", exact=True).click()
    assert response.value.request.post_data_json["movie_id"] == "2"
    assert urlsplit(page.url).path == "/grid_view"


def test_grid_preserves_library_selection(page):
    page.goto("/library")
    page.locator('[data-shelf="unwatched"]').click()
    page.locator("#collectionGenre").select_option("Drama")
    page.locator("#collectionQuery").fill("Bea")
    page.locator("#collectionSort").select_option("year")
    expect(page.locator("#collectionGrid .card-title")).to_have_text(["Beacon"])
    page.locator("#openGrid").click()
    expect(page.locator("#randomGrid .poster-card")).to_have_count(3)
    with page.expect_response("**/api/discovery?mode=grid*"):
        page.keyboard.press("n")
    page.locator(".grid-back").click()
    expect(page.locator("#collectionGrid .card-title")).to_have_text(["Beacon"])
    expect(page.locator('[data-shelf="unwatched"]')).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#collectionGenre")).to_have_value("Drama")
    expect(page.locator("#collectionQuery")).to_have_value("Bea")
    expect(page.locator("#collectionSort")).to_have_value("year")
    assert not page.context.cookies()


@pytest.mark.parametrize("cinema", [True, False])
@pytest.mark.parametrize("way", ["menu", "browser"])
def test_leaving_before_the_results_arrive_keeps_library_selection(page, options, cinema, way):
    options.update(cinema_mode=cinema)
    if not cinema:
        modern_api(page, {"/all_movies_grid": {"movies": []}})
    page.goto("/library")
    expect(page.locator("#collectionCount")).to_have_text("4 movies")
    page.wait_for_load_state("networkidle")
    page.evaluate("""() => {
        const send = window.fetch;
        const held = new Promise(done => { window.release = done; });
        window.fetch = (...args) => held.then(() => send(...args));
        document.querySelector('#openGrid').addEventListener('click', event => event.preventDefault());
    }""")
    page.locator("#collectionQuery").fill("Bea")
    expect(page.locator("#collectionGrid")).to_have_attribute("aria-busy", "true")
    page.locator("#openGrid").click()
    page.evaluate("release()")
    expect(page.locator("#collectionGrid .card-title")).to_have_text(["Beacon"])
    page.evaluate("location.assign('/grid_view')")
    page.wait_for_url("**/grid_view")
    page.wait_for_load_state("networkidle")
    if way == "browser":
        page.go_back()
    else:
        if not cinema:
            page.locator(".media-menu-trigger").click()
        page.locator("nav a[href='/library']").click()
    page.wait_for_url("**/library")
    expect(page.locator("#collectionGrid .card-title")).to_have_text(["Beacon"])
    expect(page.locator("#collectionQuery")).to_have_value("Bea")


def test_library_loads_when_the_browser_refuses_to_save_its_state(page):
    page.goto("/library")
    expect(page.locator("#collectionCount")).to_have_text("4 movies")
    page.evaluate("() => { history.replaceState = () => { throw new DOMException('Too many calls', 'SecurityError'); }; }")
    page.locator("#collectionQuery").fill("Bea")
    expect(page.locator("#collectionGrid .card-title")).to_have_text(["Beacon"])
    page.locator("#collectionShuffle").click()
    expect(page.locator("#title")).to_have_text("Beacon")


def test_grid_empty_library_without_filter_controls(page, movies, options):
    for movie in movies:
        movie["watched"] = True
    options.update(use_filter=False, use_watch_button=False)
    page.goto("/grid_view")
    expect(page.locator("#gridFilters")).to_have_count(0)
    expect(page.locator("#gridCount")).to_have_text("0 movies")
    page.get_by_role("button", name="Show all movies").click()
    expect(page.locator("#gridCount")).to_have_text("4 movies")
    expect(page.locator(".grid-play")).to_have_count(0)
    page.locator("#shuffleGrid").click()
    expect(page.locator("#randomGrid .poster-card")).to_have_count(4)
    options.update(use_grid_view=False)
    page.goto("/library")
    expect(page.locator("#collectionGrid .poster-card")).to_have_count(4)
    expect(page.locator("#openGrid")).to_have_count(0)


def test_grid_resize_orientation_and_save(page, movies):
    movies.extend(dict(movies[0], id=str(n), tmdb_id=n, title=f"Summit {n}") for n in range(10, 124))
    page.set_viewport_size(dict(width=320, height=568))
    page.goto("/grid_view")
    grid = page.locator("#randomGrid")
    cards = grid.locator(".poster-card")
    expect(cards.first).to_be_visible()
    first = cards.first.locator(".card-title").text_content()
    cards.first.locator("[data-save]").click()
    expect(cards.first.locator("[data-save]")).to_have_attribute("aria-pressed", "true")
    assert page.locator("#notice").evaluate("""n => n.getBoundingClientRect().bottom <
        document.querySelector('.mr-links').getBoundingClientRect().top""")
    expect(page.locator("#notice")).to_be_hidden()
    for width, height in [(320, 568), (568, 320), (844, 390), (390, 844), (1147, 893), (768, 1024)]:
        page.set_viewport_size(dict(width=width, height=height))
        page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
        capture(page, f"grid-resize-{width}")
        expect(cards.first.locator(".card-title")).to_have_text(first)
        expect(cards.first.locator("[data-save]")).to_have_attribute("aria-pressed", "true")
        assert grid.evaluate("""g => {
            const cols = getComputedStyle(g).gridTemplateColumns.split(' ').length;
            const nav = document.querySelector('.mr-links');
            const edge = getComputedStyle(nav).position === 'fixed' ? nav.getBoundingClientRect().top : innerHeight;
            return g.children.length % cols === 0 && g.getBoundingClientRect().bottom <= edge;
        }""")


def test_short_screen_grid_filter_and_rotate(page):
    page.set_viewport_size(dict(width=844, height=390))
    page.goto("/grid_view")
    toggle = page.get_by_role("button", name="Filters", exact=True)
    toggle.click()
    dialog = page.get_by_role("dialog", name="Filter random movies")
    dialog.get_by_label("Filter by year").select_option("2003")
    expect(page.locator("#gridCount")).to_have_text("1 movie")
    capture(page, "landscape-filters")
    page.set_viewport_size(dict(width=390, height=844))
    dialog.get_by_role("button", name="Done").click()
    expect(page.locator("#gridFilters")).to_be_visible()
    expect(page.locator("#randomGrid .card-title")).to_have_text(["Crosswind"])
    expect(page.get_by_label("Filter by year")).to_have_value("2003")
    page.locator("#resetGrid").click()
    expect(page.locator("#randomGrid .poster-card")).to_have_count(3)
    page.set_viewport_size(dict(width=320, height=568))
    toggle.click()
    dialog.get_by_label("Filter by genre").select_option("Drama")
    expect(page.locator("#gridCount")).to_have_text("2 movies")
    page.keyboard.press("Escape")
    expect(page.locator("#gridFilters")).to_be_hidden()
    expect(page.locator("#randomGrid .poster-card")).to_have_count(2)
    expect(toggle).to_be_focused()


@pytest.mark.parametrize("width", [320, 390, 1147])
def test_equal_movie_actions(page, width):
    page.set_viewport_size(dict(width=width, height=893))
    page.route("**/api/requests/status", lambda route: route.fulfill(json=dict(service="seerr", available=True)))
    page.goto("/requests")
    page.locator("#requestQuery").fill("Evergreen")
    page.locator("#requestQuery").press("Enter")
    page.locator("#requestGrid .poster-link").filter(has_text="Evergreen").click()
    controls = page.locator(".film-detail .actions > .action")
    expect(controls).to_have_count(2)
    expect(controls.first).to_be_enabled()
    capture(page, f"movie-actions-{width}")
    trailer = controls.last.bounding_box()
    for state in ("Request", "Requested"):
        expect(controls.first).to_have_text(state)
        a, b = [controls.nth(i).bounding_box() for i in range(2)]
        assert abs(a["width"] - b["width"]) <= 1 and abs(a["height"] - b["height"]) <= 1
        assert abs(b["x"] - trailer["x"]) <= 1 and abs(b["width"] - trailer["width"]) <= 1
        assert controls.evaluate_all("items => items.every(btn => btn.scrollWidth <= btn.clientWidth + 1)")
        if state == "Request":
            controls.first.click()


@pytest.mark.parametrize("width", [320, 390, 1147, 1728])
def test_collection_poster_title_and_return_to_movie(page, franchise, width):
    page.set_viewport_size(dict(width=width, height=893))
    page.goto("/collections")
    expect(page.locator("#movie_data_overlay, #client_prompt, script[src='/static/js/script.js'], "
                        "link[href='/static/style/grid.css']")).to_have_count(0)
    opener = page.get_by_role("button", name="Mountain series")
    opener.click()
    collection = page.locator("dialog#collection_modal[open]")
    poster = collection.get_by_role("button", name="Details for Aurora")
    poster.scroll_into_view_if_needed()
    position = collection.evaluate("""d => Array.from(
        d.querySelectorAll('#collection_info_container, .collection-movies'), el => el.scrollTop)""")
    if width <= 390:
        assert max(position) > 0
    poster.click()
    movie = page.get_by_role("dialog", name="Aurora", exact=True)
    expect(movie.locator(".film-detail")).to_contain_text("SIMKL 74%")
    expect(movie.get_by_role("button", name="Alex Lane")).to_be_visible()
    expect(movie.get_by_role("link", name="TMDb")).to_be_visible()
    capture(page, f"franchise-movie-{width}")
    movie.get_by_role("button", name="Trailer", exact=True).click()
    expect(page.get_by_text("No trailer found")).to_be_visible()
    page.keyboard.press("Escape")
    expect(movie).to_be_visible()
    movie.get_by_role("button", name="Rewatch", exact=True).click()
    clients = page.get_by_role("dialog", name="Watch on a device")
    expect(clients.get_by_text("Den player")).to_be_visible()
    expect(clients.get_by_role("link", name="Open in Plex")).to_have_attribute(
        "href", "https://plex.test/web/index.html#!/server/home/details?key=/library/metadata/local-1")
    page.keyboard.press("Escape")
    expect(clients).to_have_count(0)
    page.keyboard.press("Escape")
    expect(movie).to_have_count(0)
    expect(poster).to_be_focused()
    assert collection.evaluate("""d => Array.from(
        d.querySelectorAll('#collection_info_container, .collection-movies'), el => el.scrollTop)""") == position
    title = collection.get_by_role("button", name="Aurora (2006)", exact=True)
    title.focus()
    page.keyboard.press("Enter")
    movie.get_by_role("button", name="Rewatch", exact=True).click()
    with page.expect_response("**/play_movie/tv") as playback:
        clients.get_by_text("Den player").click()
    assert playback.value.request.post_data_json == dict(scope=franchise["scope"], movie_id="local-1")
    expect(clients).to_have_count(0)
    movie.get_by_role("button", name="Close", exact=True).click()
    expect(title).to_be_focused()
    page.keyboard.press("Escape")
    expect(collection).to_have_count(0)
    expect(opener).to_be_focused()
    assert urlsplit(page.url).path == "/collections"


def test_movie_request_updates_collection_and_survives_reopen(page, franchise):
    requests = []
    page.on("request", lambda r: requests.append(r.post_data_json) if r.url.endswith("/api/request_movie") else None)
    page.goto("/collections")
    opener = page.get_by_role("button", name="Mountain series")
    opener.click()
    collection = page.locator("#collection_modal")
    collection.get_by_role("button", name="Details for Stream").click()
    expect(page.locator(".film-detail").get_by_role("button", name="Requested")).to_be_disabled()
    page.keyboard.press("Escape")
    collection.get_by_role("button", name="Details for Evergreen").click()
    details = page.locator(".film-detail")
    details.get_by_role("button", name="Request", exact=True).click()
    expect(details.get_by_role("button", name="Requested")).to_be_disabled()
    assert requests == [dict(scope=franchise["scope"], movie_id=5, title="Evergreen", service="seerr")]
    page.keyboard.press("Escape")
    expect(collection.locator("#franchise-summary")).to_contain_text("1 missing · 2 requested")
    expect(collection.locator(".status-requested")).to_have_count(2)
    expect(collection.locator("#request_collection_movies")).to_have_text("Request Missing Movies (1)")
    page.keyboard.press("Escape")
    expect(opener).to_be_focused()
    opener.click()
    expect(collection.locator(".status-requested")).to_have_count(2)
    expect(collection.get_by_role("button", name="Request Evergreen")).to_have_count(0)


def test_collection_build_progress_and_viewer_preferences(page, franchise, options):
    options.update(use_links=False, use_watch_button=False)
    page.route("**/static/vendor/socket.io/socket.io.min.js", lambda route: route.fulfill(
        content_type="application/javascript",
        body="window.events = {}; window.io = () => ({on(name, callback) {events[name] = callback}})"))
    page.route("**/api/collections?*", lambda route: route.fulfill(status=202, json=dict(status="building")), times=1)
    page.goto("/collections")
    progress = page.get_by_role("progressbar")
    expect(progress).to_be_visible()
    page.evaluate("window.events.collections_cache_progress({progress: 38})")
    expect(progress).to_have_attribute("aria-valuenow", "38")
    page.evaluate("window.events.collections_cache_complete()")
    expect(progress).to_be_hidden()
    page.get_by_role("button", name="Mountain series").click()
    expect(page.locator("#collection_modal .watch-button")).to_have_count(0)
    page.get_by_role("button", name="Details for Aurora").click()
    expect(page.locator(".film-detail")).to_contain_text("An unexpected discovery.")
    expect(page.locator(".film-detail .action, .film-detail .external-links a")).to_have_count(0)


def test_collection_checks_existing_requests_and_retries_safely(page, franchise):
    page.route("**/api/requests/media/5", lambda route: route.fulfill(json=dict(mediaInfo=dict(status=5))))
    page.route("**/api/requests/media/5", lambda route: route.fulfill(status=503, json={"error": "Offline"}), times=1)
    sent = []
    page.on("request", lambda r: sent.append(r.url) if r.url.endswith("/api/request_movie") else None)
    page.goto("/collections")
    page.get_by_role("button", name="Mountain series").click()
    collection = page.locator("#collection_modal")
    collection.get_by_role("button", name="Details for Evergreen").click()
    expect(page.locator(".film-detail").get_by_role("button", name="Check again")).to_be_enabled()
    page.keyboard.press("Escape")
    expect(collection.locator("#request_collection_movies")).to_be_disabled()
    collection.get_by_role("button", name="Check again Evergreen").click()
    expect(collection.locator(".status-available")).to_have_text("Available")
    expect(collection.locator("#request_collection_movies")).to_have_text("Request Missing Movies (1)")
    expect(collection.locator("#request_collection_movies")).to_be_enabled()
    collection.get_by_role("button", name="Details for Evergreen").click()
    expect(page.locator(".film-detail").get_by_role("button", name="Available")).to_be_disabled()
    assert sent == []


def test_bulk_request_keeps_confirmed_movies_when_dialog_closed(page, franchise):
    pending = []

    def submit(route):
        pending.append(route)
        if len(pending) > 1:
            route.fulfill(json={"success": True})

    page.route("**/api/request_movie", submit)
    page.goto("/collections")
    page.get_by_role("button", name="Mountain series").click()
    page.locator("#request_collection_movies").click()
    with page.expect_request("**/api/request_movie"):
        page.get_by_role("button", name="Request Movies", exact=True).click()
    page.get_by_role("button", name="Dismiss", exact=True).click()
    expect(page.locator("#collection_modal")).to_be_hidden()
    pending[0].fulfill(json={"success": True})
    expect(page.locator("#notice")).to_contain_text("Successfully requested 2 movies")
    assert [r.request.post_data_json["movie_id"] for r in pending] == [5, 6]
    assert all(r.request.post_data_json["service"] == "seerr" for r in pending)
    page.get_by_role("button", name="Mountain series").click()
    expect(page.locator("#collection_modal .status-requested")).to_have_count(3)


def test_collection_edition_changed_or_metadata_missing(page, franchise):
    page.route("**/api/library/movie/1", lambda r: r.fulfill(status=404, json={"error": "No details"}))
    page.route("**/api/library/resolve/1?*", lambda r: r.fulfill(
        status=409, json={"error": "Your active library changed. Refresh the page."}), times=1)
    page.goto("/collections")
    page.get_by_role("button", name="Mountain series").click()
    page.get_by_role("button", name="Details for Aurora").click()
    page.locator(".film-detail").get_by_role("button", name="Rewatch").click()
    expect(page.get_by_text("Your active library changed.", exact=False)).to_be_visible()
    page.get_by_role("button", name="Try again").click()
    expect(page.get_by_text("Den player")).to_be_visible()
    page.keyboard.press("Escape")
    page.mouse.click(1, 1)
    expect(page.locator(".film-detail")).to_have_count(0)
    expect(page.locator("#collection_modal")).to_be_visible()
    page.mouse.click(1, 1)
    expect(page.locator("#collection_modal")).to_be_hidden()


def test_focus_ring_appears_only_for_keyboard_navigation(page):
    page.goto("/?id=2")
    opener = page.locator("#credits").get_by_role("button", name="Alex Lane")
    close = page.locator("dialog.filmography").get_by_role("button", name="Close")
    opener.click()
    expect(close).to_be_focused()
    expect(close).to_have_css("outline-style", "none")
    close.click()
    expect(opener).to_be_focused()
    expect(opener).to_have_css("outline-style", "none")
    page.keyboard.press("Tab")
    opener.focus()
    expect(opener).to_have_css("outline-style", "solid")
    page.keyboard.press("Enter")
    expect(close).to_be_focused()
    expect(close).to_have_css("outline-style", "solid")
    search = page.get_by_role("searchbox", name="Search filmography")
    search.click()
    expect(page.locator(".panel .input-shell").filter(has=search)).to_have_css("outline-style", "solid")
