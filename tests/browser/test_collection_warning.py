"""Collection warning on a pick, independent of the full Collections cache."""
import os
from pathlib import Path

import pytest

expect = pytest.importorskip("playwright.sync_api").expect


def capture(page, label):
    output = os.getenv('MOVIE_ROULETTE_CAPTURES')
    if output:
        Path(output).mkdir(exist_ok=True, parents=True)
        page.evaluate("document.fonts.ready")
        page.screenshot(path=Path(output) / (label + '.png'), animations='disabled')


@pytest.mark.parametrize("width", [320, 390, 1407])
def test_badge_and_previous_playback(page, movies, width):
    # Keep the long synopsis at 320px to check the warning without scrolling.
    if width > 320:
        movies[1]['description'] = (
            'A signal from an abandoned weather station draws two sisters back '
            'to the mountain where their father disappeared.'
        )
    page.set_viewport_size(dict(width=width, height=844 if width < 400 else 906))
    page.goto('/?id=2')
    warning = page.locator('#collectionButton')
    expect(warning).to_be_visible()
    # Aurora is earlier and unseen, Evergreen is missing. The in-library sequel is not a warning.
    expect(warning.locator('.badge')).to_have_text('2')
    expect(warning).to_contain_text('1 earlier unwatched movie')
    expect(warning).to_contain_text('1 more missing')
    expect(page.locator('#collectionLink')).to_be_hidden()
    rect = warning.bounding_box()
    assert rect['y'] + rect['height'] <= page.locator('.synopsis').bounding_box()['y']
    assert rect['y'] + rect['height'] < page.viewport_size['height'] - 65
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    capture(page, 'warning-' + str(width))
    warning.click()
    dialog = page.get_by_role('dialog', name='Mountain series')
    expect(dialog.locator('[aria-current=true]')).to_contain_text('Beacon')
    previous = dialog.get_by_role('button', name='Watch previous movie')
    expect(previous).to_have_attribute('title', 'Aurora')
    expect(dialog.get_by_role('link', name='Set up requests')).to_be_visible()
    assert dialog.evaluate('e => e.scrollWidth <= e.clientWidth + 1')
    capture(page, 'warning-open-' + str(width))
    previous.click()
    player = page.get_by_role('dialog', name='Watch on a device')
    expect(player).to_contain_text('Aurora')
    with page.expect_response('**/play_movie/tv') as played:
        player.get_by_role('button', name='Den player').click()
    assert played.value.ok
    assert played.value.request.post_data_json['movie_id'] == '1'


@pytest.mark.parametrize("provider,label", [('simkl', 'SIMKL'), ('trakt', 'Trakt')])
def test_tracked_and_local_views_do_not_warn(page, options, provider, label):
    options.update(tracking_provider=provider, tracking_enabled=True)
    parts = [
        dict(id=1, title='Aurora', released=True, library_id='1', watched=True),
        dict(id=6, title='Valley', released=True, watched=True, tracking_watched=True),
        dict(id=2, title='Beacon', released=True, library_id='2'),
        dict(id=7, title='Summit', tracking_watched=True, watched=True),
    ]
    page.route('**/api/library/collection/*', lambda route: route.fulfill(json=dict(name='Series', parts=parts)))
    page.goto('/?id=2')
    expect(page.locator('#collectionLink')).to_be_visible()
    expect(page.locator('#collectionButton')).to_be_hidden()
    page.locator('#collectionLink').click()
    dialog = page.get_by_role('dialog', name='Series')
    expect(dialog).to_contain_text('Watched on ' + label)
    expect(dialog.locator('#watch_collection_movie, #request_collection_movies')).to_have_count(0)
    dialog.get_by_role('button', name='Dismiss').click()
    expect(dialog).to_have_count(0)


