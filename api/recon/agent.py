"""The reconciliation agent. The plan is fixed and short on purpose:
fetch the three sources, match, then explain and draft an action for each
discrepancy. The model writes words; the engine owns every number; the
approval gate owns every risky action.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date

import httpx

from recon.actions import Action, ActionStore
from recon.audit import AuditLog
from recon.config import CustomerConfig
from recon.connectors.clients import GatewayConnector, MarketplaceConnector, StoreConnector
from recon.llm import Writer, make_writer
from recon.models import MatchResult
from recon.tools import Explanation, RunContext, call_tool


@dataclass
class RunState:
    run_id: str
    as_of: date
    result: MatchResult
    explanations: dict[str, Explanation]
    action_ids: list[str]
    writer: str


def run_agent(http: httpx.Client, as_of: date, config: CustomerConfig, audit: AuditLog, actions: ActionStore,
              writer: Writer | None = None) -> RunState:
    writer = writer or make_writer(config.name)
    run_id = f"run-{uuid.uuid4().hex[:8]}"
    ctx = RunContext(run_id=run_id, as_of=as_of, config=config, store=StoreConnector(http), gateway=GatewayConnector(http),
                     marketplace=MarketplaceConnector(http), writer=writer, audit=audit, actions=actions)
    audit.append(actor="agent", event="run_started", run_id=run_id,
                 input={"as_of": as_of.isoformat(), "customer": config.slug, "writer": writer.name})

    call_tool(ctx, "fetch_orders")
    call_tool(ctx, "fetch_settlements")
    call_tool(ctx, "fetch_payments")
    result = call_tool(ctx, "match")
    assert isinstance(result, MatchResult)

    action_ids: list[str] = []
    for d in result.discrepancies:
        call_tool(ctx, "explain_mismatch", {"discrepancy_id": d.id})
        action = call_tool(ctx, "draft_action", {"discrepancy_id": d.id})
        assert isinstance(action, Action)
        actions.submit(action)
        action_ids.append(action.id)

    pending = sum(1 for i in action_ids if actions.actions[i].status == "pending_approval")
    audit.append(actor="agent", event="run_finished", run_id=run_id,
                 output={"discrepancies": len(result.discrepancies),
                         "money_at_risk_paise": result.money_at_risk_paise,
                         "actions": len(action_ids), "pending_approval": pending})
    return RunState(run_id=run_id, as_of=as_of, result=result, explanations=ctx.explanations,
                    action_ids=action_ids, writer=writer.name)
