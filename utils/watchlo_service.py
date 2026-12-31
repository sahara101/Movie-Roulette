import json
import logging
import os
from threading import Lock

import requests

from utils.auth.manager import auth_manager
from utils.json_store import write_cache
from utils.settings import settings
from utils.version import VERSION


logger = logging.getLogger(__name__)

WATCHLO_URL = 'https://watchlo.tv'
WATCHLO_API_URL = f'{WATCHLO_URL}/api/v1'
REQUIRED_SCOPES = {'read:history', 'read:media'}
HISTORY_PAGE_SIZE = 1000
DATA_DIR = '/app/data'
USER_DATA_DIR = os.path.join(DATA_DIR, 'user_data')
WATCHED_FILENAME = 'watchlo_watched_movies.json'

_sync_locks = {}
_sync_locks_guard = Lock()


def is_watchlo_env_controlled():
    return bool(os.getenv('WATCHLO_API_TOKEN'))


def _resolve_user_id(user_id):
    if user_id is not None:
        return user_id
    from utils.tracking_service import get_current_user_id
    return get_current_user_id()


def _get_user_data(user_id):
    if user_id == 'global':
        return None
    return (
        auth_manager.db.get_managed_user_by_username(user_id)
        or auth_manager.db.get_user(user_id)
    )


def get_user_watchlo_token(user_id=None):
    env_token = os.getenv('WATCHLO_API_TOKEN')
    if env_token:
        return env_token

    user_id = _resolve_user_id(user_id)
    if user_id == 'global':
        return settings.get('watchlo', {}).get('api_token') or None
    user_data = _get_user_data(user_id)
    return user_data.get('watchlo_api_token') if user_data else None


def _update_user(user_id, update_data):
    if auth_manager.db.get_managed_user_by_username(user_id):
        return auth_manager.db.update_managed_user_data(user_id, update_data)
    return auth_manager.db.update_user_data(user_id, update_data)


def save_watchlo_token(api_token, user_id=None):
    user_id = _resolve_user_id(user_id)
    if is_watchlo_env_controlled():
        return False, 'Watchlo access is controlled by WATCHLO_API_TOKEN'
    if not api_token:
        return False, 'Missing Watchlo API token'

    if user_id == 'global':
        settings.update('watchlo', {'api_token': api_token})
        settings.update('tracking', {'provider': 'watchlo'})
        settings.update('trakt', {'enabled': False})
        return True, 'Watchlo connected'

    return _update_user(user_id, {
        'watchlo_api_token': api_token,
        'tracking_provider': 'watchlo',
        'trakt_enabled': False,
    })


def clear_watchlo_token(user_id=None):
    user_id = _resolve_user_id(user_id)
    if is_watchlo_env_controlled():
        return False, 'Watchlo access is controlled by WATCHLO_API_TOKEN'

    if user_id == 'global':
        settings.update('watchlo', {'api_token': None})
        if settings.get('tracking', {}).get('provider') == 'watchlo':
            settings.update('tracking', {'provider': 'none'})
        result = True, 'Watchlo disconnected'
    else:
        user_data = _get_user_data(user_id)
        if not user_data:
            return False, 'User not found'
        update_data = {'watchlo_api_token': None}
        if user_data.get('tracking_provider') == 'watchlo':
            update_data['tracking_provider'] = 'none'
        result = _update_user(user_id, update_data)

    # The next account must never inherit this account's history.
    try:
        os.unlink(_watched_path(user_id))
    except FileNotFoundError:
        pass
    except OSError as exc:
        logger.warning('Could not remove the Watchlo history of %s: %s', user_id, exc)
    return result


def _request(method, endpoint, token, **kwargs):
    try:
        return requests.request(
            method,
            f'{WATCHLO_API_URL}/{endpoint}',
            headers={
                'Authorization': f'Bearer {token}',
                'User-Agent': f'Movie-Roulette/{VERSION}',
            },
            timeout=20,
            **kwargs,
        )
    except requests.RequestException as exc:
        logger.warning('Watchlo request failed for %s: %s', endpoint, exc)
        return None


def _payload(response):
    try:
        payload = response.json()
    except ValueError:
        return {}
    return payload if isinstance(payload, dict) else {}


