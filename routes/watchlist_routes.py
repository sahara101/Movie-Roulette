from flask import Blueprint, current_app, g, jsonify
import logging
from pathlib import Path
from utils.auth.manager import auth_manager
from utils.settings import settings

logger = logging.getLogger(__name__)
watchlist_bp = Blueprint('watchlist_bp', __name__)


def _get_requester_plex_token():
    """
    Plex token whose friends and watchlist represent the logged-in user.
    Local admin and managed users have no plex.tv token of their own, so they fall back to the server owner's.
    """
    internal_username = (g.user or {}).get('internal_username', '')
    user_token = auth_manager.db.users.get(internal_username, {}).get('plex_token')
    return user_token or settings.get('plex', {}).get('token', '')


def _fetch_plex_friends(token):
    """Return the id and username of each Plex friend of the token's owner."""
    import requests as _req
    resp = _req.post(
        'https://community.plex.tv/api',
        json={'query': 'query { allFriendsV2 { user { id username } } }'},
        headers={'X-Plex-Token': token, 'Content-Type': 'application/json'},
        timeout=10
    )
    resp.raise_for_status()
    friends = (resp.json().get('data') or {}).get('allFriendsV2')
    if friends is None:
        raise ValueError('Plex returned no friend list')
    return [friend['user'] for friend in friends]


@watchlist_bp.route('/api/plex/app_users')
@auth_manager.require_auth
def get_plex_app_users():
    """Legacy endpoint — kept for backward compatibility."""
    admin_token = settings.get('plex', {}).get('token', '')
    if not admin_token:
        return jsonify({'users': []})
    try:
        users = [{'username': friend['id'], 'display_name': friend['username']}
                 for friend in _fetch_plex_friends(admin_token)]
        return jsonify({'users': users})
    except Exception as e:
        logger.error("Failed to fetch Plex friends: %s", e)
        return jsonify({'users': []})


def library_partners():
    """
    Everyone else with an account here whose Plex library is indexed, keyed by cache folder.
    Accounts decide who is listed, so a folder left behind by a deleted account never counts.
    """
    shared = current_app.config.get('GLOBAL_CACHE_MANAGER')
    if not shared:
        return {}
    viewer = (g.user or {}).get('internal_username', '')
    accounts = auth_manager.db.get_users()
    managed = auth_manager.db.get_all_managed_users()
    # A local admin, or an install without logins, already sees the server owner's history.
    views_as_owner = viewer not in managed and accounts.get(viewer, {}).get('service_type') != 'plex'
    candidates = {}
    for account, record in accounts.items():
        if record.get('service_type') != 'plex' or (views_as_owner and record.get('is_plex_owner')):
            continue
        name = account[len('plex_'):] if account.startswith('plex_') else account
        candidates[f'plex_{name}'] = (name, account, record.get('is_plex_owner'))
    for account, record in managed.items():
        candidates[f"plex_managed_{record.get('plex_user_id')}"] = (account, account, False)

    root = Path(shared.all_movies_cache_path).resolve().parent / 'user_data'
    managers = current_app.config.get('user_cache_managers') or {}
    people = {}
    for folder, (name, account, is_owner) in candidates.items():
        path = root / folder / 'plex_all_movies.json'
        if account == viewer or path.resolve() != path or not path.is_file():
            continue
        service = getattr(managers.get(account), 'plex_service', None)
        if service and not is_owner and service._managed_user_server is None:
            # Plex refused this profile, so its index holds the owner's history instead.
            logger.warning("Watch Together: skipping a profile that Plex does not let us read")
            continue
        people[folder] = {'name': name, 'account': account, 'path': path}
    return people


@watchlist_bp.route('/api/plex/watch_partners')
@auth_manager.require_auth
def get_watch_partners():
    """
    List the people who can join: Plex friends (their watchlist) and app users (their watch history).
    A missing id means that source is not available for that person.
    """
    viewer = (g.user or {}).get('internal_username', '')
    partners = {
        folder: {'display_name': person['name'], 'library_id': folder, 'watchlist_id': None}
        for folder, person in library_partners().items()
    }
    friends_unavailable = False
    token = _get_requester_plex_token()
    if token:
        try:
            for friend in _fetch_plex_friends(token):
                name = friend['username']
                if not name or viewer == f'plex_{name}':
                    continue
                # Only an app user who signs in with Plex is the same person. A managed profile can share the name.
                entry = partners.setdefault(f'plex_{name}', {'display_name': name, 'library_id': None})
                entry['watchlist_id'] = friend['id']
        except Exception as e:
            logger.error("watch_partners: failed to fetch Plex friends: %s", type(e).__name__)
            friends_unavailable = True
    return jsonify({
        'partners': sorted(partners.values(), key=lambda entry: entry['display_name'].casefold()),
        'friends_unavailable': friends_unavailable,
    })