def test_missing_later_film_still_warns_and_already_requested_is_excluded(page):
    sent = []
    parts = [
        dict(id=1, title='Aurora', released=True, library_id='1', watched=True),
        dict(id=2, title='Beacon', released=True, library_id='2'),
        dict(id=5, title='Evergreen', released=True),
        dict(id=6, title='Valley', released=False),
    ]
    page.route('**/api/library/collection/*', lambda route: route.fulfill(json=dict(name='Series', parts=parts)))
    page.route('**/api/requests/status', lambda route: route.fulfill(json=dict(service='ombi', available=True)))
    page.route('**/api/requests/media/*', lambda route: route.fulfill(json={
        'mediaInfo': {'status': 3 if route.request.url.endswith('/6') else 1},
    }))

    def submit(route):
        sent.append(route.request.post_data_json)
        route.fulfill(json={'success': True})

    page.route('**/api/request_movie', submit)
    page.goto('/?id=2')
    warning = page.locator('#collectionButton')
    expect(warning.locator('.badge')).to_have_text('2')
    expect(warning).to_contain_text('2 movies missing from your library')
    warning.click()
    dialog = page.get_by_role('dialog', name='Series')
    expect(dialog.locator('#watch_collection_movie')).to_have_count(0)
    expect(dialog.locator('[data-request="6"]')).to_have_text('Requested')
    dialog.get_by_role('button', name='Request missing movie (1)').click()
    confirm = page.get_by_role('dialog', name='Request 1 movie?')
    expect(confirm.locator('.copy')).to_have_text('Evergreen')
    assert not sent
    confirm.get_by_role('button', name='Request with Ombi').click()
    expect(dialog.get_by_role('status')).to_have_text('1 request sent')
    assert [(item['movie_id'], item['service']) for item in sent] == [(5, 'ombi')]


def test_missing_earlier_movie_is_counted_once_and_stale_warning_is_cleared(page):
    parts = [dict(id=5, title='Evergreen', released=True), dict(id=2, title='Beacon', library_id='2')]
    page.route('**/api/library/collection/*', lambda route: route.fulfill(json=dict(name='Series', parts=parts)))
    page.goto('/?id=2')
    expect(page.locator('#collectionButton .badge')).to_have_text('1')
    page.route('**/api/library/movie/*', lambda route: route.fulfill(json={'credits': {}}))
    with page.expect_response('**/api/library/movie/*'):
        page.locator('#btn_next_movie').click()
    expect(page.locator('#collectionButton')).to_be_hidden()
    expect(page.locator('#collectionLink')).to_be_hidden()


def test_retry_collection_lookup_keeps_pick_available(page):
    page.route('**/api/library/collection/*', lambda route: route.fulfill(status=503, json={'error': 'Busy'}), times=1)
    page.goto('/?id=2')
    expect(page.locator('#collectionLink')).to_contain_text('Try again')
    expect(page.locator('#btn_watch')).to_be_enabled()
    page.locator('#collectionLink').click()
    expect(page.get_by_role('dialog', name='Mountain series')).to_be_visible()
    page.keyboard.press('Escape')
    expect(page.locator('#collectionButton .badge')).to_have_text('2')
    expect(page.locator('#collectionButton')).to_be_focused()


def test_late_collection_response_cannot_restore_an_old_warning(page):
    # Simulate a response that has already reached the client when it shuffles.
    page.add_init_script("""const realFetch = window.fetch;
        window.fetch = async (...args) => {
            const response = await realFetch(...args);
            if (String(args[0]).includes('/api/library/collection/')) {
                const body = await response.text();
                return new Promise(resolve => {
                    window.finishCollection = () => resolve(new Response(body, {
                        headers: {'Content-Type': 'application/json'}
                    }));
                });
            }
            return response;
        };
    """)
    page.goto('/?id=2')
    page.wait_for_function("() => typeof window.finishCollection === 'function'")
    page.route('**/api/library/movie/*', lambda route: route.fulfill(json={'credits': {}}))
    with page.expect_response('**/api/library/movie/*'):
        page.locator('#btn_next_movie').click()
    expect(page.locator('#title')).not_to_have_text('Beacon')
    page.evaluate('() => { window.finishCollection(); return new Promise(requestAnimationFrame); }')
    expect(page.locator('#collectionButton')).to_be_hidden()
    expect(page.locator('#collectionLink')).to_be_hidden()


def test_long_collection_name_and_disabled_playback(page, options):
    options.update(use_watch_button=False, can_configure=False)
    page.set_viewport_size(dict(width=320, height=680))
    name = 'Mountain' * 24
    parts = [
        dict(id=1, title='Aurora', library_id='1', released=True),
        dict(id=2, title='Beacon', library_id='2', released=True),
        dict(id=5, title='Evergreen', released=True),
    ]
    page.route('**/api/library/collection/*', lambda route: route.fulfill(json=dict(name=name, parts=parts)))
    page.goto('/?id=2')
    warning = page.locator('#collectionButton')
    expect(warning).to_contain_text(name)
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    warning.click()
    dialog = page.get_by_role('dialog', name=name)
    expect(dialog.get_by_role('button', name='Dismiss')).to_be_visible()
    expect(dialog.locator('#watch_collection_movie, [href="/settings#requests"]')).to_have_count(0)
    assert dialog.evaluate('e => e.scrollWidth <= e.clientWidth + 1')
