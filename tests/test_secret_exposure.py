"""Fails if a media-server credential reaches a browser over HTTP or a websocket.

Starts the real app against a fake Plex/Jellyfin/Emby server, so it needs an
empty /app/data and its own process. Run it in a throwaway container:

docker build -t movie-roulette:test .
docker run --rm --network none -v "$PWD/tests:/app/tests:ro" \\
  movie-roulette:test python -m unittest tests/test_secret_exposure.py
"""
import json
import os
import sys
import threading
import unittest
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

DATA_DIR = Path('/app/data')
SECRETS = {'plex': 'FAKE-PLEX-TOKEN', 'jellyfin': 'FAKE-JELLYFIN-KEY', 'emby': 'FAKE-EMBY-KEY'}
MOVIE_XML = (
    '<Video ratingKey="42" key="/library/metadata/42" type="movie" title="Test Movie" year="2020" '
    'duration="5400000" summary="A test." guid="plex://movie/42" thumb="/library/metadata/42/thumb/1700000000" '
    'art="/library/metadata/42/art/1700000000"><Guid id="tmdb://42"/><Genre tag="Drama"/></Video>'
)
LIBRARY_META_XML = (
    '<Meta><Type key="/library/sections/1/all?type=1" type="movie" title="Movies" active="1">'
    '<Field key="movie.unwatched" title="Unplayed" type="boolean"/></Type>'
    '<FieldType type="boolean"><Operator key="=" title="is true"/><Operator key="!=" title="is false"/></FieldType></Meta>'
)
MEDIA_ITEM = {
    'Id': 'abc123', 'Name': 'Test Movie', 'Type': 'Movie', 'ProductionYear': 2020, 'RunTimeTicks': 54000000000,
    'Genres': ['Drama'], 'ProviderIds': {'Tmdb': '42'}, 'BackdropImageTags': ['tag'], 'UserData': {'Played': False},
    'People': [], 'MediaStreams': [], 'MediaSources': [],
}
# Slow device discovery, or routes that would end the session the crawl is using.
SKIPPED_ROUTES = ('/api/tv/', '/api/appletv/', '/turn_on_device/', '/devices', '/logout')
MOVIE_ROUTES = ('/random_movie', '/next_movie', '/filter_movies', '/search_movies', '/random_movies_grid', '/all_movies_grid')
ROUTE_ARGS = {'service': 'plex', 'poster_id': '42/thumb/1700000000', 'item_id': '42', 'filename': 'missing'}


class FakeMediaServer(BaseHTTPRequestHandler):
    requests_seen = []

    def do_GET(self):
        path = self.path.split('?')[0].rstrip('/')
        self.requests_seen.append((self.path, dict(self.headers)))
        if path.endswith(('/Images/Primary', '/Images/Backdrop')) or '/thumb' in path or path.endswith('/art'):
            return self.reply(b'image-bytes', 'image/jpeg')
        if path.startswith(('/Users', '/Items', '/Sessions', '/System', '/Genres')):
            return self.reply(json.dumps(self.media_json(path)).encode(), 'application/json')
        if path == '/library/sections':
            body = '<Directory type="movie" key="1" title="Movies" agent="a" scanner="s" uuid="u"/>'
        elif 'includeMeta=1' in self.path:
            body = LIBRARY_META_XML
        elif path in ('/library/sections/1/all', '/library/metadata/42'):
            body = MOVIE_XML
        else:
            body = ''
        self.reply(f'<MediaContainer size="1" totalSize="1" machineIdentifier="m" version="1.40.0" '
                   f'friendlyName="Fake">{body}</MediaContainer>'.encode(), 'text/xml')

    @staticmethod
    def media_json(path):
        if path.startswith('/Sessions') or path == '/Users':
            return []
        if path.endswith('/abc123'):
            return MEDIA_ITEM
        if path.startswith('/System'):
            return {'ServerName': 'Fake', 'Id': 'fake', 'Version': '10.10.0'}
        return {'Items': [MEDIA_ITEM], 'TotalRecordCount': 1}

    def reply(self, body, content_type):
        self.send_response(200)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def old_cached_movie(server_url):
    """A movie as v5.5.7 saved it, with the token in both artwork URLs."""
    art = f'{server_url}/library/metadata/42/{{}}/1700000000?X-Plex-Token={SECRETS["plex"]}'
    return {
        'id': 42, 'tmdb_id': '42', 'title': 'Test Movie', 'year': 2020, 'duration_hours': 1, 'duration_minutes': 30,
        'description': 'A test.', 'poster': art.format('thumb'), 'background': art.format('art'),
        'contentRating': 'PG', 'genres': ['Drama'], 'directors': [], 'writers': [], 'actors': [],
    }


