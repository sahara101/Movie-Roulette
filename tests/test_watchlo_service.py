import json
import os
from types import SimpleNamespace

from flask import Flask
import pytest
import requests

from routes import tracking_routes
from utils import tracking_service, watchlo_service

READ_SCOPES = ['read:profile', 'read:media', 'read:history', 'read:ratings']


class Response:
    def __init__(self, payload=None, status_code=200):
        self.payload, self.status_code = payload, status_code
        self.ok = status_code < 400

    def json(self):
        if self.payload is None:
            raise ValueError('not JSON')
        return self.payload


def history(*tmdb_ids, page=1, total_pages=1):
    return Response({
        'history': [{'mediaType': 'movie', 'movie': {'ids': {'watchlo': 9, 'tmdb': tmdb_id}}} for tmdb_id in tmdb_ids],
        'pagination': {'page': page, 'limit': 1000, 'totalPages': total_pages},
    })


class Users:
    def __init__(self):
        self.users = {'alex': {'tracking_provider': 'watchlo', 'watchlo_api_token': 'wlo_alex'}}
        self.managed = {'kid': {'plex_user_id': '77', 'tracking_provider': 'watchlo', 'watchlo_api_token': 'wlo_kid'}}
        self.get_user = self.users.get
        self.get_managed_user_by_username = self.managed.get

    def update_user_data(self, name, data):
        self.users[name].update(data)
        return True, 'updated'

    def update_managed_user_data(self, name, data):
        self.managed[name].update(data)
        return True, 'updated'


class Settings(dict):
    def update(self, category, data):
        self.setdefault(category, {}).update(data)


@pytest.fixture
def site(tmp_path, monkeypatch):
    for key in ('TRACKING_PROVIDER', 'TRAKT_ACCESS_TOKEN', 'SIMKL_ACCESS_TOKEN', 'WATCHLO_API_TOKEN'):
        monkeypatch.delenv(key, raising=False)
    db, settings = Users(), Settings()
    for module in (tracking_service, watchlo_service):
        monkeypatch.setattr(module.auth_manager, 'db', db)
        monkeypatch.setattr(module, 'settings', settings)
    monkeypatch.setattr(watchlo_service, 'DATA_DIR', str(tmp_path))
    monkeypatch.setattr(watchlo_service, 'USER_DATA_DIR', str(tmp_path / 'user_data'))
    state = SimpleNamespace(db=db, settings=settings, path=tmp_path, calls=[], replies=[])

    def respond(method, url, **kwargs):
        state.calls.append((method, url.removeprefix('https://watchlo.tv/api/v1/'), kwargs))
        reply = state.replies.pop(0)
        if callable(reply):
            reply = reply()
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(watchlo_service.requests, 'request', respond)
    return state


def test_sync_reads_every_page_and_replaces_removed_plays(site):
    site.replies = [history(22, 11, None, page=1, total_pages=2), history(33, 11, page=2, total_pages=2)]
    assert tracking_service.sync_watched_status('alex') == [11, 22, 33]
    assert [call[2]['params']['page'] for call in site.calls] == [1, 2]
    assert site.calls[0][2]['params'] | {'page': 0} == {'type': 'movie', 'limit': 1000, 'page': 0}
    assert site.calls[0][2]['headers']['Authorization'] == 'Bearer wlo_alex'
    assert site.calls[0][2]['headers']['User-Agent'].startswith('Movie-Roulette/')
    site.replies = [history(33)]
    tracking_service.sync_watched_status('alex')
    assert tracking_service.get_local_watched_movies('alex') == [33]
    assert tracking_service.is_movie_watched('33', 'alex') and not tracking_service.is_movie_watched(11, 'alex')
    site.replies = [history()]
    assert tracking_service.sync_watched_status('alex') == []


@pytest.mark.parametrize('failure', [
    Response({'error': 'busy'}, 429), Response(None, 502), Response(None), requests.ConnectionError('offline')])
def test_failed_page_keeps_the_previous_history(site, failure):
    site.replies = [history(11, 22)]
    tracking_service.sync_watched_status('alex')
    site.replies = [history(33, total_pages=2), failure]
    assert tracking_service.sync_watched_status('alex') == [11, 22]
    assert tracking_service.get_local_watched_movies('alex') == [11, 22]
    assert site.db.users['alex']['watchlo_api_token'] == 'wlo_alex'


def test_accounts_keep_separate_history(site):
    site.replies = [history(1), history(2)]
    tracking_service.sync_watched_status('alex')
    tracking_service.sync_watched_status('kid')
    assert json.loads((site.path / 'user_data/alex/watchlo_watched_movies.json').read_text()) == [1]
    assert json.loads((site.path / 'user_data/plex_managed_77/watchlo_watched_movies.json').read_text()) == [2]
    assert [call[2]['headers']['Authorization'] for call in site.calls] == ['Bearer wlo_alex', 'Bearer wlo_kid']


def test_revoked_token_disconnects_and_forgets_history(site):
    site.replies = [history(11), Response({'error': 'Invalid API token'}, 401)]
    tracking_service.sync_watched_status('alex')
    assert tracking_service.sync_watched_status('alex') == []
    assert site.db.users['alex'] == {'tracking_provider': 'none', 'watchlo_api_token': None}
    assert not os.path.exists(site.path / 'user_data/alex/watchlo_watched_movies.json')


