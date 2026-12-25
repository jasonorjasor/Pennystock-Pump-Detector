"""SQLite storage for posts, mention counts and collection coverage.

Authors and post IDs are stored as salted hashes: a Bluesky post ID contains its author's
account ID. Handles, display names and post links are never saved.
"""
import hashlib
import secrets
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from .text import cashtags

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS posts (
    id TEXT PRIMARY KEY, source TEXT NOT NULL, author TEXT NOT NULL, author_created_at TEXT,
    posted_at TEXT NOT NULL, text TEXT NOT NULL, engagement INTEGER NOT NULL,
    n_cashtags INTEGER NOT NULL, collected_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS mentions (
    ticker TEXT NOT NULL, post_id TEXT NOT NULL REFERENCES posts(id), PRIMARY KEY (ticker, post_id)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS coverage (
    source TEXT NOT NULL, ticker TEXT NOT NULL, start TEXT NOT NULL, end TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('complete', 'failed')), error TEXT, collected_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS coverage_lookup ON coverage (source, ticker, status);
CREATE TABLE IF NOT EXISTS reddit (
    ticker TEXT NOT NULL, observed_at TEXT NOT NULL, mentions INTEGER NOT NULL,
    mentions_prior INTEGER NOT NULL, upvotes INTEGER NOT NULL, PRIMARY KEY (ticker, observed_at)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS subreddit (
    name TEXT NOT NULL, ticker TEXT NOT NULL, observed_at TEXT NOT NULL, mentions INTEGER NOT NULL,
    mentions_prior INTEGER NOT NULL, upvotes INTEGER NOT NULL, PRIMARY KEY (name, ticker, observed_at)) WITHOUT ROWID;
"""


class Store:
    def __init__(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Default rollback journal, not WAL: the project folder is synced by OneDrive.
        self.db = sqlite3.connect(path, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO meta VALUES ('author_salt', ?)", (secrets.token_hex(32),))
        self.salt = self.db.execute("SELECT value FROM meta WHERE key = 'author_salt'").fetchone()[0]

    def close(self):
        self.db.close()

    def _hash(self, source, value):
        return hashlib.sha256(f"{self.salt}\0{source}\0{value}".encode()).hexdigest()[:24]

    def save_window(self, source, ticker, start, end, posts, collected_at):
        """Save a fully collected window and its coverage together, or neither."""
        added = 0
        with self.db:
            for post in posts:
                tags, key = cashtags(post["text"]), self._hash(source, post["id"])
                if ticker not in tags:
                    continue
                added += self.db.execute(
                    "INSERT OR IGNORE INTO posts VALUES (?,?,?,?,?,?,?,?,?)",
                    (key, source, self._hash(source, post["author"]), post["author_created_at"],
                     post["posted_at"], post["text"], post["engagement"], len(tags), collected_at)).rowcount
                self.db.execute("INSERT OR IGNORE INTO mentions VALUES (?,?)", (ticker, key))
            self._cover(source, ticker, start, end, "complete", None, collected_at)
        return added

    def save_failure(self, source, ticker, start, end, error, collected_at):
        with self.db:
            self._cover(source, ticker, start, end, "failed", error, collected_at)

    def _cover(self, *row):
        self.db.execute("INSERT INTO coverage VALUES (?,?,?,?,?,?,?)", row)

    def save_reddit(self, rows, observed_at):
        with self.db:
            self.db.executemany("INSERT OR REPLACE INTO reddit VALUES (?,?,?,?,?)",
                                [(r["ticker"], observed_at, r["mentions"], r["mentions_prior"], r["upvotes"]) for r in rows])

    def save_subreddit(self, name, rows, observed_at):
        with self.db:
            self.db.executemany("INSERT OR REPLACE INTO subreddit VALUES (?,?,?,?,?,?)",
                                [(name, r["ticker"], observed_at, r["mentions"], r["mentions_prior"], r["upvotes"]) for r in rows])

    def covered(self, source, ticker):
        """Completed windows merged into disjoint [start, end] spans."""
        spans = []
        for row in self.db.execute("SELECT start, end FROM coverage WHERE source=? AND ticker=? AND status='complete' "
                                   "ORDER BY start", (source, ticker)):
            if spans and row["start"] <= spans[-1][1]:
                spans[-1][1] = max(spans[-1][1], row["end"])
            else:
                spans.append([row["start"], row["end"]])
        return [tuple(s) for s in spans]

    def rows(self, sql, args=()):
        return [dict(r) for r in self.db.execute(sql, args)]


@contextmanager
def open_store(path):
    store = Store(path)
    try:
        yield store
    finally:
        store.close()
