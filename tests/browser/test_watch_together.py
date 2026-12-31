"""Choosing a group: who joins, which movies suit everyone, and what happens when none do."""
from urllib.parse import parse_qs, urlsplit

import pytest

from duo_viewport import POSES, resize

expect = pytest.importorskip("playwright.sync_api").expect

PEOPLE = [
    dict(display_name="Ari", library_id="plex_ari", watchlist_id="105"),
    dict(display_name="Kim", library_id="plex_kim", watchlist_id="107"),
    dict(display_name="Robin", library_id=None, watchlist_id="106"),
    dict(display_name="Sam", library_id="plex_managed_7", watchlist_id=None),
]


@pytest.fixture
def group(page, app, options):
    """Serve four people and record every request made for a group."""
    options.update(plex_watch_together=True, show_pick_wheel=False)
    pick = app.test_client().get("/api/discovery?mode=spin&id=1&facets=1").get_json()
    state = dict(partners=PEOPLE, offline=False, requests=[], library=dict(count=183, shared=183, empty_watchlists=[]),
                 watchlist=dict(count=4, shared=4, empty_watchlists=[]))

    def partners(route):
        route.fulfill(json=dict(partners=state["partners"], friends_unavailable=state["offline"]))

    def discovery(route):
        query = parse_qs(urlsplit(route.request.url).query)
        if "partner_username" not in query:
            return route.fallback()
        state["requests"].append(query)
        answer = state[query["partner_mode"][0]] if query.get("mode") == ["count"] else pick
        route.fulfill(json=answer) if isinstance(answer, dict) else route.fulfill(status=503, json=dict(error=answer))

    page.route("**/api/plex/watch_partners", partners)
    page.route("**/api/discovery?*", discovery)
    return state


def person(page, name):
    return page.get_by_role("checkbox", name=name, exact=True)


def test_group_from_the_start_screen(page, group):
    page.goto("/")
    page.locator("#togetherButton").click()
    dialog = page.locator("#filterDialog")
    expect(dialog.get_by_role("heading")).to_have_text("Watch together")
    expect(person(page, "Ari")).to_be_focused()
    expect(page.locator(".together-sources")).to_be_hidden()
    person(page, "Ari").check()
    person(page, "Kim").check()
    expect(page.locator("#applyFilter")).to_have_text("Pick from 183 movies")
    expect(page.locator(".together-source")).to_have_text(["Nobody has seen it183", "On everyone’s watchlist4"])
    assert {q["partner_mode"][0]: q["partner_username"] for q in group["requests"][-2:]} == {
        "library": ["plex_ari", "plex_kim"], "watchlist": ["105", "107"]}
    page.get_by_role("radio", name="On everyone’s watchlist").check()
    expect(page.locator("#applyFilter")).to_have_text("Pick from 4 movies")
    page.locator("#applyFilter").click()
    label = page.locator("#withPeople")
    expect(label).to_have_text("With Ari and Kim")
    assert group["requests"][-1]["partner_username"] == ["105", "107"] and "partner_name" not in group["requests"][-1]
    # The label opens the same group again, and its filter chip removes it.
    label.click()
    expect(person(page, "Kim")).to_be_checked()
    expect(person(page, "Sam")).not_to_be_checked()
    expect(page.get_by_role("radio", name="On everyone’s watchlist")).to_be_checked()
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Remove filter With Ari and Kim").click()
    expect(label).to_be_hidden()


def test_group_survives_leaving_the_page(page, group):
    page.goto("/")
    page.locator("#togetherButton").click()
    person(page, "Sam").check()
    page.locator("#applyFilter").click()
    expect(page.locator("#withPeople")).to_have_text("With Sam")
    page.goto("/library")
    page.go_back()
    expect(page.locator("#withPeople")).to_have_text("With Sam")
    page.locator("#withPeople").click()
    expect(person(page, "Sam")).to_be_checked()
    expect(page.locator("#applyFilter")).to_have_text("Pick from 183 movies")


