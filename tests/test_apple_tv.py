"""Synthetic Apple TV fixtures. No test starts a device command or contacts a LAN."""
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock

from flask import Flask, session
import pytest

from utils import appletv_discovery as atv

ADDRESS = '192.168.10.11'
ID = '02:00:00:00:00:01'
TV = dict(name='Lounge', identifier=ID, address=ADDRESS, services=[dict(protocol='companion')],
          device_info=dict(model='AppleTV4KGen3', model_str='Apple TV 4K (gen 3)', operating_system='TvOS'))


@pytest.fixture
def device(tmp_path, monkeypatch):
    path = tmp_path / 'pyatv.conf'
    monkeypatch.setattr(atv, 'PERSISTENT_PATH', str(path))
    monkeypatch.setattr(atv, 'ROOT_CONFIG_PATH', str(tmp_path / 'cli.conf'))
    run = Mock(return_value=SimpleNamespace(stdout='', returncode=0))
    monkeypatch.setattr(atv.subprocess, 'run', run)
    child = Mock(exitstatus=0, before='Pairing seems to have succeeded, yey!\nYou may now use these credentials: private')
    spawn = Mock(return_value=child)
    monkeypatch.setattr(atv.pexpect, 'spawn', spawn)
    yield SimpleNamespace(run=run, spawn=spawn, child=child, path=path)
    if atv._pairing:
        atv._pairing.close()


def test_structured_discovery_supports_new_models_and_alternate_ids(device):
    homepod = dict(TV, identifier='speaker', device_info=dict(model='HomePodGen2', operating_system='TvOS'))
    fallback = dict(TV, identifier=None, all_identifiers=['alt-id'], name='Cinema',
                    device_info=dict(model='Unknown', model_str='4K tvOS', operating_system='TvOS'))
    device.run.return_value.stdout = json.dumps(dict(
        result='success', devices=[TV, homepod, fallback, TV, dict(TV, identifier=None), {}]))
    found = atv.scan_for_appletv()
    assert [row['identifier'] for row in found] == ['alt-id', ID]
    assert found[1]['model'] == 'Apple TV 4K (gen 3)'
    assert device.run.call_args.args[0] == ['atvscript', '--storage', 'none', 'scan']
    assert not device.path.exists()


@pytest.mark.parametrize('address', ['127.0.0.1', '8.8.8.8', '169.254.169.254', 'example.com', '::1',
                                     '192.168.1.1,192.168.1.2', '10.0.0.1/24', '--debug', ['10.0.0.1']])
def test_direct_lookup_accepts_exactly_one_local_ipv4(device, address):
    with pytest.raises(ValueError):
        atv.scan_for_appletv(address)
    with pytest.raises(ValueError):
        atv.pair_appletv(ID, address, owner='owner')
    device.run.assert_not_called()
    device.spawn.assert_not_called()


def _credentials(path, value):
    path.write_text(json.dumps({'version': 1, 'devices': [{'protocols': {
        'companion': {'credentials': value, 'identifier': 'alias'}, 'airplay': {'identifier': ID}
    }}]}))


def test_cancel_timeout_and_bad_pin_preserve_known_credentials(device, caplog):
    _credentials(device.path, 'previous')
    original = device.path.read_bytes()
    for failure in ('cancel', 'timeout', 'incorrect'):
        atv.pair_appletv(ID, ADDRESS, owner='owner')
        with pytest.raises(atv.AppleTVError):
            atv.submit_pin(ID, '1234', owner='other')
        with pytest.raises(atv.AppleTVError):
            atv.submit_pin('other', '1234', owner='owner')
        with pytest.raises(ValueError):
            atv.submit_pin(ID, 'bad', owner='owner')
        assert not device.child.sendline.called
        if failure == 'cancel':
            atv.cancel_pairing(ID, owner='owner')
        elif failure == 'timeout':
            atv._pairing.expire()
        else:
            device.child.exitstatus = 3
            with pytest.raises(atv.AppleTVError):
                atv.submit_pin(ID, '1234', owner='owner')
        assert atv._pairing is None and device.path.read_bytes() == original
        assert list(device.path.parent.iterdir()) == [device.path]
    assert '1234' not in caplog.text and 'private' not in caplog.text


def test_pin_waits_for_pyatv_storage_and_reuses_address_for_power_and_launch(device, caplog):
    atv.pair_appletv(ID, ADDRESS, owner='owner')
    binary, args = device.spawn.call_args.args
    assert binary == 'atvremote'
    assert args[args.index('--scan-hosts') + 1] == ADDRESS and args[args.index('--id') + 1] == ID
    staging = Path(args[args.index('--storage-filename') + 1])
    assert not device.path.exists()

    def finish(event, timeout):
        assert event is atv.pexpect.EOF
        _credentials(staging, 'private')

    device.child.expect.side_effect = finish
    assert atv.submit_pin(ID, '0123', owner='owner')['status'] == 'success'
    device.child.sendline.assert_called_once_with('0123')
    assert atv.check_credentials(ID) and atv.check_credentials('alias') and not staging.exists()
    assert '0123' not in caplog.text and 'private' not in caplog.text
    app = Flask('test')
    app.secret_key = 'development'
    with app.test_request_context():
        session['current_service'] = 'emby'
        assert atv.launch_streaming_app(ID, ADDRESS)['status'] == 'success'
    command = device.run.call_args.args[0]
    assert command[command.index('--scan-hosts') + 1] == ADDRESS
    assert command[-2:] == ['turn_on', 'launch_app=emby.media.emby-tvos']
    assert 'private' not in command and '--companion-credentials' not in command


