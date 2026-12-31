"""Exercise the actual v5 request adapters with isolated HTTP responses."""
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import requests
from flask import Flask, g, session
from flask_wtf.csrf import CSRFProtect, generate_csrf

from utils.request_history import LIMIT, recent, record

ROOT = Path(__file__).resolve().parents[1]


def load(monkeypatch, name):
    path = ROOT / (name.replace(".", "/") + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, result)
    spec.loader.exec_module(result)
    return result


@pytest.fixture
def site(monkeypatch, tmp_path):
    for service in ("OMBI", "SEERR"):
        for suffix in ("URL", "API_KEY"):
            monkeypatch.delenv(f"{service}_{suffix}", raising=False)
    settings = {
        "seerr": {"url": "https://seerr.test/api/v1/", "enabled": True, "api_key": "test-key"},
        "ombi": {"url": "https://ombi.test/", "enabled": True, "api_key": "test-ombi"},
        "request_services": {"default": "seerr", "jellyfin_override": "ombi"},
    }
    viewer = SimpleNamespace(scope="a" * 64)
    fake_cache = Mock()
    monkeypatch.setitem(sys.modules, "utils.auth", SimpleNamespace(
        auth_manager=SimpleNamespace(require_auth=lambda fn: fn)))
    monkeypatch.setitem(sys.modules, "utils.collection_service", SimpleNamespace(collection_service=fake_cache))
    monkeypatch.setitem(sys.modules, "utils.settings", SimpleNamespace(settings=settings))
    monkeypatch.setitem(sys.modules, "utils.tmdb_service", SimpleNamespace(tmdb_service=Mock()))
    monkeypatch.setitem(sys.modules, "routes.library_routes", SimpleNamespace(
        current_library=lambda: viewer, LibraryUnavailable=RuntimeError))
    load(monkeypatch, "utils.request_client")
    load(monkeypatch, "utils.seerr_service")
    load(monkeypatch, "utils.ombi_service")
    routes = load(monkeypatch, "routes.request_routes")
    app = Flask("requests")
    app.config.update(SECRET_KEY="fixture", TESTING=True, REQUEST_HISTORY_DB=str(tmp_path / "requests.sqlite"))
    CSRFProtect(app)
    app.register_blueprint(routes.request_bp)

    @app.before_request
    def user():
        g.user = {"internal_username": "viewer"}
        session.setdefault("current_service", "plex")

    @app.get("/csrf")
    def csrf():
        return generate_csrf()

    response = Mock(status_code=201, cookies={"XSRF-TOKEN": "provider-token"})
    response.json.return_value = {"id": 789}
    http = Mock(return_value=response)
    monkeypatch.setattr(requests, "get", http)
    monkeypatch.setattr(requests, "post", http)
    client = app.test_client()
    token = client.get("/csrf").text

    def send(movie_id=42, headers=None, **extra):
        return client.post("/api/request_movie", json={"movie_id": movie_id, **extra},
                           headers={"X-CSRFToken": token, **(headers or {})})

    return SimpleNamespace(
        settings=settings, app=app, client=client, http=http, response=response, send=send,
        cache=fake_cache, routes=routes, viewer=viewer,
        history=lambda: client.get("/api/requests/recent").json["movies"],
    )


def test_service_selection_updates_without_restart(site, monkeypatch):
    assert site.routes.get_request_service("plex") == "seerr"
    assert site.routes.get_request_service("jellyfin") == "ombi"
    site.settings["seerr"]["enabled"] = False
    assert site.routes.get_request_service("plex") == "ombi"
    site.settings["ombi"]["enabled"] = False
    assert site.client.get("/api/requests/status").json["available"] is False
    assert site.send().status_code == 404
    monkeypatch.setenv("SEERR_URL", "https://seerr.test")
    monkeypatch.setenv("SEERR_API_KEY", "env-key")
    status = site.client.get("/api/requests/status")
    assert status.json["available"] and status.json["service"] == "seerr"
    assert "env-key" not in status.text
    site.http.assert_not_called()


