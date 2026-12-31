"""Verify release notices with a fake clock and no external network."""
from concurrent.futures import ThreadPoolExecutor
from functools import wraps
import json
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

from flask import Flask, g
from flask_wtf.csrf import CSRFProtect, generate_csrf
import pytest
import requests

from utils import releases


def response(data, status=200):
    reply = requests.Response()
    reply.status_code = status
    reply._content = data if isinstance(data, bytes) else json.dumps(data).encode()
    return reply


@pytest.fixture
def site(monkeypatch, tmp_path):
    clock = [1]
    monkeypatch.setattr(releases, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    http = Mock(return_value=response({"tag_name": "v4.10", "body": "New features",
                                      "html_url": "https://example.invalid"}))
    monkeypatch.setattr(requests.sessions.Session, "request", http)
    auth = SimpleNamespace(auth_enabled=True, user={"internal_username": "plex_viewer", "service_type": "plex"})

    def require_auth(fn):
        @wraps(fn)
        def guarded():
            if auth.auth_enabled and not auth.user:
                return "Login required", 401
            g.user = auth.user
            return fn()
        return guarded

    auth.require_auth = require_auth
    path = tmp_path / "data" / "version_info.json"
    app = Flask(__name__)
    app.config.update(SECRET_KEY="local", TESTING=True)
    CSRFProtect(app)
    app.add_url_rule("/csrf", "csrf", generate_csrf)
    releases.register_release_routes(app, auth, "4.1.2", path)
    client = app.test_client()
    headers = {"X-CSRFToken": client.get("/csrf").text}
    return SimpleNamespace(
        clock=clock, app=app, auth=auth, client=client, http=http, path=path,
        check=lambda manual=False: client.get("/api/check_version" + ("?manual=true" if manual else "")),
        dismiss=lambda version: client.post("/api/dismiss_update", json={"version": version}, headers=headers),
    )


def test_checks_are_cached_until_refresh_or_expiry(site):
    first = site.check()
    assert first.json == dict(current_version="4.1.2", latest_version="4.10", changelog="New features",
                              update_available=True, show_popup=True,
                              download_url="https://github.com/sahara101/Movie-Roulette/releases/tag/v4.10")
    assert "no-store" in first.headers["Cache-Control"]
    assert site.check().json == first.json
    assert not site.path.exists()
    site.http.assert_called_once()
    assert site.http.call_args.kwargs["allow_redirects"] is False
    assert site.http.call_args.kwargs["timeout"] == (3, 6)
    site.http.return_value = response({"tag_name": "4.10.1", "body": None})
    assert site.check(True).json["latest_version"] == "4.10.1"
    assert site.check(True).json["changelog"] == ""
    assert site.http.call_count == 2
    site.clock[0] += 6 * 3600
    assert site.check().json["latest_version"] == "4.10.1"
    assert site.http.call_count == 3


def test_dismissal_belongs_to_this_account_and_release(site):
    site.path.parent.mkdir()
    site.path.write_text('{"last_version_seen": "4.10"}')
    assert site.check().json["show_popup"]
    assert site.dismiss("4.10").json == {"status": "success"}
    assert "plex_viewer" not in site.path.read_text()
    assert not site.check().json["show_popup"]
    assert site.check(True).json["show_popup"]
    assert not site.check().json["show_popup"]
    site.auth.user.update(user_type="plex_managed", plex_user_id=31)
    assert site.check().json["show_popup"]
    assert site.dismiss("4.10").status_code == 200
    site.auth.user.update(plex_user_id=32)
    assert site.check().json["show_popup"]
    site.auth.auth_enabled = False
    assert site.check().json["show_popup"]
    assert site.dismiss("4.10").status_code == 200
    assert not site.check().json["show_popup"]
    site.auth.auth_enabled = True
    site.auth.user.update(plex_user_id=31)
    assert not site.check().json["show_popup"]
    site.clock[0] += 6 * 3600
    site.http.return_value = response({"tag_name": "v4.11"})
    assert site.check().json["show_popup"]
    assert site.dismiss("4.10").status_code == 400


def test_authentication_and_csrf_required(site):
    site.auth.user = None
    assert site.check().status_code == site.dismiss("4.10").status_code == 401
    site.http.assert_not_called()
    site.auth.user = {"internal_username": "owner"}
    assert site.dismiss("4.10").status_code == 400
    assert site.check().status_code == 200
    assert site.client.get("/api/dismiss_update").status_code == 400
    assert site.client.get("/api/dismiss_update?version=4.10",
                           headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert site.client.post("/api/dismiss_update", json={"version": "4.10"}).status_code == 400
    assert site.dismiss("9.0").status_code == 400
    assert not site.path.exists()


@pytest.mark.parametrize("reply", [
    requests.Timeout("private"), response({"message": "private"}, 403), response(b"bad json"),
    response({"tag_name": None}), response([]), response({"tag_name": "v5.1-rc1"}),
    response({"tag_name": "v5.1", "prerelease": True}), response({"tag_name": "v5.1/other"}),
])
def test_failed_checks_back_off_then_retry(site, reply):
    site.http.side_effect = [reply, response({"tag_name": "v4.1.2"})]
    for mode in (False, False, True):
        failure = site.check(mode)
        assert failure.status_code == 503 and b"private" not in failure.data
    site.http.assert_called_once()
    site.clock[0] += 300
    assert site.check().json["update_available"] is False
    assert not site.check().json["show_popup"]
    assert site.http.call_count == 2
    assert site.dismiss("4.1.2").status_code == 400


def test_concurrent_checks_share_the_same_lookup(site):
    entered, finish = Event(), Event()

    def fetch(*args, **kwargs):
        entered.set()
        assert finish.wait(timeout=5)
        return response({"tag_name": "v4.2"})

    def check():
        return site.app.test_client().get("/api/check_version").json

    site.http.side_effect = fetch
    with ThreadPoolExecutor(max_workers=8) as pool:
        jobs = [pool.submit(check) for _ in range(8)]
        assert entered.wait(timeout=5)
        finish.set()
        assert all(job.result()["latest_version"] == "4.2" for job in jobs)
    site.http.assert_called_once()

def test_original_dismissal_and_query_string_compatibility(site):
    site.auth.auth_enabled = False
    site.path.parent.mkdir()
    site.path.write_text('{"dismissed_version": "4.10"}')
    assert not site.check().json["show_popup"]
    site.clock[0] += 6 * 3600
    site.http.return_value = response({"tag_name": "v4.11"})
    assert site.check().json["show_popup"]
    assert site.client.get("/api/dismiss_update?version=v4.11").status_code == 200
    assert not site.check().json["show_popup"]
