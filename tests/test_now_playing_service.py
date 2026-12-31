"""Playback identity and progress checks with isolated clients and no live sessions."""
from datetime import timezone
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock
from xml.etree import ElementTree

import pytest


@pytest.fixture
def playing(monkeypatch):
    proxy = lambda url, service: url
    monkeypatch.setitem(sys.modules, 'utils.poster_view', SimpleNamespace(
        get_poster_proxy_url=proxy, get_backdrop_proxy_url=proxy, get_current_timezone=lambda: timezone.utc))
    monkeypatch.setitem(sys.modules, 'utils.settings', SimpleNamespace(settings={}))
    path = Path(__file__).resolve().parents[1] / 'utils' / 'now_playing_service.py'
    spec = importlib.util.spec_from_file_location('fixture_playing', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_owner_identity_is_scoped_to_plex_connection(playing):
    account = Mock(return_value=SimpleNamespace(username='Alice', id=41))
    service = SimpleNamespace(plex=SimpleNamespace(myPlexAccount=account))
    assert playing.is_plex_owner_session(service, '1', 'Display name')
    account.assert_not_called()
    assert playing.is_plex_owner_session(service, '41', 'Display name')
    assert not playing.is_plex_owner_session(service, '42', 'Alice')
    assert playing.is_plex_owner_session(service, None, 'alice')
    account.assert_called_once()
    service.plex = SimpleNamespace(myPlexAccount=lambda: SimpleNamespace(username='Bob', id=42))
    assert not playing.is_plex_owner_session(service, '41', 'Alice')
    assert playing.is_plex_owner_session(service, '42', 'Bob')


def test_plex_rewatch_falls_back_to_matching_session(playing):
    session = SimpleNamespace(_data=ElementTree.fromstring('<Video><User id="1"/></Video>'),
                              type='movie', title='Aurora', ratingKey='42', usernames=['Alice'],
                              duration=5400000, viewOffset=77000, player=SimpleNamespace(state='paused'))
    service = SimpleNamespace(plex=SimpleNamespace(sessions=lambda: [session]),
                              get_movie_by_id=lambda key: {'id': '90', 'title': 'Other', 'tmdb_id': key})
    app = SimpleNamespace(config={'PLEX_SERVICE': service})
    data = playing.get_now_playing(None, app)
    assert (data['title'], data['status'], data['position_seconds']) == ('Aurora', 'PAUSED', 77)
    assert playing.get_now_playing(dict(username='plex_Bob', service_type='plex'), app) is None


@pytest.mark.parametrize('name', ['jellyfin', 'emby'])
def test_current_viewer_uses_live_runtime_and_ignores_idle_clients(playing, name):
    item = {'Id': 'a', 'Name': 'Aurora', 'Type': 'Movie', 'RunTimeTicks': 54860000000}
    sessions = [
        {'UserName': 'Alex', 'NowPlayingItem': None},
        {'UserName': 'Other', 'NowPlayingItem': item, 'PlayState': {'PositionTicks': 20000000}},
        {'UserName': 'Alex', 'NowPlayingItem': item,
         'PlayState': {'PositionTicks': 770000000, 'IsPaused': True}},
    ]
    service = SimpleNamespace(get_active_sessions=lambda: sessions, get_movie_by_id=lambda key: None)
    app = SimpleNamespace(config={name.upper() + '_SERVICE': service})
    data = playing.get_now_playing(dict(username=name + '_Alex', service_type=name), app)
    assert data['title'] == 'Aurora' and data['status'] == 'PAUSED'
    assert data['total_seconds'] == 5486 and data['position_seconds'] == 77
