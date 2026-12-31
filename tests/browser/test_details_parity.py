"""Verify credits, filmography, details and request checks with a simulated library."""
import os
from pathlib import Path
import sys

import pytest

expect = pytest.importorskip("playwright.sync_api").expect
ROOT = Path(__file__).resolve().parents[2]


def capture(page, label):
    directory = os.getenv('MOVIE_ROULETTE_CAPTURES')
    if directory:
        Path(directory).mkdir(parents=True, exist_ok=True)
        page.evaluate('document.fonts.ready')
        page.screenshot(path=Path(directory) / (label + '.png'), animations='disabled')


def test_crew_list_searches_merged_jobs_and_keeps_primary_credits_first(page):
    crew = [
        dict(name='Jess Hill', id=11, department='Directing', job='First Assistant Director'),
        dict(name='Kai Dale', id=12, department='Directing', job='Second Assistant Director'),
        dict(name='Alex Lane', id=17, department='Directing', job='Director'),
        dict(name='Jess Hill', id=11, department='Directing', job='Script Supervisor'),
        dict(name='Robin Peak', id=20, department='Writing', job='Story'),
        dict(name='Finn Vale', id=21, department='Writing', job='Characters'),
        dict(name='Lee Lake', id=22, department='Writing', job='Screenplay'),
    ]
    page.route('**/api/library/movie/*', lambda route: route.fulfill(json=dict(credits=dict(crew=crew))))
    page.goto('/?id=2')
    rows = page.locator('#credits dd')
    expect(rows.nth(0).locator('button')).to_have_text(['Alex Lane', 'Jess Hill', '+1'])
    expect(rows.nth(1).locator('button')).to_have_text(['Lee Lake', 'Robin Peak', '+1'])
    page.get_by_role('button', name='View all directors').click()
    page.get_by_role('searchbox', name='Search names or roles').fill('supervisor')
    expect(page.locator('dialog .movie-row strong')).to_have_text(['Jess Hill'])
    expect(page.locator('dialog .card-sub')).to_have_text('First Assistant Director, Script Supervisor')
    page.get_by_role('dialog', name='Directors').get_by_role('button', name='Close').click()
    page.get_by_role('button', name='View all writers').click()
    page.get_by_role('searchbox', name='Search names or roles').fill('characters')
    page.locator('dialog .movie-row').click()
    expect(page.get_by_role('combobox', name='Role')).to_have_value('writer')


@pytest.mark.parametrize('width', [320, 390, 1407])
def test_movie_details_restore_backdrop_director_and_five_cast_members(page, width):
    page.set_viewport_size(dict(width=width, height=844))
    cast = ['Dana Vale', 'Morgan Frost', 'Jules Lake', 'Kit Rivers', 'Drew Bell', 'Terry Summit']
    credits = dict(
        cast=[dict(id=i, name=name, character='Hiker ' + str(i)) for i, name in enumerate(cast, 1)],
        crew=[dict(id=11, name='Jess Hill', department='Directing', job='First Assistant Director'),
              dict(id=17, name='Alex Lane', department='Directing', job='Director')],
    )
    page.route('**/api/library/movie/1', lambda route: route.fulfill(json=dict(
        title='Aurora', release_date='2021-02-18', runtime=103, certification='PG', vote_average=8.1,
        genres=[dict(name='Adventure'), dict(name='Drama')], backdrop_path='/fixture.webp', credits=credits,
        overview='When the sun disappears for a month, six hikers set out to capture the northern lights.',
    )))
    page.route('https://image.tmdb.org/**', lambda route: route.fulfill(path=ROOT / 'static/images/projector.webp'))
    page.goto('/?id=2')
    page.locator('#collectionButton').click()
    page.locator('dialog .movie-row').first.click()
    details = page.locator('dialog .film-detail')
    expect(details.locator('.credits dt')).to_have_text(['Director', 'Cast'])
    expect(details.locator('.credits button:not(.extra)')).to_have_text(['Alex Lane'] + cast[:5])
    expect(details.locator('.detail-backdrop')).to_be_visible()
    page.wait_for_function("() => document.querySelector('.detail-backdrop')?.naturalWidth > 0")
    expect(details).to_contain_text('Trakt 79%')
    assert details.evaluate('e => e.scrollWidth <= e.clientWidth + 1')
    capture(page, 'movie-detail-' + str(width))
    details.get_by_role('button', name='View all cast').click()
    page.get_by_role('searchbox', name='Search names or characters').fill('Hiker 6')
    expect(page.locator('dialog .row-list .movie-row strong')).to_have_text([cast[-1]])
    expect(page.locator('dialog .row-list .avatar .fa-user')).to_be_visible()
    capture(page, 'cast-without-photos-' + str(width))
    page.get_by_role('dialog', name='Cast').get_by_role('button', name='Close').click()
    details.get_by_role('button', name='Alex Lane').click()
    expect(page.get_by_role('searchbox', name='Search filmography')).to_be_visible()
    page.keyboard.press('Escape')
    expect(details).to_be_visible()


