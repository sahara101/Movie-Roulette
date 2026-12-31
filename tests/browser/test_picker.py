"""End-to-end interactions with synthetic movies and players."""

import pytest


expect = pytest.importorskip("playwright.sync_api").expect


def test_early_pick_works_before_the_picker_module_is_ready(page):
    # Simulate the first paint while the JS module is still in transit. A
    # normal form submission passes the intent to the next page load.
    page.route("**/static/js/cinema/script.js", lambda route: route.fulfill(
        body="", content_type="text/javascript"), times=1)
    page.goto("/")
    page.locator("#btn_get_movie").click()
    expect(page.locator("#title")).to_be_visible()
    assert "?" not in page.url


def test_starting_a_pick_does_not_wait_for_summary_counts(page):
    page.add_init_script("""const realFetch = window.fetch;
        window.fetch = (...args) => String(args[0]).includes('mode=options')
            ? new Promise(() => {}) : realFetch(...args);
    """)
    page.goto("/")
    expect(page.locator("#btn_get_movie")).to_be_enabled()
    page.locator("#btn_get_movie").click()
    expect(page.locator("#title")).to_be_visible()
    expect(page.locator("#librarySummary")).to_contain_text("4 movies")


def test_shuffle_recent_and_saved(page):
    page.goto("/")
    page.locator("#btn_get_movie").click()
    title = page.locator("#title")
    expect(title).to_be_visible()
    first = title.inner_text()
    page.keyboard.press("s")
    expect(page.locator("#saveButton")).to_have_attribute("aria-pressed", "true")
    page.keyboard.press("n")
    expect(title).not_to_have_text(first)
    second = title.inner_text()
    page.keyboard.press("p")
    expect(title).to_have_text(first)
    expect(page.locator("#saveButton")).to_have_attribute("aria-pressed", "true")

    page.locator("nav a[href='/library']").click()
    expect(page.locator("#collectionCount")).to_have_text("4 movies")
    page.keyboard.press("h")
    expect(page.locator("dialog[open] .movie-row strong")).to_have_text([first, second])
    page.get_by_text("Clear recent picks").click()
    page.keyboard.press("h")
    expect(page.get_by_text("No picks yet")).to_be_visible()
    page.keyboard.press("Escape")
    page.locator("[data-shelf=saved]").click()
    expect(page.locator("#collectionGrid .card-title")).to_have_text([first])
    page.locator("#collectionGrid .bookmark").click()
    expect(page.get_by_text("No saved movies yet")).to_be_visible()
    expect(page.locator("#collectionShuffle")).to_be_disabled()
    page.get_by_text("Browse all movies").click()
    expect(page.locator("#collectionCount")).to_have_text("4 movies")


def test_previous_walks_back_through_three_distinct_picks(page):
    page.goto("/?id=1")
    title = page.locator("#title")
    expect(title).to_have_text("Aurora")
    page.keyboard.press("n")
    expect(title).not_to_have_text("Aurora")
    second = title.inner_text()
    page.keyboard.press("n")
    expect(title).not_to_have_text(second)
    expect(title).not_to_have_text("Aurora")
    page.keyboard.press("p")
    expect(title).to_have_text(second)
    page.keyboard.press("p")
    expect(title).to_have_text("Aurora")
    expect(page.locator("#previousPick")).to_be_hidden()


def test_keyboard_search_includes_watched_and_escapes_titles(page):
    page.goto("/")
    expect(page.locator("#welcomeCount")).to_contain_text("3 unwatched movies")
    expect(page.locator("#librarySummary")).to_contain_text("4 movies")
    page.keyboard.press("/")
    field = page.locator("#movie_search")
    expect(field).to_be_focused()
    field.fill("missing")
    expect(page.get_by_text("No matches")).to_be_visible()
    field.fill("deja vu")
    result = page.locator("#search_results .movie-row")
    expect(result.locator("strong")).to_have_text("Déjà Vu <Encore>")
    field.press("ArrowDown")
    expect(result).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator("#title")).to_have_text("Déjà Vu <Encore>")
    expect(page.locator("dialog[open]")).to_have_count(0)
    page.keyboard.press("?")
    expect(page.get_by_text("Keyboard shortcuts")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("dialog[open]")).to_have_count(0)


