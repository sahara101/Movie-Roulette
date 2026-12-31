"""The theme and backdrop a viewer chose. An account keeps its own, on every device.

The browser remembers them as well, for the sign-in page and for apps without sign-in.
"""
import os

from flask import request

CHOICES = {
    "theme": ("movie_roulette_view", ("cinema", "modern")),
    "movie_backdrop": ("movie_roulette_backdrop", ("cinema", "faded", "glow")),
}


def current_choices(account=None):
    """Read from an account with `account(key)`, or from this browser when nobody is signed in."""
    cinema = os.getenv("CINEMA_MODE", "true").strip().lower() not in ("false", "0", "no", "off")
    result = {"theme": "cinema" if cinema else "modern", "movie_backdrop": "cinema"}
    for key, (cookie, options) in CHOICES.items():
        choice = account(key) if account else request.cookies.get(cookie)
        if key == "theme" and choice == "original":
            choice = "modern"  # The name older browsers saved.
        if choice in options:
            result[key] = choice
    return result


def remember_choices(response, choices):
    for key, value in choices.items():
        cookie = CHOICES[key][0]
        if request.cookies.get(cookie) != value:
            response.set_cookie(cookie, value, max_age=31536000, secure=request.is_secure, samesite="Lax")
