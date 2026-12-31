"""Each viewer keeps their own display choices, whatever kind of account they use."""
from flask import Flask, render_template_string
import pytest

pytest.importorskip("webauthn")
DEFAULTS = dict(show_now_watching_card=True, show_pick_wheel=True, pick_wheel_sound=False,
                load_movie_on_start=True, enable_movie_logos=False, mobile_truncation=False)


@pytest.fixture
def preferences(monkeypatch, tmp_path):
    from utils.auth import auth_bp, auth_manager
    for variable, _ in auth_manager.USER_PREFERENCES.values():
        monkeypatch.delenv(variable, raising=False)
    db = auth_manager.db
    monkeypatch.setattr(db, "db_path", str(tmp_path / "auth.json"))
    for name, value in dict(users={}, managed_users={}, sessions={}, last_load_time=0).items():
        monkeypatch.setattr(db, name, value)
    monkeypatch.setattr(auth_manager, "_auth_enabled", True)
    db.add_user("alex", "a-long-password", is_admin=True)
    db.add_user("robin", "a-long-password")
    db.add_managed_user("kim", "a-long-password", "55")
    app = Flask(__name__)
    app.secret_key = "fixture"
    app.register_blueprint(auth_bp)

    def call(user, body=None):
        client = app.test_client()
        client.set_cookie("auth_token", db.create_session(user, *(("plex_managed", "55") if user == "kim" else ())))
        if body is None:
            return client.get("/api/user/preferences").get_json()
        return client.put("/api/user/preferences", json=body)

    return call


@pytest.mark.parametrize("user,others", [("robin", ["alex", "kim"]), ("kim", ["alex", "robin"])])
def test_choice_belongs_to_one_viewer(preferences, user, others):
    saved = preferences(user, {"show_pick_wheel": False})
    assert saved.status_code == 200 and saved.get_json() == {"updated": {"show_pick_wheel": False}}
    assert preferences(user) == {**DEFAULTS, "show_pick_wheel": False}
    for other in others:
        assert preferences(other) == DEFAULTS
    preferences(user, {"show_now_watching_card": False})
    preferences(user, {"show_pick_wheel": True})
    preferences(user, {"pick_wheel_sound": True})
    assert preferences(user) == {**DEFAULTS, "show_now_watching_card": False, "pick_wheel_sound": True}


@pytest.mark.parametrize("key", DEFAULTS)
def test_everyone_starts_with_the_shared_value(preferences, monkeypatch, key):
    from utils.auth import manager
    monkeypatch.setattr(manager, "settings", {"features": {key: not DEFAULTS[key]}})
    assert preferences("robin") == preferences("kim") == {**DEFAULTS, key: not DEFAULTS[key]}
    assert preferences("robin", {key: DEFAULTS[key]}).status_code == 200
    assert preferences("robin") == DEFAULTS
    assert preferences("kim")[key] != DEFAULTS[key]


@pytest.fixture
def browser(preferences, monkeypatch):
    """Sign in on a browser, and return its client and the theme and backdrop of a page."""
    from routes.cinema import cinema_bp
    from utils.auth import auth_bp, auth_manager
    monkeypatch.delenv("CINEMA_MODE", raising=False)
    app = Flask(__name__)
    app.secret_key = "fixture"
    app.register_blueprint(auth_bp)
    app.register_blueprint(cinema_bp)
    look = "{{ 'cinema' if cinema_mode else 'modern' }} {{ movie_backdrop }}"
    app.add_url_rule("/page", "page", auth_manager.require_auth(lambda: render_template_string(look)))
    app.add_url_rule("/welcome", "welcome", lambda: render_template_string(look))

    def sign_in(user, client=None):
        client = client or app.test_client()
        if user:
            client.set_cookie("auth_token", auth_manager.db.create_session(
                user, *(("plex_managed", "55") if user == "kim" else ())))
        else:
            client.delete_cookie("auth_token")
        return client, lambda path="/page": client.get(path).get_data(as_text=True)

    return sign_in


def choose(client, **choice):
    return client.put("/api/user/preferences", json=choice)


@pytest.mark.parametrize("user,other", [("robin", "alex"), ("kim", "robin")])
def test_theme_and_backdrop_follow_the_account(browser, user, other):
    shared, look = browser(user)
    assert look() == "cinema cinema"
    assert choose(shared, theme="modern").get_json() == {"updated": {"theme": "modern"}}
    assert choose(shared, movie_backdrop="glow").status_code == 200
    assert look() == "modern glow"
    assert browser(user)[1]() == "modern glow", "on another device"
    # The next person on this browser gets their own look, and so does the sign-in page after them.
    assert browser(None, shared)[1]("/welcome") == "modern glow"
    assert browser(other, shared)[1]() == "cinema cinema"
    assert browser(None, shared)[1]("/welcome") == "cinema cinema"
    assert browser(user, shared)[1]() == "modern glow"


def test_without_sign_in_each_browser_remembers_its_own(browser, monkeypatch):
    from utils.auth import auth_manager
    monkeypatch.setattr(auth_manager, "_auth_enabled", False)
    client, look = browser(None)
    assert choose(client, theme="modern").status_code == choose(client, movie_backdrop="faded").status_code == 200
    assert look() == "modern faded"
    assert browser(None)[1]() == "cinema cinema"


def test_only_the_theme_can_change_with_settings_disabled(browser, monkeypatch):
    from utils.auth import routes
    monkeypatch.setattr(routes, "settings", {"system": {"disable_settings": True}})
    client, look = browser("robin")
    assert choose(client, theme="modern").status_code == 200
    assert choose(client, movie_backdrop="glow").status_code == 403
    assert choose(client, show_pick_wheel=False).status_code == 403
    assert look() == "modern cinema"


@pytest.mark.parametrize("variable,key,name", [
    ("SHOW_PICK_WHEEL", "show_pick_wheel", "poster wheel"),
    ("LOAD_MOVIE_ON_START", "load_movie_on_start", "page start"),
    ("ENABLE_MOVIE_LOGOS", "enable_movie_logos", "title logos"),
    ("ENABLE_MOBILE_TRUNCATION", "mobile_truncation", "truncation"),
])
def test_environment_locks_only_its_own_choice(preferences, monkeypatch, variable, key, name):
    monkeypatch.setenv(variable, str(DEFAULTS[key]))
    refused = preferences("alex", {key: not DEFAULTS[key]})
    assert refused.status_code == 403 and name in refused.get_json()["error"]
    assert preferences("alex", {"show_now_watching_card": False}).status_code == 200
    assert preferences("alex") == {**DEFAULTS, "show_now_watching_card": False}


@pytest.mark.parametrize("body", [{}, [], {"show_pick_wheel": "no"}, {"is_admin": True},
                                  {"show_pick_wheel": False, "show_now_watching_card": False},
                                  {"theme": "original"}, {"theme": ["modern"]}, {"movie_backdrop": True}])
def test_anything_else_is_rejected(preferences, body):
    assert preferences("robin", body).status_code == 400
    assert preferences("robin") == DEFAULTS