def test_genre_shortcuts_match_unwatched_until_everything_is_seen(page, movies):
    movies[3]["genres"].append("Mystery")
    page.goto("/")
    shortcuts = page.locator("#genreShortcuts button")
    expect(shortcuts).to_have_text(["Drama", "Comedy"])
    shortcuts.last.click()
    expect(page.locator("#title")).to_have_text("Crosswind")
    expect(page.locator("#matchCount")).to_have_text("1 movie unwatched")
    for movie in movies:
        movie["watched"] = True
    page.goto("/")
    expect(shortcuts).to_have_text(["Comedy", "Drama", "Mystery"])
    shortcuts.last.click()
    expect(page.locator("#title")).to_have_text("Déjà Vu <Encore>")


def test_filter_counts_apply_and_clear(page):
    page.goto("/")
    expect(page.locator("#genreShortcuts")).to_be_visible()
    page.keyboard.press("f")
    apply = page.locator("#applyFilter")
    expect(apply).to_have_text("Pick from 3 movies")
    page.locator("#filters").get_by_text("90 min", exact=True).click()
    expect(apply).to_have_text("Show 1 movie")
    page.locator("#genreSelect").get_by_text("Comedy").click()
    expect(apply).to_have_text("No matches")
    expect(apply).to_be_disabled()
    page.locator("#filters").get_by_text("All movies").click()
    expect(apply).to_have_text("Show 1 movie")
    apply.click()
    expect(page.locator("#title")).to_have_text("Déjà Vu <Encore>")
    expect(page.locator("#activeFilters button")).to_have_count(3)
    page.locator("#filterButton").click()
    page.locator("#clearFilter").click()
    expect(apply).to_have_text("Pick from 3 movies")
    apply.click()
    expect(page.locator("#activeFilters")).to_be_hidden()
    expect(page.locator("#suggestions .poster-card")).to_have_count(2)


def test_finish_by_recalculates_across_midnight_and_can_be_cleared(page):
    start = page.evaluate("new Date(2026, 8, 11, 22, 20).getTime() / 1000")
    page.clock.set_fixed_time(start)
    page.goto("/")
    expect(page.locator("#genreShortcuts")).to_be_visible()
    page.keyboard.press("f")
    clock = page.locator("#finishTime")
    clock.fill("00:20")
    expect(page.locator("#finishHint")).to_have_text("Tomorrow · 120 min left")
    expect(page.locator("#applyFilter")).to_have_text("Pick from 2 movies")
    page.locator("#applyFilter").click()
    expect(page.locator("#finishEstimate")).to_contain_text("Ends at")
    chip = page.locator("#activeFilters button")
    expect(chip).to_contain_text("Finish by")
    page.clock.set_fixed_time(start + 30 * 60)
    with page.expect_request("**/api/discovery?*") as request:
        page.locator("#btn_next_movie").click()
    assert "max_runtime=90" in request.value.url and "finish_at" not in request.value.url
    expect(page.locator("#title")).to_have_text("Aurora")
    page.locator("#filterButton").click()
    expect(clock).to_have_value("00:20")
    expect(page.locator("#finishHint")).to_have_text("Tomorrow · 90 min left")
    page.locator("#filters").get_by_text("3 hours", exact=True).click()
    expect(clock).to_have_value("")
    expect(page.locator("#applyFilter")).to_have_text("Pick from 3 movies")
    page.keyboard.press("Escape")
    page.clock.set_fixed_time(start + 122 * 60)
    page.locator("#btn_next_movie").click()
    expect(page.locator("#notice")).to_contain_text("finish time has passed")
    chip.click()
    expect(page.locator("#activeFilters")).to_be_hidden()


