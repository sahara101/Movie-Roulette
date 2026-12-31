import logging
import os
from threading import Lock

from flask import Blueprint, current_app, has_request_context, jsonify, request, session

from utils.auth import auth_manager
from utils.ombi_service import get_media_status as ombi_get_media_status, get_ombi_csrf_token, request_movie as ombi_request_movie
from utils.request_client import client_for
from utils.request_history import recent, record
from utils.seerr_service import get_media_status as seerr_get_media_status, get_seerr_csrf_token, request_movie as seerr_request_movie
from utils.settings import settings
from utils.tmdb_service import tmdb_service

request_bp = Blueprint("request_bp", __name__)
logger = logging.getLogger(__name__)
_pending = set()
_guard = Lock()


def get_request_service(current_service=None):
    """Apply the media-server override, global preference, then an enabled fallback."""
    if current_service is None and has_request_context():
        current_service = session.get("current_service")
        if not current_service:
            from movie_selector import get_available_service
            current_service = get_available_service()
    preferences = settings.get("request_services", {})
    choices = (preferences.get(f"{current_service}_override"), preferences.get("default"), "seerr", "ombi")
    return next((name for name in choices if client_for(name)), None)


def _history_db():
    return current_app.config.get("REQUEST_HISTORY_DB", "/app/data/request_history.sqlite3")


@request_bp.get("/api/requests/recent")
@auth_manager.require_auth
def recent_requests():
    from routes.library_routes import current_library, LibraryUnavailable
    try:
        library = current_library()
        if request.headers.get("X-Library-Scope", library.scope[:16]) != library.scope[:16]:
            return jsonify(error="The active library changed. Refresh and try again."), 409
        return jsonify(movies=recent(_history_db(), library.scope))
    except LibraryUnavailable:
        return jsonify(error="This library is unavailable."), 503
    except Exception as error:
        logger.warning("Cannot load recent requests (%s)", type(error).__name__)
        return jsonify(error="Couldn’t load recent requests."), 503


@request_bp.route('/api/requests/status')
@auth_manager.require_auth
def get_request_status():
    """Check if any request service is available and properly configured"""
    seerr_settings = settings.get('seerr', {})
    ombi_settings = settings.get('ombi', {})

    has_seerr_env = bool(os.getenv('SEERR_URL') and os.getenv('SEERR_API_KEY'))
    has_ombi_env = bool(os.getenv('OMBI_URL') and os.getenv('OMBI_API_KEY'))

    service = get_request_service()

    return jsonify({
        "available": bool(service),
        "service": service,
        "seerr_enabled": bool(seerr_settings.get('enabled', False) or has_seerr_env),
        "ombi_enabled": bool(ombi_settings.get('enabled', False) or has_ombi_env)
    })

@request_bp.route('/api/search_person', methods=['GET'])
@auth_manager.require_auth
def search_person_route():
    """Endpoint to search for a person by name."""
    name = request.args.get('name')
    if not name or len(name) > 160:
        return jsonify({"error": "Name parameter is required"}), 400
    person = tmdb_service.search_person(name)
    if person:
        return jsonify(person), 200
    else:
        return jsonify({"error": "Person not found"}), 404

@request_bp.route('/api/movies_by_person', methods=['GET'])
@auth_manager.require_auth
def movies_by_person_route():
    """Endpoint to fetch person details and their movies from TMDb."""
    person_id = request.args.get('person_id')
    if not person_id or not person_id.isdecimal() or len(person_id) > 12:
        return jsonify({"error": "person_id parameter is required"}), 400
    person_data = tmdb_service.get_person_details_with_credits(person_id)
    if person_data is not None:
        return jsonify(person_data), 200
    else:
        return jsonify({"error": "Failed to fetch person details and credits"}), 500

@request_bp.route('/api/get_request_csrf', methods=['GET'])
@auth_manager.require_auth
def get_request_csrf():
    """Endpoint to get CSRF token from appropriate service."""
    service = get_request_service()
    if not service:
        return jsonify({'error': 'No request service available or enabled'}), 404

    token = None
    if service == 'seerr':
        token = get_seerr_csrf_token()
    else:
        token = get_ombi_csrf_token()

    if token:
        session[f'{service}_csrf_token'] = token
        return jsonify({'token': token}), 200
    else:
        return jsonify({'message': 'CSRF token not available. Requests will be made without CSRF.'}), 200

@request_bp.route('/api/request_movie', methods=['POST'])
@auth_manager.require_auth
def request_movie_route():
    """Endpoint to request a movie via appropriate service."""
    service = get_request_service()
    if not service:
        return jsonify({"error": "No request service available or enabled"}), 404

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="Expected a movie request."), 400
    movie_id = str(data.get("movie_id", ""))
    if not movie_id.isascii() or not movie_id.isdecimal() or len(movie_id) > 12 or int(movie_id) < 1:
        return jsonify(error="A positive TMDb movie ID is required."), 400
    movie_id = int(movie_id)
    if "scope" in data or request.headers.get("X-Library-Scope"):
        from routes.cinema import check_scope
        failure = check_scope()
        if failure:
            return failure
    if data.get("service", service) != service:
        return jsonify(error="The request service changed. Refresh and try again."), 409
    # Do not forward the Flask-WTF page token to an external provider.
    provider_token = session.get(f"{service}_csrf_token")
    if provider_token != request.headers.get("X-CSRF-Token"):
        provider_token = None
    key = (service, movie_id)
    with _guard:
        if key in _pending:
            return jsonify(error="A request for this movie is already in progress."), 409
        _pending.add(key)
    try:
        send = seerr_request_movie if service == "seerr" else ombi_request_movie
        result = send(movie_id, provider_token)
        if result:
            try:
                from routes.library_routes import current_library
                record(_history_db(), current_library().scope, movie_id, service, data)
            except Exception as error:
                # The upstream request succeeded even if local history is read-only.
                logger.warning("Cannot save the recent request (%s)", type(error).__name__)
            return jsonify(result)
        return jsonify(error=f"{service.title()} didn’t accept the request. Check the movie status and try again."), 502
    finally:
        with _guard:
            _pending.discard(key)


@request_bp.route('/api/requests/media/<int:tmdb_id>')
@auth_manager.require_auth
def get_media_status_route(tmdb_id):
    """Check media status in appropriate service"""
    service = get_request_service()
    if not service:
        return jsonify({"error": "No request service available or enabled"}), 404

    if service == 'seerr':
        result = seerr_get_media_status(tmdb_id)
    else:
        result = ombi_get_media_status(tmdb_id)

    if result:
        return jsonify(result), 200
    return jsonify({"error": "Failed to get media status"}), 500