def make_watchlo_request(method, endpoint, user_id=None, **kwargs):
    """Return the JSON body of a successful request, or None."""
    user_id = _resolve_user_id(user_id)
    token = get_user_watchlo_token(user_id)
    if not token:
        return None

    response = _request(method, endpoint, token, **kwargs)
    if response is None:
        return None
    if response.status_code == 401 and not is_watchlo_env_controlled():
        logger.warning('Watchlo token is no longer valid for user %s', user_id)
        # A token saved while this request was running must survive.
        if get_user_watchlo_token(user_id) == token:
            clear_watchlo_token(user_id)
        return None
    if not response.ok:
        logger.warning('Watchlo returned %s for %s', response.status_code, endpoint)
        return None
    return _payload(response)


def check_watchlo_token(api_token):
    """Return an error message for a token that cannot be used, or None."""
    response = _request('GET', 'me', api_token)
    if response is None:
        return 'Could not reach Watchlo. Try again in a moment.'
    if response.status_code == 401:
        return 'Watchlo did not accept this token. Create a new one and paste it here.'

    payload = _payload(response)
    scopes = (payload.get('token') or {}).get('scopes') if response.ok else None
    if 'missingScopes' in payload or (scopes is not None and not REQUIRED_SCOPES.issubset(scopes)):
        return 'This token has too few permissions. Create one with Read only access.'
    if scopes is None:
        return f'Watchlo could not check the token (error {response.status_code}). Try again later.'
    return None


def _watched_path(user_id):
    if user_id == 'global':
        return os.path.join(DATA_DIR, WATCHED_FILENAME)
    managed_user = auth_manager.db.get_managed_user_by_username(user_id)
    directory = user_id
    if managed_user and managed_user.get('plex_user_id'):
        directory = f"plex_managed_{managed_user['plex_user_id']}"
    return os.path.join(USER_DATA_DIR, directory, WATCHED_FILENAME)


def get_local_watched_movies(user_id=None):
    try:
        with open(_watched_path(_resolve_user_id(user_id))) as handle:
            watched = json.load(handle)
    except (OSError, ValueError):
        return []
    return watched if isinstance(watched, list) else []


def _fetch_watched_movies(user_id):
    """Read the whole movie history, because Watchlo does not report removed plays."""
    watched = set()
    page = total_pages = 1
    while page <= total_pages:
        payload = make_watchlo_request('GET', 'history', user_id, params={
            'type': 'movie', 'limit': HISTORY_PAGE_SIZE, 'page': page,
        })
        if payload is None or not isinstance(payload.get('history'), list):
            return None
        for play in payload['history']:
            tmdb_id = ((play.get('movie') or {}).get('ids') or {}).get('tmdb')
            if tmdb_id:
                watched.add(int(tmdb_id))
        total_pages = (payload.get('pagination') or {}).get('totalPages') or 1
        page += 1
    return sorted(watched)


def _get_sync_lock(user_id):
    with _sync_locks_guard:
        return _sync_locks.setdefault(user_id, Lock())


def sync_watched_status(user_id=None):
    user_id = _resolve_user_id(user_id)
    from utils.tracking_service import get_tracking_provider
    token = get_user_watchlo_token(user_id)
    if get_tracking_provider(user_id) != 'watchlo' or not token:
        return []

    with _get_sync_lock(user_id):
        watched = _fetch_watched_movies(user_id)
        # Disconnecting or switching accounts during the download makes it obsolete.
        if watched is None or get_user_watchlo_token(user_id) != token:
            return get_local_watched_movies(user_id)
        path = _watched_path(user_id)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        write_cache(path, watched)
        return watched


def get_watchlo_movie_url(tmdb_id, user_id=None):
    """Find the movie page. Watchlo adds the title if it does not have it yet."""
    payload = make_watchlo_request('POST', 'media/resolve', user_id, json={
        'mediaType': 'movie', 'tmdbId': tmdb_id,
    })
    watchlo_id = ((payload or {}).get('media') or {}).get('id')
    return f'{WATCHLO_URL}/movies/{watchlo_id}' if watchlo_id else None
