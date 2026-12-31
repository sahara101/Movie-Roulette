"""Media snapshots and artwork. No real servers or application data are used."""
import importlib.util
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from threading import Event, RLock
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import requests

from utils import library as media
from utils.library import SnapshotCache, LibraryBuilding, LibraryUnavailable, MediaLibrary


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    media.catalogs.clear()
    monkeypatch.setattr(requests.sessions.Session, "request",
                        lambda *a, **k: pytest.fail("unexpected network request"))
    monkeypatch.setitem(sys.modules, "utils.settings", SimpleNamespace(settings={}))
    # Load the v5 formatters without creating either service's background threads.
    for name in ("emby", "jellyfin"):
        path = Path(__file__).resolve().parents[1] / "utils" / f"{name}_service.py"
        spec = importlib.util.spec_from_file_location(f"utils.{name}_service", path)
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, spec.name, module)
        spec.loader.exec_module(module)
    yield
    media.catalogs.clear()


def response(content, mime="application/json", status=200):
    result = requests.Response()
    result.status_code = status
    result.raw = BytesIO(content if isinstance(content, bytes) else json.dumps(content).encode())
    result.headers["Content-Type"] = mime
    return result


def remote(name="jellyfin", user="a", token="session", server="https://media.invalid/"):
    cls = getattr(sys.modules[f"utils.{name}_service"], f"{name.title()}Service")
    service = object.__new__(cls)
    service.server_url = server
    return MediaLibrary(name, service, ["viewer"], user_id=user, api_key=token)


def test_scopes_and_token_rotation():
    first = remote()
    for changed in [remote("emby"), remote(user="b"), remote(server="https://another.invalid")]:
        assert first.scope != changed.scope
        assert first.key != changed.key
    renewed = remote(token="new-session")
    assert renewed.scope == first.scope
    assert renewed.key != first.key


def test_rebuild_uses_the_most_recent_plex_snapshot(tmp_path):
    pending, full = tmp_path / "pending.json", tmp_path / "full.json"
    first = {"id": 1, "title": "First", "watched": False}
    second = {"id": 2, "title": "Second", "watched": True}
    third = {"id": 3, "title": "Third", "watched": False}
    service = SimpleNamespace(PLEX_URL="https://plex.invalid", PLEX_TOKEN="secret")
    cache = SimpleNamespace(
        all_movies_cache_path=full, cache_file_path=pending,
        get_cached_movies=Mock(return_value=[]), _cache_lock=RLock(), _initializing=False,
        socketio=Mock(), start_cache_build=Mock(),
    )
    library = MediaLibrary("plex", service, ["owner"], cache=cache)
    with pytest.raises(LibraryBuilding):
        library.catalog()
    cache.socketio.start_background_task.assert_called_once_with(cache.start_cache_build)
    full.write_text(json.dumps([first, second]))
    os.utime(full, (100, 100))
    assert library.catalog().unwatched == 1
    pending.touch()
    os.utime(pending, (200, 200))
    assert library.catalog().unwatched == 0
    cache.get_cached_movies.return_value = [second, third]
    fresh = library.catalog()
    assert fresh.unwatched == 2
    assert fresh.by_id["1"]["watched"] and not fresh.by_id["2"]["watched"]
    assert second["watched"] and not first["watched"]
    assert library.catalog() is fresh
    # A full rebuild can also revoke access to a previously unwatched film.
    full.write_text(json.dumps([first, dict(second, title="Replacement")]))
    os.utime(full, (300, 300))
    rebuilt = library.catalog()
    assert "3" not in rebuilt.by_id and rebuilt.unwatched == 1
    assert rebuilt.by_id["2"]["title"] == "Replacement"


def test_missing_full_snapshot_rebuilds_once_without_blocking_unwatched(tmp_path):
    pending = tmp_path / "pending.json"
    pending.touch()
    cache = SimpleNamespace(
        all_movies_cache_path=tmp_path / "full.json", cache_file_path=pending,
        _cache_lock=RLock(), cache_all_plex_movies=Mock(),
        get_cached_movies=Mock(return_value=[{"id": 1, "title": "Already indexed"}]),
    )
    service = SimpleNamespace(PLEX_URL="https://plex.invalid", PLEX_TOKEN="secret")
    library = MediaLibrary("plex", service, ["owner"], cache=cache)
    assert library.catalog().unwatched == 1
    assert library.catalog().by_id["1"]["title"] == "Already indexed"
    cache.cache_all_plex_movies.assert_called_once_with()


