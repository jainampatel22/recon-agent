"""Health, readiness, metrics and request ids: what an operator and Prometheus see."""
import json
import logging

from fastapi.testclient import TestClient

from recon.main import app
from recon.obs import JsonFormatter, REQUEST_ID, log


def test_health_and_ready():
    c = TestClient(app)
    c.get("/api/runs/latest")
    h = c.get("/api/health")
    assert h.status_code == 200
    body = h.json()
    assert body["checks"]["db"] == "ok"
    assert body["checks"]["config"].endswith(".yaml")
    assert body["checks"]["last_run"]["age_s"] >= 0
    assert body["llm_mode"] == "demo"  # the dashboard sidebar still reads this
    assert c.get("/api/ready").json() == {"ready": True}


def test_metrics_in_prometheus_format():
    c = TestClient(app)
    c.get("/api/runs/latest")
    r = c.get("/api/metrics")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/plain")
    samples = {line.split(" ")[0]: line.split(" ")[1] for line in r.text.splitlines() if not line.startswith("#")}
    for name in ("recon_runs_total{status=\"complete\"}", "recon_run_duration_seconds_count", "recon_mismatches",
                 "recon_money_at_risk_paise", "recon_approvals_pending", "recon_actions_executed_total",
                 "recon_source_up{source=\"gateway\"}", "recon_last_run_age_seconds", "recon_db_up"):
        assert name in samples, name
    assert samples["recon_db_up"] == "1"
    assert "e+" not in r.text  # exact integers, not 1.4e+06


def test_request_id_is_returned_and_kept():
    c = TestClient(app)
    assert c.get("/api/config", headers={"X-Request-ID": "drill-42"}).headers["x-request-id"] == "drill-42"
    assert len(c.get("/api/config").headers["x-request-id"]) == 16
    # a header that is not a plain id is replaced, so it cannot inject text into the logs
    assert c.get("/api/config", headers={"X-Request-ID": 'x" injected'}).headers["x-request-id"] != 'x" injected'


def test_log_lines_are_json_with_request_id():
    record = logging.LogRecord("recon", logging.INFO, __file__, 1, "run_finished", None, None)
    record.event, record.fields = "run_finished", {"run_id": "run-1", "status": "complete"}
    token = REQUEST_ID.set("abc123")
    try:
        line = json.loads(JsonFormatter().format(record))
    finally:
        REQUEST_ID.reset(token)
    assert line["event"] == "run_finished" and line["request_id"] == "abc123" and line["run_id"] == "run-1"
    log("test_event", answer=42)  # must not raise


def test_alert_rules_only_use_metrics_we_export():
    import re
    from pathlib import Path

    import yaml

    rules = yaml.safe_load((Path(__file__).resolve().parents[2] / "deploy/prometheus/alerts.yml").read_text())
    exprs = [r["expr"] for g in rules["groups"] for r in g["rules"]]
    c = TestClient(app)
    c.get("/api/runs/latest")
    exported = {line.split("{")[0].split(" ")[0] for line in c.get("/api/metrics").text.splitlines()
                if not line.startswith("#")}
    used = {m for e in exprs for m in re.findall(r"recon_[a-z_]+", e)}
    assert used and used <= exported, used - exported
