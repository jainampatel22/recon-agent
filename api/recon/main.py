"""HTTP API for the dashboard. Also mounts the mock partner portals under /mock
so the demo runs as one process. Set MOCK_BASE_URL to point connectors at
portals running elsewhere.
"""
from __future__ import annotations

import json
import os
import threading
from datetime import date
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from recon.actions import ActionStore
from recon.agent import RunState, run_agent
from recon.audit import AuditLog
from recon.connectors.mock_services import create_mock_app
from recon.config import load_customer
from recon.guardrails import GuardrailError
from recon.llm import llm_mode
from recon.models import KIND_LABELS

ROOT = Path(__file__).resolve().parents[2]
DATASET = os.environ.get("RECON_DATASET", "demo-week")
DATASET_DIR = ROOT / "evals" / "datasets" / DATASET
PORT = int(os.environ.get("API_PORT", "8201"))
MOCK_BASE_URL = os.environ.get("MOCK_BASE_URL", f"http://127.0.0.1:{PORT}/mock")
AUDIT_PATH = Path(os.environ.get("AUDIT_PATH", str(ROOT / "var" / "audit.jsonl")))

CONFIG = load_customer()  # fails fast at startup if the customer file is missing or invalid

app = FastAPI(title="recon-agent API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("WEB_ORIGINS", "http://localhost:3201,http://127.0.0.1:3201").split(","),
    allow_methods=["*"], allow_headers=["*"],
)
MOCK_APP = create_mock_app(DATASET_DIR)
app.mount("/mock", MOCK_APP)


class State:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.audit = AuditLog(AUDIT_PATH)
        self.actions = ActionStore(self.audit, CONFIG)
        self.run: RunState | None = None


STATE = State()


def _as_of() -> date:
    return date.fromisoformat(json.loads((DATASET_DIR / "meta.json").read_text())["as_of"])


def _start_run(force: bool = True) -> RunState:
    with STATE.lock:
        if STATE.run is not None and not force:
            return STATE.run
        if MOCK_BASE_URL == "inprocess":  # tests: talk to the mock portals without a socket
            from fastapi.testclient import TestClient
            client = TestClient(MOCK_APP)
        else:
            client = httpx.Client(base_url=MOCK_BASE_URL, timeout=20)
        with client as http:
            STATE.run = run_agent(http, _as_of(), CONFIG, STATE.audit, STATE.actions)
        return STATE.run


def _ensure_run() -> RunState:
    return STATE.run or _start_run(force=False)


def _run_payload(run: RunState) -> dict:
    r = run.result
    acts = {a.discrepancy_id: a for a in STATE.actions.actions.values() if a.run_id == run.run_id}
    by_kind: dict[str, dict] = {}
    for d in r.discrepancies:
        k = by_kind.setdefault(d.kind.value, {"kind": d.kind.value, "label": KIND_LABELS[d.kind], "count": 0,
                                              "money_at_risk_paise": 0})
        k["count"] += 1
        k["money_at_risk_paise"] += d.money_at_risk_paise
    return {
        "run_id": run.run_id, "as_of": run.as_of.isoformat(), "writer": run.writer, "dataset": DATASET,
        "summary": {
            "orders_total": r.orders_total, "orders_matched": r.orders_matched,
            "orders_pending": r.orders_pending, "discrepancies": len(r.discrepancies),
            "money_at_risk_paise": r.money_at_risk_paise, "checked_paise": r.checked_paise,
            "by_kind": sorted(by_kind.values(), key=lambda x: -x["money_at_risk_paise"]),
            "pending_approval": sum(1 for a in acts.values() if a.status == "pending_approval"),
        },
        "discrepancies": [{
            **d.model_dump(mode="json"),
            "explanation": run.explanations[d.id].model_dump() if d.id in run.explanations else None,
            "action": acts[d.id].model_dump() if d.id in acts else None,
        } for d in r.discrepancies],
    }


class Review(BaseModel):
    reviewer: str
    note: str | None = None


class EditBody(BaseModel):
    reviewer: str
    message: str | None = None
    amount_paise: int | None = None


@app.get("/api/health")
def health():
    return {"status": "ok", "llm_mode": llm_mode(), "dataset": DATASET,
            "customer": CONFIG.slug, "approval_threshold_paise": CONFIG.approval_threshold_paise, "recon_bug": os.environ.get("RECON_BUG")}


@app.post("/api/runs")
def new_run():
    return _run_payload(_start_run())


@app.get("/api/config")
def config():
    return CONFIG.model_dump()


@app.get("/api/runs/latest")
def latest_run():
    return _run_payload(_ensure_run())


@app.get("/api/discrepancies/{discrepancy_id}")
def get_discrepancy(discrepancy_id: str):
    payload = _run_payload(_ensure_run())
    for d in payload["discrepancies"]:
        if d["id"] == discrepancy_id:
            return d
    raise HTTPException(404, "not found")


@app.get("/api/actions")
def list_actions(status: str | None = None):
    run = _ensure_run()
    items = [a for a in STATE.actions.actions.values() if a.run_id == run.run_id]
    if status:
        items = [a for a in items if a.status == status]
    return [a.model_dump() for a in items]


def _act(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs).model_dump()
    except KeyError:
        raise HTTPException(404, "action not found")
    except GuardrailError as exc:
        raise HTTPException(409, str(exc))


@app.post("/api/actions/{action_id}/approve")
def approve(action_id: str, body: Review):
    return _act(STATE.actions.approve, action_id, body.reviewer, body.note)


@app.post("/api/actions/{action_id}/reject")
def reject(action_id: str, body: Review):
    return _act(STATE.actions.reject, action_id, body.reviewer, body.note)


@app.patch("/api/actions/{action_id}")
def edit(action_id: str, body: EditBody):
    return _act(STATE.actions.edit, action_id, body.reviewer, body.message, body.amount_paise)


@app.post("/api/actions/{action_id}/execute")
def force_execute(action_id: str):
    """Exists so the guardrail can be seen refusing a direct call."""
    return _act(STATE.actions.execute, action_id, "api")


@app.get("/api/audit")
def audit(limit: int = 500):
    _ensure_run()
    entries = STATE.audit.entries[-limit:]
    return {"verified": STATE.audit.verify(), "total": len(STATE.audit.entries),
            "entries": [e.model_dump() for e in reversed(entries)]}


@app.get("/api/outbox")
def outbox():
    return STATE.actions.outbox
