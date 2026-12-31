"""Share what is playing with, and without, the browser's own share menu."""
from urllib.parse import parse_qs, urlsplit

import pytest

from test_now_playing_parity import ART, capture, fake_socket

expect = pytest.importorskip("playwright.sync_api").expect

PLAYING = dict(active=True, status="PLAYING", title="Aurora", year=2021, service="plex", username="Alex",
               tmdb_id=1, imdb_id="tt0000001", poster_proxy=ART, backdrop_proxy=ART,
               position_seconds=1800, total_seconds=5400)
HTTP = """
for (const name of ['clipboard', 'share', 'canShare'])
    Object.defineProperty(navigator, name, {value: undefined, configurable: true});
"""
HTTPS = """
window.shares = [];
window.answers = [];
navigator.canShare = data => data.files?.[0].type === 'image/png';
navigator.share = async data => {
    window.shares.push({text: data.text, name: data.files[0].name, size: data.files[0].size,
                        active: navigator.userActivation?.isActive ?? true});
    const error = window.answers.shift();
    if (error) throw new DOMException('', error);
};
"""


def open_card(page, options, **changes):
    options.update(show_now_watching_card=True)
    fake_socket(page)
    page.route("**/api/now_playing", lambda route: route.fulfill(json=dict(PLAYING, **changes)))
    page.goto("/")
    expect(page.locator("#now_watching_card")).to_be_visible()


@pytest.mark.parametrize("width", [390, 1407])
def test_plain_http_offers_apps_instead_of_a_silent_download(page, options, width):
    page.add_init_script(HTTP)
    page.set_viewport_size(dict(width=width, height=860))
    downloads = []
    page.on("download", lambda file: downloads.append(file))
    open_card(page, options)
    page.locator("#nw_share_btn").click()
    panel = page.locator("dialog.share-panel")
    expect(panel.locator(".share-preview img")).to_be_visible(timeout=12000)
    assert not downloads
    assert panel.evaluate("el => el.scrollWidth <= el.clientWidth")
    picture = panel.locator(".share-preview img").bounding_box()
    assert picture["width"] > 150 and 1.35 < picture["height"] / picture["width"] < 1.65
    capture(page, f"share-http-{width}")

    whatsapp = urlsplit(panel.get_by_role("link", name="WhatsApp").get_attribute("href"))
    text = parse_qs(whatsapp.query)["text"][0]
    assert "Now watching: Aurora (2021) · 33% through" in text
    assert "https://www.themoviedb.org/movie/1" in text and "https://www.imdb.com/title/tt0000001" in text
    telegram = parse_qs(urlsplit(panel.get_by_role("link", name="Telegram").get_attribute("href")).query)
    assert telegram["url"] == ["https://www.themoviedb.org/movie/1"]
    expect(panel.get_by_role("link", name="Email")).not_to_have_attribute("target", "_blank")
    expect(panel.get_by_role("button", name="Copy picture")).to_have_count(0)

    page.evaluate("document.addEventListener('copy', () => { window.copied = document.activeElement.value; })")
    panel.get_by_role("button", name="Copy text").click()
    expect(page.locator("#notice")).to_have_text("Copied")
    assert page.evaluate("window.copied") == text
    expect(panel.locator("textarea")).to_have_count(0)
    with page.expect_download() as saved:
        panel.get_by_role("link", name="Save picture").click()
    assert saved.value.suggested_filename == "now-watching.png"
    page.keyboard.press("Escape")
    expect(panel).to_have_count(0)


def test_https_opens_the_share_menu_with_the_picture(page, options):
    page.add_init_script(HTTPS)
    open_card(page, options)
    page.locator("#nw_share_btn").click()
    panel = page.locator("dialog.share-panel")
    share = panel.get_by_role("button", name="Share", exact=True)
    expect(share).to_be_focused(timeout=12000)
    expect(panel.get_by_role("link", name="WhatsApp")).to_have_count(0)
    capture(page, "share-https")

    page.evaluate("window.answers = ['AbortError', 'NotAllowedError']")
    share.click()
    page.wait_for_function("window.shares.length === 1")
    expect(panel).to_be_visible()
    expect(page.locator("#notice")).to_be_hidden()
    share.click()
    expect(page.locator("#notice")).to_contain_text("Copy or save the picture instead")
    share.click()
    expect(panel).to_have_count(0)
    shares = page.evaluate("window.shares")
    assert len(shares) == 3
    for sent in shares:
        assert sent["name"] == "now-watching.png" and sent["size"] > 10000 and sent["active"]
        assert "Aurora (2021)" in sent["text"]


def test_text_can_still_be_sent_when_the_picture_fails(page, options):
    page.add_init_script(HTTP + "HTMLCanvasElement.prototype.toBlob = done => done(null);")
    open_card(page, options)
    page.locator("#nw_share_btn").click()
    panel = page.locator("dialog.share-panel")
    expect(panel).to_contain_text("The picture could not be created.")
    expect(panel.get_by_role("link", name="Save picture")).to_have_count(0)
    expect(panel.get_by_role("button", name="Copy text")).to_be_visible()
    expect(panel.get_by_role("link", name="WhatsApp")).to_be_visible()


def test_card_opens_the_movie_and_replaces_missing_art(page, options):
    broken = []
    page.route("**/missing.jpg*", lambda route: (broken.append(1), route.fulfill(body="Not a picture")))
    open_card(page, options, poster_proxy="/missing.jpg", backdrop_proxy="/missing.jpg?back")
    card = page.locator("#now_watching_card")
    expect(card).to_have_attribute("data-status", "PLAYING")
    expect(page.locator("#nw_ends")).to_contain_text("ends ")
    expect(page.locator("#nw_poster")).to_have_attribute("src", "/static/images/no_poster.jpg")
    expect(page.locator("#nw_poster")).to_be_visible()
    requests = len(broken)
    with page.expect_response("**/api/now_playing"):
        page.evaluate("events.now_playing_update({})")
    page.wait_for_timeout(300)
    assert len(broken) == requests
    box = card.bounding_box()
    page.mouse.click(box["x"] + box["width"] * .6, box["y"] + 8)
    expect(page.locator(".detail-layout")).to_contain_text("An unexpected discovery.")
    expect(page.locator("dialog.share-panel")).to_have_count(0)
