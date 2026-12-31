"""End-to-end check of the built image. Run only with --network none and an empty tmpfs.

docker run --rm --network none --tmpfs /app/data -i movie-roulette:local python - < tests/docker_smoke.py
"""
import json
import os
from pathlib import Path
import re
import socket
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
import time
from urllib.parse import parse_qs, urlsplit

import requests


class Library(BaseHTTPRequestHandler):
    """The actual HTTP clients see only synthetic section data on loopback."""

    def log_message(self, *args):
        pass

    def send(self, data, mime=None):
        if isinstance(data, dict) or isinstance(data, list):
            data = json.dumps(data).encode()
            mime = "application/json"
        elif isinstance(data, str):
            data = data.encode()
            mime = "application/xml"
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        target = urlsplit(self.path)
        if target.path in ("/api/v1/request", "/api/v1/Request/movie"):
            body = json.loads(self.rfile.read(int(self.headers['content-length'])))
            key = 'X-Api-Key' if target.path == '/api/v1/request' else 'ApiKey'
            if self.headers.get(key) != 'request-fixture':
                return self.send_error(403)
            movie_id = body.get('theMovieDbId') or body.get('mediaId')
            self.server.sent.append((target.path, movie_id))
            return self.send({"result": True, "id": movie_id})
        if (target.path == "/Sessions/screen-fixture/Playing" and
                self.headers.get("Authorization") == 'MediaBrowser Token="local-key"' and
                parse_qs(target.query) == {"ItemIds": ["1"], "PlayCommand": ["PlayNow"]}):
            self.server.plays += 1
            self.send_response(204)
            self.end_headers()
        else:
            self.send_error(404)

    def do_GET(self):
        path = urlsplit(self.path).path
        parts = [
            dict(id=41, title="Aurora", release_date="2020-03-01", overview="Across the mountains.", poster_path="/a.jpg"),
            dict(id=42, title="Evergreen", release_date="2021-08-08", overview="A new beginning.", poster_path="/b.jpg"),
        ]
        if path == "/tmdb/search/movie":
            return self.send(dict(results=parts, page=1, total_pages=1, total_results=len(parts)))
        if path == "/tmdb/movie/41":
            return self.send(dict(parts[0], belongs_to_collection={"id": 9}, genres=[]))
        if path == "/tmdb/movie/42":
            return self.send(parts[1])
        if path == "/tmdb/collection/9":
            return self.send(dict(id=9, name="Mountain series", parts=parts))
        if path.startswith('/api/v1/movie/'):
            if not self.server.resume_checks.is_set():
                self.server.check_pending.set()
                self.server.resume_checks.wait(timeout=8)
            return self.send({"mediaInfo": {"status": 1}})
        if path == '/api/v1/Request/movie':
            return self.send([])
        if path == "/System/Info":
            return self.send({"Id": "screen"})
        if path == "/":
            return self.send('<MediaContainer machineIdentifier="local" friendlyName="Screen" version="1.40.1"/>')
        if path == "/library/sections":
            if "application/json" in self.headers.get("Accept", ""):
                return self.send({"MediaContainer": {"Directory": [{"title": "Movies", "type": "movie"}]}})
            return self.send('<MediaContainer size="1"><Directory type="movie" key="1" title="Movies" uuid="fixture"/></MediaContainer>')
        if path == "/library/sections/1/all":
            return self.send('<MediaContainer size="2" totalSize="2" offset="0">'
                             '<Video ratingKey="1" key="/library/metadata/1" type="movie" title="Aurora" '
                             'thumb="/library/metadata/1/thumb/43" duration="5400000" year="2020">'
                             '<Genre tag="Drama"/><Guid id="tmdb://41"/></Video>'
                             '<Video ratingKey="2" key="/library/metadata/2" type="movie" title="Beacon" '
                             'viewCount="1" duration="7200000"/></MediaContainer>')
        if path == "/library/metadata/1":
            if "application/json" not in self.headers.get("Accept", ""):
                return self.send('<MediaContainer size="1"><Video ratingKey="1" key="/library/metadata/1" '
                                 'type="movie" title="Aurora" thumb="/library/metadata/1/thumb/43" '
                                 'duration="5400000" year="2020"><Guid id="tmdb://41"/></Video></MediaContainer>')
            return self.send({"MediaContainer": {"Metadata": [
                {"ratingKey": "1", "Role": [{"tag": "Example performer"}]}]}})
        if path in {"/library/metadata/1/thumb/43", "/Items/1/Images/Primary"}:
            token = self.headers.get("X-Plex-Token") or self.headers.get("X-Emby-Token")
            if self.headers.get("Authorization") == 'MediaBrowser Token="local-key"':
                token = "local-key"
            if token == "local-key":
                return self.send(Path("/app/static/icons/icon-192x192.png").read_bytes(), "image/png")
        if path == "/Users/viewer/Items" or path == "/Users/viewer/Items/1":
            item = {"Id": "1", "Name": "Aurora", "ProductionYear": 2020, "Type": "Movie",
                    "Genres": ["Drama"], "ProviderIds": {"Tmdb": "41"}, "ImageTags": {"Primary": "art"},
                    "RunTimeTicks": 54000000000, "UserData": {"Played": False}, "MediaSources": [],
                    "People": [{"Name": "Example performer", "Type": "Actor"}]}
            if path.endswith("/1"):
                return self.send(item)
            return self.send({"Items": [item, dict(item, Id="2", Name="Beacon",
                                                  ProviderIds={}, UserData={"Played": True})],
                              "TotalRecordCount": 2})
        if path == "/Sessions":
            item = {"Id": "1", "Type": "Movie", "Name": "Aurora", "RunTimeTicks": 54000000000}
            return self.send([
                {"Id": "other", "UserName": "Other", "NowPlayingItem": item,
                 "PlayState": {"PositionTicks": 20000000}},
                {"Id": "screen-fixture", "UserName": "Cinema", "NowPlayingItem": item,
                 "SupportsRemoteControl": True, "DeviceName": "TV",
                 "PlayState": {"PositionTicks": 770000000, "IsPaused": True}},
            ])
        if path == "/status/sessions":
            return self.send('<MediaContainer size="2">'
                             '<Video ratingKey="1" type="movie" sessionKey="8" title="Aurora" '
                             'key="/library/metadata/1" viewOffset="2000" duration="5400000">'
                             '<User title="Other" id="82"/><Player machineIdentifier="other" '
                             'state="playing" title="Other"/></Video>'
                             '<Video ratingKey="1" type="movie" sessionKey="9" '
                             'title="Aurora" key="/library/metadata/1" viewOffset="77000" duration="5400000">'
                             '<User title="Cinema" id="1"/><Player machineIdentifier="screen-fixture" '
                             'state="paused" title="Fixture"/></Video></MediaContainer>')
        if path in {"/clients", "/library"}:
            return self.send('<MediaContainer size="0"/>')
        self.send_error(404)


