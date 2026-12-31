import logging
from datetime import datetime, timedelta

from utils.settings import settings
from utils.poster_view import get_poster_proxy_url, get_backdrop_proxy_url, get_current_timezone

logger = logging.getLogger(__name__)


def get_now_playing(user_data, app):
    """Main entry point. Returns a dict with now-playing info, or None."""
    try:
        if _is_admin_or_global(user_data):
            return _get_owner_session(app)
        return _get_user_session(user_data, app)
    except Exception as e:
        logger.error(f"Error in get_now_playing: {e}", exc_info=True)
        return None


def _is_admin_or_global(user_data):
    """Return True if global (no auth) or local admin."""
    if user_data is None:
        return True
    return user_data.get('service_type', 'local') == 'local'


def _get_owner_session(app):
    """Branch A: fetch primary owner's active movie session across all services."""
    plex_service = app.config.get('PLEX_SERVICE')
    jellyfin_service = app.config.get('JELLYFIN_SERVICE')
    emby_service = app.config.get('EMBY_SERVICE')

    if plex_service:
        result = _get_plex_owner_session(plex_service)
        if result:
            return result

    if jellyfin_service:
        result = _get_jellyfin_owner_session(jellyfin_service)
        if result:
            return result

    if emby_service:
        result = _get_emby_owner_session(emby_service)
        if result:
            return result

    return None


def _get_user_session(user_data, app):
    """Branch B: fetch the logged-in service user's own session."""
    service_type = user_data.get('service_type', 'local')
    internal_username = user_data.get('username', '')

    media_username = _strip_service_prefix(internal_username, service_type)

    plex_service = app.config.get('PLEX_SERVICE')
    jellyfin_service = app.config.get('JELLYFIN_SERVICE')
    emby_service = app.config.get('EMBY_SERVICE')

    if service_type in ('plex', 'plex_managed') and plex_service:
        return _find_plex_session_by_username(plex_service, media_username)

    if service_type == 'jellyfin' and jellyfin_service:
        return _find_jellyfin_session_by_username(jellyfin_service, media_username)

    if service_type == 'emby' and emby_service:
        return _find_emby_session_by_username(emby_service, media_username)

    return None


def _strip_service_prefix(internal_username, service_type):
    """Strip the service prefix from an internal username.

    E.g. 'jellyfin_alice' -> 'alice', 'plex_john' -> 'john'.
    For plex_managed users, the username may or may not have a prefix.
    """
    prefix_map = {
        'plex': 'plex_',
        'plex_managed': 'plex_managed_',
        'jellyfin': 'jellyfin_',
        'emby': 'emby_',
    }
    prefix = prefix_map.get(service_type, '')
    if prefix and internal_username.startswith(prefix):
        return internal_username[len(prefix):]
    return internal_username


def _compute_status(position_seconds, total_seconds, is_paused):
    """Compute playback status from position, duration and pause state."""
    if is_paused:
        return 'PAUSED'
    if total_seconds > 0 and position_seconds > 0 and (position_seconds / total_seconds) >= 0.90:
        return 'ENDING'
    return 'PLAYING'


def _parse_imdb_id(imdb_url):
    """Extract tt-ID from a full IMDb URL."""
    if imdb_url and '/title/' in imdb_url:
        return imdb_url.split('/title/')[-1].strip('/')
    return ''


def _runtime_seconds(movie):
    return (movie.get('duration_hours') or 0) * 3600 + (movie.get('duration_minutes') or 0) * 60


def _build_response(movie_data, service, position_seconds, total_seconds, is_paused, username):
    """Build the standard response dict from movie_data and playback state."""
    tz = get_current_timezone()
    start_time = (datetime.now(tz) - timedelta(seconds=position_seconds)).isoformat()
    status = _compute_status(position_seconds, total_seconds, is_paused)

    return {
        'active': True,
        'status': status,
        'title': movie_data.get('title', ''),
        'year': movie_data.get('year', ''),
        'poster': get_poster_proxy_url(movie_data.get('poster', ''), service),
        'service': service,
        'start_time': start_time,
        'total_seconds': int(total_seconds),
        'position_seconds': int(position_seconds),
        'username': username,
        'tmdb_id': movie_data.get('tmdb_id', ''),
        'imdb_id': _parse_imdb_id(movie_data.get('imdb_url', '')),
        'poster_proxy': get_poster_proxy_url(movie_data.get('poster', ''), service),
        'backdrop_proxy': get_backdrop_proxy_url(movie_data.get('background', ''), service),
    }

