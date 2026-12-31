"""Apple TV discovery, pairing and app launch via the installed pyatv tools."""
import ipaddress
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading

import pexpect
from flask import session

from utils.json_store import write_cache

logger = logging.getLogger(__name__)
PERSISTENT_PATH = '/app/data/pyatv.conf'
ROOT_CONFIG_PATH = '/root/.pyatv.conf'
_LOCAL_NETWORKS = tuple(ipaddress.ip_network(net) for net in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16'))
_IDENTIFIER = re.compile(r'[A-Za-z0-9][A-Za-z0-9:_.-]{0,127}')
_BUNDLES = {
    'plex': 'com.plexapp.plex',
    'jellyfin': 'org.jellyfin.swiftfin',
    'emby': 'emby.media.emby-tvos',
}
_WAKE_DELAY_MS = 3000


class AppleTVError(Exception):
    """Only these curated errors should be displayed to a user."""


def _address(value):
    """pyatv accepts a comma-separated host list. Only pass one local address."""
    if value is None or value == '':
        return None
    if isinstance(value, str):
        try:
            ip = ipaddress.IPv4Address(value)
            if any(ip in network for network in _LOCAL_NETWORKS):
                return str(ip)
        except ValueError:
            pass
    raise ValueError('Enter the local IPv4 address shown in Apple TV Settings → Network.')


def _identifier(value):
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise ValueError('Choose an Apple TV or enter a valid device ID.')
    return value


def _device(row):
    """Read the structured atvscript result, including new or partially identified models."""
    info = row.get('device_info')
    if not isinstance(info, dict):
        return None
    model = str(info.get('model') or '')
    label = str(info.get('model_str') or '')
    companion = any(isinstance(s, dict) and s.get('protocol') == 'companion'
                    for s in row.get('services') or [])
    # HomePod devices can also report tvOS. Do not treat every AirPlay target as a TV.
    if 'homepod' in (model + label).lower() or 'audioaccessory' in label.lower():
        return None
    if not (model in ('Gen2', 'Gen3', 'Gen4', 'Gen4K') or model.startswith('AppleTV')
            or re.match(r'^(Apple ?TV|4K\b)', label, re.IGNORECASE)
            or (model in ('', 'Unknown') and info.get('operating_system') == 'TvOS' and companion)):
        return None

    identifiers = [row.get('identifier'), *(row.get('all_identifiers') or [])]
    identifier = next((i for i in identifiers if isinstance(i, str) and _IDENTIFIER.fullmatch(i)), None)
    if not identifier:
        return None
    try:
        address = _address(row.get('address'))
    except ValueError:
        # Keep multicast pairing by ID available on non-RFC1918 LANs.
        address = None
    return {
        'name': str(row.get('name') or 'Apple TV')[:128],
        'model': label[:80] if label and label != 'Unknown' else 'Apple TV',
        'identifier': identifier,
        'address': address or '',
        'companion': companion,
    }


def scan_for_appletv(address=None):
    """Scan via mDNS or target one TV directly, without loading or modifying pairings."""
    host = _address(address)
    args = ['atvscript', '--storage', 'none']
    if host:
        args += ['--scan-hosts', host]
    try:
        result = subprocess.run([*args, 'scan'], capture_output=True, text=True, timeout=15)
    except subprocess.TimeoutExpired:
        raise AppleTVError('Discovery timed out. Wake the Apple TV and try its IP address.') from None
    except OSError:
        raise AppleTVError('Apple TV discovery cannot start. Check the pyatv installation.') from None

    # Background transport errors can produce extra JSON lines before the final result.
    try:
        data = json.loads(result.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        data = None
    if (result.returncode or not isinstance(data, dict) or data.get('result') != 'success'
            or not isinstance(data.get('devices'), list)):
        raise AppleTVError('Apple TV discovery failed. Check the network and try again.')
    devices = {}
    for row in data['devices']:
        if not isinstance(row, dict):
            continue
        device = _device(row)
        if device and (not host or device['address'] == host):
            devices[device['identifier']] = device
    return sorted(devices.values(), key=lambda item: item['name'].casefold())


def _config(path):
    with open(path, encoding='utf-8') as config:
        data = json.load(config)
    if not isinstance(data, dict) or not isinstance(data.get('devices'), list):
        raise ValueError('Invalid pyatv configuration.')
    return data


def fix_config_format():
    """Migrate older Movie Roulette files without rewriting native pyatv records."""
    path = Path(PERSISTENT_PATH)
    if not path.is_file():
        return
    config = _config(path)
    changed = 'version' not in config
    config.setdefault('version', 1)
    for device in config['devices']:
        if 'identifier' in device and 'credentials' in device:
            protocols = device.setdefault('protocols', {})
            credentials = device.pop('credentials')
            protocols.setdefault('companion', {}).update(
                identifier=device.pop('identifier'), credentials=credentials.get('companion'))
            if credentials.get('airplay'):
                protocols.setdefault('airplay', {})['credentials'] = credentials['airplay']
            device.setdefault('info', {})
            changed = True
    if changed:
        write_cache(PERSISTENT_PATH, config, indent=2)
    # Keep manual atvremote use compatible. Never delete an existing user file.
    if not os.path.lexists(ROOT_CONFIG_PATH):
        try:
            os.symlink(PERSISTENT_PATH, ROOT_CONFIG_PATH)
        except OSError:
            logger.warning('Could not link the optional atvremote home configuration')


def _is_device(record, device_id):
    """Match any protocol ID for the TV, as pyatv's own storage lookup does."""
    return record.get('identifier') == device_id or any(
        isinstance(p, dict) and p.get('identifier') == device_id for p in record.get('protocols', {}).values()
    )


def check_credentials(device_id, path=None):
    try:
        _identifier(device_id)
        return any(
            _is_device(device, device_id) and bool(
                device.get('credentials', {}).get('companion')
                or device.get('protocols', {}).get('companion', {}).get('credentials'))
            for device in _config(path or PERSISTENT_PATH)['devices']
        )
    except (OSError, ValueError, AttributeError):
        return False


def _options(device_id, address, storage):
    options = ['--storage-filename', storage, '--scan-timeout', '5', '--id', _identifier(device_id)]
    if host := _address(address):
        options.extend(['--scan-hosts', host])
    return options


# One worker owns a single interactive atvremote process. A separate copy of the
# storage keeps the last working pairing intact until a fresh PIN succeeds.
_pairing_lock = threading.Lock()
_pairing = None


class _Pairing:
    def __init__(self, device_id, owner):
        self.device_id = device_id
        self.owner = owner
        self.child = None
        self.timer = threading.Timer(120, self.expire)
        self.timer.daemon = True
        self.storage = None

    def expire(self):
        with _pairing_lock:
            if _pairing is self:
                self.close()

    def close(self):
        global _pairing
        self.timer.cancel()
        if _pairing is self:
            _pairing = None
        try:
            if self.child is not None:
                self.child.close(force=True)
        finally:
            if self.storage:
                Path(self.storage).unlink(missing_ok=True)

    def start(self, address):
        path = Path(PERSISTENT_PATH)
        path.parent.mkdir(parents=True, exist_ok=True)
        config = _config(path) if path.exists() else {'version': 1, 'devices': []}
        with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False) as handle:
            self.storage = handle.name
            json.dump(config, handle)
        args = _options(self.device_id, address, self.storage) + ['--protocol', 'companion', 'pair']
        self.child = pexpect.spawn('atvremote', args, encoding='utf-8', echo=False)
        self.child.expect_exact('Enter PIN on screen:', timeout=20)
        self.timer.start()


def pair_appletv(device_id, address=None, *, owner):
    """Start an interactive pairing. Keep PINs and command output out of logs."""
    global _pairing
    _identifier(device_id)
    _address(address)
    with _pairing_lock:
        if _pairing is not None:
            if _pairing.owner != owner:
                raise AppleTVError('Pairing is already in progress. Try again in two minutes.')
            _pairing.close()
        pending = _Pairing(device_id, owner)
        try:
            pending.start(address)
        except (pexpect.ExceptionPexpect, OSError, ValueError):
            pending.close()
            raise AppleTVError('Could not start pairing. Wake the Apple TV and check that remote pairing is allowed.') from None
        _pairing = pending
        return {'status': 'awaiting_pin', 'message': 'Enter the PIN shown on your Apple TV.'}


def cancel_pairing(device_id, *, owner):
    with _pairing_lock:
        if _pairing and _pairing.owner == owner and _pairing.device_id == device_id:
            _pairing.close()
        return {'status': 'success', 'message': 'Pairing cancelled.'}


def forget_appletv(device_id):
    """Delete the stored pairing of one TV and leave other pyatv records alone."""
    _identifier(device_id)
    with _pairing_lock:
        try:
            config = _config(PERSISTENT_PATH)
            config['devices'] = [d for d in config['devices'] if not _is_device(d, device_id)]
            write_cache(PERSISTENT_PATH, config, indent=2)
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError):
            raise AppleTVError('Could not remove the saved pairing. Try again.') from None
    return {'status': 'success', 'message': 'Apple TV removed.'}