def exercise(proc, server):
    client = requests.Session()
    client.trust_env = False
    root = 'http://127.0.0.1:4000'

    def get(path):
        response = client.get(root + path, timeout=30)
        assert response.ok, (path, response.status_code, response.text[:160])
        return response

    for _ in range(300):
        if proc.poll() is not None:
            raise RuntimeError("Server exited during startup")
        try:
            if get("/healthz").json()["status"] == "ok":
                break
        except requests.RequestException:
            pass
        time.sleep(0.2)
    else:
        raise RuntimeError("Timed out waiting for server")

    homepage = get('/')
    assert 'cinema/script.js' in homepage.text, homepage.url
    manifest = get('/static/manifest.json').json()
    assert manifest['orientation'] == 'any' and manifest['display'] == 'standalone'
    assert manifest['start_url'] == manifest['scope'] == '/'
    assert 'movie-roulette-static-' in get('/service-worker.js').text
    for icon in manifest['icons']:
        assert get(icon['src']).headers['Content-Type'].startswith('image/png')
    csrf = re.search(r'name="csrf-token" content="([^"]+)"', homepage.text).group(1)
    client.headers["X-CSRFToken"] = csrf

    for path in ["/", "/settings", "/grid_view", "/library", "/requests", "/collections", "/poster"]:
        response = get(path)
        assert 'no-store' in response.headers["Cache-Control"]
        assert response.text.count('name="viewport"') == 1 and 'viewport-fit=cover' in response.text, path
        assert '/static/js/duo.js' in response.text and '/static/style/duo.css' in response.text, path
        assert '/static/manifest.json' in response.text, path
    print('Home Screen app, orientation, service worker and install icons passed', flush=True)
    grid = get('/grid_view').text
    assert 'id="randomGrid"' in grid and '/static/js/grid_view.js' not in grid
    collections = get('/collections').text
    assert '<dialog id="collection_modal"' in collections and 'window.roulette' in collections
    assert '/static/js/script.js' not in collections and 'movie_data_overlay' not in collections
    for theme in ("original", "modern"):
        client.cookies.set("movie_roulette_view", theme)
        modern = get("/").text
        assert 'class="heroui-main"' in modern and 'class="movie-hero-card"' in modern
        assert 'data-change-view="' not in modern and '/static/js/main-heroui.js' in modern
        assert 'class="heroui-main"' in get("/discover").text
        assert '/static/js/grid_view.js' in get('/grid_view').text
        assert 'id="movie_data_overlay"' in get('/collections').text
        for path in ('/grid_view', '/collections', '/settings', '/library', '/requests'):
            text = get(path).text
            assert '/static/style/heroui-theme.css' in text and 'class="mr-top"' not in text, path
    client.cookies.set("movie_roulette_view", "cinema")
    assert 'cinema/script.js' in get("/").text
    assert "request-fixture" not in get("/api/settings").text
    assert set(get("/api/tracking/status").json()['providers']) == {'simkl', 'trakt', 'watchlo'}
    print("Cinema and Modern themes, legacy preferences, tracking and credential masking passed", flush=True)

    workers = get('/fixture/services').json()
    preview = get('/?preview=homepage')
    assert 'class="heroui-main homepage-mode"' in preview.text
    assert preview.headers['X-Frame-Options'] == 'SAMEORIGIN'
    assert 'cinema/script.js' in get('/').text
    for enabled in (True, False):
        edited = client.post(root+'/api/settings/features', json={'homepage_mode': enabled}, timeout=30)
        assert edited.ok
        for choice in ('modern', 'cinema'):
            client.cookies.set('movie_roulette_view', choice)
            home = get('/')
            assert ('/static/js/homepage.js' in home.text) is enabled
            assert ('X-Frame-Options' not in home.headers) is enabled
            if enabled:
                assert 'class="heroui-main homepage-mode"' in home.text
                assert 'class="movie-hero-card"' in home.text and 'class="aurora-container"' in home.text
                assert 'data-change-view' not in home.text and '<button' not in home.text
                assert '/static/js/script.js' not in home.text and 'cinema/script.js' not in home.text
            else:
                assert ('cinema/script.js' in home.text) == (choice == 'cinema')
            assert ('window.cinemaMode = true' in get('/settings').text) == (choice == 'cinema')
            discover = get('/discover').text
            assert ('cinema/script.js' in discover) == (choice == 'cinema') and '/static/js/homepage.js' not in discover
        assert get('/fixture/services').json() == workers
    print('Homepage Mode always uses HeroUI and preserves both browser choices passed', flush=True)
    for enabled in (False, True):
        edited = client.post(root+'/api/settings/features', json={'use_filter': enabled}, timeout=30)
        assert edited.ok, edited.text[:180]
        assert get('/fixture/services').json() == workers
    print('Settings autosave retained all running media services and the cache manager', flush=True)

    for enabled in (False, True):
        state = {'show_now_watching_card': enabled}
        response = client.put(root + '/api/user/preferences', json=state, timeout=15)
        assert response.ok and response.json()['updated'] == state, response.status_code
        assert get('/api/user/preferences').json() == {
            'show_pick_wheel': True, 'pick_wheel_sound': False, 'load_movie_on_start': False,
            'enable_movie_logos': False, 'mobile_truncation': False, **state}
        assert ('id="now_watching_card"' in get('/discover').text) == enabled
        if not enabled:
            assert get('/api/now_playing').json() == {'card_enabled': False, 'active': False}
    for enabled in (False, True):
        response = client.put(root + '/api/user/preferences', json={'show_pick_wheel': enabled}, timeout=15)
        assert response.ok, response.status_code
        assert f'"wheel": {json.dumps(enabled)}' in get('/discover').text
    for key, flag, name in (('mobile_truncation', 'truncate', 'MOBILE_TRUNCATION'),
                            ('enable_movie_logos', 'logos', 'ENABLE_MOVIE_LOGOS'),
                            ('load_movie_on_start', 'auto', 'LOAD_MOVIE_ON_START')):
        for enabled in (True, False):
            response = client.put(root + '/api/user/preferences', json={key: enabled}, timeout=15)
            assert response.ok, response.status_code
            for theme in ('modern', 'cinema'):
                assert client.put(root + '/api/user/preferences', json={'theme': theme}, timeout=15).ok
                expected = f'"{flag}": ' if theme == 'cinema' else f'{name} = '
                assert expected + json.dumps(enabled) in get('/discover').text, (key, theme, enabled)
    assert get('/fixture/services').json() == workers
    watching = get('/api/now_playing').json()
    assert watching['active'] and watching['service'] == 'plex' and watching['title'] == 'Aurora', watching
    assert watching['status'] == 'PAUSED' and watching['position_seconds'] == 77 and watching['total_seconds'] == 5400
    print('Poster wheel and Now Watching preferences, markup, local owner playback, pause and disabled endpoint passed', flush=True)
    for service in ('plex', 'jellyfin', 'emby'):
        selected = get('/fixture/progress/' + service).json()
        assert selected['IsPaused'] and not selected['IsStopped'], selected
        assert selected['position'] == 77 and selected['duration'] == 5400, selected
    print('Poster position and pause for simultaneous viewers of the same movie passed', flush=True)

    scopes = []
    for name in ['plex', 'emby', 'jellyfin']:
        assert get('/switch_service?service=' + name).json()['service'] == name
        pick = get('/api/discovery?mode=spin&facets=1')
        for _ in range(60):
            if pick.status_code != 202:
                break
            time.sleep(.25)
            pick = get('/api/discovery?mode=spin&facets=1')
        data = pick.json()
        assert 'local-key' not in pick.text
        assert data['service'] == name and data['total'] == 2 and data['unwatched'] == 1, data
        assert data['movie']['title'] == 'Aurora'
        grid = get('/api/discovery?mode=grid').json()
        assert grid['scope'] == data['scope']
        assert [m['title'] for m in grid['results']] == ['Aurora']
        assert data['scope'] not in scopes and not data['movie']['saved']
        scopes.append(data['scope'])
        assert get(data['movie']['poster']).content.startswith(b'\x89PNG')
        saved = client.post(root+'/api/library/saved', json={
            'scope': data['scope'], 'id': '1', 'saved': True
        }, timeout=20)
        assert saved.json()['saved_count'] == 1
        assert get('/api/discovery?mode=browse&saved=1').json()['count'] == 1
        assert get('/api/requests/recent').json()['movies'] == []

        status = get('/api/requests/status').json()
        provider = 'ombi' if name == 'jellyfin' else 'seerr'
        assert status['available'] and status['service'] == provider, status
        search = get('/api/requests/search?query=Evergreen').json()['movies']
        assert str(search[0]['library_id']) == '1' and not search[1]['library_id']
        assert get('/api/library/movie/41').json()['belongs_to_collection']['id'] == 9
        assert get('/api/library/collection/9').json()['parts'][0]['title'] == 'Aurora'
        print(f'{name} selection, poster, saved picks, TMDb search and {provider} routing passed', flush=True)

        request_data = {'movie_id': 42, 'scope': data['scope'], 'title': 'Evergreen', 'service': provider}
        # Exercise the actual background builder with a disposable TMDb fixture.
        if name == 'plex':
            # Hold the last provider request so that two tabs query the same
            # job before it finishes, without relying on Socket.IO events.
            server.resume_checks.clear()
            try:
                assert get('/api/collections').status_code == 202
                assert server.check_pending.wait(timeout=8)
                pending = get('/api/collections?service_name=plex')
                assert pending.status_code == 202 and pending.json()['progress'] == 70
                assert pending.json()['phase'] == 'collections' and pending.json()['total'] == 1
                duplicate = client.post(root+'/api/collections/build_cache', timeout=10)
                assert duplicate.status_code == 409 and duplicate.json()['progress'] == 70
            finally:
                server.resume_checks.set()
        for _ in range(60):
            response = get('/api/collections')
            if response.status_code != 202:
                break
            time.sleep(.25)
        results = response.json().get('collections', [])
        assert results, response.text[:180]
        assert response.json()['scope'] == data['scope']
        assert response.json()['service'] == name
        lookup = '/api/library/resolve/41?scope='
        assert get(lookup+data['scope']).json()['movie_id'] == '1'
        assert client.get(root+lookup+'stale', timeout=10).status_code == 409
        assert results[0]['movies'][0]['in_library']
        assert not results[0]['movies'][1]['is_requested']
        print(f'{name} live cache build passed', flush=True)
        if name == 'plex':
            server.check_pending.clear()
            server.resume_checks.clear()
            try:
                assert client.post(root+'/fixture/refresh-collections', timeout=10).ok
                assert server.check_pending.wait(timeout=8)
                pending = get('/api/collections?service_name=plex&wait=1')
                assert pending.status_code == 202 and pending.json()['progress'] == 70
                cached = get('/api/collections?service_name=plex')
                assert cached.status_code == 200 and cached.json()['collections'] == results
                assert client.get(root+'/api/collections?service_name=emby', timeout=10).status_code == 409
            finally:
                server.resume_checks.set()
            for _ in range(60):
                if get('/api/collections?wait=1').status_code == 200:
                    break
                time.sleep(.1)
            else:
                raise AssertionError('The scheduled refresh did not finish')
            print('Collection snapshot during scheduled refresh and progress polling passed', flush=True)
        sent = client.post(root+'/api/request_movie', json=request_data, timeout=20)
        assert sent.ok, sent.text[:160]
        assert get('/api/requests/recent').json()['movies'][0]['title'] == 'Evergreen'
        assert get('/api/collections').json()['collections'][0]['movies'][1]['is_requested']
        assert client.post(root+'/api/request_movie', json=dict(request_data, scope='old'), timeout=20).status_code == 409
        assert client.post(root+'/play_movie/screen-fixture', json={
            'scope': 'stale', 'movie_id': '1'
        }, timeout=20).status_code == 409
    assert server.sent == [('/api/v1/request', 42), ('/api/v1/request', 42), ('/api/v1/Request/movie', 42)]
    assert server.plays == 0
    assert client.post(root+'/play_movie/screen-fixture', json={
        'scope': scopes[-1], 'movie_id': '1'
    }, timeout=20).json()['status'] == 'playing'
    assert server.plays == 1
    print("Per-server request history, accepted requests, stale tabs and playback passed", flush=True)

    stats = get('/api/user_cache/stats').json()['global_cache']['stats']
    for service in ('jellyfin', 'emby', 'plex'):
        assert stats[service]['configured']
        assert 'updated_at' in stats[service]
        result = client.post(root+'/api/refresh_global_cache', json={'service': service}, timeout=15)
        assert (result.ok and result.json()['success']) or result.status_code == 409, (service, result.status_code)
    print('Cache status and refresh routing passed for all three servers', flush=True)


