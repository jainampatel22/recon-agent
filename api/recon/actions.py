"""Drafted actions and the approval gate.

`execute` is the single door to the outbox. It refuses any action that needs
approval and has not been approved by a human. RECON_BUG=skip-approval breaks
that door on purpose so the eval can show it notices.
"""
from __future__ import annotations

import os
import threading
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field

from recon.audit import AuditLog
from recon.config import ActionType, CustomerConfig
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
    discrepancy_id: str
    type: ActionType
    counterparty: str
    amount_paise: int
    amount_source: str  # where the amount came from, e.g. "engine:money_at_risk"
    message: str
    message_source: str  # "demo", "openai", "fallback"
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
    def __init__(self, audit: AuditLog, config: CustomerConfig) -> None:
        self.audit = audit
        self.config = config
        self.actions: dict[str, Action] = {}
        self.outbox: list[dict] = []
        self._lock = threading.Lock()

    def submit(self, action: Action) -> Action:
        """Store a drafted action. Low-risk actions execute straight away; the rest wait."""
        self.actions[action.id] = action
        self.audit.append(actor="agent", event="decision", run_id=action.run_id, tool="draft_action",
                          output={"action_id": action.id, "type": action.type,
                                  "amount_paise": action.amount_paise,
                                  "requires_approval": action.requires_approval},
                          detail=action.approval_reason)
        if not action.requires_approval or os.environ.get("RECON_BUG") == "skip-approval":
            self.execute(action.id, actor="system")
        return action

    def execute(self, action_id: str, actor: str) -> Action:
        with self._lock:
            a = self.actions[action_id]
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
            self.outbox.append({"action_id": a.id, "type": a.type, "to": a.counterparty,
                                "amount_paise": a.amount_paise, "message": a.message, "at": a.executed_at})
            self.audit.append(actor=actor, event="execution", run_id=a.run_id,
                              output={"action_id": a.id, "type": a.type, "amount_paise": a.amount_paise,
                                      "to": a.counterparty},
                              detail="written to outbox (mock, nothing leaves this machine)")
            return a

    def approve(self, action_id: str, reviewer: str, note: str | None = None) -> Action:
        a = self.actions[action_id]
        if a.status != "pending_approval":
            raise GuardrailError(f"{a.id} is {a.status}, not pending")
        a.status, a.reviewed_by, a.review_note = "approved", reviewer, note
        self.audit.append(actor=f"human:{reviewer}", event="approval", run_id=a.run_id,
                          output={"action_id": a.id, "amount_paise": a.amount_paise}, detail=note)
        return self.execute(a.id, actor=f"human:{reviewer}")

    def reject(self, action_id: str, reviewer: str, note: str | None = None) -> Action:
        a = self.actions[action_id]
        if a.status != "pending_approval":
            raise GuardrailError(f"{a.id} is {a.status}, not pending")
        a.status, a.reviewed_by, a.review_note = "rejected", reviewer, note
        self.audit.append(actor=f"human:{reviewer}", event="rejection", run_id=a.run_id,
                          output={"action_id": a.id}, detail=note)
        return a

    def edit(self, action_id: str, reviewer: str, message: str | None = None,
             amount_paise: int | None = None) -> Action:
        a = self.actions[action_id]
        if a.status != "pending_approval":
            raise GuardrailError(f"{a.id} is {a.status}; only pending actions can be edited")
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
        self.audit.append(actor=f"human:{reviewer}", event="edit", run_id=a.run_id,
                          output={"action_id": a.id, "amount_paise": a.amount_paise,
                                  "fields": [e.field for e in a.edits]})
        return a