def test_person_metadata_and_live_filter_counts_use_unique_movies(page, movies):
    cinema = sys.modules['routes.cinema']
    movies[0]['emby_internal_id'] = 'web-101'
    cinema.current_library().tracking_user = 'fixture'
    cinema.get_local_watched_movies = lambda user: [2, 5]
    crew = [dict(id=i, title=name, department='Directing', job='Director')
            for i, name in [(1, 'Aurora'), (2, 'Beacon'), (4, 'Déjà Vu'), (5, 'Evergreen')]]
    crew += [dict(crew[0], job='Script Supervisor'), dict(id=8, title='Television', media_type='tv')]
    cinema.tmdb_service.get_person_details_with_credits = lambda key: dict(
        id=key, name='Alex Lane', biography='A filmmaker.', known_for_department='Directing',
        imdb_id='nm00171', credits=dict(crew=crew),
    )
    page.goto('/?id=2')
    with page.expect_response('**/api/library/person/17') as response:
        page.get_by_role('button', name='Alex Lane').click()
    assert response.value.json()['credits']['crew'][0]['web_id'] == 'web-101'
    panel = page.locator('dialog.filmography')
    expect(panel.locator('.card-title')).to_have_count(4)
    availability = panel.get_by_role('combobox', name='Availability')
    status = panel.get_by_role('combobox', name='Watch status')
    expect(availability.locator('[value="owned"]')).to_have_attribute('label', 'In library (3)')
    # Seen in the library or on the tracker both count as watched, so there is one choice for it.
    expect(status.locator('option')).to_have_text(['Any status', 'Watched', 'Unwatched'])
    expect(status.locator('[value="watched"]')).to_have_attribute('label', 'Watched (3)')
    availability.select_option('owned')
    expect(status.locator('[value="watched"]')).to_have_attribute('label', 'Watched (2)')
    status.select_option('watched')
    expect(availability.locator('[value="missing"]')).to_have_attribute('label', 'Outside library (1)')
    expect(panel.locator('.card-title')).to_have_text(['Beacon', 'Déjà Vu'])
    status.select_option('all')
    panel.get_by_role('searchbox', name='Search filmography').fill('supervisor')
    expect(panel.locator('.card-title')).to_have_text(['Aurora'])
    expect(panel.locator('.poster-card .card-sub')).to_have_text('Director, Script Supervisor')
    about = panel.get_by_role('button', name='About Alex Lane')
    expect(about.locator('.fa-user')).to_be_visible()
    expect(panel.locator('.poster-card .art-fallback img')).to_have_attribute('src', '/static/icons/icon-mark.svg')
    capture(page, 'filmography-without-photo')
    about.click()
    expect(page.locator('.detail-layout .highlight')).to_have_text('Directing')
    expect(page.locator('.person-profile .art-fallback .fa-user')).to_be_visible()
    expect(page.locator('.person-profile .art-fallback img')).to_have_count(0)
    capture(page, 'profile-without-photo')
    expect(page.get_by_role('link', name='IMDb')).to_have_attribute('href', 'https://www.imdb.com/name/nm00171')


@pytest.mark.parametrize('service', ['seerr', 'ombi'])
def test_filmography_checks_visible_requests_before_enabling_submission(page, service):
    lookups, pending, submitted = [], [], []
    films = [dict(id=i, title='Film ' + str(i), job='Director', department='Directing') for i in range(5, 50)]
    films[0]['library_id'] = '1'
    page.route('**/api/requests/status', lambda route: route.fulfill(json=dict(available=True, service=service)))
    page.route('**/api/library/person/17', lambda route: route.fulfill(json=dict(
        id=17, name='Alex Lane', credits=dict(crew=films))))

    def check(route):
        key = int(route.request.url.split('/')[-1])
        lookups.append(key)
        if key == 6:
            pending.append(route)
        elif key == 8 and lookups.count(key) == 1:
            route.fulfill(status=503, json={'error': 'Busy'})
        else:
            route.fulfill(json={'mediaInfo': {'status': 5 if key == 7 else 1}})

    def submit(route):
        submitted.append(route.request.post_data_json['movie_id'])
        route.fulfill(json={'success': True})

    page.route('**/api/requests/media/*', check)
    page.route('**/api/request_movie', submit)
    page.set_viewport_size(dict(width=1407, height=906))
    page.goto('/?id=2')
    with page.expect_request('**/api/requests/media/6'):
        page.get_by_role('button', name='Alex Lane').click()
    panel = page.locator('dialog.filmography')
    expect(panel.locator('[data-request="6"]')).to_be_disabled()
    expect(panel.locator('[data-request="7"]')).to_have_text('Available')
    expect(panel.locator('[data-request="8"]')).to_have_text('Check again')
    assert 5 not in lookups and 30 not in lookups and 46 not in lookups
    pending.pop().fulfill(json={'mediaInfo': {'status': 3}})
    expect(panel.locator('[data-request="6"]')).to_have_text('Requested')
    expect(panel.locator('[data-request="6"]')).to_be_disabled()
    panel.locator('[data-request="8"]').click()
    expect(panel.locator('[data-request="8"]')).to_have_text('Request')
    assert not submitted
    panel.locator('[data-request="8"]').click()
    expect(panel.locator('[data-request="8"]')).to_have_text('Requested')
    assert submitted == [8]
    panel.get_by_role('searchbox', name='Search filmography').fill('Film 46')
    expect(panel.locator('[data-request="46"]')).to_have_text('Request')
    panel.get_by_role('searchbox', name='Search filmography').fill('')
    expect(panel.locator('[data-request="8"]')).to_have_text('Requested')
    assert lookups.count(6) == 1 and lookups.count(7) == 1 and lookups.count(8) == 2
