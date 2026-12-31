"""Library search and selection. No network calls or Flask request state here."""
import random
import re
import unicodedata
from collections import Counter, OrderedDict
from dataclasses import dataclass
from functools import cached_property
from threading import Lock


def normalize(text):
    """Match titles without requiring exact punctuation, accents or casing."""
    text = unicodedata.normalize("NFKD", str(text).casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.findall(r"\w+", text))


def number(value):
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
        return 0


def runtime(movie):
    return 60 * number(movie.get("duration_hours")) + number(movie.get("duration_minutes"))


def values(args, *keys, csv=True):
    # Modern requests use repeated keys. A custom genre can contain a comma.
    return frozenset(
        part.strip() for key in keys for value in args.getlist(key)
        for part in (value.split(",") if csv else [value]) if part.strip()
    )


@dataclass(frozen=True)
class Filters:
    watch_status: str = "unwatched"
    genres: frozenset = frozenset()
    years: frozenset = frozenset()
    ratings: frozenset = frozenset()
    max_runtime: int = 0

    @classmethod
    def parse(cls, args, default_status="unwatched", *, csv=True):
        status = args.get("watch_status", default_status)
        if status not in {"watched", "unwatched", "all"}:
            raise ValueError("Choose a valid watch status.")
        minutes = args.get("max_runtime", "0")
        if not minutes.isdecimal() or len(minutes) > 4 or int(minutes) > 1440:
            raise ValueError("Runtime must be between 0 and 1440 minutes.")
        years = values(args, "years")
        if any(len(year) != 4 or not year.isdecimal() for year in years):
            raise ValueError("Choose a four-digit year.")
        return cls(status, values(args, "genres", csv=csv), years,
                   values(args, "pg_ratings", "pgRatings", csv=csv), int(minutes))

    def matches(self, movie):
        if self.watch_status != "all" and bool(movie.get("watched")) != (self.watch_status == "watched"):
            return False
        if self.genres and self.genres.isdisjoint(movie.get("genres") or ()):
            return False
        if self.years and str(movie.get("year")) not in self.years:
            return False
        if self.ratings and movie.get("contentRating") not in self.ratings:
            return False
        # A missing runtime cannot guarantee that a movie fits the time budget.
        return not self.max_runtime or 0 < runtime(movie) <= self.max_runtime