def test_account_changed_during_sync_is_not_overwritten(site):
    def switch(status):
        def reply():
            site.db.users['alex']['watchlo_api_token'] = 'wlo_new'
            return status
        return reply

    for late in (history(11), Response({'error': 'Invalid API token'}, 401)):
        site.db.users['alex']['watchlo_api_token'] = 'wlo_old'
        site.replies = [switch(late)]
        assert tracking_service.sync_watched_status('alex') == []
        assert site.db.users['alex'] == {'tracking_provider': 'watchlo', 'watchlo_api_token': 'wlo_new'}


def test_shared_installation_connects_and_disconnects(site):
    assert watchlo_service.save_watchlo_token('wlo_home', 'global')[0]
    assert tracking_service.get_tracking_provider('global') == 'watchlo'
    assert tracking_service.is_tracking_enabled('global')
    assert watchlo_service.clear_watchlo_token('global')[0]
    assert tracking_service.get_tracking_provider('global') == 'none'
    assert not tracking_service.is_tracking_enabled('global')


def test_environment_token_is_used_and_locked(site, monkeypatch):
    monkeypatch.setenv('WATCHLO_API_TOKEN', 'wlo_env')
    assert tracking_service.get_tracking_provider('global') == 'watchlo'
    assert watchlo_service.get_user_watchlo_token('alex') == 'wlo_env'
    assert not watchlo_service.save_watchlo_token('wlo_other', 'alex')[0]
    assert not watchlo_service.clear_watchlo_token('alex')[0]
    site.replies = [Response({'error': 'Invalid API token'}, 401)]
    tracking_service.sync_watched_status('alex')
    assert site.db.users['alex']['tracking_provider'] == 'watchlo'
    assert tracking_service.get_tracking_status('alex')['providers']['watchlo'] == {
        'connected': True, 'configured': True, 'env_controlled': True}


def test_no_rating_and_no_lookup_until_the_link_is_opened(site):
    ratings = tracking_service.get_movie_ratings(603, 'alex')
    assert ratings['tracking_rating'] is None and ratings['tracking_rating_label'] == 'Watchlo'
    assert tracking_service.get_tracking_url(603, 'https://trakt.tv/x', 'alex') == '/watchlo/movie/603'
    assert tracking_service.get_tracking_url(None, None, 'alex') is None
    assert not site.calls


@pytest.fixture
def client(site, monkeypatch):
    monkeypatch.setattr(tracking_service.auth_manager, '_auth_enabled', False)
    app = Flask(__name__)
    app.secret_key = 'testing'
    app.register_blueprint(tracking_routes.tracking_bp)
    return app.test_client()


def test_connect_checks_the_token_and_syncs(site, client):
    site.replies = [Response({'user': {}, 'token': {'scopes': READ_SCOPES}}), history(11)]
    response = client.post('/watchlo/connect', json={'token': ' wlo_home '})
    assert response.get_json() == {'status': 'success', 'provider': 'watchlo'}
    assert site.settings['watchlo']['api_token'] == 'wlo_home'
    assert client.get('/api/tracking/watched').get_json()['watched_tmdb_ids'] == [11]
    assert 'wlo_home' not in client.get('/api/tracking/status').text
    assert client.post('/watchlo/disconnect').status_code == 200
    assert client.get('/api/tracking/watched').get_json()['watched_tmdb_ids'] == []


@pytest.mark.parametrize('reply,message', [
    (Response({'error': 'Invalid API token'}, 401), 'did not accept'),
    (Response({'error': 'Forbidden', 'missingScopes': ['read:profile']}, 403), 'Read only'),
    (Response({'token': {'scopes': ['read:profile', 'read:media']}}), 'Read only'),
    (Response(None, 403), 'error 403'),
    (Response(None, 503), 'error 503'),
    (Response(None), 'error 200'),
    (requests.Timeout('slow'), 'Could not reach'),
])
def test_unusable_token_is_never_saved(site, client, reply, message):
    site.replies = [reply]
    response = client.post('/watchlo/connect', json={'token': 'wlo_home'})
    assert response.status_code == 400 and message in response.get_json()['error']
    assert not site.settings


@pytest.mark.parametrize('body', [None, {}, {'token': None}, {'token': 5}, {'token': 'abc'},
                                  {'token': 'wlo_a\nb'}, {'token': 'wlo_\u00e9'}, []])
def test_malformed_token_is_rejected_without_a_request(site, client, body):
    assert client.post('/watchlo/connect', json=body).status_code == 400
    assert not site.calls


def test_movie_link_opens_the_exact_page_or_watchlo(site, client):
    site.settings.update('watchlo', {'api_token': 'wlo_home'})
    site.replies = [Response({'media': {'mediaType': 'movie', 'id': 42}}), Response({'error': 'busy'}, 503)]
    assert client.get('/watchlo/movie/603').location == 'https://watchlo.tv/movies/42'
    assert site.calls[0][:2] == ('POST', 'media/resolve')
    assert site.calls[0][2]['json'] == {'mediaType': 'movie', 'tmdbId': 603}
    assert client.get('/watchlo/movie/603').location == 'https://watchlo.tv'
    assert client.get('/watchlo/movie/https:evil.test').status_code == 404
