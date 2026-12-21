"""Append-only audit log. Every tool call, guardrail decision, approval and
execution lands here. Entries are hash-chained so an edited or deleted entry
breaks verification.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel

from recon.db import Db
from recon.obs import log

# Human decisions and executions also go to the JSON log, so a copy survives outside the
# database if it ever has to be restored from an older backup (drill finding).
MIRRORED = {"approval", "rejection", "edit", "execution", "demo_switch"}


class AuditEntry(BaseModel):
    seq: int
    at: str
    run_id: str | None
    actor: str  # "agent", "engine", "guardrail", "human:<name>", "system"
    event: str  # tool_call, decision, guardrail, approval, rejection, edit, execution
    tool: str | None = None
    input: dict[str, Any] | None = None
    output: dict[str, Any] | None = None
    detail: str | None = None
    duration_ms: int | None = None
    prev_hash: str
    hash: str


class AuditLog:
    """Entries live in the audit table. Appends take a write lock on the database, so the
    API and the ingest CLI can both write to the same chain without breaking it."""

    def __init__(self, db: Db | None = None) -> None:
        self.db = db or Db()

    @property
    def entries(self) -> list[AuditEntry]:
        return [AuditEntry.model_validate_json(r["data"]) for r in self.db.all("SELECT data FROM audit ORDER BY seq")]

    def append(self, *, actor: str, event: str, run_id: str | None = None, tool: str | None = None,
               input: dict | None = None, output: dict | None = None, detail: str | None = None,
               duration_ms: int | None = None) -> AuditEntry:
        with self.db.lock:
            self.db.run("BEGIN IMMEDIATE")
            try:
                last = self.db.one("SELECT seq, data FROM audit ORDER BY seq DESC LIMIT 1")
                body = {
                    "seq": last["seq"] + 1 if last else 1,
                    "at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                    "run_id": run_id, "actor": actor, "event": event, "tool": tool,
                    "input": input, "output": output, "detail": detail, "duration_ms": duration_ms,
                    "prev_hash": AuditEntry.model_validate_json(last["data"]).hash if last else "0" * 64,
                }
                entry = AuditEntry(**body, hash=_digest(body))
                self.db.run("INSERT INTO audit (seq, data) VALUES (?, ?)", (entry.seq, entry.model_dump_json()))
                self.db.run("COMMIT")
            except Exception:
                self.db.run("ROLLBACK")
                raise
        if event in MIRRORED:
            log("audit", seq=entry.seq, audit_event=event, actor=actor, run_id=run_id, output=output,
                hash=entry.hash)
        return entry

    def verify(self) -> bool:
        prev = "0" * 64
        for e in self.entries:
            body = e.model_dump(exclude={"hash"})
            if body["prev_hash"] != prev or _digest(body) != e.hash:
                return False
            prev = e.hash
        return True


def _digest(body: dict) -> str:
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()
