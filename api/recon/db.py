"""SQLite storage (stdlib sqlite3). One connection, one lock, autocommit.

Migrations are plain .sql files in recon/migrations, applied in name order and
recorded in schema_migrations, so a restart never re-applies one.

WAL journal: readers (the dashboard, health, metrics) keep working while another
process holds the write lock. A write waits RECON_DB_BUSY_TIMEOUT_MS, then fails.
A damaged file is refused at startup instead of serving 500s (found in the drill).
"""
from __future__ import annotations

import os
import sqlite3
import threading
from pathlib import Path

MIGRATIONS = Path(__file__).parent / "migrations"


class DatabaseCorrupt(Exception):
    pass


class Db:
    def __init__(self, path: str | Path = ":memory:") -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.busy_ms = int(os.environ.get("RECON_DB_BUSY_TIMEOUT_MS", "5000"))
        self.conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None,
                                    timeout=self.busy_ms / 1000)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        problem = self.integrity()
        if problem != "ok":
            self.conn.close()
            raise DatabaseCorrupt(f"{self.path} failed its integrity check ({problem}). Do not delete it. "
                                  "Restore the latest good backup: see 'Restore' in docs/RUNBOOK.md")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.execute("PRAGMA foreign_keys = ON")
        self._migrate()

    def integrity(self) -> str:
        """'ok', or what SQLite says is wrong. quick_check reads every page: milliseconds at this size."""
        try:
            with self.lock:
                return self.conn.execute("PRAGMA quick_check(1)").fetchone()[0]
        except sqlite3.DatabaseError as exc:
            return str(exc)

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
        """Take and release the write lock. Raises sqlite3.OperationalError if another process holds it.
        Waits at most half a second, so a probe answers 503 quickly instead of hanging (drill finding)."""
        with self.lock:
            self.conn.execute("PRAGMA busy_timeout = 500")
            try:
                self.conn.execute("BEGIN IMMEDIATE")
                self.conn.execute("ROLLBACK")
            finally:
                self.conn.execute(f"PRAGMA busy_timeout = {self.busy_ms}")

    def all(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        with self.lock:
            return self.conn.execute(sql, params).fetchall()

    def one(self, sql: str, params: tuple = ()) -> sqlite3.Row | None:
        rows = self.all(sql, params)
        return rows[0] if rows else None

    def run(self, sql: str, params: tuple = ()) -> None:
        with self.lock:
            self.conn.execute(sql, params)
