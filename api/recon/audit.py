"""Append-only audit log. Every tool call, guardrail decision, approval and
execution lands here. Entries are hash-chained so an edited or deleted entry
breaks verification.
"""
from __future__ import annotations

import hashlib
import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel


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
    def __init__(self, path: Path | None = None) -> None:
        self.entries: list[AuditEntry] = []
        self.path = path
        self._lock = threading.Lock()
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("")

    def append(self, *, actor: str, event: str, run_id: str | None = None, tool: str | None = None,
               input: dict | None = None, output: dict | None = None, detail: str | None = None,
               duration_ms: int | None = None) -> AuditEntry:
        with self._lock:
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
            self.entries.append(entry)
            if self.path:
                with self.path.open("a") as fh:
                    fh.write(entry.model_dump_json() + "\n")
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
