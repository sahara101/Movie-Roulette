"""Cache worker lifecycle, with temporary indexes and no media-server connection."""
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from utils import cache_manager
from utils.library import LibraryBuilding, MediaLibrary


@pytest.fixture
def manager(monkeypatch, tmp_path):
    paths = (str(tmp_path), str(tmp_path / "unwatched.json"),
             str(tmp_path / "all.json"), str(tmp_path / "metadata.json"))
    monkeypatch.setattr(cache_manager.CacheManager, "_get_cache_paths", lambda self: paths)
    monkeypatch.setattr(cache_manager.CacheManager, "_instances", {})
    return cache_manager.CacheManager(None, None, None)


def test_repeated_start_and_restart_have_one_live_worker(manager, monkeypatch):
    worker = Mock()
    monkeypatch.setattr(cache_manager, "Thread", worker)
    manager.start()
    manager.start()
    assert worker.call_count == worker.return_value.start.call_count == 1
    old_event, = worker.call_args.kwargs["args"]
    manager.stop()
    manager.start()
    new_event, = worker.call_args.kwargs["args"]
    assert old_event.is_set() and not new_event.is_set()
    assert worker.call_count == worker.return_value.start.call_count == 2
    manager.stop()


def test_rebuilt_index_invalidates_reads_and_rejects_late_writes(manager):
    path = manager.all_movies_cache_path
    assert manager.get_all_plex_movies() == []
    assert manager.publish(path, [{"id": 2}])
    assert manager.get_all_plex_movies() == [{"id": 2}]
    manager._instances["plex_viewer"] = manager
    manager.clear_instances()
    assert not manager._instances
    assert not manager.publish(path, [{"id": 1}])
    assert json.loads(Path(path).read_text()) == [{"id": 2}]


@pytest.mark.parametrize("full_first", [False, True])
def test_replacement_does_not_read_old_server_during_rebuild(manager, full_first):
    old = [{"id": "1", "title": "Previous"}]
    new = [{"id": "2", "title": "Current"}]
    full, unwatched = manager.all_movies_cache_path, manager.cache_file_path
    for path in (full, unwatched):
        manager.publish(path, old)
    manager.stop()

    replacement = cache_manager.CacheManager(None, Mock(), None, load_cache=False)
    replacement._initializing = True
    server = SimpleNamespace(PLEX_URL="https://private.test", PLEX_TOKEN="test")
    library = MediaLibrary("plex", server, ["viewer"], cache=replacement)
    with pytest.raises(LibraryBuilding):
        library.catalog()
    assert replacement.get_all_plex_movies() == []
    first, second = (full, unwatched) if full_first else (unwatched, full)
    assert replacement.publish(first, new)
    assert json.loads(Path(second).read_text()) == old
    if not full_first:
        replacement._init_memory_cache()
    assert list(library.catalog().by_id) == ["2"]
    assert replacement.publish(second, new)
    replacement._init_memory_cache()
    assert not replacement.pending_indexes
    assert replacement.get_all_plex_movies() == new
    assert list(library.catalog().by_id) == ["2"]


@pytest.mark.parametrize("name", ["jellyfin", "emby"])
def test_viewer_does_not_poll_and_replaced_server_cannot_publish(name, monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "utils.settings", SimpleNamespace(settings={}))
    path = Path(__file__).resolve().parents[1] / "utils" / f"{name}_service.py"
    spec = importlib.util.spec_from_file_location(f"utils.{name}_service", path)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    worker = Mock()
    monkeypatch.setattr(module, "Thread", worker)
    client = getattr(module, f"{name.title()}Service")
    viewer = client("https://media.test", "viewer-key", "viewer", start_updater=False)
    assert not viewer.running
    worker.assert_not_called()
    active = client("https://media.test", "admin-key", "admin")
    active.cache_path = str(tmp_path / "cache.json")
    active._start_cache_updater()
    worker.assert_called_once()

    def replace_before_response(*args, **kwargs):
        active.stop_cache_updater()
        Path(active.cache_path).write_text("[]")
        return Mock(json=lambda: {"Items": [{"Id": "old"}]})

    monkeypatch.setattr(module.requests, "get", replace_before_response)
    getattr(active, f"cache_all_{name}_movies")()
    assert not active.running
    assert Path(active.cache_path).read_text() == "[]"


def test_refresh_retries_a_profile_plex_refused_at_startup(manager, monkeypatch):
    calls = Mock()
    manager.plex_service = calls
    calls._get_user_plex_instance.side_effect = RuntimeError("stop here")
    monkeypatch.setattr(manager, "cache_all_plex_movies", calls.index)
    manager.publish(manager.cache_file_path, [])
    manager.check_for_changes()
    assert [call[0] for call in calls.mock_calls[:2]] == ["reconnect_user", "index"]