def test_expired_finish_time_allows_deliberate_search_and_previous_picks(page):
    start = page.evaluate("new Date(2026, 8, 11, 19, 0).getTime() / 1000")
    page.clock.set_fixed_time(start)
    page.goto("/?id=2")
    page.locator("#filterButton").click()
    page.locator("#finishTime").fill("20:30")
    expect(page.locator("#applyFilter")).to_have_text("Show 1 movie")
    page.locator("#applyFilter").click()
    expect(page.locator("#title")).to_have_text("Aurora")
    page.clock.set_fixed_time(start + 91 * 60)
    page.keyboard.press("p")
    expect(page.locator("#title")).to_have_text("Beacon")
    expect(page.locator("#activeFilters")).to_be_hidden()
    page.locator("#filterButton").click()
    page.locator("#finishTime").fill("22:01")
    expect(page.locator("#applyFilter")).to_have_text("Show 1 movie")
    page.locator("#applyFilter").click()
    expect(page.locator("#title")).to_have_text("Aurora")
    page.clock.set_fixed_time(start + 182 * 60)
    page.keyboard.press("/")
    page.locator("#movie_search").fill("Crosswind")
    page.locator("#search_results .movie-row").click()
    expect(page.locator("#title")).to_have_text("Crosswind")


def test_indexing_is_not_a_completed_save_search_or_shelf_refresh(page):
    def indexing(route):
        route.fulfill(status=202, json=dict(loading_in_progress=True))

    page.goto("/library")
    expect(page.locator("#collectionCount")).to_have_text("4 movies")
    page.route("**/api/library/saved", indexing, times=1)
    bookmark = page.locator("#collectionGrid .bookmark").first
    bookmark.click()
    expect(page.locator("#notice")).to_contain_text("indexing")
    expect(bookmark).to_have_attribute("aria-pressed", "false")
    expect(page.locator("#savedCount")).to_have_text("0")
    bookmark.click()
    expect(page.locator("#savedCount")).to_have_text("1")
    page.route("**/api/discovery?*", indexing, times=2)
    page.keyboard.press("/")
    page.locator("#movie_search").fill("Aurora")
    expect(page.locator("#search_results")).to_contain_text("indexing")
    page.get_by_role("button", name="Close search").click()
    page.locator("[data-shelf=saved]").click()
    expect(page.locator("#collectionEmpty")).to_contain_text("indexing")
    page.locator("#collectionEmpty button").click()
    expect(page.locator("#collectionCount")).to_have_text("1 movie")


def test_index_failure_offers_retry_without_continuous_rebuilds(page):
    requests = []

    def pending(route):
        requests.append(route.request.url)
        if len(requests) > 2:
            route.fallback()
            return
        route.fulfill(status=202, json=dict(loading_in_progress=True, failed=len(requests) == 2))

    page.route("**/api/discovery?*", pending)
    page.route("**/start_loading?*", lambda route: route.fulfill(status=202, json={}))
    page.goto("/")
    expect(page.locator("#statusTitle")).to_have_text("Building your library")
    expect(page.locator("#statusTitle")).to_have_text("Library unavailable", timeout=7000)
    assert len(requests) == 2
    page.locator("#retryButton").click()
    expect(page.locator("#title")).to_be_visible()


