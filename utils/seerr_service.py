"""Movie Roulette's Seerr adapter. Resolve live settings per call."""
from utils.request_client import client_for


def initialize_seerr():
    global SEERR_URL, SEERR_API_KEY, SEERR_INITIALIZED, SEERR_HEADERS
    client = client_for("seerr")
    SEERR_INITIALIZED = bool(client)
    SEERR_URL = client.url if client else None
    SEERR_API_KEY = client.key if client else None
    SEERR_HEADERS = client.headers if client else {}
    return SEERR_INITIALIZED


def update_headers():
    initialize_seerr()


def update_configuration(url, api_key):
    # The settings manager persists updates and applies environment precedence.
    return initialize_seerr()


def get_seerr_csrf_token():
    client = client_for("seerr")
    return client.fetch("/api/v1/auth/me", token_only=True) if client else None


def request_movie(movie_id, csrf_token=None):
    client = client_for("seerr")
    return client.request_movie(movie_id, csrf_token) if client else None


def get_media_status(tmdb_id):
    client = client_for("seerr")
    return client.fetch(f"/api/v1/movie/{int(tmdb_id)}") if client else None


initialize_seerr()
