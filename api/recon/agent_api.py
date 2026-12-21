"""Read-only routes for assistants (MCP clients), used by the MCP server in mcp/.

Every route needs `Authorization: Bearer <RECON_READ_TOKEN>`. There is no route here
that approves, rejects, edits or executes anything, and none that starts a run: an
assistant can look and draft, a person decides in the dashboard.
"""
from __future__ import annotations

import hmac
import os
from typing import Callable

from fastapi import APIRouter, Depends, Header, HTTPException

from recon.agent import RunState

PENDING = "pending_approval"


def require_read_token(authorization: str | None = Header(None)) -> None:
    expected = os.environ.get("RECON_READ_TOKEN", "")
    given = (authorization or "").removeprefix("Bearer ").strip()
    if not expected:
        raise HTTPException(503, "read access for assistants is off: set RECON_READ_TOKEN on the API")
    if not hmac.compare_digest(given.encode(), expected.encode()):
        raise HTTPException(401, "missing or wrong read token")


def make_router(latest: Callable[[], RunState | None], payload: Callable[[RunState], dict]) -> APIRouter:
    """latest() returns the saved latest run without starting one; payload() is the dashboard's JSON."""
    router = APIRouter(prefix="/api/agent", dependencies=[Depends(require_read_token)])

    def run_data() -> dict:
        run = latest()
        if run is None:
            raise HTTPException(404, "no run yet: start one from the dashboard")
        return payload(run)

    def one(discrepancy_id: str) -> tuple[dict, dict]:
        data = run_data()
        for d in data["discrepancies"]:
            if d["id"] == discrepancy_id:
                return data, d
        raise HTTPException(404, f"no mismatch {discrepancy_id} in run {data['run_id']}")

    @router.get("/mismatches")
    def list_mismatches(kind: str | None = None, status: str | None = None, limit: int = 50):
        data = run_data()
        rows = [{"id": d["id"], "kind": d["kind"], "title": d["title"], "order_id": d["order_id"],
                 "money_at_risk_paise": d["money_at_risk_paise"],
                 "action_status": d["action"]["status"] if d["action"] else None}
                for d in data["discrepancies"]
                if (kind is None or d["kind"] == kind)
                and (status is None or (d["action"] and d["action"]["status"] == status))]
        return {"run_id": data["run_id"], "as_of": data["as_of"], "run_status": data["status"],
                "failed_sources": data["failed_sources"], "total": len(rows), "mismatches": rows[:max(1, limit)]}

    @router.get("/mismatches/{discrepancy_id}")
    def get_mismatch(discrepancy_id: str):
        data, d = one(discrepancy_id)
        return {"run_id": data["run_id"], **{k: v for k, v in d.items() if k not in ("explanation", "action")}}

    @router.get("/mismatches/{discrepancy_id}/explanation")
    def explain_mismatch(discrepancy_id: str):
        _, d = one(discrepancy_id)
        return {"id": d["id"], "expected_paise": d["expected_paise"], "actual_paise": d["actual_paise"],
                "money_at_risk_paise": d["money_at_risk_paise"], "explanation": d["explanation"],
                "evidence": d["evidence"]}

    @router.get("/mismatches/{discrepancy_id}/draft")
    def draft_action(discrepancy_id: str):
        _, d = one(discrepancy_id)
        if d["action"] is None:
            raise HTTPException(404, f"no action drafted for {discrepancy_id}")
        a = d["action"]
        return {**{k: a[k] for k in ("id", "type", "counterparty", "amount_paise", "amount_source", "message",
                                     "requires_approval", "approval_reason", "status")},
                "next_step": f"A person reviews this at /app/mismatches/{d['id']}" if a["status"] == PENDING
                else f"Already {a['status']}; nothing to do"}

    @router.get("/approvals/pending")
    def list_pending_approvals():
        data = run_data()
        rows = [{"action_id": d["action"]["id"], "mismatch_id": d["id"], "type": d["action"]["type"],
                 "amount_paise": d["action"]["amount_paise"], "counterparty": d["action"]["counterparty"],
                 "approval_reason": d["action"]["approval_reason"], "created_at": d["action"]["created_at"]}
                for d in data["discrepancies"] if d["action"] and d["action"]["status"] == PENDING]
        return {"run_id": data["run_id"], "pending": len(rows), "approvals": rows,
                "how_to_decide": "Only a person can approve or reject, in the dashboard at /app/approvals"}

    return router