class Catalog:
    """Immutable for the lifetime of a single user's cached library snapshot."""

    def __init__(self, movies, watched=frozenset()):
        self.by_id = {}
        self.titles = {}
        self.by_tmdb_id = {}
        self._by_status = {"watched": [], "unwatched": []}
        genres = Counter()
        unwatched_genres = Counter()
        ratings = set()
        years = set()
        for movie in movies:
            if not isinstance(movie, dict) or not isinstance(movie.get("title"), str) or not movie["title"].strip():
                continue
            if not isinstance(movie.get("id"), (str, int)) or isinstance(movie["id"], bool):
                continue
            key = str(movie["id"])
            if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", key) or key in self.by_id:
                continue
            tags = movie.get("genres")
            if isinstance(tags, str):
                tags = [tags]
            elif not isinstance(tags, (list, tuple)):
                tags = []
            tags = list(dict.fromkeys(tag.strip() for tag in tags if isinstance(tag, str) and tag.strip()))
            rating = str(movie.get("contentRating") or "").strip()
            # Never mutate a record shared with a running Plex cache refresh.
            if tags != movie.get("genres") or rating != movie.get("contentRating"):
                movie = dict(movie, genres=tags, contentRating=rating)
            if watched and not movie.get("watched") and str(movie.get("tmdb_id")) in watched:
                movie = dict(movie, watched=True)
            self.by_id[key] = movie
            self.titles[key] = normalize(movie["title"])
            self._by_status["watched" if movie.get("watched") else "unwatched"].append(key)
            if movie.get("tmdb_id"):
                external_id = str(movie["tmdb_id"])
                # Count a film as watched if any edition has been seen.
                if external_id not in self.by_tmdb_id or movie.get("watched"):
                    self.by_tmdb_id[external_id] = movie
            genres.update(tags)
            if not movie.get("watched"):
                unwatched_genres.update(tags)
            if rating:
                ratings.add(rating)
            year = number(movie.get("year"))
            if 1000 <= year <= 9999:
                years.add(year)
        self.unwatched = len(self._by_status["unwatched"])
        # The welcome page offers unwatched picks until the viewer is caught up.
        shortcuts = unwatched_genres if self.unwatched else genres
        self.facets = {
            "genres": sorted(genres, key=str.casefold),
            "genre_counts": dict(genres),
            "genre_shortcuts": sorted(shortcuts, key=lambda tag: (-shortcuts[tag], tag.casefold()))[:5],
            "years": sorted(years, reverse=True),
            "pg_ratings": sorted(ratings, key=str.casefold),
        }

    def facet(self, name, status):
        """Return values present among movies of a given watch status."""
        if status == "all":
            return self.facets[name]
        movies = (self.by_id[key] for key in self._by_status[status])
        if name == "genres":
            present = {tag for movie in movies for tag in movie["genres"]}
        elif name == "years":
            present = {number(movie.get("year")) for movie in movies}
        else:
            present = {movie["contentRating"] for movie in movies}
        return [value for value in self.facets[name] if value in present]

    @cached_property
    def filter_options(self):
        return {status: {kind: self.facet(kind, status) for kind in ("genres", "years", "pg_ratings")}
                for status in ("watched", "unwatched")}

    @cached_property
    def _title_order(self):
        # A collection can span hundreds of pages of the same snapshot.
        return tuple(sorted(self.by_id, key=lambda key: (self.titles[key], key)))

    @cached_property
    def _year_order(self):
        return tuple(sorted(self._title_order, key=lambda key: -number(self.by_id[key].get("year"))))

    @cached_property
    def _runtime_order(self):
        return tuple(sorted(self._title_order, key=lambda key: runtime(self.by_id[key]) or float("inf")))

    def matching(self, filters, query="", ids=None, *, sort="relevance"):
        if ids is None and sort in {"title", "year", "runtime"}:
            keys = getattr(self, f"_{sort}_order")
            if not query and filters == Filters("all"):
                return list(keys)
            sort = None
        elif ids is None:
            keys = self._by_status.get(filters.watch_status, self.by_id)
            if not (query or filters.genres or filters.years or filters.ratings or filters.max_runtime):
                return list(keys)
        else:
            keys = dict.fromkeys(str(i) for i in ids)
        terms = normalize(query)
        if query and not terms:
            return []
        words = terms.split()
        found = []
        for key in keys:
            movie = self.by_id.get(key)
            if movie is None or not filters.matches(movie):
                continue
            if terms and terms not in self.titles[key]:
                if len(words) == 1 or not all(word in self.titles[key] for word in words):
                    continue
            found.append(key)
        if sort == "title":
            found.sort(key=lambda key: (self.titles[key], key))
        elif sort == "year":
            found.sort(key=lambda key: (-number(self.by_id[key].get("year")), self.titles[key], key))
        elif sort == "runtime":
            found.sort(key=lambda key: (runtime(self.by_id[key]) or float("inf"), self.titles[key], key))
        elif terms and sort == "relevance":
            found.sort(key=lambda key: (
                self.titles[key] != terms,
                not self.titles[key].startswith(terms),
                self.titles[key],
                -number(self.by_id[key].get("year")), key,
            ))
        return found


class ShuffleSessions:
    """Keep the current shuffle cycle separate from each tab's short Back list."""

    def __init__(self, capacity=128):
        self._capacity = capacity
        self._seen = OrderedDict()
        self._lock = Lock()

    def choose(self, session, keys, previous, selected=None):
        with self._lock:
            seen = self._seen.get(session, set())
            if selected:
                return [selected] + draw(keys, [selected, *seen], 9), False
            fresh = [key for key in keys if key not in seen and key != previous]
            # The last pick of one cycle is eligible again after the first
            # pick in the next cycle. A single matching movie can repeat.
            if not fresh and previous in keys and previous not in seen:
                fresh = [previous]
            if not fresh:
                return draw(keys, [previous] if previous else [], 9), bool(keys and seen)
            first = random.choice(fresh)
            return [first] + draw(keys, [first, *seen], 8), False

    def record(self, session, movie_id, reset_keys=()):
        # Record only once fetching the selected movie's details has succeeded.
        with self._lock:
            seen = self._seen.setdefault(session, set())
            self._seen.move_to_end(session)
            if len(self._seen) > self._capacity:
                self._seen.popitem(last=False)
            seen.difference_update(reset_keys)
            seen.add(movie_id)


def draw_grid(keys, previous, size):
    """Prefer titles outside the last screen, mixing repeats when the pool is small."""
    shuffled = random.sample(previous, len(previous))
    result = draw(keys, shuffled, size)
    if len(result) > 1 and result == previous:
        result = result[1:] + result[:1]
    return result


def draw(keys, recent, size=1):
    """Random picks without replacement. Revisit the oldest picks only when needed."""
    if not keys or size < 1:
        return []
    history = dict.fromkeys(recent)  # newest first
    fresh = [key for key in keys if key not in history]
    result = random.sample(fresh, min(size, len(fresh)))
    if len(result) < size:
        eligible = set(keys)
        result.extend([key for key in reversed(history) if key in eligible][:size - len(result)])
    return result