def setUpModule():
    global main, server_url, clients
    if not DATA_DIR.is_dir() or (DATA_DIR / 'auth.json').exists():
        raise RuntimeError('needs a throwaway container with an empty /app/data (see module docstring)')

    if 'utils.settings' in sys.modules:
        raise RuntimeError('needs its own process, because settings were already loaded without the fake credentials')

    fake = ThreadingHTTPServer(('127.0.0.1', 0), FakeMediaServer)
    threading.Thread(target=fake.serve_forever, daemon=True).start()
    server_url = f'http://127.0.0.1:{fake.server_port}'
    unittest.addModuleCleanup(fake.shutdown)

    movies = json.dumps([old_cached_movie(server_url)])
    for cache_dir in (DATA_DIR, DATA_DIR / 'user_data' / 'plex_viewer'):
        cache_dir.mkdir(parents=True, exist_ok=True)
        for name in ('plex_unwatched_movies', 'plex_all_movies'):
            (cache_dir / f'{name}.json').write_text(movies)
        (cache_dir / 'plex_metadata_cache.json').write_text('{}')

    os.environ.update({
        'AUTH_ENABLED': 'TRUE',
        'PLEX_URL': server_url, 'PLEX_TOKEN': SECRETS['plex'], 'PLEX_MOVIE_LIBRARIES': 'Movies',
        'JELLYFIN_URL': server_url, 'JELLYFIN_API_KEY': SECRETS['jellyfin'], 'JELLYFIN_USER_ID': 'user1',
        'EMBY_URL': server_url, 'EMBY_API_KEY': SECRETS['emby'], 'EMBY_USER_ID': 'user1',
    })
    import movie_selector as main
    main.app.config['WTF_CSRF_ENABLED'] = False

    clients = {'anonymous': main.app.test_client()}
    for role, username, service_type in (('admin', 'admin', 'local'), ('viewer', 'plex_viewer', 'plex')):
        main.auth_manager.db.add_user(username, 'long-password', is_admin=role == 'admin', service_type=service_type)
        clients[role] = main.app.test_client()
        clients[role].set_cookie('auth_token', main.auth_manager.db.create_session(username, user_type=service_type))


def tearDownModule():
    main.app.config['PLAYBACK_MONITOR'].stop()


def get(client, service, url):
    with client.session_transaction() as session:
        session['current_service'] = service
    return client.get(url, query_string={'query': 'test', 'watch_status': 'unwatched'})