def _get_plex_owner_info(plex_service):
    """Keep the identity with this connection so a server switch drops the cache."""
    server = plex_service.plex
    cached = getattr(plex_service, '_playing_owner', None)
    if cached and cached[0] is server:
        return cached[1]
    try:
        account = server.myPlexAccount()
        info = (account.username, str(account.id) if account.id else None)
        if any(info):
            plex_service._playing_owner = (server, info)
        return info
    except Exception:
        logger.warning("Could not fetch Plex owner information")
        return None, None


def is_plex_owner_session(plex_service, account_id, username):
    """PlexAPI uses local user 1 for the owner, even with a different cloud ID."""
    if str(account_id) == '1':
        return True
    owner_name, owner_id = _get_plex_owner_info(plex_service)
    if account_id and owner_id:
        return str(account_id) == owner_id
    return bool(owner_name and username and username.casefold() == owner_name.casefold())


def _get_plex_session_account_id(session):
    """Extract the User id attribute from a Plex session's XML element.

    In Plex, each <Video> session carries a <User id="…" title="…"/> child.
    The server can return a local owner ID or an account ID.
    """
    try:
        user_elem = session._data.find('User')
        if user_elem is not None:
            return user_elem.get('id')
    except Exception:
        pass
    return None


def _get_plex_owner_session(plex_service):
    """Find an active movie belonging to the configured Plex owner."""
    try:
        for session in plex_service.plex.sessions():
            if session.type != 'movie':
                continue
            username = session.usernames[0] if session.usernames else None
            if is_plex_owner_session(plex_service, _get_plex_session_account_id(session), username):
                return _build_plex_response(plex_service, session)
        return None
    except Exception as e:
        logger.error("Error fetching Plex owner session: %s", e, exc_info=True)
        return None


def _find_plex_session_by_username(plex_service, media_username):
    """Find a Plex session by media server username."""
    try:
        sessions = plex_service.plex.sessions()
        for s in sessions:
            if s.type != 'movie':
                continue
            session_user = s.usernames[0] if s.usernames else None
            if session_user and session_user.lower() == media_username.lower():
                return _build_plex_response(plex_service, s)
        return None
    except Exception as e:
        logger.error(f"Error fetching Plex session for user {media_username}: {e}", exc_info=True)
        return None


def _build_plex_response(plex_service, session):
    """Build a response dict from a Plex session object."""
    try:
        username = session.usernames[0] if session.usernames else ''
        position_ms = getattr(session, 'viewOffset', 0) or 0
        duration_ms = getattr(session, 'duration', 0) or 0
        position_seconds = position_ms / 1000
        total_seconds = duration_ms / 1000
        player_state = getattr(getattr(session, 'player', None), 'state', 'playing') or 'playing'
        is_paused = player_state == 'paused'

        movie_data = plex_service.get_movie_by_id(session.ratingKey)
        # A rewatch can be absent from the unwatched cache. Use the matched
        # session if the lookup fails or finds a different title by TMDb ID.
        if not movie_data or str(movie_data.get('id', session.ratingKey)) != str(session.ratingKey):
            movie_data = {'title': session.title, 'poster': getattr(session, 'thumb', '')}
        if not total_seconds:
            total_seconds = _runtime_seconds(movie_data)
        return _build_response(movie_data, 'plex', position_seconds, total_seconds, is_paused, username)
    except Exception as e:
        logger.error(f"Error building Plex response: {e}", exc_info=True)
        return None