def test_labels_follow_the_watch_status_and_reset(page, group):
    page.goto("/")
    page.get_by_role("button", name="Filters", exact=True).click()
    expect(page.locator("#filterTitle")).to_have_text("Filter your picks")
    person(page, "Ari").check()
    page.get_by_role("radio", name="Watched", exact=True).check()
    expect(page.locator(".together-label").first).to_have_text("Everyone has seen it")
    page.get_by_role("radio", name="All movies", exact=True).check()
    expect(page.locator(".together-label").first).to_have_text("Any movie in the library")
    page.locator("#clearFilter").click()
    expect(person(page, "Ari")).not_to_be_checked()
    expect(page.locator("#applyFilter")).to_have_text("Pick from 3 movies")


def test_group_without_a_common_source_says_why(page, group):
    page.goto("/")
    page.locator("#togetherButton").click()
    hint, apply = page.locator(".together-hint"), page.locator("#applyFilter")
    person(page, "Robin").check()
    expect(page.get_by_role("radio", name="Nobody has seen it")).to_be_disabled()
    expect(page.get_by_role("radio", name="On everyone’s watchlist")).to_be_checked()
    expect(hint).to_have_text("Movie Roulette can’t tell what Robin watched until they sign in here.")
    expect(apply).to_be_enabled()
    group["requests"].clear()
    person(page, "Sam").check()
    expect(hint).to_contain_text("There’s no Plex watchlist to compare for Sam.")
    expect(apply).to_be_disabled()
    assert not group["requests"]
    person(page, "Robin").uncheck()
    expect(page.get_by_role("radio", name="Nobody has seen it")).to_be_checked()
    expect(apply).to_have_text("Pick from 183 movies")


@pytest.mark.parametrize("answer,text", [
    (dict(count=0, shared=0, empty_watchlists=["105"]), "Ari’s watchlist is empty or private."),
    (dict(count=0, shared=0, empty_watchlists=["me", "105"]), "Your and Ari’s watchlists are empty or private."),
    (dict(count=0, shared=0, empty_watchlists=[]), "No movie in the library is on everyone’s watchlist."),
    (dict(count=0, shared=3, empty_watchlists=[]), "Some movies suit all of you, but none match your other filters."),
    ("Couldn’t load the watchlists from Plex. Try again shortly.", "Couldn’t load the watchlists from Plex. Try again shortly."),
])
def test_no_match_is_explained(page, group, answer, text):
    group["watchlist"] = answer
    page.goto("/")
    page.locator("#togetherButton").click()
    person(page, "Ari").check()
    # A problem with the other source must not stop this one.
    expect(page.locator("#applyFilter")).to_have_text("Pick from 183 movies")
    page.get_by_role("radio", name="On everyone’s watchlist").check()
    expect(page.locator(".together-hint")).to_have_text(text)
    expect(page.locator("#applyFilter")).to_be_disabled()


def test_missing_friends_can_be_retried(page, group):
    group.update(offline=True, partners=PEOPLE[3:])
    page.goto("/")
    page.locator("#togetherButton").click()
    expect(page.locator(".together-hint")).to_contain_text("Plex didn’t answer, so friends may be missing.")
    group.update(offline=False, partners=PEOPLE)
    page.get_by_role("button", name="Try again").click()
    expect(page.locator(".together-person")).to_have_count(4)
    expect(page.locator(".together-hint")).to_have_text("Choose who’s joining you.")
    group["partners"] = []
    page.reload()
    page.locator("#togetherButton").click()
    expect(page.locator(".together-hint")).to_contain_text("Nobody to add yet.")


@pytest.mark.parametrize("width", [320, 360, 375, 390, 430])
def test_start_buttons_share_the_phone_width(page, group, width):
    page.set_viewport_size(dict(width=width, height=844))
    page.goto("/")
    pick, together = page.locator("#btn_get_movie").bounding_box(), page.locator("#togetherButton").bounding_box()
    right = width - pick["x"]
    if width >= 360:
        assert abs(pick["y"] - together["y"]) < 1
    else:
        assert abs(pick["width"] - together["width"]) < 1
    assert abs(together["x"] + together["width"] - right) < 1.5