@pytest.mark.parametrize("name", ["jellyfin", "emby"])
def test_remote_pagination_and_scoped_details(name, monkeypatch):
    get = Mock(side_effect=[
        response({"Items": [{"Id": "1", "Name": "First", "UserData": {"Played": True}}], "TotalRecordCount": 2}),
        response({"Items": [{"Id": "2", "InternalId": 9234, "Name": "Second", "ProviderIds": {"Tmdb": "30"},
                             "RunTimeTicks": 90 * 600_000_000, "BackdropImageTags": ["tag"]}],
                  "TotalRecordCount": 2}),
        response({"Id": "2", "Name": "Second", "Overview": "Story", "ProviderIds": {"Tmdb": "30"},
                  "BackdropImageTags": ["tag"], "People": [{"Name": "A", "Type": "Actor"}]}),
        response(b"art", "image/png"),
    ])
    monkeypatch.setattr(requests, "get", get)
    library = remote(name)
    catalog = library.catalog()
    assert library.catalog() is catalog
    assert catalog.unwatched == 1
    assert [c.kwargs["params"]["StartIndex"] for c in get.call_args_list] == [0, 1]
    headers = {"Authorization": 'MediaBrowser Token="session"'} if name == "jellyfin" else {"X-Emby-Token": "session"}
    for call in get.call_args_list:
        assert call.args == ("https://media.invalid/Users/a/Items",)
        assert call.kwargs["headers"] == headers
        assert not call.kwargs["allow_redirects"] and call.kwargs["timeout"]
    result = library.details(catalog.by_tmdb_id["30"], {"2"})
    assert get.call_args.args[0] == "https://media.invalid/Users/a/Items/2"
    assert get.call_args.kwargs["headers"] == headers and not get.call_args.kwargs["allow_redirects"]
    assert result["actors"] == ["A"] and result["description"] == "Story"
    if name == "emby":
        assert result["emby_internal_id"] == "9234" and result["id"] == "2"
        assert library.card(catalog.by_id["2"], set())["emby_internal_id"] == "9234"
    else:
        assert "emby_internal_id" not in result
    assert result["saved"] and result["duration_hours"] == 1 and result["duration_minutes"] == 30
    assert result["background"].endswith("/2/background")
    assert result["poster"].endswith("/2/poster")
    assert "session" not in json.dumps(result) and "media.invalid" not in json.dumps(result)
    assert library.artwork(catalog.by_id["2"], "poster", True) == (b"art", "image/png")
    assert get.call_args.args[0] == "https://media.invalid/Items/2/Images/Primary"
    assert get.call_args.kwargs["params"] == {"maxWidth": 360} and get.call_args.kwargs["headers"] == headers


def test_remote_index_update_invalidates_viewer_snapshot(tmp_path, monkeypatch):
    library = remote("emby")
    library.service.cache_path = tmp_path / "emby_all_movies.json"
    get = Mock(side_effect=[
        response({"Items": [{"Id": "1", "Name": "First"}], "TotalRecordCount": 1}),
        response({"Items": [{"Id": "2", "Name": "Second"}], "TotalRecordCount": 1}),
    ])
    monkeypatch.setattr(requests, "get", get)
    assert list(library.catalog().by_id) == ["1"]
    assert list(library.catalog().by_id) == ["1"]
    library.service.cache_path.write_text('[{"id": "global-only"}]')
    assert list(library.catalog().by_id) == ["2"]
    assert get.call_count == 2


def test_remote_details_cannot_substitute_a_different_movie(monkeypatch):
    monkeypatch.setattr(requests, "get", Mock(return_value=response({"Id": "other"})))
    with pytest.raises(LibraryUnavailable):
        remote().details({"id": "1"}, set())


@pytest.mark.parametrize("bad_response", [
    response({}, status=302), response([], status=403), response(b"<html>not JSON</html>"),
    response({"Items": {}}), response({"Items": [], "TotalRecordCount": 20}),
])
def test_bad_pages_never_replace_a_catalog(bad_response, monkeypatch):
    monkeypatch.setattr(requests, "get", Mock(return_value=bad_response))
    with pytest.raises(LibraryUnavailable):
        remote().catalog()
    assert not media.catalogs.entries and not media.catalogs.pending


def test_pagination_cannot_continue_forever(monkeypatch):
    monkeypatch.setattr(media, "MAX_PAGES", 2)
    get = Mock(side_effect=[response({"Items": [{"Id": i, "Name": "Title"}], "TotalRecordCount": 100})
                            for i in [1, 2]])
    monkeypatch.setattr(requests, "get", get)
    with pytest.raises(LibraryUnavailable):
        remote().catalog()
    assert get.call_count == 2 and not media.catalogs.entries


