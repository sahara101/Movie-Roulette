"""Pure selection rules and the private saved-list store."""
from concurrent.futures import ThreadPoolExecutor

import pytest
from werkzeug.datastructures import MultiDict

from utils.discovery import Catalog, Filters, ShuffleSessions, draw
from utils.saved_movies import saved_ids, set_saved


@pytest.fixture
def catalog():
    return Catalog([
        {"id": 1, "title": "Café de Flore", "year": 2011, "contentRating": "R",
         "genres": ["Drama", "Drama", "Romance"], "duration_hours": 1, "duration_minutes": 30},
        {"id": "1", "title": "Duplicated"},
        {"id": 2, "title": "Flore", "year": "2000", "genres": ["Drama"], "watched": True},
        {"id": 3, "title": "Flore!", "year": 2020, "genres": ["Action, Adventure"]},
        {"id": 4, "title": "Flore: The Return", "genres": ["Action", None]},
        {"id": None}, None, {"id": "bad/path", "title": "Bad record"},
    ])


def test_facets_and_status_match_unique_movies(catalog):
    assert catalog.unwatched == 3
    assert catalog.facets["genre_counts"]["Drama"] == 2
    assert catalog.facets["years"] == [2020, 2011, 2000]
    assert catalog.facet("genres", "watched") == ["Drama"]
    assert catalog.facet("pg_ratings", "watched") == []
    assert catalog.filter_options["watched"]["years"] == [2000]
    assert catalog.filter_options["unwatched"]["pg_ratings"] == ["R"]
    assert catalog.matching(Filters()) == ["1", "3", "4"]
    # Sorting a previous response must not reorder a shared snapshot.
    catalog.matching(Filters()).reverse()
    assert catalog.matching(Filters()) == ["1", "3", "4"]


def test_shuffle_every_pick_before_reset_across_more_than_40_titles():
    history = ShuffleSessions(capacity=2)
    keys = [str(n) for n in range(160)]
    previous = None
    for cycle in range(3):
        seen = set()
        for i in range(len(keys)):
            picks, reset = history.choose("first", keys, previous)
            assert reset == (cycle > 0 and not i)
            assert picks[0] != previous and picks[0] not in seen
            assert len(picks) == len(set(picks)) == 9
            history.record("first", picks[0], keys if reset else ())
            seen.add(picks[0])
            previous = picks[0]
        assert seen == set(keys)
    assert history.choose("first", keys, previous)[1]
    assert not history.choose("first", [], previous)[1]
    assert not history.choose("second", keys, previous)[1]
    history.record("second", "2")
    history.record("third", "3")
    assert not history.choose("first", keys, previous)[1]


def test_shortcuts_only_include_available_unwatched_genres():
    watched = {"id": 1, "title": "Seen", "genres": ["Drama"], "watched": True}
    unknown = {"id": 2, "title": "New", "genres": []}
    assert Catalog([watched, unknown]).facets["genre_shortcuts"] == []
    assert Catalog([watched]).facets["genre_shortcuts"] == ["Drama"]
    new = dict(unknown, genres=list("GFEDCBA"))
    assert Catalog([watched, new]).facets["genre_shortcuts"] == list("ABCDE")


def test_partial_accented_search_exact_matches_then_prefix_then_substring(catalog):
    assert catalog.matching(Filters("all"), "  FLORE ") == ["3", "2", "4", "1"]
    assert catalog.matching(Filters(), "flore cafe") == ["1"]
    assert catalog.matching(Filters(), "!?") == []
    assert catalog.matching(Filters("all"), ids=[3, "1", "3", "gone"]) == ["3", "1"]


def test_sorted_pages_keep_stable_ties_and_place_missing_runtime_last(catalog):
    filters = Filters("all")
    catalog.matching(filters, sort="title").clear()
    assert catalog.matching(filters, sort="title") == ["1", "2", "3", "4"]
    assert catalog.matching(filters, "flore", sort="year") == ["3", "1", "2", "4"]
    assert catalog.matching(filters, sort="runtime") == ["1", "2", "3", "4"]


def test_filter_values_are_or_within_each_group_and_and_between_groups(catalog):
    args = MultiDict([("genres", "Drama"), ("genres", "Romance"), ("years", "2000,2011"),
                      ("pgRatings", "PG,R"), ("watch_status", "all"), ("max_runtime", "90")])
    assert catalog.matching(Filters.parse(args)) == ["1"]
    assert catalog.matching(Filters("all", max_runtime=89)) == []  # unknown runtimes excluded
    tagged = MultiDict([("genres", "Action, Adventure")])
    assert catalog.matching(Filters.parse(tagged, csv=False)) == ["3"]


@pytest.mark.parametrize("key, value", [
    ("years", "x"), ("years", "199"), ("max_runtime", "-1"), ("max_runtime", "1441"),
    ("max_runtime", "10.5"), ("watch_status", "other"),
])
def test_bad_filters_fail_before_loading_a_library(key, value):
    with pytest.raises(ValueError):
        Filters.parse(MultiDict([(key, value)]))


def test_draw_uses_unseen_titles_before_recycling_the_oldest():
    keys = ["a", "b", "c", "d"]
    result = draw(keys, ["d", "c", "not-here", "d"], 9)
    assert set(result[:2]) == {"a", "b"}
    assert result[2:] == ["c", "d"]
    assert draw(keys, ["a", "b", "c", "d"]) == ["d"]
    assert draw([], []) == []


def test_saved_list_is_ordered_idempotent_and_private(tmp_path):
    path = tmp_path / "saved.sqlite3"
    assert saved_ids(path, "one") == []
    assert not path.exists()
    path.touch()  # A concurrent first write may have opened SQLite without a schema.
    assert saved_ids(path, "one") == []
    set_saved(path, "one", "a", True)
    set_saved(path, "one", "b", True)
    set_saved(path, "one", "a", True)
    set_saved(path, "two", "a", True)
    assert saved_ids(path, "one") == ["b", "a"]
    set_saved(path, "one", "a", False)
    assert saved_ids(path, "one") == ["b"]
    assert saved_ids(path, "two") == ["a"]


def test_concurrent_first_writes(tmp_path):
    path = tmp_path / "concurrent.sqlite3"
    with ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(lambda i: set_saved(path, "one", i, True), range(12)))
    assert set(saved_ids(path, "one")) == {str(i) for i in range(12)}
