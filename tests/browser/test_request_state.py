"""Exercise requests with the offline test client and simulated provider replies."""
import pytest

expect = pytest.importorskip("playwright.sync_api").expect


def test_search_rechecks_only_recent_matches_and_allows_cancelled_requests(page):
    lookups = []
    history = [dict(id=5, title="Evergreen", provider="ombi", requested_at=1700000000)]
    films = [dict(id=5, title="Evergreen"), dict(id=6, title="Summer")]
    status = {"requested": True, "status": 3}

    def check(route):
        lookups.append(route.request.url.split("/")[-1])
        route.fulfill(json={"mediaInfo": status})

    page.route("**/api/requests/media/*", check)
    page.route("**/api/requests/status", lambda route: route.fulfill(json=dict(service="ombi", available=True)))
    page.route("**/api/requests/recent", lambda route: route.fulfill(json={"movies": history}))
    page.route("**/api/requests/search?*", lambda route: route.fulfill(json=dict(
        movies=films, total_results=len(films), page=1, total_pages=1,
    )))

    def search():
        page.locator("#requestQuery").fill("forest")
        page.locator("#requestQuery").press("Enter")
        expect(page.get_by_role("button", name="Request Summer", exact=True)).to_be_enabled()

    page.goto("/requests")
    search()
    expect(page.get_by_role("button", name="Requested Evergreen", exact=True)).to_be_disabled()
    assert lookups == ["5"]
    status.update(requested=False, status=1)
    page.reload()
    search()
    expect(page.get_by_role("button", name="Request Evergreen", exact=True)).to_be_enabled()
    assert lookups == ["5", "5"]


def test_batch_waits_for_status_and_reports_only_successful_submissions(page):
    sent, pending = [], []
    films = [dict(id=index, title=title, released=True) for index, title in enumerate(
        ["River", "Valley", "Sunrise", "Rain", "Cloud"], start=5)]
    films.append(dict(id=2, title="Beacon", library_id="2", released=True))
    page.route("**/api/requests/status", lambda route: route.fulfill(json=dict(service="seerr", available=True)))
    page.route("**/api/library/collection/*", lambda route: route.fulfill(json=dict(name="Series", parts=films)))

    def check(route):
        movie_id = int(route.request.url.split("/")[-1])
        if movie_id == 5:
            pending.append(route)
        elif movie_id == 6:
            route.fulfill(status=503, json={"error": "Provider unavailable"})
        else:
            route.fulfill(json={"mediaInfo": {"status": 5 if movie_id == 7 else 1}})

    def request(route):
        payload = route.request.post_data_json
        assert payload["scope"] and payload["service"] == "seerr"
        sent.append(payload["movie_id"])
        if sent[-1] == 9:
            route.fulfill(status=503, json={"error": "Try again later"})
        else:
            route.fulfill(json={"success": True})

    page.route("**/api/requests/media/*", check)
    page.route("**/api/request_movie", request)
    page.goto("/?id=2")
    with page.expect_request("**/api/requests/media/5"):
        page.locator("#collectionButton").click()
    dialog = page.get_by_role("dialog", name="Series")
    expect(dialog.locator('[data-request="7"]')).to_have_text("Available")
    expect(dialog.get_by_role("button", name="Check again", exact=True)).to_be_enabled()
    expect(dialog.get_by_role("button", name="Checking requests…")).to_be_disabled()
    assert sent == []
    pending.pop().fulfill(json={"mediaInfo": {"status": 3}})
    dialog.get_by_role("button", name="Request missing earlier movies (2)").click()
    confirm = page.get_by_role("dialog", name="Request 2 movies?")
    expect(confirm.locator(".copy")).to_have_text("Rain\nCloud")
    confirm.get_by_role("button", name="Request with Seerr").click()
    expect(dialog.get_by_role("alert")).to_have_text("1 request sent. 1 failed. Try those again.")
    assert sent == [8, 9]
    expect(dialog.locator('[data-request="8"]')).to_be_disabled()
    expect(dialog.locator('[data-request="9"]')).to_be_enabled()