def test_legacy_credentials_and_home_config_survive_migration(device):
    home = Path(atv.ROOT_CONFIG_PATH)
    home.write_text('leave this file alone')
    device.path.write_text(json.dumps({'devices': [{'identifier': ID, 'credentials': {'companion': 'original'}}]}))
    atv.fix_config_format()
    assert atv.check_credentials(ID) and home.read_text() == 'leave this file alone'
    assert json.loads(device.path.read_text())['version'] == 1


@pytest.fixture
def site(monkeypatch, device):
    app = Flask('apple_tv')
    app.config.update(TESTING=True, SECRET_KEY='development')
    auth = SimpleNamespace(require_admin=lambda fn: lambda: fn() if session.get('admin') else ('', 403))
    monkeypatch.setitem(sys.modules, 'utils.auth', SimpleNamespace(auth_manager=auth))
    monkeypatch.setitem(sys.modules, 'utils.settings.routes', SimpleNamespace(check_settings_enabled=lambda: None))
    path = Path(__file__).resolve().parents[1] / 'routes/appletv_routes.py'
    spec = importlib.util.spec_from_file_location('routes.appletv_routes', path)
    routes = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(routes)
    app.register_blueprint(routes.apple_tv_bp)
    return app.test_client()


def test_lookup_path_and_admin_access(site, device):
    assert site.get('/api/appletv/scan').status_code == 403
    assert site.post('/api/appletv/pair/' + ID, json={'address': ADDRESS}).status_code == 403
    assert site.post('/api/appletv/forget/' + ID, json={}).status_code == 403
    device.run.assert_not_called()
    device.spawn.assert_not_called()
    with site.session_transaction() as cookie:
        cookie['admin'] = True
    assert site.post('/api/appletv/scan', json={'address': ''}).status_code == 400
    assert site.post('/api/appletv/pair/--debug', json={}).status_code == 400
    assert site.post('/api/appletv/forget/--debug', json={}).status_code == 400
    device.run.return_value.stdout = json.dumps(dict(result='success', devices=[TV, dict(TV, address='10.1.2.3')]))
    reply = site.post('/api/appletv/scan', json={'address': ADDRESS})
    assert reply.json['found'] and reply.json['devices'][0]['identifier'] == ID
    assert device.run.call_args.args[0][-3:] == ['--scan-hosts', ADDRESS, 'scan']
    assert site.post('/api/appletv/pair/' + ID, json={'address': ADDRESS}).json['status'] == 'awaiting_pin'
    assert site.post('/api/appletv/cancel/' + ID).json['status'] == 'success'
    assert atv._pairing is None
    device.run.return_value.stdout = json.dumps(dict(result='failure', error='private'))
    error = site.get('/api/appletv/scan')
    assert error.status_code == 502 and b'private' not in error.data


def test_plex_link_keeps_its_path_encoded_and_reports_a_sleeping_tv(device):
    _credentials(device.path, 'private')
    device.run.return_value.stdout = 'PowerState.Off\n'
    assert atv.open_in_plex(ID, ADDRESS, 'server', 42) == {'status': 'success', 'awake': False}
    command = device.run.call_args.args[0]
    assert command[-4:] == ['power_state', 'turn_on', 'delay=3000',
                            'launch_app=plex://libraries/server/unmatched/%2Flibrary%2Fmetadata%2F42']
    device.run.return_value.stdout = 'PowerState.On\n'
    assert atv.open_in_plex(ID, ADDRESS, 'server', 42)['awake'] is True


def test_forget_removes_only_the_chosen_tv(device):
    _credentials(device.path, 'private')
    config = json.loads(device.path.read_text())
    other = {'protocols': {'companion': {'credentials': 'kept', 'identifier': 'other'}}}
    device.path.write_text(json.dumps(dict(config, devices=[*config['devices'], other])))
    assert atv.forget_appletv(ID)['status'] == 'success'
    assert json.loads(device.path.read_text())['devices'] == [other]
    assert not atv.check_credentials(ID) and atv.check_credentials('other')
    device.path.unlink()
    assert atv.forget_appletv(ID)['status'] == 'success' and not device.path.exists()


def _session(movie_id, address=ADDRESS, product='Plex for Apple TV'):
    return SimpleNamespace(ratingKey=movie_id, usernames=['viewer'],
                           player=SimpleNamespace(address=address, product=product, local=True))