def _get_jellyfin_owner_session(jellyfin_service):
    """Find the Jellyfin session belonging to the configured admin user."""
    try:
        sessions = jellyfin_service.get_active_sessions()
        movie_sessions = [
            s for s in sessions
            if (s.get('NowPlayingItem') or {}).get('Type') == 'Movie'
        ]
        if not movie_sessions:
            return None

        jellyfin_user_id = settings.get('jellyfin', {}).get('user_id', '')
        if not jellyfin_user_id:
            logger.warning("Jellyfin user_id not configured; no session returned for admin/global view")
            return None

        for s in movie_sessions:
            if s.get('UserId') == jellyfin_user_id:
                return _build_jellyfin_emby_response(jellyfin_service, s, 'jellyfin')

        logger.info("Jellyfin primary user (ID=%s) has no active movie session", jellyfin_user_id)
        return None
    except Exception as e:
        logger.error(f"Error fetching Jellyfin owner session: {e}", exc_info=True)
        return None


def _find_jellyfin_session_by_username(jellyfin_service, media_username):
    """Find a Jellyfin session by media server username."""
    try:
        sessions = jellyfin_service.get_active_sessions()
        for s in sessions:
            if (s.get('NowPlayingItem') or {}).get('Type') != 'Movie':
                continue
            if s.get('UserName', '').lower() == media_username.lower():
                return _build_jellyfin_emby_response(jellyfin_service, s, 'jellyfin')
        return None
    except Exception as e:
        logger.error(f"Error fetching Jellyfin session for user {media_username}: {e}", exc_info=True)
        return None

def _get_emby_owner_session(emby_service):
    """Find the Emby session belonging to the configured admin user."""
    try:
        sessions = emby_service.get_active_sessions()
        movie_sessions = [
            s for s in sessions
            if (s.get('NowPlayingItem') or {}).get('Type') == 'Movie'
        ]
        if not movie_sessions:
            return None

        emby_user_id = settings.get('emby', {}).get('user_id', '')
        if not emby_user_id:
            logger.warning("Emby user_id not configured; no session returned for admin/global view")
            return None

        for s in movie_sessions:
            if s.get('UserId') == emby_user_id:
                return _build_jellyfin_emby_response(emby_service, s, 'emby')

        logger.info("Emby primary user (ID=%s) has no active movie session", emby_user_id)
        return None
    except Exception as e:
        logger.error(f"Error fetching Emby owner session: {e}", exc_info=True)
        return None


def _find_emby_session_by_username(emby_service, media_username):
    """Find an Emby session by media server username."""
    try:
        sessions = emby_service.get_active_sessions()
        for s in sessions:
            if (s.get('NowPlayingItem') or {}).get('Type') != 'Movie':
                continue
            if s.get('UserName', '').lower() == media_username.lower():
                return _build_jellyfin_emby_response(emby_service, s, 'emby')
        return None
    except Exception as e:
        logger.error(f"Error fetching Emby session for user {media_username}: {e}", exc_info=True)
        return None

def _build_jellyfin_emby_response(service, session, service_name):
    """Build a response dict from a Jellyfin or Emby session dict."""
    try:
        username = session.get('UserName', '')
        play_state = session.get('PlayState') or {}
        position_ticks = play_state.get('PositionTicks', 0) or 0
        position_seconds = position_ticks / 10_000_000
        is_paused = play_state.get('IsPaused', False)

        now_playing = session.get('NowPlayingItem', {})
        movie_id = now_playing.get('Id')
        if not movie_id:
            return None

        movie_data = service.get_movie_by_id(movie_id) or {
            'title': now_playing.get('Name', ''), 'poster': f'/Items/{movie_id}/Images/Primary'
        }
        total_seconds = (now_playing.get('RunTimeTicks') or 0) / 10_000_000 or _runtime_seconds(movie_data)
        return _build_response(movie_data, service_name, position_seconds, total_seconds, is_paused, username)
    except Exception as e:
        logger.error(f"Error building {service_name} response: {e}", exc_info=True)
        return None