def test_single_request_keeps_provider_and_page_tokens_separate(site):
    assert site.client.post("/api/request_movie", json={"movie_id": 42}).status_code == 400
    assert not site.history()
    assert site.send(title="Evergreen", poster_path="/test.jpg").status_code == 200
    args, kwargs = site.http.call_args
    assert args == ("https://seerr.test/api/v1/request",)
    assert kwargs["headers"]["X-Api-Key"] == "test-key"
    assert kwargs["allow_redirects"] is False and kwargs["timeout"]
    assert "X-CSRF-Token" not in kwargs["headers"]
    assert kwargs["json"] == {"mediaId": 42, "mediaType": "movie"}
    site.cache.mark_movie_requested.assert_called_once_with(42, {"internal_username": "viewer"}, "plex")
    assert site.history()[0]["title"] == "Evergreen"
    assert "test-key" not in str(site.history())
    assert site.client.get("/api/get_request_csrf").json["token"] == "provider-token"
    assert site.send(43, headers={"X-CSRF-Token": "provider-token"}).status_code == 200
    assert site.http.call_args.kwargs["headers"]["X-CSRF-Token"] == "provider-token"


def test_rejected_or_in_flight_requests_do_not_mark_collections(site):
    site.routes._pending.add(("seerr", 42))
    assert site.send().status_code == 409
    assert site.send(15, service="ombi").status_code == 409
    site.http.assert_not_called()
    site.response.status_code = 403
    assert site.send(19).status_code == 502
    site.http.side_effect = requests.Timeout("private-test-key")
    result = site.send(19)
    assert result.status_code == 502 and "private-test-key" not in result.text
    assert site.history() == []
    site.cache.mark_movie_requested.assert_not_called()


@pytest.mark.parametrize("value", [True, 0, False, -1, 0.5, None, [], {}, "bad", "1.5", "1" * 90])
def test_bad_ids_are_rejected_before_provider_contact(site, value):
    assert site.send(value).status_code == 400
    site.http.assert_not_called()


def test_ombi_body_failure_and_historical_request_isolation(site):
    with site.client.session_transaction() as state:
        state["current_service"] = "jellyfin"
    site.response.json.return_value = {"result": False}
    assert site.send().status_code == 502
    assert not site.history()
    site.response.json.return_value = {"result": True}
    assert site.send(8, title="Forecast").status_code == 200
    assert site.http.call_args.args == ("https://ombi.test/api/v1/Request/movie",)
    assert site.http.call_args.kwargs["headers"]["ApiKey"] == "test-ombi"
    assert site.http.call_args.kwargs["json"]["theMovieDbId"] == 8
    assert site.history()[0]["provider"] == "ombi"
    site.viewer.scope = "b" * 64
    assert not site.history()
    assert site.client.get("/api/requests/recent", headers={"X-Library-Scope": "a" * 16}).status_code == 409
    site.response.json.return_value = [{"theMovieDbId": 8, "approved": True, "available": True}]
    assert site.client.get("/api/requests/media/8").json["mediaInfo"]["status"] == 5


def test_history_limit_and_deduplication(tmp_path):
    file = tmp_path / "requests.sqlite"
    for number in range(1, LIMIT + 10):
        record(file, "A", number, "seerr", {"title": "Film", "poster_path": "https://example.test"})
    record(file, "B", 1, "ombi", {})
    record(file, "A", 10, "seerr", {"title": "Title"})
    rows = recent(file, "A")
    assert len(rows) == LIMIT
    assert rows[0]["id"] == 10 and rows[0]["title"] == "Title"
    assert all(row["poster_path"] is None for row in rows)
    assert len(recent(file, "B")) == 1


def test_accepted_request_survives_local_cache_failure(site):
    site.cache.mark_movie_requested.side_effect = OSError()
    site.app.config["REQUEST_HISTORY_DB"] = "/missing-fixture-folder/request-history"
    assert site.send().status_code == 200
    site.http.assert_called_once()
