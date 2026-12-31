"""Last 24 successful movie requests per viewer and library.

Keep display metadata locally so browsing this list never needs a provider's
admin-wide request feed or a TMDb lookup. Provider status is checked on demand.
"""
import os
import re
import sqlite3
from contextlib import closing

LIMIT = 24


def record(path, scope, movie_id, provider, data):
    title = data.get("title")
    title = title.strip()[:250] if isinstance(title, str) else ""
    poster = data.get("poster_path")
    if not isinstance(poster, str) or not re.fullmatch(r"/[a-zA-Z0-9_-]{1,128}\.(?:jpg|jpeg|png|webp)", poster):
        poster = None
    with closing(sqlite3.connect(path, timeout=1)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS recent_requests (
            owner TEXT NOT NULL, movie INTEGER NOT NULL, provider TEXT NOT NULL,
            title TEXT NOT NULL, poster TEXT, requested_at INTEGER NOT NULL,
            UNIQUE (owner, movie))""")
        db.execute("""INSERT OR REPLACE INTO recent_requests
            (owner, movie, provider, title, poster, requested_at) VALUES (?, ?, ?, ?, ?, strftime('%s','now'))""",
                   (scope, movie_id, provider, title or f"TMDb #{movie_id}", poster))
        db.execute("""DELETE FROM recent_requests WHERE owner = ? AND rowid NOT IN
                   (SELECT rowid FROM recent_requests WHERE owner = ? ORDER BY rowid DESC LIMIT ?)""",
                   (scope, scope, LIMIT))


def recent(path, scope):
    if not os.path.exists(path):
        return []
    with closing(sqlite3.connect(path, timeout=1)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='recent_requests'").fetchone():
            return []
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute("""SELECT movie AS id, provider, title,
            poster AS poster_path, requested_at FROM recent_requests WHERE owner = ?
            ORDER BY rowid DESC LIMIT ?""", (scope, LIMIT))]
