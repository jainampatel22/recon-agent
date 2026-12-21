"""SQLite storage (stdlib sqlite3). One connection, one lock, autocommit.

Migrations are plain .sql files in recon/migrations, applied in name order and
recorded in schema_migrations, so a restart never re-applies one.
"""
from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

MIGRATIONS = Path(__file__).parent / "migrations"


class Db:
    def __init__(self, path: str | Path = ":memory:") -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.lock = threading.RLock()
        self._migrate()

    def _migrate(self) -> None:
        with self.lock:
            self.conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (name TEXT PRIMARY KEY)")
            done = {r["name"] for r in self.conn.execute("SELECT name FROM schema_migrations")}
            for f in sorted(MIGRATIONS.glob("*.sql")):
                if f.name not in done:
                    self.conn.executescript("BEGIN;" + f.read_text() +
                                            f";INSERT INTO schema_migrations VALUES ('{f.name}');COMMIT;")

    def pending_migrations(self) -> list[str]:
        done = {r["name"] for r in self.all("SELECT name FROM schema_migrations")}
        return [f.name for f in sorted(MIGRATIONS.glob("*.sql")) if f.name not in done]

    def check_writable(self) -> None:
        """Take and release the write lock. Raises sqlite3.OperationalError if another process holds it."""
        with self.lock:
            self.conn.execute("BEGIN IMMEDIATE")
            self.conn.execute("ROLLBACK")

    def all(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        with self.lock:
            return self.conn.execute(sql, params).fetchall()

    def one(self, sql: str, params: tuple = ()) -> sqlite3.Row | None:
        rows = self.all(sql, params)
        return rows[0] if rows else None

    def run(self, sql: str, params: tuple = ()) -> None:
        with self.lock:
            self.conn.execute(sql, params)
