import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from flask import Flask
from utils.collection_service import CollectionService
from utils.tmdb_service import TMDBService, tmdb_service


class FakeCacheManager:
    def __init__(self, cache_path, build_cache=True):
        self.all_movies_cache_path = str(cache_path)
        self.build_cache = build_cache
        self.build_calls = []

    def cache_all_plex_movies(self, synchronous=False):
        self.build_calls.append(synchronous)
        if self.build_cache:
            with open(self.all_movies_cache_path, 'w') as cache_file:
                cache_file.write('[]')


class CollectionCacheTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.cache_path = Path(self.temp_dir.name) / 'plex_all_movies.json'

    def test_builds_missing_cache(self):
        cache_manager = FakeCacheManager(self.cache_path)

        CollectionService._ensure_plex_all_movies_cache(cache_manager)

        self.assertEqual(cache_manager.build_calls, [True])

    def test_reuses_existing_cache(self):
        self.cache_path.write_text('[]')
        cache_manager = FakeCacheManager(self.cache_path)

        CollectionService._ensure_plex_all_movies_cache(cache_manager)

        self.assertEqual(cache_manager.build_calls, [])

    def test_requires_cache_manager(self):
        for cache_manager in (
            None,
            SimpleNamespace(all_movies_cache_path=None),
        ):
            with self.subTest(cache_manager=cache_manager):
                with self.assertRaises(RuntimeError):
                    CollectionService._ensure_plex_all_movies_cache(cache_manager)

    def test_fails_when_build_does_not_write(self):
        cache_manager = FakeCacheManager(self.cache_path, build_cache=False)

        with self.assertRaisesRegex(RuntimeError, 'could not be built'):
            CollectionService._ensure_plex_all_movies_cache(cache_manager)


class CollectionStatusTests(unittest.TestCase):
    def test_returns_complete_collection_in_release_order(self):
        service = CollectionService()
        parts = [
            {'id': 1, 'title': 'First', 'release_date': '2020-01-01'},
            {'id': 2, 'title': 'Current', 'release_date': '2021-01-01'},
            {'id': 3, 'title': 'Later', 'release_date': '2022-01-01'},
        ]
        library_movies = [
            {'tmdb_id': 1, 'watched': True},
            {'tmdb_id': 2, 'watched': False},
        ]

        with patch(
            'utils.collection_service.tmdb_service.get_movie_details',
            return_value={
                'belongs_to_collection': {
                    'id': 99,
                    'name': 'Example Collection',
                    'poster_path': '/collection.jpg',
                }
            },
        ), patch.object(
            service,
            'get_collection_info',
            return_value={'parts': parts},
        ), patch.object(
            service,
            '_is_movie_in_plex',
            side_effect=lambda movie_id: movie_id in {1, 2},
        ), patch.object(
            service,
            'get_all_movies',
            return_value=library_movies,
        ) as all_movies_mock, patch.object(
            service,
            'check_request_status',
            side_effect=lambda movie_id: movie_id == 3,
        ) as request_mock, patch(
            'utils.collection_service.get_local_watched_movies',
            return_value=[3],
        ), patch(
            'utils.collection_service.get_tracking_provider',
            return_value='simkl',
        ):
            result = service.check_collection_status(2, 'plex')

        self.assertEqual(
            [movie['id'] for movie in result['collection_movies']],
            [1, 2, 3],
        )
        self.assertEqual(
            [movie['relation'] for movie in result['collection_movies']],
            ['previous', 'current', 'later'],
        )
        self.assertEqual([movie['id'] for movie in result['previous_movies']], [1])
        self.assertEqual([movie['id'] for movie in result['other_movies']], [3])
        self.assertTrue(result['collection_movies'][0]['is_watched'])
        self.assertTrue(result['collection_movies'][2]['is_watched_on_tracker'])
        self.assertFalse(result['collection_movies'][2]['is_watched_on_trakt'])
        self.assertTrue(result['collection_movies'][2]['is_requested'])
        self.assertEqual(result['current_movie_id'], 2)
        self.assertEqual(result['tracking_provider'], 'simkl')
        self.assertEqual(result['tracking_provider_label'], 'Simkl')
        all_movies_mock.assert_called_once_with()
        request_mock.assert_called_once_with(3)