class SecretExposureTests(unittest.TestCase):
    def assert_no_secret(self, content, source):
        for service, secret in SECRETS.items():
            self.assertNotIn(secret, content, f'{service} credential exposed by {source}')

    def test_all_services_started(self):
        for service in ('PLEX', 'JELLYFIN', 'EMBY'):
            self.assertTrue(getattr(main, f'{service}_AVAILABLE'), service)

    def test_no_get_route_returns_a_credential(self):
        for service in SECRETS:
            for role, client in clients.items():
                for rule in main.app.url_map.iter_rules():
                    if 'GET' not in rule.methods or rule.rule.startswith(SKIPPED_ROUTES):
                        continue
                    url = rule.rule
                    for arg in rule.arguments:
                        converter = 'int:' if f'<int:{arg}>' in url else 'path:' if f'<path:{arg}>' in url else ''
                        url = url.replace(f'<{converter}{arg}>', ROUTE_ARGS.get(arg, '42'))
                    with self.subTest(service=service, role=role, url=url):
                        response = get(client, service, url)
                        self.assert_no_secret(str(response.headers) + response.get_data(as_text=True), url)

    def test_movie_routes_return_loadable_proxied_artwork(self):
        for role, service in (('admin', 'plex'), ('admin', 'jellyfin'), ('admin', 'emby'), ('viewer', 'plex')):
            for url in MOVIE_ROUTES:
                with self.subTest(role=role, service=service, url=url):
                    response = get(clients[role], service, url)
                    self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
                    data = response.get_json()
                    self.assertEqual(data['service'], service)
                    movies = [data['movie']] if 'movie' in data else data.get('movies') or data['results']
                    self.assertTrue(movies)
                    for artwork in (movies[0]['poster'], movies[0].get('background')):
                        if artwork is None and url == '/search_movies':
                            continue
                        self.assertTrue(artwork.startswith('/proxy/'), artwork)
                        self.assertEqual(clients[role].get(artwork).data, b'image-bytes')

    def test_plex_artwork_is_built_without_the_token(self):
        from plexapi.video import Movie
        movie = Movie(main.plex.plex, ET.fromstring(MOVIE_XML), '/library/metadata/42')
        data = main.plex._basic_movie_data(movie)
        self.assertEqual(data['poster'], '/proxy/poster/plex/42/thumb/1700000000')
        self.assertEqual(data['background'], '/proxy/backdrop/plex/42')

    def test_old_cache_files_are_cleaned_at_startup(self):
        cache_files = list(DATA_DIR.rglob('plex_*.json'))
        self.assertGreaterEqual(len(cache_files), 6)
        for path in cache_files:
            self.assertNotIn('X-Plex-Token', path.read_text(), path)

    def test_poster_socket_requires_login_and_sends_no_credential(self):
        sockets = {
            role: main.socketio.test_client(main.app, namespace='/poster', flask_test_client=client)
            for role, client in clients.items()
        }
        self.assertFalse(sockets['anonymous'].is_connected('/poster'))

        with main.app.app_context(), patch.object(main.app.config['PLAYBACK_MONITOR'], 'is_poster_user', return_value=True):
            for service, instance, movie_id in (('plex', main.plex, 42), ('jellyfin', main.jellyfin, 'abc123'),
                                                ('emby', main.emby, 'abc123')):
                main.set_current_movie(instance.get_movie_by_id(movie_id), service, username='viewer')
                manager = main.app.config['DEFAULT_POSTER_MANAGER']
                manager.movie_service = instance
                (DATA_DIR / 'current_movie.json').unlink()
                manager.configure({'features': {'poster_mode': 'screensaver', 'screensaver_interval': 300}})
                manager.stop_screensaver()

        for role in ('admin', 'viewer'):
            events = sockets[role].get_received('/poster')
            self.assertLessEqual({'movie_changed', 'update_screensaver'}, {event['name'] for event in events})
            self.assert_no_secret(json.dumps(events), f'/poster socket ({role})')

    def test_only_admins_can_use_stored_credentials_against_a_url(self):
        requests_to_try = [
            ('/api/media/test_connection', {'service': 'plex', 'url': server_url, 'token': '***'}),
            ('/api/media/test_connection', {'service': 'jellyfin', 'url': server_url, 'api_key': '***'}),
            ('/api/media/test_connection', {'service': 'emby', 'url': server_url, 'api_key': '***'}),
            ('/api/plex/libraries', {'plex_url': server_url, 'plex_token': '***'}),
            ('/api/plex/users', {'plex_url': server_url, 'plex_token': '***'}),
            ('/api/jellyfin/users', {'jellyfin_url': server_url, 'api_key': '***'}),
            ('/api/emby/users', {'emby_url': server_url, 'api_key': '***'}),
        ]
        for url, body in requests_to_try:
            with self.subTest(url=url, body=body):
                self.assertEqual(clients['anonymous'].post(url, json=body).status_code, 302)
                self.assertEqual(clients['viewer'].post(url, json=body).status_code, 403)
                self.assertNotIn(clients['admin'].post(url, json=body).status_code, (302, 403))

    def test_image_proxy_cannot_reach_other_endpoints(self):
        for kind in ('poster', 'backdrop'):
            for service in SECRETS:
                for item in ('..%2FAuth%2FKeys%3F', '..%2F..%2Faccounts%3F', '42%3Fx=', '42%2F..%2F..%2Fx', '42%23'):
                    with self.subTest(kind=kind, service=service, item=item):
                        seen = len(FakeMediaServer.requests_seen)
                        response = clients['viewer'].get(f'/proxy/{kind}/{service}/{item}')
                        self.assertEqual(response.status_code, 400)
                        paths = [path for path, _ in FakeMediaServer.requests_seen[seen:]]
                        self.assertFalse([p for p in paths if 'Keys' in p or 'accounts' in p])


if __name__ == '__main__':
    unittest.main()