def test_duplicate_final_page_does_not_publish_a_partial_library(monkeypatch):
    page = {"Items": [{"Id": "1", "Name": "Repeated"}], "TotalRecordCount": 2}
    get = Mock(side_effect=[response(page), response(page)])
    monkeypatch.setattr(requests, "get", get)
    with pytest.raises(LibraryUnavailable):
        remote().catalog()
    assert get.call_count == 2 and not media.catalogs.entries


def test_plex_art_uses_known_server_and_item_only(monkeypatch):
    library = MediaLibrary("plex", SimpleNamespace(PLEX_URL="https://plex.invalid", PLEX_TOKEN="secret"), ["viewer"])
    get = Mock(side_effect=lambda *a, **k: response(b"art", "image/jpeg; charset=binary"))
    monkeypatch.setattr(requests, "get", get)
    movie = {"id": "20", "poster": "https://wrong.invalid/library/metadata/4/thumb/123?X-Plex-Token=stale"}
    assert library.artwork(movie, "poster", True) == (b"art", "image/jpeg")
    assert get.call_args.args[0] == "https://plex.invalid/photo/:/transcode"
    assert get.call_args.kwargs["params"]["url"] == "/library/metadata/20/thumb"
    assert get.call_args.kwargs["headers"] == {"X-Plex-Token": "secret"}
    assert get.call_args.kwargs["allow_redirects"] is False
    movie["poster"] = "/library/metadata/20/thumb/123?X-Plex-Token=stale"
    library.artwork(movie, "poster", False)
    assert get.call_args.args[0] == "https://plex.invalid/library/metadata/20/thumb/123"
    with pytest.raises(LibraryUnavailable):
        library.artwork({"id": "../lost"}, "poster", False)


@pytest.mark.parametrize("body,mime,status", [
    (b"html", "text/html", 200), (b"image", "image/png", 302),
    (b"oversized", "image/webp", 200), (b"", "image/jpeg", 200),
])
def test_invalid_artwork_is_rejected(monkeypatch, body, mime, status):
    monkeypatch.setattr(media, "MAX_ART_BYTES", 5)
    monkeypatch.setattr(requests, "get", Mock(return_value=response(body, mime, status)))
    with pytest.raises(LibraryUnavailable):
        remote().artwork({"id": "1"}, "background", False)


def test_cache_coalesces_loads_and_evicts_old_entries():
    cache = SnapshotCache(capacity=1)
    entered, finish = Event(), Event()

    def load():
        entered.set()
        assert finish.wait(3)
        return []

    loader = Mock(side_effect=load)
    with ThreadPoolExecutor(max_workers=4) as executor:
        tasks = [executor.submit(cache.get, "one", None, 10, loader) for _ in range(3)]
        assert entered.wait(3)
        cache.get("other", None, 10, list)
        finish.set()
        assert all(task.result() is tasks[0].result() for task in tasks)
    assert loader.call_count == 1
    assert list(cache.entries) == ["one"]


def test_cache_clear_during_refresh_never_repopulates_stale_entries():
    cache = SnapshotCache()

    def refresh():
        cache.clear()
        return [{"id": 1, "title": "Old"}]

    cache.get("one", None, 10, refresh)
    assert not cache.entries
    assert not cache.get("one", None, 10, list)


def test_cache_slow_revision_cannot_replace_newer_snapshot():
    cache = SnapshotCache()
    started, finish = Event(), Event()

    def old():
        started.set()
        assert finish.wait(3)
        return "old"

    with ThreadPoolExecutor(max_workers=1) as executor:
        stale = executor.submit(cache.get, "scope", 1, 10, old)
        assert started.wait(3)
        assert cache.get("scope", 2, 10, lambda: "fresh") == "fresh"
        finish.set()
        assert stale.result() == "old"
        assert cache.get("scope", 2, 10, lambda: "reloaded") == "fresh"


def test_plex_background_and_transcode_fallback(monkeypatch):
    library = MediaLibrary("plex", SimpleNamespace(PLEX_URL="https://plex.invalid", PLEX_TOKEN="test"), ["viewer"])
    image = {"id": "777", "background": "/library/metadata/777/art/109"}
    get = Mock(side_effect=lambda *a, **k: response(b"art", "image/jpeg"))
    monkeypatch.setattr(requests, "get", get)
    for small, size in [(True, 960), (False, 1920)]:
        library.artwork(image, "background", small)
        assert get.call_args.kwargs["params"]["width"] == size
        assert get.call_args.kwargs["params"]["url"] == "/library/metadata/777/art/109"
    failed = response(b"unavailable", "text/plain")
    failed.status_code = 404
    get.side_effect = [failed, response(b"fallback", "image/jpeg")]
    assert library.artwork(image, "background", True) == (b"fallback", "image/jpeg")
    assert get.call_args.args[0] == "https://plex.invalid/library/metadata/777/art/109"