@pytest.fixture
def plex(device, monkeypatch):
    from utils import plex_service

    _credentials(device.path, 'private')
    monkeypatch.delenv('APPLE_TV_ID', raising=False)
    saved = dict(enabled=True, id=ID, address=ADDRESS, name='Lounge')
    monkeypatch.setattr(plex_service, 'settings', {'clients': {'apple_tv': saved}})
    clock = SimpleNamespace(now=0)
    monkeypatch.setattr(plex_service, 'time', SimpleNamespace(
        monotonic=lambda: clock.now, sleep=lambda seconds: setattr(clock, 'now', clock.now + seconds)))
    service = plex_service.PlexService.__new__(plex_service.PlexService)
    service.plex = Mock(machineIdentifier='server')
    service.plex.clients.return_value = []
    service.plex.sessions.return_value = []
    service.saved = saved
    service.clock = clock
    return service


def test_paired_tv_is_listed_only_when_plex_does_not_advertise_it(plex, device):
    paired = {'id': 'apple_tv', 'title': 'Lounge'}
    phone = SimpleNamespace(machineIdentifier='phone', title='Phone', product='Plex for iOS',
                            _baseurl='http://192.168.10.12:32500')
    television = SimpleNamespace(machineIdentifier='tv', title='Apple TV', product='Plex for Apple TV',
                                 _baseurl=f'http://{ADDRESS}:32500')
    assert plex.get_clients() == [paired]
    plex.plex.clients.return_value = [phone]
    assert plex.get_clients() == [{'id': 'phone', 'title': 'Phone'}, paired]
    plex.plex.clients.return_value = [television]
    assert plex.get_clients() == [{'id': 'tv', 'title': 'Apple TV'}]
    plex.saved['address'] = ''
    assert plex.get_clients() == [{'id': 'tv', 'title': 'Apple TV'}]
    plex.plex.clients.return_value = []
    plex.saved['enabled'] = False
    assert plex.get_clients() == []
    plex.saved['enabled'] = True
    device.path.unlink()
    assert plex.get_clients() == []


MOVIE = SimpleNamespace(ratingKey=42)


def _presses(device):
    return [call.args[0][-1] for call in device.run.call_args_list if call.args[0][-1] == 'select']


def _start_after(plex, device, presses, session):
    """The server reports playback once select has been pressed this many times."""
    plex.plex.sessions.side_effect = lambda: [session] if len(_presses(device)) >= presses else []


def test_a_sleeping_tv_gets_more_time_and_repeated_presses(plex, device):
    pressed_at = []

    def run(command, **options):
        if command[-1] == 'select':
            pressed_at.append(plex.clock.now)
        return SimpleNamespace(returncode=0, stdout='PowerState.On' if pressed_at else 'PowerState.Off')

    device.run.side_effect = run
    _start_after(plex, device, 3, _session(42))
    assert plex._play_on_apple_tv(MOVIE) == 'viewer'
    assert pressed_at == [12, 19, 30]
    opened = [call for call in device.run.call_args_list if 'launch_app=' in call.args[0][-1]]
    assert len(opened) == 2 and plex.apple_tv_progress is None


def test_an_awake_tv_starts_with_one_press(plex, device):
    device.run.return_value.stdout = 'PowerState.On'
    steps = []
    device.run.side_effect = lambda *args, **options: steps.append(plex.apple_tv_progress) or device.run.return_value
    _start_after(plex, device, 1, _session(42))
    assert plex._play_on_apple_tv(MOVIE) == 'viewer'
    assert plex.clock.now == 4 and steps == ['Waking the Apple TV…', 'Starting playback…']


def test_a_public_tv_address_does_not_cause_a_second_select(plex, device):
    _start_after(plex, device, 1, _session(42, address='203.0.113.9'))
    assert plex._play_on_apple_tv(MOVIE) == 'viewer'
    assert len(_presses(device)) == 1


def test_active_playback_is_never_interrupted(plex, device):
    plex.plex.sessions.return_value = [_session(7)]
    with pytest.raises(ValueError, match='already playing'):
        plex._play_on_apple_tv(MOVIE)
    device.run.assert_not_called()
    _start_after(plex, device, 1, _session(7))
    with pytest.raises(ValueError, match='Something else'):
        plex._play_on_apple_tv(MOVIE)
    assert len(_presses(device)) == 1


def test_only_one_start_at_a_time_and_failures_release_it(plex, device):
    with plex._apple_tv_lock:
        with pytest.raises(ValueError, match='already starting'):
            plex._play_on_apple_tv(MOVIE)
    device.run.assert_not_called()
    with pytest.raises(ValueError, match='didn’t start'):
        plex._play_on_apple_tv(MOVIE)
    assert len(_presses(device)) == 4 and plex.clock.now <= 60
    device.run.return_value.returncode = 1
    with pytest.raises(ValueError, match='Could not reach'):
        plex._play_on_apple_tv(MOVIE)
    assert plex.apple_tv_progress is None and not plex._apple_tv_lock.locked()


def test_advertised_players_keep_the_original_route(plex, device):
    client = Mock(machineIdentifier='tv', usernames=['viewer'])
    plex.plex.clients.return_value = [client]
    movie = SimpleNamespace(ratingKey=42)
    assert plex._play_on_client(movie, 'tv') == 'viewer'
    client.proxyThroughServer.assert_called_once_with()
    client.playMedia.assert_called_once_with(movie)
    device.run.assert_not_called()
