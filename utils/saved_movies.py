"""Persistent saved picks, scoped to a user and server. No artwork or tokens on disk."""
import os
import sqlite3
from contextlib import closing


def _ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS saved (
                  owner TEXT NOT NULL, movie TEXT NOT NULL, UNIQUE(owner, movie))""")


def _read_ids(db, owner):
    return [row[0] for row in db.execute(
        "SELECT movie FROM saved WHERE owner = ? ORDER BY rowid DESC", (owner,)
    )]


def saved_ids(path, owner):
    if not os.path.exists(path):
        return []
    with closing(sqlite3.connect(path)) as db:
        # A first write may have created the file but not yet created its table.
        _ensure_schema(db)
        return _read_ids(db, owner)


def set_saved(path, owner, movie_id, saved):
    """Return this viewer's IDs in the same transaction as the change."""
    with closing(sqlite3.connect(path)) as db, db:
        _ensure_schema(db)
        if saved:
            db.execute("INSERT OR IGNORE INTO saved (owner, movie) VALUES (?, ?)", (owner, movie_id))
        else:
            db.execute("DELETE FROM saved WHERE owner = ? AND movie = ?", (owner, movie_id))
        return _read_ids(db, owner)
