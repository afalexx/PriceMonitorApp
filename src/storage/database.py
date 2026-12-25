"""SQLite database connection and schema management.

Uses Python's built-in `sqlite3` module with raw SQL so you can see
exactly how tables, foreign keys, and indexes work.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

DEFAULT_DB_PATH = Path("data") / "prices_monitor.db"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS tracked_items (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    name              TEXT    NOT NULL,
    query             TEXT    NOT NULL,
    item_type         TEXT    NOT NULL DEFAULT 'specific',
    providers         TEXT    NOT NULL DEFAULT 'hotline,rozetka',
    min_price         REAL,
    max_price         REAL,
    target_price      REAL,
    excluded_keywords TEXT    NOT NULL DEFAULT '',
    currency          TEXT    NOT NULL DEFAULT 'UAH',
    enabled           INTEGER NOT NULL DEFAULT 1,
    created_at        TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS price_snapshots (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id     INTEGER NOT NULL,
    provider    TEXT    NOT NULL,
    store_name  TEXT    NOT NULL DEFAULT '',
    title       TEXT    NOT NULL,
    price       REAL    NOT NULL,
    currency    TEXT    NOT NULL DEFAULT 'UAH',
    url         TEXT    NOT NULL,
    checked_at  TEXT    NOT NULL,
    FOREIGN KEY (item_id) REFERENCES tracked_items(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_price_snapshots_item_date
    ON price_snapshots (item_id, checked_at DESC);

CREATE TABLE IF NOT EXISTS app_settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


class Database:
    """Thin wrapper around a local SQLite database file."""

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)

    def initialize(self) -> None:
        """Create parent directories and ensure all tables/indexes exist."""
        if str(self.db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as conn:
            conn.executescript(SCHEMA_SQL)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Yield a SQLite connection with foreign keys enabled and dict-like rows."""
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
