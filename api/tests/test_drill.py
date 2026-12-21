"""Regression tests for what the December 2026 incident drill found (docs/POSTMORTEM-2026-12-drill.md)."""
from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient

from conftest import DATASETS
from recon.actions import ActionStore
from recon.agent import run_agent
from recon.audit import AuditLog
from recon.config import load_customer
from recon.connectors.clients import PortalSources, SourceError, get_with_retry
from recon.connectors.mock_services import create_mock_app
from recon.obs import REQUEST_ID

CONFIG = load_customer("neelgiri-threads")


def _run(monkeypatch, tmp_path, outage=None):
    portals = create_mock_app(DATASETS / "demo-week")
    if outage:
        portals.state.outage = outage
    audit = AuditLog()
    with TestClient(portals) as http:
        return run_agent(PortalSources(http, "portal:demo-week"), date(2026, 12, 14), CONFIG, audit,
                         ActionStore(audit, CONFIG))


def test_expired_gateway_key_is_reported_as_a_credential_problem(monkeypatch, tmp_path):
    monkeypatch.setenv("MOCK_GATEWAY_KEY", "key-2026-12")   # the gateway now expects the new key
    monkeypatch.setenv("GATEWAY_API_KEY", "key-2026-11")    # we still send the old one
    run = _run(monkeypatch, tmp_path)
    assert run.status == "incomplete"
    [failure] = run.failed_sources
    assert failure.kind == "auth" and failure.attempts == 1  # not retried: a bad key will not fix itself
    assert "GATEWAY_API_KEY" in failure.reason and "expired" in failure.reason


def test_current_gateway_key_passes(monkeypatch, tmp_path):
    monkeypatch.setenv("MOCK_GATEWAY_KEY", "key-2026-12")
    monkeypatch.setenv("GATEWAY_API_KEY", "key-2026-12")
    assert _run(monkeypatch, tmp_path).status == "complete"


def test_gateway_500s_are_a_server_failure_after_retries(monkeypatch, tmp_path):
    run = _run(monkeypatch, tmp_path, {"source": "gateway", "mode": "error"})
    [failure] = run.failed_sources
    assert failure.kind == "server" and failure.attempts == 3 and "HTTP 500" in failure.reason


def test_outbound_calls_carry_the_request_id():
    seen = []
    http = httpx.Client(transport=httpx.MockTransport(
        lambda req: seen.append(req.headers.get("x-request-id")) or httpx.Response(200, json={})),
        base_url="http://x")
    token = REQUEST_ID.set("drill-500")
    try:
        get_with_retry(http, "gateway", "/p")
    finally:
        REQUEST_ID.reset(token)
    assert seen == ["drill-500"]


def test_other_4xx_is_a_client_failure():
    http = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(404, json={"detail": "no"})),
                        base_url="http://x")
    with pytest.raises(SourceError) as err:
        get_with_retry(http, "store", "/p")
    assert err.value.kind == "client"


# ---- database: locked by another process, and damaged on disk ----

import sqlite3  # noqa: E402

from recon.db import DatabaseCorrupt, Db  # noqa: E402


def test_dashboard_keeps_reading_while_another_process_holds_the_write_lock():
    from recon.main import DB, app
    c = TestClient(app)
    c.get("/api/runs/latest")
    other = sqlite3.connect(DB.path, isolation_level=None)
    other.execute("BEGIN EXCLUSIVE")  # e.g. a CLI import or a stuck admin session
    try:
        assert c.get("/api/runs/latest").status_code == 200   # WAL: readers are not blocked
        assert c.get("/api/health").status_code == 200
        ready = c.get("/api/ready")
        assert ready.status_code == 503 and "locked" in ready.json()["reason"]
        run = c.post("/api/runs", json={"source": "portal"}, headers={"X-Request-ID": "drill-lock"})
        assert run.status_code == 503  # a clear, retryable answer instead of a bare 500
        assert "database busy" in run.json()["detail"] and run.headers["retry-after"] == "10"
        assert run.json()["request_id"] == "drill-lock"
    finally:
        other.execute("ROLLBACK")
        other.close()
    assert c.get("/api/ready").status_code == 200


def test_a_damaged_database_is_refused_at_startup(tmp_path):
    path = tmp_path / "recon.db"
    db = Db(path)
    AuditLog(db).append(actor="system", event="seed")
    for i in range(50):  # enough rows to span several pages
        AuditLog(db).append(actor="system", event="seed", detail="x" * 500)
    db.conn.close()
    data = bytearray(path.read_bytes())
    data[4096 * 2:4096 * 4] = bytes((i * 7) % 251 for i in range(4096 * 2))
    path.write_bytes(data)
    with pytest.raises(DatabaseCorrupt, match="RUNBOOK"):
        Db(path)


def test_ready_fails_when_the_file_is_damaged_after_start(monkeypatch):
    from recon import main
    monkeypatch.setattr(main.DB, "integrity", lambda: "database disk image is malformed")
    r = TestClient(main.app).get("/api/ready")
    assert r.status_code == 503 and "damaged" in r.json()["reason"]


def test_human_decisions_are_mirrored_to_the_json_log(caplog):
    import logging

    from recon.obs import LOGGER
    LOGGER.propagate = True  # let caplog see the records
    try:
        with caplog.at_level(logging.INFO, logger="recon"):
            AuditLog().append(actor="human:asha", event="approval", output={"action_id": "act-1"})
    finally:
        LOGGER.propagate = False
    assert any(getattr(r, "event", "") == "audit" and r.fields["audit_event"] == "approval" for r in caplog.records)
