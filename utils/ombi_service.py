"""Movie Roulette's Ombi adapter. Resolve live settings per call."""
from utils.request_client import client_for


def initialize_ombi():
    global OMBI_URL, OMBI_API_KEY, OMBI_INITIALIZED, OMBI_HEADERS
    client = client_for("ombi")
    OMBI_INITIALIZED = bool(client)
    OMBI_URL = client.url if client else None
    OMBI_API_KEY = client.key if client else None
    OMBI_HEADERS = client.headers if client else {}
    return OMBI_INITIALIZED


def update_headers():
    initialize_ombi()


def update_configuration(url, api_key):
    # The settings manager persists updates and applies environment precedence.
    return initialize_ombi()


def get_ombi_csrf_token():
    client = client_for("ombi")
    return client.fetch("/api/v1/Settings/about", token_only=True) if client else None


def request_movie(movie_id, csrf_token=None):
    client = client_for("ombi")
    return client.request_movie(movie_id, csrf_token) if client else None


def get_user_requests():
    client = client_for("ombi")
    if client:
        records = client.fetch("/api/v1/Request/movie")
        if isinstance(records, list):
            return [record for record in records if isinstance(record, dict)]
    return None


def get_media_status(tmdb_id):
    records = get_user_requests()
    if records is None:
        return None
    for item in records:
        if str(item.get("theMovieDbId")) != str(tmdb_id):
            continue
        status = 4 if item.get("approved") else 3
        if item.get("available"):
            status = 5
        if item.get("denied"):
            status = 2
        return {"mediaInfo": {"status": status, "requested": True,
                              "available": item.get("available", False),
                              "approved": item.get("approved", False)}}
    return {"mediaInfo": {"status": 1, "requested": False}}


initialize_ombi()