def submit_pin(device_id, pin, *, owner):
    if not isinstance(pin, str) or not re.fullmatch('[0-9]{4}', pin):
        raise ValueError('Enter the four-digit PIN shown on the Apple TV.')
    with _pairing_lock:
        pending = _pairing
        if not pending or pending.owner != owner or device_id != pending.device_id:
            raise AppleTVError('No matching pairing session. Start pairing again.')
        try:
            child = pending.child
            child.sendline(pin)
            # pyatv writes its own complete credentials on exit, after printing success.
            child.expect(pexpect.EOF, timeout=20)
            child.close()
            if (child.exitstatus != 0 or 'Pairing seems to have succeeded' not in child.before
                    or not check_credentials(device_id, pending.storage)):
                raise AppleTVError('Pairing failed. Start again for a new PIN.')
            os.replace(pending.storage, PERSISTENT_PATH)
            pending.storage = None
            return {'status': 'success', 'message': 'Apple TV paired.'}
        except (pexpect.ExceptionPexpect, OSError, ValueError):
            raise AppleTVError('Pairing could not finish. Check the connection and start again.') from None
        finally:
            pending.close()


def _remote(device_id, address, *commands):
    try:
        options = _options(device_id, address, PERSISTENT_PATH)
        if not check_credentials(device_id):
            return {'status': 'error', 'message': 'Pair the Apple TV in Settings → Clients first.'}
        # Use pyatv storage directly. Never pass credentials on the process command line.
        result = subprocess.run(
            ['atvremote', *options, *commands], capture_output=True, text=True, timeout=25
        )
        if result.returncode:
            return {'status': 'error', 'message': 'Could not reach the Apple TV. Check its address and pairing.'}
        if commands == ('app_list',):
            return {'status': 'success', 'apps': result.stdout}
        if commands[0] == 'power_state':
            return {'status': 'success', 'awake': 'PowerState.On' in result.stdout}
        return {'status': 'success', 'message': 'Apple TV powered on.'}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {'status': 'error', 'message': 'Apple TV did not respond. Check its address and try again.'}


def turn_on_apple_tv(device_id, address=None):
    return _remote(device_id, address, 'turn_on')


def list_appletv_apps(device_id, address=None):
    return _remote(device_id, address, 'app_list')


def launch_streaming_app(device_id, address=None):
    """Power on the TV and open the active service over the same connection."""
    bundle = _BUNDLES.get(session.get('current_service', 'plex'))
    if not bundle:
        return {'status': 'error', 'message': 'Unknown media service.'}
    return _remote(device_id, address, 'turn_on', 'launch_app=' + bundle)


def open_in_plex(device_id, address, machine_id, rating_key):
    """Wake the TV and open a movie page. The result says whether it was already awake."""
    # Plex for Apple TV only opens an item if its library path stays percent-encoded.
    link = f'plex://libraries/{machine_id}/unmatched/%2Flibrary%2Fmetadata%2F{int(rating_key)}'
    return _remote(device_id, address, 'power_state', 'turn_on', f'delay={_WAKE_DELAY_MS}', 'launch_app=' + link)


def press_select(device_id, address):
    return _remote(device_id, address, 'select')
