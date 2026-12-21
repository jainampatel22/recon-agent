"""The reconciliation agent. The plan is fixed and short on purpose:
fetch the three sources, match, then explain and draft an action for each
discrepancy. The model writes words; the engine owns every number; the
approval gate owns every risky action.

If a source fails (after its retries), the run carries on with the others and is
marked incomplete. Checks that need the failed source do not run, so nothing that
depends on it is reported as money at risk.
"""
from __future__ import annotations

import json
import logging
import uuid
from datetime import date, datetime, timezone
from typing import Literal

from pydantic import BaseModel

from recon.actions import Action, ActionStore
from recon.audit import AuditLog
from recon.config import CustomerConfig
from recon.connectors.clients import SourceError
from recon.db import Db
from recon.llm import Writer, make_writer
from recon.models import MatchResult, PaymentsBundle, SettlementsBundle
from recon.obs import Timer, log
from recon.tools import Explanation, RunContext, Sources, call_tool

# Which check groups each source feeds. Orders feed everything.
CHECKS_NEEDING = {"store": {"gateway", "marketplace"}, "gateway": {"gateway"}, "marketplace": {"marketplace"}}


class SourceFailure(BaseModel):
    source: str
    reason: str
    attempts: int
    kind: str = "unknown"  # see SourceError; runs saved before v3 have no kind


class RunState(BaseModel):
    run_id: str
    customer: str
    source: str
    as_of: date
    started_at: str
    writer: str
    status: Literal["complete", "incomplete"]
    failed_sources: list[SourceFailure]
    result: MatchResult
    explanations: dict[str, Explanation]
    duration_ms: int | None = None  # missing on runs saved before v3

    @property
    def scope(self) -> str:
        return scope_for(self.customer, self.source, self.as_of)


def scope_for(customer: str, source: str, as_of: date) -> str:
    return f"{customer}/{source}/{as_of.isoformat()}"


def run_agent(sources: Sources, as_of: date, config: CustomerConfig, audit: AuditLog, actions: ActionStore,
              writer: Writer | None = None) -> RunState:
    timer = Timer()
    writer = writer or make_writer(config.name)
    run_id = f"run-{uuid.uuid4().hex[:8]}"
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    ctx = RunContext(run_id=run_id, scope=scope_for(config.slug, sources.label, as_of), as_of=as_of,
                     config=config, sources=sources, writer=writer, audit=audit, actions=actions)
    audit.append(actor="agent", event="run_started", run_id=run_id,
                 input={"as_of": as_of.isoformat(), "customer": config.slug, "source": sources.label,
                        "writer": writer.name})

    failures: list[SourceFailure] = []
    for source, tool in (("store", "fetch_orders"), ("marketplace", "fetch_settlements"),
                         ("gateway", "fetch_payments")):
        try:
            call_tool(ctx, tool)
        except SourceError as exc:
            failures.append(SourceFailure(**exc.as_dict()))
            log("source_failed", logging.WARNING, run_id=run_id, **exc.as_dict())
    ctx.orders = ctx.orders or []
    ctx.payments = ctx.payments or PaymentsBundle(payments=[], refunds=[])
    ctx.settlements = ctx.settlements or SettlementsBundle(lines=[], payouts=[])
    ctx.skip = frozenset(group for f in failures for group in CHECKS_NEEDING[f.source])
    if failures:
        audit.append(actor="guardrail", event="guardrail", run_id=run_id,
                     output={"failed_sources": [f.source for f in failures], "skipped_checks": sorted(ctx.skip)},
                     detail="run marked incomplete: checks that need a failed source were not run")

    result = call_tool(ctx, "match")
    assert isinstance(result, MatchResult)

    for d in result.discrepancies:
        call_tool(ctx, "explain_mismatch", {"discrepancy_id": d.id})
        action = call_tool(ctx, "draft_action", {"discrepancy_id": d.id})
        assert isinstance(action, Action)
        actions.submit(action)

    state = RunState(run_id=run_id, customer=config.slug, source=sources.label, as_of=as_of, started_at=started,
                     writer=writer.name, status="incomplete" if failures else "complete", failed_sources=failures,
                     result=result, explanations=ctx.explanations, duration_ms=timer.ms)
    save_run(audit.db, state)
    audit.append(actor="agent", event="run_finished", run_id=run_id,
                 output={"status": state.status, "discrepancies": len(result.discrepancies),
                         "money_at_risk_paise": result.money_at_risk_paise,
                         "orders_unchecked": result.orders_unchecked})
    log("run_finished", run_id=run_id, customer=config.slug, source=sources.label, status=state.status,
        mismatches=len(result.discrepancies), money_at_risk_paise=result.money_at_risk_paise,
        failed_sources=[f.source for f in failures], duration_ms=state.duration_ms)
    return state


def save_run(db: Db, run: RunState) -> None:
    head = run.model_dump_json(exclude={"result": {"discrepancies"}, "explanations": True})
    with db.lock:
        db.run("INSERT INTO runs (id, customer, source, period, status, started_at, data) VALUES (?, ?, ?, ?, ?, ?, ?)",
               (run.run_id, run.customer, run.source, run.as_of.isoformat(), run.status, run.started_at, head))
        for d in run.result.discrepancies:
            exp = run.explanations.get(d.id)
            db.run("INSERT INTO discrepancies (run_id, id, kind, money_at_risk_paise, data, explanation) "
                   "VALUES (?, ?, ?, ?, ?, ?)", (run.run_id, d.id, d.kind.value, d.money_at_risk_paise,
                                                 d.model_dump_json(), exp.model_dump_json() if exp else None))


def load_run(db: Db, run_id: str) -> RunState | None:
    row = db.one("SELECT data FROM runs WHERE id = ?", (run_id,))
    if row is None:
        return None
    rows = db.all("SELECT data, explanation FROM discrepancies WHERE run_id = ? ORDER BY rowid", (run_id,))
    run = json.loads(row["data"])
    run["result"]["discrepancies"] = [json.loads(r["data"]) for r in rows]
    run["explanations"] = {}
    for r in rows:
        if r["explanation"]:
            exp = json.loads(r["explanation"])
            run["explanations"][exp["discrepancy_id"]] = exp
    return RunState.model_validate(run)


def latest_run(db: Db, customer: str) -> RunState | None:
    row = db.one("SELECT id FROM runs WHERE customer = ? ORDER BY started_at DESC, rowid DESC LIMIT 1", (customer,))
    return load_run(db, row["id"]) if row else None
