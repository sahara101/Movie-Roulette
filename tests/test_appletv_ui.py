"""Settings dialog checks using simulated Apple TVs and a fake PIN only."""
import os
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest

pw = pytest.importorskip('playwright.sync_api')
from test_settings_ui import browser, settings, pytestmark  # noqa: E402,F401

TV = dict(name='Cinema <East>', model='Apple TV 4K (gen 3)', address='192.168.10.11',
          identifier='02:00:00:00:00:01')


def capture(page, label):
    output = os.getenv('MOVIE_ROULETTE_CAPTURES')
    if output:
        page.evaluate('document.fonts.ready')
        page.screenshot(path=Path(output) / (label + '.png'), animations='disabled')


def mock_tv(page, visible):
    calls = []

    def fixture(route):
        req = route.request
        path = unquote(urlsplit(req.url).path).removeprefix('/api/appletv/')
        body = req.post_data_json if req.method == 'POST' else None
        if body is not None:
            assert req.headers.get('x-csrftoken') == 'fixture-csrf'
        calls.append((path, body))
        if path == 'scan':
            return route.fulfill(json={'devices': [TV] if visible or body else []})
        if path.startswith('pair/'):
            return route.fulfill(json={'status': 'awaiting_pin'})
        if path == 'check_credentials':
            return route.fulfill(json={'has_credentials': True})
        return route.fulfill(json={'status': 'success'})

    page.route('**/api/appletv/**', fixture)
    return calls


@pytest.mark.parametrize('width,visible', [(320, False), (390, False), (1147, True)])
def test_pair_by_address_or_discovery(settings, width, visible):
    page = settings.page
    page.set_viewport_size(dict(width=width, height=800))
    calls = mock_tv(page, visible)
    settings.open('#clients')
    page.get_by_role('button', name='Configure Apple TV').click()
    panel = page.get_by_role('dialog')
    if visible:
        panel.get_by_role('button', name='Cinema <East>').click()
        pw.expect(panel.locator('#manual-address')).to_have_value(TV['address'])
        pw.expect(panel.locator('#manual-id')).to_have_value(TV['identifier'])
    else:
        pw.expect(panel.get_by_role('status')).to_contain_text('No Apple TVs found')
        panel.locator('#manual-address').fill(TV['address'])
    assert panel.evaluate('d => d.scrollWidth <= d.clientWidth')
    capture(page, 'apple-tv-' + str(width))
    panel.get_by_role('button', name='Start pairing').click()
    panel.locator('#appleTVPin').fill('0123')
    assert ('pair/' + TV['identifier'], {'address': TV['address']}) in calls
    assert (('scan', {'address': TV['address']}) in calls) != visible
    panel.get_by_role('button', name='Submit PIN').click()
    pw.expect(panel).to_have_count(0)
    pw.expect(page.locator('.apple-tv-current')).to_contain_text('Paired')
    assert ('pin/' + TV['identifier'], {'pin': '0123'}) in calls
    assert settings.writes == [('POST', '/api/settings/clients', {'apple_tv': {
        'id': TV['identifier'], 'address': TV['address'], 'enabled': True,
        'model': TV['model'], 'name': TV['name'],
    }})]


def test_manual_id_and_escape_cancel_without_saving(settings):
    page = settings.page
    calls = mock_tv(page, False)
    settings.open('#clients')
    page.get_by_role('button', name='Configure Apple TV').click()
    panel = page.get_by_role('dialog')
    panel.locator('#manual-id').fill('other-id')
    panel.get_by_role('button', name='Start pairing').click()
    pw.expect(panel.locator('#appleTVPin')).to_be_focused()
    with page.expect_response('**/api/appletv/cancel/other-id'):
        page.keyboard.press('Escape')
    assert ('cancel/other-id', {}) in calls and not settings.writes


def test_rejected_settings_write_does_not_claim_success(settings):
    page = settings.page
    mock_tv(page, False)
    settings.reject = True
    settings.open('#clients')
    page.get_by_role('button', name='Configure Apple TV').click()
    panel = page.get_by_role('dialog')
    panel.locator('#manual-address').fill(TV['address'])
    panel.get_by_role('button', name='Start pairing').click()
    panel.locator('#appleTVPin').fill('0123')
    panel.get_by_role('button', name='Submit PIN').click()
    pw.expect(panel.get_by_role('alert')).to_contain_text('could not be saved')
    settings.reject = False
    panel.get_by_role('button', name='Save settings').click()
    pw.expect(panel).to_have_count(0)
    assert len(settings.writes) == 2


def paired(settings):
    settings.settings['clients']['apple_tv'] = dict(
        enabled=True, id=TV['identifier'], name=TV['name'], model=TV['model'], address=TV['address'])


@pytest.mark.parametrize('cinema,width', [(True, 390), (True, 1147), (False, 1147)])
def test_rename_and_delete(settings, cinema, width):
    page = settings.page
    page.set_viewport_size(dict(width=width, height=800))
    calls = mock_tv(page, False)
    paired(settings)
    settings.open('#clients', cinema=cinema, modern=not cinema)
    label = f"{'cinema' if cinema else 'modern'}-{width}"
    pw.expect(page.locator('.apple-tv-current')).to_contain_text('Cinema <East>')
    page.get_by_role('button', name='Rename').scroll_into_view_if_needed()
    capture(page, 'apple-tv-manage-' + label)
    if cinema:
        look = 'e => [getComputedStyle(e).backgroundColor, getComputedStyle(e).borderRadius]'
        assert page.get_by_role('button', name='Rename').evaluate(look) == \
            page.get_by_role('button', name='Configure Apple TV').evaluate(look)
    page.get_by_role('button', name='Rename').click()
    panel = page.get_by_role('dialog')
    pw.expect(panel.get_by_label('Name')).to_have_value('Cinema <East>')
    capture(page, 'apple-tv-rename-' + label)
    panel.get_by_label('Name').fill('  Living room  ')
    panel.get_by_role('button', name='Save').click()
    pw.expect(panel).to_have_count(0)
    pw.expect(page.locator('.apple-tv-current')).to_contain_text('Living room')
    assert settings.writes == [('POST', '/api/settings/clients', {'apple_tv': {'name': 'Living room'}})]

    page.get_by_role('button', name='Delete').click()
    pw.expect(panel).to_contain_text('Delete Living room and its pairing?')
    capture(page, 'apple-tv-delete-' + label)
    panel.get_by_role('button', name='Cancel').click()
    pw.expect(panel).to_have_count(0)
    assert len(settings.writes) == 1 and ('forget/' + TV['identifier'], {}) not in calls
    page.get_by_role('button', name='Delete').click()
    panel.get_by_role('button', name='Delete').click()
    pw.expect(panel).to_have_count(0)
    pw.expect(page.locator('.apple-tv-current')).to_have_count(0)
    pw.expect(page.get_by_role('button', name='Delete')).to_have_count(0)
    assert ('forget/' + TV['identifier'], {}) in calls
    assert settings.writes[-1][2] == {'apple_tv': dict(id='', name='', address='', model='', enabled=False)}


def test_environment_tv_can_be_renamed_but_not_deleted(settings):
    page = settings.page
    mock_tv(page, False)
    paired(settings)
    settings.env = {'clients': {'apple_tv': {'id': True}}}
    settings.open('#clients')
    pw.expect(page.get_by_role('button', name='Rename')).to_be_visible()
    pw.expect(page.get_by_role('button', name='Delete')).to_have_count(0)
