"""Shared configuration and bounded network operations for Seerr and Ombi."""
import logging
import os
from dataclasses import dataclass
from urllib.parse import urlsplit

import requests
from flask import g, has_request_context, session

from utils.settings import settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True, repr=False)
class RequestClient:
    name: str
    url: str
    key: str

    @property
    def headers(self):
        field = "X-Api-Key" if self.name == "seerr" else "ApiKey"
        return {field: self.key, "Content-Type": "application/json"}

    def fetch(self, path, *, data=None, csrf_token=None, token_only=False):
        headers = self.headers
        if csrf_token:
            headers["X-CSRF-Token"] = csrf_token
        try:
            # API-key headers must not follow a redirect to another host.
            kwargs = {"headers": headers, "timeout": (3.05, 10), "allow_redirects": False}
            if data is None:
                response = requests.get(self.url + path, **kwargs)
            else:
                response = requests.post(self.url + path, json=data, **kwargs)
            if not 200 <= response.status_code < 300:
                logger.warning("%s returned HTTP %s", self.name, response.status_code)
                return None
            if token_only:
                return response.cookies.get("XSRF-TOKEN")
            if response.status_code == 204 and data is not None:
                return {"success": True}
            return response.json()
        except (requests.RequestException, ValueError) as error:
            logger.warning("%s request failed (%s)", self.name, type(error).__name__)
            return None

    def request_movie(self, movie_id, csrf_token=None):
        if self.name == "seerr":
            path = "/api/v1/request"
            data = {"mediaId": int(movie_id), "mediaType": "movie"}
        else:
            path = "/api/v1/Request/movie"
            data = {"theMovieDbId": int(movie_id), "languageCode": "en", "is4KRequest": False,
                    "rootFolderOverride": 0, "qualityPathOverride": 0}
        result = self.fetch(path, data=data, csrf_token=csrf_token)
        if not result or (isinstance(result, dict) and (
            result.get("result") is False or result.get("success") is False or result.get("isError")
        )):
            return None
        # A cache write failure cannot undo an accepted request. Never invite
        # resubmission because a secondary cache is being rebuilt or read-only.
        if has_request_context():
            try:
                from utils.collection_service import collection_service
                collection_service.mark_movie_requested(movie_id, g.get("user"), session.get("current_service"))
            except Exception as error:
                logger.warning("Failed to refresh requested movie (%s)", type(error).__name__)
        return result


def client_for(name):
    """Resolve environment and setting changes, including disabling a provider."""
    if name not in ("seerr", "ombi"):
        return None
    values = settings.get(name, {})
    env_url = os.getenv(name.upper() + "_URL")
    env_key = os.getenv(name.upper() + "_API_KEY")
    if not (env_url and env_key) and not values.get("enabled"):
        return None
    url = (env_url or values.get("url") or "").strip().rstrip("/")
    key = (env_key or values.get("api_key") or "").strip()
    if not key or key == "***":
        return None
    try:
        parts = urlsplit(url)
        if not parts.hostname or parts.scheme not in ("http", "https") or parts.query or parts.fragment:
            return None
        if name == "seerr":
            url = url.removesuffix("/api/v1")
    except ValueError:
        return None
    return RequestClient(name, url, key)
