import logging
import os
import json
from dataclasses import dataclass, field
from tempfile import NamedTemporaryFile
from threading import RLock

from flask import g, has_app_context, has_request_context, session
from time import monotonic
from datetime import datetime
from utils.tmdb_service import tmdb_service
from utils.tracking_service import (
    PROVIDER_LABELS,
    get_current_user_id,
    get_local_watched_movies,
    get_tracking_provider,
    get_watched_movies as get_tracking_watched_movies,
    is_tracking_enabled,
)
from utils.settings import settings

logger = logging.getLogger(__name__)


@dataclass
class _CollectionRefresh:
    pending_requests: set = field(default_factory=set)
    status: dict = field(default_factory=lambda: {'progress': 0, 'phase': 'preparing'})


class CollectionService:
    """Service to handle movie collection related operations"""

    # The app's Socket.IO service and request providers use separate instances.
    # Track refreshes by cache path so they can exchange pending request IDs.
    _cache_lock = RLock()
    _refreshing = {}

    def __init__(self, app=None, socketio=None):
        self.app = app
        self.cache = {}
        self._failures = {}
        self.socketio = socketio

    @property
    def cache_building(self):
        with self._cache_lock:
            return bool(self._refreshing)

    def is_cache_building(self, user=None, service_name=None):
        return self.refresh_status(user, service_name) is not None

    def refresh_status(self, user=None, service_name=None):
        """Progress for this viewer and server, including jobs started before the page opened."""
        path = self._get_cache_path(user=user, service_name=service_name)
        with self._cache_lock:
            refresh = self._refreshing.get(os.path.abspath(path))
            return dict(refresh.status) if refresh else None

    def recent_failure(self, user=None, service_name=None):
        """Avoid starting a new scan on every poll after a failed build."""
        path = os.path.abspath(self._get_cache_path(user=user, service_name=service_name))
        with self._cache_lock:
            if self._failures.get(path, 0) > monotonic():
                return True
            self._failures.pop(path, None)
            return False

    @staticmethod
    def _active_service():
        if has_app_context() and g.get('collection_media_service'):
            return g.collection_media_service
        if has_request_context():
            return session.get('current_service') or 'plex'
        return 'plex'

    def _get_cache_path(self, user=None, service_name=None):
        """Get the cache path for a specific user and service, ensuring it's in a user-specific directory."""
        from utils.auth import auth_manager
        base_dir = '/app/data'
        
        service_prefix = service_name or self._active_service()
        if service_prefix not in ('plex', 'jellyfin', 'emby'):
            raise ValueError('Unknown collections media service')
        cache_filename = f'{service_prefix}_collections_cache.json'

        is_admin = user and user.get('is_admin')
        auth_disabled = not auth_manager.auth_enabled

        if user and user.get('internal_username') and not is_admin and not auth_disabled:
            username = user['internal_username']
            user_dir_name = "".join(c for c in username if c.isalnum() or c in ('_', '-')).rstrip()
            user_data_dir = os.path.join(base_dir, 'user_data', user_dir_name)
            
            try:
                os.makedirs(user_data_dir, exist_ok=True)
                return os.path.join(user_data_dir, cache_filename)
            except OSError as e:
                logger.error(f"Failed to create user directory {user_data_dir}: {e}. Falling back to base data directory.")
                return os.path.join(base_dir, f'{service_prefix}_collections_cache_{user_dir_name}.json')

        return os.path.join(base_dir, cache_filename)

    def get_collection_info(self, collection_id):
        """Get detailed information about a movie collection by ID"""
        return tmdb_service.get_collection_details(collection_id)

    def get_movie_collection(self, tmdb_id):
        """
        Check if a movie belongs to a collection and return collection info

        Args:
            tmdb_id: The TMDb ID of the movie

        Returns:
            dict: Collection information if the movie is part of a collection, None otherwise
        """
        if not tmdb_id:
            return None

        collection_id = tmdb_service.get_collection_membership(tmdb_id)
        if collection_id is None:
            raise RuntimeError("Could not retrieve movie memberships from TMDb")
        if not collection_id:
            return None
        details = self.get_collection_info(collection_id)
        if not details or not isinstance(details.get('parts'), list):
            raise RuntimeError("Could not retrieve a collection from TMDb")
        return details

    def get_previous_movies_in_collection(self, tmdb_id):
        """
        Get list of movies that come before the given movie in a collection

        Args:
            tmdb_id: The TMDb ID of the movie

        Returns:
            list: List of previous movies in the collection
        """
        movie_details = tmdb_service.get_movie_details(tmdb_id)
        if not movie_details or not movie_details.get('belongs_to_collection'):
            return []

        collection_id = movie_details['belongs_to_collection']['id']
        collection = self.get_collection_info(collection_id)
        if not collection or 'parts' not in collection:
            return []

        today = datetime.now().strftime('%Y-%m-%d')

        parts = sorted(
            collection['parts'],
            key=lambda x: x.get('release_date') or '9999-99-99'
        )

        current_movie_index = next(
            (i for i, part in enumerate(parts) if str(part['id']) == str(tmdb_id)),
            -1
        )

        if current_movie_index <= 0:
            return []

        return [
            part for part in parts[:current_movie_index]
            if part.get('release_date') and part.get('release_date', '9999-99-99') <= today
        ]

    def check_request_status(self, tmdb_id):
        """Check if a movie has been requested in the appropriate request service for the current media service"""
        try:
            from routes.request_routes import get_request_service

            # Resolve the same per-server override as the request endpoint once
            # per Flask context, including background builds without a session.
            current_service = self._active_service()
            if has_app_context():
                services = g.setdefault('collection_request_services', {})
                if current_service not in services:
                    services[current_service] = get_request_service(current_service)
                request_service = services[current_service]
            else:
                request_service = get_request_service(current_service)

            if request_service == 'seerr':
                from utils.seerr_service import get_media_status
                media = (get_media_status(tmdb_id) or {}).get('mediaInfo') or {}
                return media.get('status') in (2, 3, 4, 5)
            if request_service == 'ombi':
                from utils.ombi_service import get_media_status, get_user_requests
                # Ombi's media lookup fetches the entire request list. Index it
                # once rather than downloading that list per missing movie.
                if has_app_context():
                    if 'collection_ombi_ids' not in g:
                        requests = get_user_requests()
                        g.collection_ombi_ids = {
                            str(item.get('theMovieDbId')) for item in requests or []
                        }
                    return str(tmdb_id) in g.collection_ombi_ids
                media = (get_media_status(tmdb_id) or {}).get('mediaInfo') or {}
                return bool(media.get('requested'))
        except Exception as exc:
            logger.warning("Could not check request status for movie %s: %s", tmdb_id, exc)
        return False

    def is_request_service_active(self):
        """Check if any request service is configured and enabled."""
        request_config = settings.get('request_services', {})
        seerr_enabled = settings.get('seerr', {}).get('enabled', False)
        ombi_enabled = settings.get('ombi', {}).get('enabled', False)

        if any(s in ['seerr', 'ombi'] for s in request_config.values()):
            return True

        if seerr_enabled or ombi_enabled:
            return True

        if any(os.getenv(f'{provider}_URL') and os.getenv(f'{provider}_API_KEY')
               for provider in ('SEERR', 'OMBI')):
            return True

        return False

    def check_collection_status(self, tmdb_id, current_service):
        """
        Check the status of a movie collection, including previous movies

        Args:
            tmdb_id: The TMDb ID of the movie
            current_service: The current media service (plex, jellyfin, emby)

        Returns:
            dict: Collection status information
        """
        found_future_unowned_unrequested = False
        movie_details = tmdb_service.get_movie_details(tmdb_id)
        if not movie_details or not movie_details.get('belongs_to_collection'):
            return {
                'is_in_collection': False,
                'previous_movies': []
            }

        collection_name = movie_details['belongs_to_collection']['name']
        collection_id = movie_details['belongs_to_collection']['id']
        collection = self.get_collection_info(collection_id)

        if not collection or 'parts' not in collection:
            return {
                'is_in_collection': True,
                'collection_name': collection_name,
                'collection_id': collection_id,
                'previous_movies': []
            }

        today = datetime.now().strftime('%Y-%m-%d')

        parts = sorted(
            collection['parts'],
            key=lambda x: x.get('release_date') or '9999-99-99'
        )

        current_movie_index = next(
            (i for i, part in enumerate(parts) if str(part['id']) == str(tmdb_id)),
            -1
        )

        previous_movies = [
            part for part in parts[:max(0, current_movie_index)]
            if part.get('release_date') and part.get('release_date', '9999-99-99') <= today
        ]

        previous_movie_ids = {int(movie['id']) for movie in previous_movies}
        library = self._library_index(self.get_all_movies())
        tracking_provider = get_tracking_provider()
        tracking_watched_ids = {str(mid) for mid in get_local_watched_movies()}
        result_movies = []
        result_previous = []
        result_other = []

        for movie in parts:
            # Use this user's complete library once, never a global file per part.
            movie_id = int(movie['id'])
            in_library = str(movie_id) in library
            is_watched_in_library = library.get(str(movie_id), False)
            is_watched_tracker = str(movie_id) in tracking_watched_ids
            is_requested = self.check_request_status(movie['id']) if not in_library else False

            if movie_id == int(tmdb_id):
                relation = 'current'
            elif movie_id in previous_movie_ids:
                relation = 'previous'
            else:
                relation = 'later'

            result_movie = {
                'id': movie['id'],
                'title': movie['title'],
                'release_date': movie.get('release_date', ''),
                'poster_path': movie.get('poster_path', ''),
                'in_library': in_library,
                'is_watched': is_watched_in_library,
                'is_watched_on_tracker': is_watched_tracker,
                'is_watched_on_trakt': is_watched_tracker and tracking_provider == 'trakt',
                'is_requested': is_requested,
                'relation': relation,
            }
            result_movies.append(result_movie)

            if relation == 'previous':
                result_previous.append(result_movie)
            elif relation == 'later':
                result_other.append(result_movie)

            if relation == 'later' and not found_future_unowned_unrequested:
                movie_release_date_str = movie.get('release_date')
                if movie_release_date_str:
                    try:
                        movie_release_date = datetime.strptime(movie_release_date_str, '%Y-%m-%d').date()
                        if movie_release_date > datetime.now().date() and not in_library and not is_requested:
                            found_future_unowned_unrequested = True
                    except ValueError:
                        logger.warning(f"Could not parse release_date '{movie_release_date_str}' for movie {movie['id']}")


        final_result = {
            'is_in_collection': True,
            'collection_name': collection_name,
            'collection_id': collection_id,
            'collection_poster': movie_details['belongs_to_collection'].get('poster_path', ''),
            'previous_movies': result_previous,
            'other_movies': result_other,
            'collection_movies': result_movies,
            'current_movie_id': int(tmdb_id),
            'has_future_unowned_unrequested_movie': found_future_unowned_unrequested,
            'tracking_provider': tracking_provider,
            'tracking_provider_label': PROVIDER_LABELS[tracking_provider]
        }
        return final_result

    def _is_movie_in_plex(self, tmdb_id):
        """Check if a movie exists in the Plex library"""
        try:
            cache_path = '/app/data/plex_all_movies.json'
            if os.path.exists(cache_path):
                with open(cache_path, 'r') as f:
                    all_movies = json.load(f)
                return any(str(m.get('tmdb_id')) == str(tmdb_id) for m in all_movies) 
        except Exception as e:
            logger.error(f"Error checking Plex library for movie {tmdb_id}: {e}")
        return False

    def _is_movie_in_jellyfin(self, tmdb_id):
        """Check if a movie exists in the Jellyfin library"""
        try:
            cache_path = '/app/data/jellyfin_all_movies.json'
            if os.path.exists(cache_path):
                with open(cache_path, 'r') as f:
                    all_movies = json.load(f)
                return any(str(m.get('tmdb_id')) == str(tmdb_id) for m in all_movies)
        except Exception as e:
            logger.error(f"Error checking Jellyfin library for movie {tmdb_id}: {e}")
        return False

    def _is_movie_in_emby(self, tmdb_id):
        """Check if a movie exists in the Emby library"""
        try:
            cache_path = '/app/data/emby_all_movies.json'
            if os.path.exists(cache_path):
                with open(cache_path, 'r') as f:
                    all_movies = json.load(f)
                return any(str(m.get('tmdb_id')) == str(tmdb_id) for m in all_movies)
        except Exception as e:
            logger.error(f"Error checking Emby library for movie {tmdb_id}: {e}")
        return False

    def _is_movie_watched(self, tmdb_id, all_movies):
        """Check if a movie is marked as watched in the media service"""
        try:
            for movie in all_movies:
                if str(movie.get('tmdb_id')) == str(tmdb_id):
                    return movie.get('watched', False)
        except Exception as e:
            logger.error(f"Error checking watched status for movie {tmdb_id}: {e}")
        return False

    @staticmethod
    def _library_index(all_movies):
        # Multiple editions of the same TMDb film share watched progress.
        index = {}
        for movie in all_movies or []:
            if movie.get('tmdb_id'):
                key = str(movie['tmdb_id'])
                index[key] = index.get(key, False) or bool(movie.get('watched'))
        return index

    def get_all_movies(self):
        return self._viewer_movies(g.media_service, self._active_service(), g.get('user'))

    @staticmethod
    def _ensure_plex_all_movies_cache(cache_manager):
        """Ensure collection status checks use the complete Plex library."""
        if cache_manager is None:
            raise RuntimeError("Cannot build the Plex collections cache without a cache manager")

        cache_path = getattr(cache_manager, 'all_movies_cache_path', None)
        if not cache_path:
            raise RuntimeError("The Plex all-movies cache path is not configured")

        if os.path.exists(cache_path) and os.path.getsize(cache_path) > 0:
            return

        logger.info("Plex all-movies cache is missing. Building it before the collections cache.")
        cache_manager.cache_all_plex_movies(synchronous=True)

        if not os.path.exists(cache_path) or os.path.getsize(cache_path) <= 0:
            raise RuntimeError("The Plex all-movies cache could not be built")

    def get_collections_from_cache(self, user=None, path=None, service_name=None):
        """Treat incomplete/invalid legacy writes as misses so the API can rebuild."""
        cache_path = path or self._get_cache_path(user=user, service_name=service_name)
        try:
            with open(cache_path, encoding='utf-8') as cache_file:
                data = json.load(cache_file)
        except FileNotFoundError:
            return None
        except (ValueError, UnicodeError):
            logger.warning("Cannot read collection cache at %s. Rebuilding.", cache_path)
            return None

        if not isinstance(data, dict) or not isinstance(data.get('collections'), list):
            return None
        for collection in data['collections']:
            if not isinstance(collection, dict) or not collection.get('id'):
                return None
            if not isinstance(collection.get('movies'), list) or any(
                not isinstance(movie, dict) or not movie.get('id') for movie in collection['movies']
            ):
                return None
        return data

    def current_snapshot(self, user, service_name, provider):
        """A compatible snapshot stays readable until a refresh atomically replaces it."""
        data = self.get_collections_from_cache(user=user, service_name=service_name)
        if data is None or (service_name == 'plex' and data.get('library_cache_scope') != 'all'):
            return None
        cached_provider = data.get('tracking_provider_in_cache')
        if cached_provider is None:
            cached_provider = 'trakt' if data.get('trakt_enabled_in_cache') else 'none'
        return data if cached_provider == provider else None

    @staticmethod
    def _write_cache(path, data):
        directory = os.path.dirname(os.path.abspath(path))
        os.makedirs(directory, exist_ok=True)
        with NamedTemporaryFile(mode='w', encoding='utf-8', dir=directory, delete=False) as tmp:
            try:
                json.dump(data, tmp, ensure_ascii=False)
                tmp.close()
                os.replace(tmp.name, path)
            except Exception:
                tmp.close()
                os.unlink(tmp.name)
                raise

    @staticmethod
    def _apply_requests(data, requested_ids):
        changed = False
        for collection in data['collections']:
            for movie in collection['movies']:
                if str(movie['id']) in requested_ids and not movie.get('in_library'):
                    movie.update(is_requested=True, status='Requested')
                    changed = True
        return changed

    def mark_movie_requested(self, movie_id, user=None, service_name=None):
        """Persist a successful Seerr/Ombi request, even during a refresh."""
        path = os.path.abspath(self._get_cache_path(user=user, service_name=service_name))
        with self._cache_lock:
            if path in self._refreshing:
                self._refreshing[path].pending_requests.add(str(movie_id))
            data = self.get_collections_from_cache(path=path)
            if data and self._apply_requests(data, {str(movie_id)}):
                self._write_cache(path, data)

    @staticmethod
    def _viewer_movies(service, service_name, user):
        """Use the selected viewer's media account for watched and library status."""
        if not user or user.get('is_admin') or service_name == 'plex':
            return service.get_all_movies('all')
        if user.get('service_type') != service_name:
            raise RuntimeError("The selected media service does not match the viewer")

        from utils.auth import auth_manager
        profile = auth_manager.db.get_user(user['internal_username']) or {}
        if service_name == 'jellyfin':
            user_id, token = profile.get('jellyfin_user_id'), profile.get('jellyfin_token')
            if user_id and token:
                return service.get_all_movies('all', user_id=user_id, api_key=token)
        if service_name == 'emby':
            from utils.emby_service import EmbyService
            user_id, token = profile.get('service_user_id'), profile.get('service_token')
            if user_id and token:
                viewer = EmbyService(url=service.server_url, user_id=user_id, api_key=token,
                                     start_updater=False)
                return viewer.get_all_movies('all')
        raise RuntimeError("The viewer's media account is unavailable")

    def _load_library(self, app, current_service, cache_manager, user):
        from movie_selector import plex, jellyfin, emby

        g.collection_media_service = current_service
        g.user = user
        g.media_service = {'plex': plex, 'jellyfin': jellyfin, 'emby': emby}[current_service]
        if current_service == 'plex':
            if not cache_manager and user:
                from utils.cache_manager import CacheManager
                cache_manager = CacheManager.get_user_cache_manager(
                    plex, self.socketio, app, username=user.get('internal_username'),
                    service_type='plex', plex_user_id=user.get('plex_user_id') or user.get('id'),
                    user_type=user.get('user_type', 'plex')
                )
            if user and not user.get('is_admin') and (
                getattr(cache_manager, 'username', None) != user.get('internal_username')
            ):
                raise RuntimeError("The viewer's Plex cache is unavailable")
            self._ensure_plex_all_movies_cache(cache_manager)
            g.cache_manager = cache_manager
            g.media_service = getattr(cache_manager, 'plex_service', None) or plex
        if not g.media_service:
            raise RuntimeError("The media service is unavailable")
        return self._library_index(self.get_all_movies())

    def _collection_movies(self, collection, library, watched_ids, tracking_enabled):
        parts = collection.get('parts') or collection.get('movies') or []
        if parts and all(
            library.get(str(part['id'])) or str(part['id']) in watched_ids for part in parts
        ):
            return None

        movies = []
        for part in parts:
            movie_id = str(part['id'])
            in_library = movie_id in library
            watched = library.get(movie_id, False) or movie_id in watched_ids
            requested = not in_library and self.check_request_status(movie_id)
            if in_library:
                status = 'Watched' if watched else 'In Library'
            elif requested:
                status = 'Requested'
            elif watched:
                status = 'Watched'
            else:
                status = 'unwatched' if tracking_enabled else 'request'

            # TMDb collection parts usually include the poster, date and overview.
            # Only ask for a separate movie record when a field is missing.
            details = {}
            if 'parts' in collection and not all(
                part.get(field) for field in ('poster_path', 'release_date', 'overview')
            ):
                details = tmdb_service.get_movie_details(part['id']) or {}
            movies.append({
                'id': part['id'],
                'title': part.get('title') or details.get('title') or 'Untitled',
                'poster_path': part.get('poster_path') or details.get('poster_path'),
                'release_date': part.get('release_date') or details.get('release_date'),
                'overview': part.get('overview') or details.get('overview') or '',
                'in_library': in_library,
                'is_requested': requested,
                'is_watched': watched,
                'is_watched_on_tracker': movie_id in watched_ids,
                'status': status,
            })
        return movies

    def _collect(self, library, user_id, previous, progress):
        provider = get_tracking_provider(user_id)
        enabled = is_tracking_enabled(user_id)
        # A tracker change requires rediscovery, including tracker-only franchises.
        incremental = (
            previous and previous.get('tracking_provider_in_cache') == provider
            and previous.get('library_cache_scope') == 'all'
        )
        watched_ids = set()
        if enabled:
            progress(0, 'tracking')
            get_watched = get_local_watched_movies if incremental else get_tracking_watched_movies
            watched_ids = {str(mid) for mid in get_watched(user_id) or [] if mid}

        collections = {}
        known_ids = set()
        if incremental:
            for collection in previous['collections']:
                collections[collection['id']] = collection
                known_ids.update(str(movie['id']) for movie in collection['movies'])

        to_scan = list(library)
        to_scan.extend(sorted(watched_ids.difference(library)))
        progress(0, 'movies', 0, len(to_scan))
        for index, movie_id in enumerate(to_scan):
            # One successful franchise lookup supplies all its parts. Avoid
            # repeating it for every edition, sequel and tracker entry.
            if movie_id not in known_ids:
                collection = self.get_movie_collection(movie_id)
                if collection and collection.get('id') and 'parts' in collection:
                    collections[collection['id']] = collection
                    known_ids.update(str(part['id']) for part in collection.get('parts') or [])
            progress((index + 1) * 70 // len(to_scan), 'movies', index + 1, len(to_scan))

        result = []
        progress(70, 'collections', 0, len(collections))
        for index, collection in enumerate(collections.values()):
            movies = self._collection_movies(collection, library, watched_ids, enabled)
            if movies is not None:
                result.append({
                    'id': collection['id'],
                    'name': collection['name'],
                    'poster_path': collection.get('poster_path'),
                    'overview': collection.get('overview'),
                    'movies': movies,
                })
            progress(70 + (index + 1) * 29 // len(collections), 'collections', index + 1, len(collections))
        return {
            'collections': result,
            'tracking_provider_in_cache': provider,
            'trakt_enabled_in_cache': provider == 'trakt' and enabled,
            'library_cache_scope': 'all',
        }

    def _refresh(self, app, current_service, cache_manager, user, path, sid, user_id, incremental,
                 background=False):
        path = os.path.abspath(path or self._get_cache_path(user=user, service_name=current_service))
        with self._cache_lock:
            if path in self._refreshing:
                return False
            self._failures.pop(path, None)
            refresh = self._refreshing[path] = _CollectionRefresh()

        # Reserve the slot before scheduling. Other tabs can join immediately,
        # even when the background worker has not been given CPU time yet.
        args = (app, current_service, cache_manager, user, path, sid, user_id, incremental, refresh)
        if background:
            try:
                self.socketio.start_background_task(self._run_refresh, *args)
            except Exception:
                with self._cache_lock:
                    if self._refreshing.get(path) is refresh:
                        self._refreshing.pop(path)
                raise
        else:
            self._run_refresh(*args)
        return True

    def _run_refresh(self, app, current_service, cache_manager, user, path, sid, user_id,
                     incremental, refresh):
        last_progress = None

        def progress(value, phase, completed=0, total=0):
            nonlocal last_progress
            status = {'progress': value, 'phase': phase, 'completed': completed, 'total': total}
            with self._cache_lock:
                refresh.status = status
            if self.socketio and not incremental and (phase, value) != last_progress:
                last_progress = (phase, value)
                self.socketio.emit('collections_cache_progress', dict(status, service=current_service), room=sid)

        try:
            with app.app_context():
                progress(0, 'preparing')
                library = self._load_library(app, current_service, cache_manager, user)
                previous = self.get_collections_from_cache(path=path) if incremental else None
                data = self._collect(library, user_id, previous, progress)
                progress(99, 'saving')
                with self._cache_lock:
                    if refresh.pending_requests:
                        self._apply_requests(data, refresh.pending_requests)
                    self._write_cache(path, data)
                progress(100, 'complete')
        except Exception:
            with self._cache_lock:
                self._failures[path] = monotonic() + 30
            logger.exception("Could not refresh %s collections", current_service)
            if self.socketio and not incremental:
                self.socketio.emit('collections_cache_error', {'service': current_service}, room=sid)
            raise
        finally:
            with self._cache_lock:
                self._refreshing.pop(path, None)
        if self.socketio and not incremental:
            self.socketio.emit('collections_cache_complete', {'service': current_service}, room=sid)

    def build_collections_cache(self, app, current_service, cache_manager=None, user=None,
                                path=None, sid=None, tracking_user_id=None, trakt_user_id=None, background=False):
        """Build the complete cache, preserving the legacy tracker argument."""
        user_id = tracking_user_id if tracking_user_id is not None else trakt_user_id
        if user_id is None:
            user_id = user['internal_username'] if user else get_current_user_id()
        return self._refresh(app, current_service, cache_manager, user, path, sid, user_id, False,
                             background=background)

    def update_collections_cache(self, app, current_service, cache_manager=None, user=None):
        """Refresh watched and request status and discover newly added franchises."""
        path = self._get_cache_path(user=user, service_name=current_service)
        if os.path.exists(path):
            user_id = user['internal_username'] if user else get_current_user_id()
            self._refresh(app, current_service, cache_manager, user, path, None, user_id, True)


collection_service = CollectionService()