def test_shelves_search_and_shuffle_stay_in_selection(page):
    page.goto("/library")
    expect(page.locator("#collectionCount")).to_have_text("4 movies")
    page.locator("[data-shelf=short]").click()
    titles = page.locator("#collectionGrid .card-title")
    expect(titles).to_have_text(["Aurora", "Déjà Vu <Encore>"])
    page.locator("#collectionGenre").select_option("Drama")
    expect(titles).to_have_text(["Aurora"])
    with page.expect_response("**/api/discovery?*query=auro*"):
        page.locator("#collectionQuery").fill("auro")
    page.locator("#collectionShuffle").click()
    expect(page.locator("#title")).to_have_text("Aurora")
    expect(page.locator("#activeFilters")).to_contain_text("auro")
    expect(page.locator("#activeFilters")).to_contain_text("Drama")
    expect(page.locator("#suggestions")).to_be_hidden()
    page.go_back()
    expect(page.locator("[data-shelf=short]")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#collectionGenre")).to_have_value("Drama")
    expect(page.locator("#collectionQuery")).to_have_value("auro")
    expect(titles).to_have_text(["Aurora"])
    page.go_forward()
    expect(page.locator("#title")).to_have_text("Aurora")
    expect(page.locator("#activeFilters")).to_contain_text("auro")
    expect(page.locator("#activeFilters")).to_contain_text("Drama")


def test_back_returns_to_the_selected_card_with_fresh_saved_status(page, movies):
    movies.extend(dict(movies[0], id=str(key), tmdb_id=key, title=f"Film {key}", year=1900 + key)
                  for key in range(10, 95))
    page.set_viewport_size(dict(width=390, height=800))
    page.goto("/library")
    page.locator("#collectionSort").select_option("year")
    page.locator("#collectionQuery").fill("Film")
    titles = page.locator("#collectionGrid .card-title")
    expect(titles.first).to_have_text("Film 94")
    page.locator("#loadMore").click()
    expect(titles).to_have_count(48)
    page.locator("#loadMore").click()
    expect(titles).to_have_count(72)
    chosen = page.get_by_title("Film 40", exact=True)
    chosen.click()
    expect(page.locator("#title")).to_have_text("Film 40")
    page.locator("#saveButton").click()
    expect(page.locator("#saveButton")).to_have_attribute("aria-pressed", "true")
    page.go_back()
    expect(page.locator("#collectionSort")).to_have_value("year")
    expect(page.locator("#collectionQuery")).to_have_value("Film")
    expect(chosen).to_be_focused()
    expect(chosen).to_be_in_viewport()
    expect(page.locator('[data-save="40"]')).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#collectionCount")).to_have_text("85 movies")
    earlier = page.get_by_role("button", name="Show earlier movies")
    for total in (48, 72):
        earlier.click()
        expect(titles).to_have_count(total)
    expect(earlier).to_be_hidden()
    expect(titles.first).to_have_text("Film 94")
    page.locator("#loadMore").click()
    expect(titles).to_have_count(85)
    assert titles.all_text_contents() == [f"Film {i}" for i in range(94, 9, -1)]


def test_back_respects_a_cleared_pick_history_and_other_library_scope(page):
    page.goto("/?id=1")
    expect(page.locator("#title")).to_have_text("Aurora")
    page.locator("nav a[href='/library']").click()
    expect(page.locator("#collectionCount")).to_have_text("4 movies")
    page.locator("#recentButton").click()
    page.get_by_text("Clear recent picks").click()
    page.go_back()
    expect(page.locator("#welcome")).to_be_visible()
    expect(page.locator("#movieContent")).to_be_hidden()

    page.goto("/library")
    expect(page.locator("#collectionCount")).to_have_text("4 movies")
    page.evaluate("""history.replaceState({collection: {
        scope: 'different-account', shelf: 'saved', query: 'private', anchor: '2', sort: 'year'
    }}, '')""")
    page.reload()
    expect(page.locator("#collectionCount")).to_have_text("4 movies")
    expect(page.locator("#collectionQuery")).to_have_value("")
    expect(page.locator("[data-shelf=all]")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#collectionSort")).to_have_value("title")


def test_collection_pagination_and_sort(page, movies):
    movies.extend(dict(movies[0], id=str(key), tmdb_id=key, title=f"Film {key}", year=1900 + key)
                  for key in range(10, 40))
    page.goto("/library")
    titles = page.locator("#collectionGrid .card-title")
    expect(titles).to_have_count(24)
    page.locator("#loadMore").click()
    expect(titles).to_have_count(len(movies))
    assert len(set(titles.all_text_contents())) == len(movies)
    expect(page.locator("#loadMore")).to_be_hidden()
    page.locator("#collectionSort").select_option("year")
    expect(titles.first).to_have_text("Déjà Vu <Encore>")
    expect(titles).to_have_count(24)
    page.locator("#collectionQuery").fill("Film")
    expect(titles.first).to_have_text("Film 39")


def test_nested_details_and_filmography(page):
    page.goto("/?id=2")
    expect(page.locator("#collectionButton")).to_contain_text("1 earlier unwatched")
    page.locator("#collectionButton").click()
    page.locator("dialog .movie-row").first.click()
    expect(page.locator(".detail-layout")).to_contain_text("An unexpected discovery.")
    expect(page.locator(".detail-layout")).to_contain_text("Trakt 79%")
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog", name="Mountain series")).to_be_visible()
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Alex Lane").click()
    page.get_by_role("searchbox", name="Search filmography").fill("beacon")
    expect(page.locator("dialog .card-title")).to_have_text(["Beacon"])
    page.get_by_text("About Alex Lane").click()
    expect(page.locator(".detail-layout")).to_contain_text("A filmmaker.")


def test_missing_collection_movie_retries_request_inside_dialog(page):
    page.route("**/api/requests/status", lambda route: route.fulfill(
        json={"available": True, "service": "seerr"}))
    page.route("**/api/request_movie", lambda route: route.fulfill(
        status=503, json={"error": "Service offline"}), times=1)
    page.goto("/?id=2")
    page.locator("#collectionButton").click()
    dialog = page.get_by_role("dialog", name="Mountain series")
    request = dialog.get_by_role("button", name="Request", exact=True)
    request.click()
    expect(dialog.get_by_role("alert")).to_have_text("Service offline")
    request.click()
    expect(dialog.get_by_role("button", name="Requested")).to_be_disabled()
    expect(dialog.get_by_role("status")).to_contain_text("Seerr")


def test_suggestion_replaces_poster_and_background_with_fallback(page, movies):
    movies[0].update(poster=True, background=True)
    page.goto("/?id=1")
    expect(page.locator("#poster_img")).to_be_visible()
    expect(page.locator("#artwork img")).to_be_visible()
    suggestion = page.locator("#suggestions .poster-link").first
    title = suggestion.locator(".card-title").inner_text()
    suggestion.click()
    expect(page.locator("#title")).to_have_text(title)
    expect(page.locator("#cover .art-fallback")).to_have_text(title)
    expect(page.locator("#poster_img")).to_be_hidden()
    expect(page.locator("#artwork img")).to_have_count(0)


def test_device_discovery_retry_and_playback(page):
    page.route("**/clients?*", lambda route: route.fulfill(json=[]), times=1)
    page.goto("/?id=1")
    page.locator("#btn_power").click()
    page.get_by_text("Den TV", exact=True).click()
    expect(page.locator("#notice")).to_contain_text("Power command sent")
    page.locator("#btn_watch").click()
    retry = page.get_by_role("button", name="Check again")
    expect(retry).to_be_visible()
    for width, height in ((1407, 906), (390, 844)):
        page.set_viewport_size(dict(width=width, height=height))
        dialog = page.get_by_role("dialog").bounding_box()
        button = retry.bounding_box()
        icon = retry.locator("i").bounding_box()
        assert button["x"] + button["width"] / 2 == pytest.approx(dialog["x"] + dialog["width"] / 2, abs=1)
        assert icon["y"] + icon["height"] / 2 == pytest.approx(button["y"] + button["height"] / 2, abs=1)
    retry.click()
    page.get_by_text("Den player", exact=True).click()
    expect(page.locator("#notice")).to_contain_text("Playing on Den player")


def test_retry_preserves_existing_movie_and_saved_state(page):
    def offline(route):
        route.fulfill(status=503, json={"error": "Server offline"})

    page.route("**/api/discovery?*", offline, times=1)
    page.goto("/")
    expect(page.locator("#statusTitle")).to_have_text("Library unavailable")
    page.locator("#retryButton").click()
    title = page.locator("#title")
    expect(title).to_be_visible()
    selected = title.inner_text()
    page.route("**/api/discovery?*", offline, times=1)
    page.locator("#btn_next_movie").click()
    expect(page.get_by_role("alert")).to_have_text("Server offline")
    expect(title).to_have_text(selected)
    page.route("**/api/library/saved", lambda route: route.fulfill(
        status=503, json={"error": "Database offline"}))
    page.locator("#saveButton").click()
    expect(page.get_by_role("alert")).to_have_text("Database offline")
    expect(page.locator("#saveButton")).to_have_attribute("aria-pressed", "false")


def test_library_change_and_fully_watched_recovery(page, movies):
    for movie in movies:
        movie["watched"] = True
    page.goto("/?scope=old-server&id=1")
    expect(page.locator("#statusTitle")).to_have_text("Your library changed")
    page.locator("#retryButton").click()
    expect(page.locator("#welcomeCount")).to_contain_text("Revisit")
    page.locator("#btn_get_movie").click()
    expect(page.locator("#title")).to_be_visible()
    expect(page.locator("#activeFilters")).to_contain_text("All movies")


def test_missing_metadata_keeps_local_credits_and_trailer_fallback(page):
    page.route("**/api/library/movie/*", lambda route: route.fulfill(status=404, json={}))
    page.route("**/api/youtube_trailer?*", lambda route: route.fulfill(status=404, json={}))
    page.goto("/?id=1")
    expect(page.locator("#credits")).to_contain_text("Local director")
    page.keyboard.press("t")
    expect(page.get_by_text("No trailer found")).to_be_visible()
    expect(page.get_by_role("link", name="Search YouTube")).to_have_attribute(
        "href", "https://www.youtube.com/results?search_query=Aurora%202001%20trailer")


def test_feature_flags(page, options):
    options.update(use_links=False, use_filter=False, use_next_button=False, use_watch_button=False)
    page.goto("/?id=1")
    expect(page.locator("#title")).to_have_text("Aurora")
    expect(page.locator("#btn_watch, #btn_next_movie, #trailer_link, #filterDialog, #searchButton")).to_have_count(0)
    page.keyboard.press("n")
    page.keyboard.press("/")
    expect(page.locator("dialog[open]")).to_have_count(0)
    page.goto("/library")
    expect(page.locator("#collectionGrid .poster-card")).to_have_count(4)
    expect(page.locator("#collectionQuery, #collectionGenre, #collectionShuffle")).to_have_count(0)
    options.update(homepage_mode=True, load_movie_on_start=True)
    page.goto("/")
    expect(page.locator("#title")).to_be_visible()
    expect(page.locator("header, footer, #saveButton, #morePicks")).to_have_count(0)


def test_narrow_phone(page, movies, options):
    options.update(mobile_truncation=True)
    movies[0]["title"] = "Long" * 24
    page.set_viewport_size(dict(width=320, height=568))
    page.goto("/?id=1")
    expect(page.locator("#title")).to_have_text(movies[0]["title"])
    page.locator("#moreDescription").click()
    expect(page.locator("#moreDescription")).to_have_attribute("aria-expanded", "true")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#filterButton").click()
    expect(page.locator("#applyFilter")).to_be_in_viewport()
    page.keyboard.press("Escape")
    page.goto("/library")
    expect(page.locator("#collectionGrid .poster-card")).to_have_count(4)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_account_dialog_traps_shortcuts_and_restores_focus(page, options):
    options.update(auth_enabled=True, settings_disabled=True)
    account = dict(username="LongName" * 8, authenticated=True, service_type="local")
    page.route("**/api/auth/check", lambda route: route.fulfill(json=account))
    page.set_viewport_size(dict(width=360, height=640))
    page.goto("/?id=1")
    trigger = page.locator(".user-menu-trigger")
    trigger.click()
    page.locator("#local-user-change-password-link").click()
    current = page.locator("#current-password")
    expect(current).to_be_focused()
    current.press_sequentially("n/s")
    expect(current).to_have_value("n/s")
    page.keyboard.press("Escape")
    expect(trigger).to_be_focused()
    expect(current).to_have_value("")
    expect(page.locator("#title")).to_have_text("Aurora")
    expect(page.locator("a[href='/settings']")).to_have_count(0)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