class CollectionRefreshTests(unittest.TestCase):
    def test_scheduled_refresh_leaves_snapshot_available_and_preserves_pending_requests(self):
        app = Flask(__name__)
        service = CollectionService()
        original = {'library_cache_scope': 'all', 'tracking_provider_in_cache': 'simkl',
                    'collections': [{'id': 42, 'movies': [{'id': 3}]}]}
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / 'collections.json')
            service._write_cache(path, original)

            def collect(library, user_id, previous, progress):
                self.assertEqual(previous, original)
                progress(0, 'movies', 4, 1000)
                self.assertEqual(service.refresh_status()['completed'], 4)
                progress(35, 'movies', 500, 1000)
                self.assertEqual(service.refresh_status()['progress'], 35)
                self.assertEqual(service.current_snapshot(None, 'plex', 'simkl'), original)
                self.assertIsNone(service.current_snapshot(None, 'plex', 'trakt'))
                service.mark_movie_requested(3)
                return previous

            with patch.object(service, '_get_cache_path', return_value=path), \
                    patch.object(service, '_load_library', return_value={}), \
                    patch.object(service, '_collect', side_effect=collect):
                service.update_collections_cache(app, 'plex')
                self.assertIsNone(service.refresh_status())
                current = service.current_snapshot(None, 'plex', 'simkl')
                self.assertTrue(current['collections'][0]['movies'][0]['is_requested'])

    def test_only_one_queued_job_per_viewer_and_server(self):
        app, socket = Flask(__name__), Mock()
        service = CollectionService(socketio=socket)
        with tempfile.TemporaryDirectory() as folder:
            def path(user=None, service_name=None):
                return str(Path(folder) / f'{user["internal_username"]}-{service_name}.json')
            viewer = {'internal_username': 'one'}
            other = {'internal_username': 'two'}
            with patch.object(service, '_get_cache_path', side_effect=path), \
                    patch.object(service, '_load_library', return_value={'1': False}), \
                    patch('utils.collection_service.get_tracking_provider', return_value='none'), \
                    patch('utils.collection_service.is_tracking_enabled', return_value=False), \
                    patch.object(service, 'get_movie_collection', return_value=None):
                for expected in [True, False]:
                    self.assertIs(service.build_collections_cache(
                        app, 'plex', user=viewer, sid='one', background=True), expected)
                socket.start_background_task.assert_called_once()
                self.assertEqual(service.refresh_status(viewer, 'plex')['phase'], 'preparing')
                self.assertIsNone(service.refresh_status(other, 'plex'))
                self.assertIsNone(service.refresh_status(viewer, 'emby'))
                run, *args = socket.start_background_task.call_args.args
                run(*args)
                self.assertIsNone(service.refresh_status(viewer, 'plex'))
                self.assertEqual(service.current_snapshot(viewer, 'plex', 'none')['collections'], [])
                events = [call.args[1] for call in socket.emit.call_args_list
                          if call.args[0] == 'collections_cache_progress']
                self.assertEqual(events[-1]['progress'], 100)
                self.assertTrue(all(event['service'] == 'plex' for event in events))

    def test_task_creation_failure_releases_slot(self):
        service = CollectionService(socketio=Mock())
        service.socketio.start_background_task.side_effect = RuntimeError('No worker')
        with patch.object(service, '_get_cache_path', return_value='unused.json'):
            with self.assertRaisesRegex(RuntimeError, 'No worker'):
                service.build_collections_cache(Flask(__name__), 'plex', background=True)
            self.assertFalse(service.is_cache_building())

    def test_legacy_or_incomplete_caches_respect_provider_and_plex_scope(self):
        service = CollectionService()
        legacy = {'collections': [], 'trakt_enabled_in_cache': True}
        with patch.object(service, 'get_collections_from_cache', return_value=legacy):
            self.assertIsNone(service.current_snapshot(None, 'plex', 'trakt'))
            self.assertEqual(service.current_snapshot(None, 'emby', 'trakt'), legacy)
            self.assertIsNone(service.current_snapshot(None, 'emby', 'simkl'))
            legacy['library_cache_scope'] = 'all'
            self.assertEqual(service.current_snapshot(None, 'plex', 'trakt'), legacy)

    def test_only_successful_movie_memberships_are_cached(self):
        tmdb = TMDBService()
        with patch.object(tmdb, '_make_request', side_effect=[
                None, {'belongs_to_collection': None}, {'belongs_to_collection': {'id': 42}},
        ]) as lookup:
            self.assertIsNone(tmdb.get_collection_membership('1'))
            self.assertIs(tmdb.get_collection_membership('1'), False)
            self.assertIs(tmdb.get_collection_membership('1'), False)
            self.assertEqual(tmdb.get_collection_membership('2'), 42)
            self.assertEqual(tmdb.get_collection_membership('2'), 42)
            self.assertEqual(lookup.call_count, 3)
            self.assertTrue(all('params' not in call.kwargs for call in lookup.call_args_list))

    def test_outage_does_not_replace_cache_and_manual_retry_recovers(self):
        app = Flask(__name__)
        service = CollectionService()
        original = {'collections': [{'id': 9, 'name': 'Original', 'movies': [{'id': 1}]}]}
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / 'collections.json')
            service._write_cache(path, original)
            with patch.object(service, '_get_cache_path', return_value=path), \
                    patch.object(service, '_load_library', return_value={'1': False}), \
                    patch('utils.collection_service.get_tracking_provider', return_value='none'), \
                    patch('utils.collection_service.is_tracking_enabled', return_value=False), \
                    patch.object(tmdb_service, 'get_collection_membership', side_effect=[None, False]):
                with self.assertRaises(RuntimeError):
                    service.build_collections_cache(app, 'plex', tracking_user_id='viewer')
                self.assertEqual(service.get_collections_from_cache(path=path), original)
                self.assertTrue(service.recent_failure())
                self.assertFalse(service.is_cache_building())
                service.build_collections_cache(app, 'plex', tracking_user_id='viewer')
                self.assertFalse(service.recent_failure())
                self.assertEqual(service.get_collections_from_cache(path=path)['collections'], [])


if __name__ == '__main__':
    unittest.main()