def main():
    directory = Path("/app/data")
    if (not Path("/.dockerenv").exists() or any(directory.iterdir()) or
            ' /app/data tmpfs ' not in Path('/proc/mounts').read_text() or
            {name for _, name in socket.if_nameindex()} != {"lo"}):
        raise SystemExit("Use an isolated container with --network none and an empty /app/data tmpfs")
    server = ThreadingHTTPServer(("127.0.0.1", 0), Library)
    server.check_pending = threading.Event()
    server.resume_checks = threading.Event()
    server.resume_checks.set()
    server.plays = 0
    server.sent = []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f'http://127.0.0.1:{server.server_port}'
    media = dict(enabled=True, url=url, api_key='local-key', user_id='viewer')
    config = dict(
        plex=dict(enabled=True, url=url, token='local-key', movie_libraries=['Movies']),
        emby=media, jellyfin=media, features={'load_movie_on_start': False, 'heroui_theme': False},
        overseerr=dict(enabled=True, url=url, api_key='request-fixture'),
        ombi=dict(enabled=True, url=url, api_key='request-fixture'),
        request_services=dict(default='overseerr', jellyfin_override='ombi'),
    )
    (directory/'settings.json').write_text(json.dumps(config))
    rows = [dict(id="1", title="Aurora", tmdb_id=41, watched=False, genres=["Drama"], duration_hours=1,
                 duration_minutes=30, poster="/library/metadata/1/thumb/43"),
            dict(id="2", title="Beacon", watched=True, genres=[])]
    (directory/'plex_all_movies.json').write_text(json.dumps(rows))
    (directory/'plex_unwatched_movies.json').write_text(json.dumps(rows[:1]))
    Path('/tmp/test_site.py').write_text(
        "from utils.tmdb_service import tmdb_service\n"
        f"tmdb_service.BASE_URL = '{url}/tmdb'\n"
        "from movie_selector import app, collection_service, socketio\n"
        "from types import SimpleNamespace\n"
        "app.config['PLEX_SERVICE'].plex.myPlexAccount = lambda: SimpleNamespace(id=73, username='Owner')\n"
        "@app.post('/fixture/refresh-collections')\n"
        "def fixture_refresh_collections():\n"
        "    socketio.start_background_task(collection_service.update_collections_cache, app, 'plex', "
        "app.config['GLOBAL_CACHE_MANAGER'])\n"
        "    return {}\n"
        "@app.get('/fixture/progress/<service>')\n"
        "def fixture_progress(service):\n"
        "    return app.config[service.upper() + '_SERVICE'].get_playback_info('1', 'Cinema')\n"
        "@app.get('/fixture/services')\n"
        "def fixture_services():\n"
        "    return {k: id(app.config[k]) for k in ('PLEX_SERVICE', 'JELLYFIN_SERVICE', "
        "'EMBY_SERVICE', 'GLOBAL_CACHE_MANAGER')}\n"
    )
    proc = subprocess.Popen(
        ['gunicorn', '-k', 'eventlet', '-w', '1', '--timeout', '90', '--pythonpath', '/tmp',
         '-b', '127.0.0.1:4000', 'test_site:app'], env=dict(os.environ, FLASK_SECRET_KEY='synthetic-key')
    )
    try:
        exercise(proc, server)
    finally:
        server.shutdown()
        proc.terminate()
        proc.wait(timeout=40)


if __name__ == "__main__":
    main()
