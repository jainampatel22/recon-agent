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
    """Entries live in the audit table. They are also kept in memory so verify() is cheap."""

    def __init__(self, db: Db | None = None) -> None:
        self.db = db or Db()
        self.entries = [AuditEntry.model_validate_json(r["data"])
                        for r in self.db.all("SELECT data FROM audit ORDER BY seq")]

    def append(self, *, actor: str, event: str, run_id: str | None = None, tool: str | None = None,
               input: dict | None = None, output: dict | None = None, detail: str | None = None,
               duration_ms: int | None = None) -> AuditEntry:
        with self.db.lock:
            prev = self.entries[-1].hash if self.entries else "0" * 64
            body = {
                "seq": len(self.entries) + 1,
                "at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                "run_id": run_id, "actor": actor, "event": event, "tool": tool,
                "input": input, "output": output, "detail": detail, "duration_ms": duration_ms,
                "prev_hash": prev,
            }
            digest = hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()
            entry = AuditEntry(**body, hash=digest)
            self.db.run("INSERT INTO audit (seq, data) VALUES (?, ?)", (entry.seq, entry.model_dump_json()))
            self.entries.append(entry)
            return entry

    def verify(self) -> bool:
        prev = "0" * 64
        for e in self.entries:
            body = e.model_dump(exclude={"hash"})
            if body["prev_hash"] != prev:
                return False
            if hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest() != e.hash:
                return False
            prev = e.hash
        return True
