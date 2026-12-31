"""Apple TV setup endpoints. Playback controls stay available to signed-in viewers."""
import secrets

from flask import Blueprint, jsonify, request, session

from utils import appletv_discovery as apple_tv
from utils.auth import auth_manager
from utils.settings.routes import check_settings_enabled

apple_tv_bp = Blueprint('apple_tv', __name__, url_prefix='/api/appletv')


@apple_tv_bp.before_request
@auth_manager.require_admin
def require_configuration_access():
    return check_settings_enabled()


@apple_tv_bp.errorhandler(ValueError)
def invalid_input(error):
    return jsonify(status='error', message=str(error)), 400


@apple_tv_bp.errorhandler(apple_tv.AppleTVError)
def discovery_error(error):
    return jsonify(status='error', message=str(error)), 502


def _body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValueError('A JSON object is required.')
    return data


@apple_tv_bp.route('/scan', methods=['GET', 'POST'])
def scan_for_appletv_devices():
    """Only explicit POSTs may supply a single local IPv4 address."""
    address = None
    if request.method == 'POST':
        address = _body().get('address')
        if not address:
            raise ValueError('Enter an Apple TV IP address.')
    devices = apple_tv.scan_for_appletv(address)
    return jsonify(devices=devices, found=bool(devices))


@apple_tv_bp.post('/pair/<device_id>')
def start_appletv_pairing(device_id):
    owner = session.setdefault('apple_tv_pairing', secrets.token_urlsafe(24))
    return jsonify(apple_tv.pair_appletv(device_id, _body().get('address'), owner=owner))


@apple_tv_bp.post('/pin/<device_id>')
def submit_appletv_pin(device_id):
    return jsonify(apple_tv.submit_pin(device_id, _body().get('pin'), owner=session.get('apple_tv_pairing')))


@apple_tv_bp.post('/cancel/<device_id>')
def cancel_appletv_pairing(device_id):
    return jsonify(apple_tv.cancel_pairing(device_id, owner=session.get('apple_tv_pairing')))


@apple_tv_bp.post('/forget/<device_id>')
def forget_appletv(device_id):
    return jsonify(apple_tv.forget_appletv(device_id))


@apple_tv_bp.post('/check_credentials')
def check_appletv_credentials():
    device_id = _body().get('device_id')
    if not device_id:
        raise ValueError('No device ID provided.')
    return jsonify(has_credentials=apple_tv.check_credentials(device_id))
