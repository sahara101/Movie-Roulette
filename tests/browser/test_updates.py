"""A new release introduces itself on the start screen and never interrupts a movie."""
import pytest

expect = pytest.importorskip("playwright.sync_api").expect
NOTES = """## What's new

### Added

- **Library page** (`/library`) - see [the guide](https://github.com/sahara101/Movie-Roulette).
  - Saved movies
- <img src=x onerror="window.hacked = true">

[Not a web address](javascript:alert)
""" + "- Another fix\n" * 40


@pytest.fixture
def release(page):
    page.dismissed = []
    page.route("**/api/check_version", lambda route: route.fulfill(json=dict(
        update_available=True, show_popup=True, current_version="6.0.0", latest_version="6.1.0",
        changelog=NOTES, download_url="https://github.com/sahara101/Movie-Roulette/releases/tag/v6.1.0")))

    def dismiss(route):
        page.dismissed.append(route.request.post_data_json)
        route.fulfill(json=dict(status="success"))

    page.route("**/api/dismiss_update", dismiss)
    return page


@pytest.mark.parametrize("size", [(402, 874), (1280, 800)])
@pytest.mark.parametrize("way", ["Dismiss", "Close", "Escape"])
def test_release_opens_once_with_readable_notes(release, size, way):
    release.set_viewport_size(dict(width=size[0], height=size[1]))
    release.goto("/")
    dialog = release.get_by_role("dialog", name="Movie Roulette 6.1.0")
    expect(dialog).to_be_visible()
    notes = dialog.locator(".release-notes")
    expect(notes.locator("h3")).to_have_text("What's new")
    expect(notes.locator("h4")).to_have_text("Added")
    expect(notes.locator("strong")).to_have_text("Library page")
    expect(notes.locator("code")).to_have_text("/library")
    expect(notes.locator("a")).to_have_text("the guide")
    expect(notes.locator("ul ul li")).to_have_text("Saved movies")
    assert "**" not in notes.inner_text() and "<img" in notes.inner_text()
    assert notes.locator("img").count() == 0
    for name in ("Dismiss", "View release"):
        control = dialog.get_by_text(name, exact=True)
        expect(control).to_be_in_viewport(ratio=1)
    if way == "Escape":
        release.keyboard.press("Escape")
    else:
        dialog.get_by_role("button", name=way).click()
    expect(dialog).to_have_count(0)
    expect(release.locator("#versionUpdate")).to_have_count(0)
    assert release.dismissed == [{"version": "6.1.0"}]


def test_release_waits_in_the_footer_during_a_movie(release, options):
    options.update(load_movie_on_start=True)
    release.goto("/")
    update = release.locator("#versionUpdate")
    expect(update).to_have_text("Version 6.1.0 available")
    expect(release.locator("#movieContent")).to_be_visible()
    assert release.locator("dialog[open]").count() == 0
    update.click()
    expect(release.get_by_role("dialog", name="Movie Roulette 6.1.0")).to_be_visible()
    assert not release.dismissed


def test_release_waits_for_the_opening_sign(release):
    release.add_init_script("""
        Object.defineProperty(navigator, 'standalone', {value: true});
        new MutationObserver(() => {
            if (document.querySelector('dialog[open]')) window.covered ??= !!document.querySelector('#splash-overlay');
        }).observe(document, {subtree: true, childList: true, attributes: true});
    """)
    release.goto("/")
    expect(release.locator("#splash-overlay")).to_be_visible()
    expect(release.get_by_role("dialog", name="Movie Roulette 6.1.0")).to_be_visible()
    assert release.evaluate("window.covered") is False
