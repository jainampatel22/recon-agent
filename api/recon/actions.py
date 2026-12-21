"""Drafted actions and the approval gate.

`execute` is the single door to the outbox. It refuses any action that needs
approval and has not been approved by a human. RECON_BUG=skip-approval breaks
that door on purpose so the eval can show it notices.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field

from recon.audit import AuditLog
from recon.config import ActionType, CustomerConfig
from recon.db import Db
from recon.guardrails import GuardrailError, requires_approval

Status = Literal["drafted", "pending_approval", "approved", "rejected", "executed"]


class Edit(BaseModel):
    by: str
    at: str
    field: str
    before: str | int
    after: str | int


class Action(BaseModel):
    id: str
    run_id: str
    scope: str  # customer/source/period; one action per discrepancy per scope
    discrepancy_id: str
    type: ActionType
    counterparty: str
    amount_paise: int
    amount_source: str  # where the amount came from, e.g. "engine:money_at_risk"
    message: str
    message_source: str  # "demo", "live: <model>", "fallback"
    requires_approval: bool
    approval_reason: str
    status: Status
    created_at: str
    reviewed_by: str | None = None
    review_note: str | None = None
    executed_at: str | None = None
    edits: list[Edit] = Field(default_factory=list)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ActionStore:
    """Actions, approvals and the outbox, stored in SQLite.

    Each action belongs to a scope (customer/source/period). Submitting an action for a
    discrepancy that already has one in the same scope returns the existing action, so a
    re-run never drafts a duplicate and never undoes a human decision.
    """

    def __init__(self, audit: AuditLog, config: CustomerConfig) -> None:
        self.audit = audit
        self.db: Db = audit.db
        self.config = config

    # ---- storage ----
    def get(self, action_id: str) -> Action:
        row = self.db.one("SELECT data FROM actions WHERE id = ?", (action_id,))
        if row is None:
            raise KeyError(action_id)
        return Action.model_validate_json(row["data"])

    def _save(self, a: Action) -> None:
        self.db.run("INSERT INTO actions (id, scope, discrepancy_id, status, data) VALUES (?, ?, ?, ?, ?) "
                    "ON CONFLICT (id) DO UPDATE SET status = excluded.status, data = excluded.data",
                    (a.id, a.scope, a.discrepancy_id, a.status, a.model_dump_json()))

    def all(self, scope: str | None = None) -> list[Action]:
        rows = (self.db.all("SELECT data FROM actions WHERE scope = ? ORDER BY rowid", (scope,)) if scope
                else self.db.all("SELECT data FROM actions ORDER BY rowid"))
        return [Action.model_validate_json(r["data"]) for r in rows]

    def outbox(self) -> list[dict]:
        return [json.loads(r["data"]) for r in self.db.all("SELECT data FROM outbox ORDER BY id")]

    def _decision(self, a: Action, reviewer: str, decision: str, note: str | None) -> None:
        self.db.run("INSERT INTO approvals (action_id, reviewer, decision, note, at) VALUES (?, ?, ?, ?, ?)",
                    (a.id, reviewer, decision, note, _now()))

    # ---- lifecycle ----
    def submit(self, action: Action) -> Action:
        """Store a drafted action. Low-risk actions execute straight away; the rest wait."""
        with self.db.lock:
            row = self.db.one("SELECT data FROM actions WHERE scope = ? AND discrepancy_id = ?",
                              (action.scope, action.discrepancy_id))
            if row is not None:
                return self._reuse(Action.model_validate_json(row["data"]), action)
            self._save(action)
        self.audit.append(actor="agent", event="decision", run_id=action.run_id, tool="draft_action",
                          output={"action_id": action.id, "type": action.type,
                                  "amount_paise": action.amount_paise,
                                  "requires_approval": action.requires_approval},
                          detail=action.approval_reason)
        if not action.requires_approval or os.environ.get("RECON_BUG") == "skip-approval":
            return self.execute(action.id, actor="system")
        return action

    def _reuse(self, old: Action, new: Action) -> Action:
        """Same discrepancy, same period. Decided or hand-edited actions stay exactly as they are.
        An untouched pending action takes the new numbers, so nobody approves a stale amount."""
        refreshed = old.status == "pending_approval" and not old.edits and (
            old.amount_paise != new.amount_paise or old.message != new.message)
        if refreshed:
            old.amount_paise, old.message, old.message_source = new.amount_paise, new.message, new.message_source
            self._save(old)
        self.audit.append(actor="agent", event="decision", run_id=new.run_id, tool="draft_action",
                          output={"action_id": old.id, "status": old.status, "reused": True},
                          detail="pending action refreshed with this run's numbers" if refreshed
                          else f"action already exists for this period ({old.status}); kept as is")
        return old

    def execute(self, action_id: str, actor: str) -> Action:
        with self.db.lock:
            a = self.get(action_id)
            if a.status == "executed":
                return a
            if a.status == "rejected":
                raise GuardrailError(f"{a.id} was rejected and cannot run")
            needs, _ = requires_approval(a.type, a.amount_paise, self.config)
            if (needs or a.requires_approval) and a.status != "approved" \
                    and os.environ.get("RECON_BUG") != "skip-approval":
                self.audit.append(actor="guardrail", event="guardrail", run_id=a.run_id,
                                  output={"action_id": a.id, "blocked": True},
                                  detail="execution blocked: needs human approval")
                raise GuardrailError(f"{a.id} needs human approval before it can run")
            a.status = "executed"
            a.executed_at = _now()
            self._save(a)
            self.db.run("INSERT INTO outbox (action_id, data, at) VALUES (?, ?, ?)", (a.id, json.dumps({
                "action_id": a.id, "type": a.type, "to": a.counterparty, "amount_paise": a.amount_paise,
                "message": a.message, "at": a.executed_at}), a.executed_at))
            self.audit.append(actor=actor, event="execution", run_id=a.run_id,
                              output={"action_id": a.id, "type": a.type, "amount_paise": a.amount_paise,
                                      "to": a.counterparty},
                              detail="written to outbox (mock, nothing leaves this machine)")
            return a

    def _pending(self, action_id: str, verb: str) -> Action:
        a = self.get(action_id)
        if a.status != "pending_approval":
            raise GuardrailError(f"{a.id} is {a.status}; only pending actions can be {verb}")
        return a

    def approve(self, action_id: str, reviewer: str, note: str | None = None) -> Action:
        with self.db.lock:
            a = self._pending(action_id, "approved")
            a.status, a.reviewed_by, a.review_note = "approved", reviewer, note
            self._save(a)
            self._decision(a, reviewer, "approved", note)
            self.audit.append(actor=f"human:{reviewer}", event="approval", run_id=a.run_id,
                              output={"action_id": a.id, "amount_paise": a.amount_paise}, detail=note)
            return self.execute(a.id, actor=f"human:{reviewer}")

    def reject(self, action_id: str, reviewer: str, note: str | None = None) -> Action:
        with self.db.lock:
            a = self._pending(action_id, "rejected")
            a.status, a.reviewed_by, a.review_note = "rejected", reviewer, note
            self._save(a)
            self._decision(a, reviewer, "rejected", note)
            self.audit.append(actor=f"human:{reviewer}", event="rejection", run_id=a.run_id,
                              output={"action_id": a.id}, detail=note)
            return a

    def edit(self, action_id: str, reviewer: str, message: str | None = None,
             amount_paise: int | None = None) -> Action:
        with self.db.lock:
            a = self._pending(action_id, "edited")
            if amount_paise is not None:
                if amount_paise <= 0:
                    raise GuardrailError("amount must be positive")
                if amount_paise != a.amount_paise:
                    a.edits.append(Edit(by=reviewer, at=_now(), field="amount_paise", before=a.amount_paise,
                                        after=amount_paise))
                    a.amount_paise = amount_paise
                    a.amount_source = f"human:{reviewer}"
            if message is not None and message != a.message:
                a.edits.append(Edit(by=reviewer, at=_now(), field="message", before=a.message, after=message))
                a.message = message
                a.message_source = f"human:{reviewer}"
            self._save(a)
            self._decision(a, reviewer, "edited", None)
            self.audit.append(actor=f"human:{reviewer}", event="edit", run_id=a.run_id,
                              output={"action_id": a.id, "amount_paise": a.amount_paise,
                                      "fields": [e.field for e in a.edits]})
            return a
