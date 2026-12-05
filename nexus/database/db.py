"""SQLite connection and forward-only schema migrations.

Migrations only ever add; an existing database is never dropped or overwritten.
A timestamped backup is taken before any migration runs on an existing file.
"""
from __future__ import annotations

import logging
import shutil
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)


class DatabaseClosed(Exception):
    """The app is shutting down; a background task finished after the database closed."""

MIGRATIONS: list[str] = [
    # v1
    """
    CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        priority TEXT NOT NULL DEFAULT 'medium'
            CHECK (priority IN ('low','medium','high','urgent')),
        due TEXT,
        completed INTEGER NOT NULL DEFAULT 0,
        completed_at TEXT,
        created_at TEXT NOT NULL,
        source TEXT NOT NULL DEFAULT 'manual'
    );
    CREATE INDEX IF NOT EXISTS idx_tasks_due ON tasks(due);
    CREATE TABLE IF NOT EXISTS email_cache (
        id TEXT PRIMARY KEY,
        thread_id TEXT,
        sender_name TEXT,
        sender_email TEXT,
        subject TEXT,
        snippet TEXT,
        received TEXT,
        unread INTEGER,
        important INTEGER,
        labels TEXT,
        url TEXT,
        category TEXT,
        cached_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS event_cache (
        id TEXT PRIMARY KEY,
        title TEXT,
        start TEXT,
        end TEXT,
        all_day INTEGER,
        location TEXT,
        description TEXT,
        meeting_link TEXT,
        html_link TEXT,
        calendar TEXT,
        status TEXT,
        organizer TEXT,
        cached_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS sync_state (
        source TEXT PRIMARY KEY,
        last_success TEXT,
        last_attempt TEXT,
        last_error TEXT
    );
    """,
]


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        existed = self.path.exists() and self.path.stat().st_size > 0
        self._lock = threading.RLock()
        self.closed = False
        self.conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        try:
            self.path.chmod(0o600)
        except OSError:
            pass
        self._migrate(existed)

    @property
    def version(self) -> int:
        return self.conn.execute("PRAGMA user_version").fetchone()[0]

    def _migrate(self, existed: bool) -> None:
        current = self.version
        target = len(MIGRATIONS)
        if current > target:
            log.warning("Database schema v%s is newer than this build (v%s); opening read-compatible.", current, target)
            return
        if current == target:
            return
        if existed:
            backup = self.path.with_name(f"{self.path.stem}.backup-v{current}-{datetime.now():%Y%m%d%H%M%S}.db")
            shutil.copy2(self.path, backup)
            log.info("Backed up database before migration to %s", backup.name)
        for v in range(current, target):
            with self._lock:
                self.conn.execute("BEGIN")
                try:
                    for stmt in filter(None, (s.strip() for s in MIGRATIONS[v].split(";"))):
                        self.conn.execute(stmt)
                    self.conn.execute(f"PRAGMA user_version = {v + 1}")
                    self.conn.execute("COMMIT")
                except Exception:
                    self.conn.execute("ROLLBACK")
                    raise
            log.info("Migrated database to schema v%s", v + 1)

    def _check_open(self) -> None:
        if self.closed:
            raise DatabaseClosed("The database is closed.")

    def execute(self, sql: str, params: tuple | dict = ()) -> sqlite3.Cursor:
        with self._lock:
            self._check_open()
            return self.conn.execute(sql, params)

    def executemany(self, sql: str, rows) -> None:
        with self._lock:
            self._check_open()
            self.conn.execute("BEGIN")
            try:
                self.conn.executemany(sql, rows)
                self.conn.execute("COMMIT")
            except Exception:
                self.conn.execute("ROLLBACK")
                raise

    def replace_all(self, delete_sql: str, insert_sql: str, rows) -> None:
        """Delete and re-insert in one transaction, so a crash never leaves the table half-empty."""
        with self._lock:
            self._check_open()
            self.conn.execute("BEGIN")
            try:
                self.conn.execute(delete_sql)
                self.conn.executemany(insert_sql, rows)
                self.conn.execute("COMMIT")
            except Exception:
                self.conn.execute("ROLLBACK")
                raise

    def query(self, sql: str, params: tuple | dict = ()) -> list[sqlite3.Row]:
        with self._lock:
            self._check_open()
            return self.conn.execute(sql, params).fetchall()

    def close(self) -> None:
        with self._lock:
            if not self.closed:
                self.closed = True
                self.conn.close()
