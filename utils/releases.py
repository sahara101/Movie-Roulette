"""Share public release metadata, keeping each account's dismissal private."""
import hashlib
import json
from pathlib import Path
import re
import threading
import time

from flask import g, jsonify, request
import requests

from .json_store import write_cache


REPOSITORY = "sahara101/Movie-Roulette"
PRIVATE = {"Cache-Control": "private, no-store"}


def _parts(version):
    major, minor, *patch = version.split(".")
    return int(major), int(minor), int(patch[0]) if patch else 0


def _fetch(version):
    response = requests.get(
        f"https://api.github.com/repos/{REPOSITORY}/releases/latest",
        headers={"Accept": "application/vnd.github+json"}, timeout=(3, 6), allow_redirects=False,
    )
    if response.status_code != 200:
        raise ValueError("Release unavailable")
    data = response.json()
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        raise ValueError("Invalid release")
    tag = data.get("tag_name")
    if not isinstance(tag, str) or not re.fullmatch(r"v?[0-9]{1,6}(?:\.[0-9]{1,6}){1,2}", tag):
        raise ValueError("Invalid release tag")
    latest = tag.removeprefix("v")
    notes = data.get("body")
    return dict(update_available=_parts(latest) > _parts(version), current_version=version,
                latest_version=latest, changelog=notes[:65536] if isinstance(notes, str) else "",
                download_url=f"https://github.com/{REPOSITORY}/releases/tag/{tag}")


class ReleaseCache:
    def __init__(self, version):
        self.version = version
        self._lock = threading.Lock()
        self.release = None
        self._expires = self._retry = self._manual = 0

    def check(self, manual):
        # Concurrent callers reuse the first caller's result. Manual refreshes
        # can bypass a warm cache, with a short cooldown for repeated clicks.
        started = time.monotonic()
        with self._lock:
            now = time.monotonic()
            if self.release and now < self._expires and (not manual or started < self._manual):
                return self.release
            if now < self._retry:
                return None
            try:
                self.release = _fetch(self.version)
            except (requests.RequestException, ValueError):
                self._retry = time.monotonic() + 300
                return None
            self._expires = time.monotonic() + 6 * 3600
            self._manual = time.monotonic() + (30 if manual else 0)
            return self.release


def _owner(auth_manager):
    if not auth_manager.auth_enabled:
        return "shared"
    user = g.user
    identity = [user.get("service_type", "local"), user["internal_username"]]
    if user.get("user_type") == "plex_managed" or identity[0] == "plex_managed":
        identity = ["plex_managed", user.get("plex_user_id") or user["internal_username"]]
    return hashlib.sha256(json.dumps(identity).encode()).hexdigest()


def register_release_routes(app, auth_manager, version, path):
    checker = ReleaseCache(version)
    path = Path(path)
    write_lock = threading.Lock()

    def dismissals():
        # Old versions wrote last_version_seen on every check, including checks
        # where nobody actually saw or dismissed the notification.
        try:
            data = json.loads(path.read_text())
        except (FileNotFoundError, ValueError):
            return {}
        if not isinstance(data, dict):
            return {}
        if isinstance(data.get("dismissed"), dict):
            return data["dismissed"]
        return {"shared": data.get("dismissed_version")} if "dismissed_version" in data else {}

    @app.get("/api/check_version")
    @auth_manager.require_auth
    def check_version():
        manual = request.args.get("manual") == "true"
        release = checker.check(manual)
        if not release:
            return jsonify(error="Unable to check for updates. Try again later."), 503, PRIVATE
        try:
            dismissed = dismissals().get(_owner(auth_manager))
        except OSError:
            dismissed = None
        show = release["update_available"] and (manual or dismissed != release["latest_version"])
        return jsonify(**release, show_popup=show), 200, PRIVATE

    @app.route("/api/dismiss_update", methods=["GET", "POST"])
    @auth_manager.require_auth
    def dismiss_update():
        # Keep the query-string form used by existing v5 clients.
        if request.method == "GET":
            if request.headers.get("Sec-Fetch-Site") == "cross-site":
                return jsonify(error="Use Movie Roulette to dismiss an update."), 403, PRIVATE
            data = {"version": request.args.get("version", "").removeprefix("v")}
        else:
            data = request.get_json(silent=True)
        release = checker.release
        if (not isinstance(data, dict) or not release or not release["update_available"] or
                data.get("version") != release["latest_version"]):
            return jsonify(error="Check for an available update first."), 400, PRIVATE
        try:
            with write_lock:
                seen = dismissals()
                seen[_owner(auth_manager)] = release["latest_version"]
                path.parent.mkdir(parents=True, exist_ok=True)
                write_cache(path, {"dismissed": seen})
        except OSError:
            return jsonify(error="Unable to save the update preference."), 503, PRIVATE
        return jsonify(status="success"), 200, PRIVATE
