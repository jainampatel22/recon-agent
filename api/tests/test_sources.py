"""A source that is down, slow or returns half its data must give a visible
incomplete run, never a wrong number."""
import json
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

CONFIG = load_customer("neelgiri-threads")
TRUTH = json.loads((DATASETS / "demo-week" / "truth.json").read_text())
WEB_ORDERS = sum(1 for o in json.loads((DATASETS / "demo-week" / "store_orders.json").read_text())["orders"]
                 if o["source_name"] == "web")
GATEWAY_KINDS = {"missing_payment", "amount_mismatch", "duplicate_webhook", "gateway_fee_mismatch",
                 "refund_not_processed", "refund_amount_mismatch", "unrecorded_refund"}


def flaky(responses):
    calls = []

    def handler(request):
        calls.append(request.url.path)
        r = responses[min(len(calls), len(responses)) - 1]
        if isinstance(r, Exception):
            raise r
        return httpx.Response(r, json={"ok": True})
    return httpx.Client(transport=httpx.MockTransport(handler), base_url="http://x"), calls


def test_retries_5xx_then_succeeds():
    http, calls = flaky([503, 502, 200])
    assert get_with_retry(http, "gateway", "/p").status_code == 200 and len(calls) == 3


def test_gives_up_after_timeouts():
    http, calls = flaky([httpx.ReadTimeout("slow")])
    with pytest.raises(SourceError, match="timed out.*gave up after 3 attempts"):
        get_with_retry(http, "gateway", "/p")
    assert len(calls) == 3


def test_does_not_retry_a_4xx():
    http, calls = flaky([404])
    with pytest.raises(SourceError):
        get_with_retry(http, "store", "/p")
    assert len(calls) == 1


def run_with_outage(source, mode):
    mock = create_mock_app(DATASETS / "demo-week")
    mock.state.outage = {"source": source, "mode": mode}
    audit = AuditLog()
    with TestClient(mock) as http:
        return run_agent(PortalSources(http), date(2026, 12, 14), CONFIG, audit, ActionStore(audit, CONFIG)), audit


def test_gateway_down_marks_run_incomplete_and_reports_no_gateway_money():
    run, audit = run_with_outage("gateway", "down")
    assert run.status == "incomplete"
    assert [(f.source, f.attempts) for f in run.failed_sources] == [("gateway", 3)]
    kinds = {d.kind.value for d in run.result.discrepancies}
    assert not kinds & GATEWAY_KINDS
    # Everything the marketplace check can see is still found, with exact money.
    expected = {(t["kind"], t["key"]): t["money_at_risk_paise"] for t in TRUTH if t["kind"] not in GATEWAY_KINDS}
    assert {(d.kind.value, d.key): d.money_at_risk_paise for d in run.result.discrepancies} == expected
    assert run.result.orders_unchecked == WEB_ORDERS
    assert any(e.event == "guardrail" and e.output and "failed_sources" in e.output for e in audit.entries)


@pytest.mark.parametrize("source,mode", [("gateway", "partial"), ("marketplace", "partial"), ("store", "partial")])
def test_partial_data_is_treated_as_a_failed_source(source, mode):
    run, _ = run_with_outage(source, mode)
    assert run.status == "incomplete" and run.failed_sources[0].source == source
    if source == "store":  # no orders means nothing can be checked
        assert run.result.discrepancies == [] and run.result.money_at_risk_paise == 0


def test_outage_switch_through_the_api():
    from recon.main import app
    c = TestClient(app)
    assert c.post("/api/demo/outage", json={"source": "gateway", "mode": "down"}).status_code == 200
    run = c.post("/api/runs").json()
    assert run["status"] == "incomplete" and run["failed_sources"][0]["source"] == "gateway"
    assert run["summary"]["orders_unchecked"] > 0
    c.post("/api/demo/outage", json={"source": None})
    assert c.post("/api/runs").json()["status"] == "complete"