@pytest.mark.parametrize("pose", POSES, ids=str)
def test_picker_fits_every_fold(page, group, pose):
    group["partners"] = [dict(PEOPLE[0], display_name=f"Friend with a long name {n}", library_id=f"plex_{n}") for n in range(24)]
    page.goto("/")
    resize(page, pose)
    page.locator("#togetherButton").click()
    page.locator(".together-person").first.click()
    expect(page.locator("#applyFilter")).to_be_enabled()
    assert page.locator("#filterDialog").evaluate("""dialog => {
        const box = dialog.getBoundingClientRect();
        return [...dialog.querySelectorAll('.together-person, .together-source, .together-hint')]
            .every(node => node.getBoundingClientRect().left >= box.left && node.getBoundingClientRect().right <= box.right);
    }""")
    assert page.locator(".together-people").evaluate("list => list.clientHeight <= 192 && list.scrollHeight > list.clientHeight")


@pytest.mark.parametrize("width", [390, 1147])
def test_modern_uses_the_same_matching(page, options, group, width):
    options.update(cinema_mode=False)
    page.set_viewport_size(dict(width=width, height=893))
    for name, answer in dict(get_genres=["Drama", "Comedy"], get_years=[2001], get_pg_ratings=["PG"], debug_service={},
                             filtered_movie_count=dict(count=9), available_services=["plex"],
                             current_service=dict(service="plex"),
                             next_movie=dict(service="plex", movie=dict(id="8", title="Next", year=2000, genres=[])),
                             random_movie=dict(service="plex", movie=dict(id="9", title="Start", year=2000, genres=[]))).items():
        page.route(f"**/{name}*", (lambda value: lambda route: route.fulfill(json=value))(answer))
    page.route("**/socket.io/*", lambda route: route.fulfill(body=""))
    for url in ("api/auth/check", "api/movie_details/1", "api/movie_details/9", "api/youtube_trailer?*", "api/collection_status/*"):
        page.route("**/" + url, lambda route: route.fulfill(json={}))
    page.goto("/discover")
    page.wait_for_load_state("networkidle")
    if width > 767:  # A phone picks its first movie by itself.
        page.locator("#btn_get_movie").click()
    expect(page.locator("#title")).to_have_text("Start")
    page.evaluate("loadFilterOptions()")
    page.locator("#filterButton").click()
    apply = page.locator("#applyFilter")
    person(page, "Sam").check()
    person(page, "Sam").uncheck()
    person(page, "Ari").check()
    person(page, "Kim").check()
    expect(apply).to_have_text("Apply Filter (183)")
    # The highlighted source is the one in use, also after someone with fewer sources.
    expect(page.get_by_role("radio", name="Nobody has seen it")).to_be_checked()
    page.locator("#genreSelect").select_option(["Drama", "Comedy"])
    expect(apply).to_have_text("Apply Filter (183)")
    group["requests"].clear()
    apply.click()
    expect(page.locator("#title")).to_have_text("Aurora")
    expect(page.locator("#withPeople")).to_have_text("With Ari and Kim")
    first = group["requests"][0]
    assert first["genres"] == ["Drama", "Comedy"] and first["partner_username"] == ["plex_ari", "plex_kim"]
    expect(page.locator("#filterDropdown")).to_be_hidden()
    group["requests"].clear()
    page.evaluate("loadNextMovie()")
    page.wait_for_function("currentMovie.id === '1'")
    second = group["requests"][0]
    assert second["genres"] == first["genres"] and second["recent"] == ["1"] and second["shuffle"] == first["shuffle"]
    page.locator("#filterButton").click()
    page.locator("#clearFilter").click()
    expect(page.locator("#withPeople")).to_be_hidden()
    page.evaluate("loadNextMovie()")
    expect(page.locator("#title")).to_have_text("Next")
    assert len(group["requests"]) == 1
