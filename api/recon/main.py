"""HTTP API for the dashboard. Also mounts the mock partner portals under /mock
so the demo runs as one process. Set MOCK_BASE_URL to point connectors at
portals running elsewhere.

Startup loads and validates the customer config (RECON_CUSTOMER) and opens the
SQLite database (RECON_DB). Both fail loudly if something is wrong.

On Vercel (VERCEL is set) the filesystem is read-only except /tmp and instances
are short-lived: the database goes to /tmp, the connectors call the mock portals
in-process, and each new instance seeds the demo run at startup with the
rule-based writer, so a cold start never spends model calls.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import re
import sqlite3
import threading
from datetime import date, datetime, timezone
from pathlib import Path

import httpx
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel

from recon.actions import ActionStore
from recon.agent import RunState, latest_run, load_run, run_agent
from recon.agent_api import make_router
from recon.audit import AuditLog
from recon.config import list_customers, load_customer
from recon.connectors.clients import PortalSources
from recon.connectors.mock_services import MODES, SOURCES, create_mock_app
from recon.db import DatabaseCorrupt, Db
from recon.guardrails import GuardrailError
from recon.imports import ImportReport, import_and_run, load_import_files
from recon.llm import CLIENT_IP, TemplateWriter, live_provider, llm_mode
from recon import metrics
from recon.models import KIND_LABELS
from recon.obs import REQUEST_ID, Timer, log, new_request_id, setup_logging

ROOT = Path(__file__).resolve().parents[2]
ON_VERCEL = bool(os.environ.get("VERCEL"))  # public demo on serverless: /tmp database, data resets
DATASET = os.environ.get("RECON_DATASET", "demo-week")
DATASET_DIR = ROOT / "evals" / "datasets" / DATASET
PORT = int(os.environ.get("API_PORT", "8201"))
MOCK_BASE_URL = os.environ.get("MOCK_BASE_URL", "inprocess" if ON_VERCEL else f"http://127.0.0.1:{PORT}/mock")
DEFAULT_DB = "/tmp/recon-agent/recon.db" if ON_VERCEL else str(ROOT / "var" / "recon.db")
SOURCE_TIMEOUT_S = float(os.environ.get("SOURCE_TIMEOUT_S", "3"))
# Weekly runs: a run older than 8 days means the schedule stopped.
STALE_AFTER_S = int(os.environ.get("RECON_STALE_AFTER_S", str(8 * 86400)))

setup_logging()
CONFIG = load_customer()  # fails fast at startup if the customer file is missing or invalid
try:
    DB = Db(os.environ.get("RECON_DB", DEFAULT_DB))
except DatabaseCorrupt as exc:
    log("db_corrupt", logging.CRITICAL, error=str(exc))
    raise SystemExit(3)
AUDIT = AuditLog(DB)
ACTIONS = ActionStore(AUDIT, CONFIG)
RUN_LOCK = threading.RLock()

app = FastAPI(title="recon-agent API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("WEB_ORIGINS", "http://localhost:3201,http://127.0.0.1:3201").split(","),
    allow_methods=["*"], allow_headers=["*"],
)
MOCK_APP = create_mock_app(DATASET_DIR)
app.mount("/mock", MOCK_APP)
QUIET_PATHS = {"/api/metrics", "/api/health", "/api/ready"}  # scraped every few seconds; log only failures
HTTP_REQUESTS: dict[str, int] = {}


def client_ip(request: Request) -> str:
    """The visitor, for the model-call rate limit. Vercel puts the real client first in these headers."""
    for header in ("x-vercel-forwarded-for", "x-forwarded-for", "x-real-ip"):
        if value := request.headers.get(header, "").split(",")[0].strip():
            return value
    return request.client.host if request.client else "unknown"


# Public demo on serverless: several instances answer one visitor, each with its own /tmp database.
# The browser keeps a short journal of the decisions it made (approve, reject, edit, outage switch) and
# sends it with every request; an instance replays the ones it has not seen, through the same functions
# and guardrails as the real call. Off unless on Vercel or RECON_DEMO_JOURNAL=1.
JOURNAL_MAX = 50
APPLIED_OPS: set[str] = set()
_JOURNAL_ROUTES = [
    ("POST", re.compile(r"^/api/actions/([^/]+)/approve$"), "approve"),
    ("POST", re.compile(r"^/api/actions/([^/]+)/reject$"), "reject"),
    ("PATCH", re.compile(r"^/api/actions/([^/]+)$"), "edit"),
    ("POST", re.compile(r"^/api/demo/outage$"), "outage"),
]


def journal_on() -> bool:
    return ON_VERCEL or os.environ.get("RECON_DEMO_JOURNAL") == "1"


def _apply_journal_entry(method: str, path: str, body: dict) -> None:
    for m, pattern, op in _JOURNAL_ROUTES:
        match = pattern.match(path)
        if m != method or not match:
            continue
        if op == "outage":
            set_outage(Outage(**body))
        elif op == "edit":
            e = EditBody(**body)
            ACTIONS.edit(match.group(1), e.reviewer, e.message, e.amount_paise)
        else:
            r = Review(**body)
            (ACTIONS.approve if op == "approve" else ACTIONS.reject)(match.group(1), r.reviewer, r.note)
        return


def replay_journal(header: str) -> int:
    """Apply journal entries this instance has not seen. Returns how many were applied."""
    try:
        entries = json.loads(base64.urlsafe_b64decode(header + "=" * (-len(header) % 4)))[-JOURNAL_MAX:]
    except ValueError:
        return 0
    applied = 0
    for e in entries if isinstance(entries, list) else []:
        op_id = str(e.get("id", "")) if isinstance(e, dict) else ""
        if not op_id or op_id in APPLIED_OPS:
            continue
        APPLIED_OPS.add(op_id)
        try:
            current_run()
            _apply_journal_entry(str(e.get("method", "")).upper(), str(e.get("path", "")), e.get("body") or {})
            applied += 1
        except (KeyError, GuardrailError, ValueError, TypeError, HTTPException):
            pass  # already decided here, or no longer valid: the guardrails answer the same as for a real call
    if applied:
        AUDIT.append(actor="system", event="demo_replay",
                     detail=f"public demo: replayed {applied} decision(s) this browser made on another instance")
    return applied


@app.middleware("http")
async def request_log(request: Request, call_next):
    rid = new_request_id(request.headers.get("x-request-id"))
    token = REQUEST_ID.set(rid)
    ip_token = CLIENT_IP.set(client_ip(request))
    timer = Timer()
    try:
        if journal_on():
            if journal := request.headers.get("x-demo-journal"):
                replay_journal(journal)
            if op_id := request.headers.get("x-demo-op"):
                APPLIED_OPS.add(op_id)  # this instance applies it now; never replay it here
        response = await call_next(request)
    except sqlite3.OperationalError as exc:  # locked or busy: someone else holds the write lock
        log("db_busy", logging.ERROR, method=request.method, path=request.url.path, error=str(exc))
        response = JSONResponse({"detail": f"database busy ({exc}), try again shortly", "request_id": rid},
                                status_code=503, headers={"Retry-After": "10"})
    except sqlite3.DatabaseError as exc:
        log("db_error", logging.ERROR, method=request.method, path=request.url.path, error=str(exc))
        response = JSONResponse({"detail": f"database unavailable ({exc}); see docs/RUNBOOK.md",
                                 "request_id": rid}, status_code=503)
    except Exception:
        log("request_failed", logging.ERROR, exc_info=True, method=request.method, path=request.url.path)
        response = JSONResponse({"detail": "internal error", "request_id": rid}, status_code=500)
    response.headers["X-Request-ID"] = rid
    code = str(response.status_code)
    HTTP_REQUESTS[code] = HTTP_REQUESTS.get(code, 0) + 1
    if request.url.path not in QUIET_PATHS or response.status_code >= 400:
        log("request", logging.WARNING if response.status_code >= 500 else logging.INFO,
            method=request.method, path=request.url.path, status=response.status_code, duration_ms=timer.ms)
    REQUEST_ID.reset(token)
    CLIENT_IP.reset(ip_token)
    return response


def _portal_as_of() -> date:
    return date.fromisoformat(json.loads((DATASET_DIR / "meta.json").read_text())["as_of"])


def _http_client():
    if MOCK_BASE_URL == "inprocess":  # tests: talk to the mock portals without a socket
        from fastapi.testclient import TestClient
        return TestClient(MOCK_APP)
    return httpx.Client(base_url=MOCK_BASE_URL, timeout=SOURCE_TIMEOUT_S)


def start_portal_run(writer=None) -> RunState:
    with RUN_LOCK, _http_client() as http:
        return run_agent(PortalSources(http, f"portal:{DATASET}"), _portal_as_of(), CONFIG, AUDIT, ACTIONS,
                         writer=writer)


def current_run() -> RunState:
    """The latest run, seeding one if there is none. The seed uses the rule-based writer: opening a page
    never spends model calls. "Run again" (POST /api/runs) uses the live model when a key is set."""
    run = latest_run(DB, CONFIG.slug)
    if run is None:
        with RUN_LOCK:  # the first page load fires several requests; only one of them should run
            run = latest_run(DB, CONFIG.slug) or start_portal_run(TemplateWriter(CONFIG.name))
    return run


def _run_payload(run: RunState) -> dict:
    r = run.result
    ids = {d.id for d in r.discrepancies}
    acts = {a.discrepancy_id: a for a in ACTIONS.all(run.scope) if a.discrepancy_id in ids}
    by_kind: dict[str, dict] = {}
    for d in r.discrepancies:
        k = by_kind.setdefault(d.kind.value, {"kind": d.kind.value, "label": KIND_LABELS[d.kind], "count": 0,
                                              "money_at_risk_paise": 0})
        k["count"] += 1
        k["money_at_risk_paise"] += d.money_at_risk_paise
    return {
        "run_id": run.run_id, "as_of": run.as_of.isoformat(), "writer": run.writer, "dataset": run.source,
        "customer": run.customer, "started_at": run.started_at, "status": run.status,
        "failed_sources": [f.model_dump() for f in run.failed_sources],
        "summary": {
            "orders_total": r.orders_total, "orders_matched": r.orders_matched,
            "orders_pending": r.orders_pending, "orders_unchecked": r.orders_unchecked,
            "discrepancies": len(r.discrepancies),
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


# Read-only routes for the MCP server (mcp/). They never start a run and cannot decide anything.
app.include_router(make_router(lambda: latest_run(DB, CONFIG.slug), _run_payload))


class Review(BaseModel):
    reviewer: str
    note: str | None = None


class EditBody(BaseModel):
    reviewer: str
    message: str | None = None
    amount_paise: int | None = None


class Outage(BaseModel):
    source: str | None = None
    mode: str = "down"


def _llm_info() -> dict:
    p = live_provider()
    return {"mode": "live" if p else "demo", "provider": p.name if p else None, "model": p.model if p else None}


@app.get("/api/health")
def health():
    """Is the service alive and is the data fresh. 503 only when the database cannot be read."""
    db, last_run = "ok", None
    try:
        row = DB.one("SELECT id, status, started_at FROM runs WHERE customer = ? "
                     "ORDER BY started_at DESC, rowid DESC LIMIT 1", (CONFIG.slug,))
    except sqlite3.Error as exc:
        db, row = f"error: {exc}", None
    if row:
        age = int((datetime.now(timezone.utc) - datetime.fromisoformat(row["started_at"])).total_seconds())
        last_run = {"run_id": row["id"], "status": row["status"], "started_at": row["started_at"],
                    "age_s": age, "stale": age > STALE_AFTER_S}
    degraded = last_run is None or last_run["stale"] or last_run["status"] != "complete"
    status = "down" if db != "ok" else "degraded" if degraded else "ok"
    body = {"status": status, "checks": {"db": db, "config": f"config/customers/{CONFIG.slug}.yaml",
                                         "last_run": last_run},
            "llm_mode": llm_mode(), "llm": _llm_info(), "public_demo": ON_VERCEL,
            "dataset": f"portal:{DATASET}", "customer": CONFIG.slug,
            "customer_name": CONFIG.name, "outage": MOCK_APP.state.outage, "recon_bug": os.environ.get("RECON_BUG")}
    return JSONResponse(body, status_code=503 if status == "down" else 200)


@app.get("/api/ready")
def ready():
    """Can this process take traffic: database intact, writable and every migration applied."""
    problem = DB.integrity()
    if problem != "ok":
        return JSONResponse({"ready": False, "reason": f"database damaged: {problem}"}, status_code=503)
    try:
        DB.check_writable()
        pending = DB.pending_migrations()
    except sqlite3.Error as exc:
        return JSONResponse({"ready": False, "reason": f"database: {exc}"}, status_code=503)
    if pending:
        return JSONResponse({"ready": False, "reason": f"migrations not applied: {pending}"}, status_code=503)
    return {"ready": True}


@app.get("/api/metrics", response_class=PlainTextResponse)
def prometheus_metrics():
    return PlainTextResponse(metrics.render(DB, CONFIG.slug, HTTP_REQUESTS),
                             media_type="text/plain; version=0.0.4")


@app.get("/api/config")
def config():
    return {"active": CONFIG.model_dump(), "available": list_customers(),
            "file": f"config/customers/{CONFIG.slug}.yaml"}


class RunRequest(BaseModel):
    source: str = "portal"  # "portal" or "import:<id>"


@app.post("/api/runs")
def new_run(body: RunRequest | None = None):
    source = body.source if body else "portal"
    if source.startswith("import:"):
        saved = load_import_files(DB, source.removeprefix("import:"))
        if saved is None:
            raise HTTPException(404, "import not found")
        with RUN_LOCK:
            return _run_payload(import_and_run(saved[0], saved[1], CONFIG, AUDIT, ACTIONS)[1])
    return _run_payload(start_portal_run())


@app.post("/api/imports")
def create_import(files: list[UploadFile] = File(...), as_of: date | None = None):
    """Upload real export files (CSV). Returns what was accepted, every rejected row, and the run."""
    data = {f.filename or f"file{i}.csv": f.file.read() for i, f in enumerate(files)}
    with RUN_LOCK:
        report, run = import_and_run(data, as_of or date.today(), CONFIG, AUDIT, ACTIONS)
    return {"report": report.model_dump(mode="json"), "run": _run_payload(run)}


@app.get("/api/imports")
def list_imports():
    rows = DB.all("SELECT id, created_at, report FROM imports ORDER BY created_at DESC")
    return [{"import_id": r["id"], "created_at": r["created_at"],
             "report": ImportReport.model_validate_json(r["report"]).model_dump(mode="json")} for r in rows]


@app.get("/api/runs")
def list_runs(limit: int = 20):
    rows = DB.all("SELECT id, source, period, status, started_at, data FROM runs WHERE customer = ? "
                  "ORDER BY started_at DESC, rowid DESC LIMIT ?", (CONFIG.slug, limit))
    out = []
    for row in rows:
        data = json.loads(row["data"])
        out.append({"run_id": row["id"], "source": row["source"], "as_of": row["period"], "status": row["status"],
                    "started_at": row["started_at"], "money_at_risk_paise": data["result"]["money_at_risk_paise"],
                    "failed_sources": [f["source"] for f in data["failed_sources"]]})
    return out


@app.get("/api/runs/latest")
def get_latest_run():
    return _run_payload(current_run())


@app.get("/api/runs/{run_id}")
def get_run(run_id: str):
    run = load_run(DB, run_id)
    if run is None:
        raise HTTPException(404, "run not found")
    return _run_payload(run)


@app.get("/api/discrepancies/{discrepancy_id}")
def get_discrepancy(discrepancy_id: str):
    for d in _run_payload(current_run())["discrepancies"]:
        if d["id"] == discrepancy_id:
            return d
    raise HTTPException(404, "not found")


@app.get("/api/actions")
def list_actions(status: str | None = None):
    run = current_run()
    ids = {d.id for d in run.result.discrepancies}
    items = [a for a in ACTIONS.all(run.scope) if a.discrepancy_id in ids]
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
    return _act(ACTIONS.approve, action_id, body.reviewer, body.note)


@app.post("/api/actions/{action_id}/reject")
def reject(action_id: str, body: Review):
    return _act(ACTIONS.reject, action_id, body.reviewer, body.note)


@app.patch("/api/actions/{action_id}")
def edit(action_id: str, body: EditBody):
    return _act(ACTIONS.edit, action_id, body.reviewer, body.message, body.amount_paise)


@app.post("/api/actions/{action_id}/execute")
def force_execute(action_id: str):
    """Exists so the guardrail can be seen refusing a direct call."""
    return _act(ACTIONS.execute, action_id, "api")


@app.get("/api/audit")
def audit(limit: int = 500):
    current_run()
    entries = AUDIT.entries[-limit:]
    return {"verified": AUDIT.verify(), "total": len(AUDIT.entries),
            "entries": [e.model_dump() for e in reversed(entries)]}


@app.get("/api/outbox")
def outbox():
    return ACTIONS.outbox()


@app.get("/api/demo/outage")
def get_outage():
    return MOCK_APP.state.outage


@app.post("/api/demo/outage")
def set_outage(body: Outage):
    """Demo switch: make one mock portal fail so the incomplete-run path can be seen."""
    if body.source is not None and (body.source not in SOURCES or body.mode not in MODES):
        raise HTTPException(422, f"source must be one of {SOURCES} and mode one of {MODES}")
    MOCK_APP.state.outage = {"source": body.source, "mode": body.mode if body.source else None}
    AUDIT.append(actor="human:operator", event="demo_switch", output=MOCK_APP.state.outage,
                 detail="simulated outage set" if body.source else "simulated outage cleared")
    return MOCK_APP.state.outage


if ON_VERCEL:  # a fresh instance has an empty /tmp: seed the demo run now so health and the first page are ready
    try:
        current_run()
    except Exception:
        log("seed_failed", logging.ERROR, exc_info=True)
