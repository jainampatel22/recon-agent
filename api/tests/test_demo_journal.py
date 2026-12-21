"""Public demo: a decision made on one serverless instance is replayed on another from the browser's journal,
through the same guardrails, and only once."""
import base64
import json

from fastapi.testclient import TestClient

from recon.main import app


def header(entries):
    return base64.urlsafe_b64encode(json.dumps(entries).encode()).decode().rstrip("=")


def test_journal_replays_a_decision_once_and_only_when_enabled(monkeypatch):
    c = TestClient(app)
    c.post("/api/runs")
    pending = c.get("/api/actions", params={"status": "pending_approval"}).json()
    first, second = pending[0]["id"], pending[1]["id"]
    entry = {"id": "op-1", "method": "POST", "path": f"/api/actions/{first}/approve",
             "body": {"reviewer": "Asha (finance)", "note": "from another instance"}}

    monkeypatch.delenv("RECON_DEMO_JOURNAL", raising=False)
    c.get("/api/health", headers={"X-Demo-Journal": header([entry])})
    statuses = {a["id"]: a["status"] for a in c.get("/api/actions").json()}
    assert statuses[first] == "pending_approval"  # ignored outside the public demo

    monkeypatch.setenv("RECON_DEMO_JOURNAL", "1")
    c.get("/api/health", headers={"X-Demo-Journal": header([entry])})
    statuses = {a["id"]: a["status"] for a in c.get("/api/actions").json()}
    assert statuses[first] == "executed"
    audit = c.get("/api/audit").json()["entries"]
    assert any(e["event"] == "approval" and e["detail"] == "from another instance" for e in audit)
    replays = [e for e in audit if e["event"] == "demo_replay"]
    assert len(replays) == 1

    c.get("/api/health", headers={"X-Demo-Journal": header([entry])})  # same op again: not re-applied
    assert len([e for e in c.get("/api/audit").json()["entries"] if e["event"] == "demo_replay"]) == 1

    # A replayed call cannot do more than a real one: a direct execute is not journaled, and a reject of an
    # already approved action is refused by the same guardrail.
    bad = [{"id": "op-2", "method": "POST", "path": f"/api/actions/{first}/reject", "body": {"reviewer": "x"}},
           {"id": "op-3", "method": "POST", "path": f"/api/actions/{second}/execute", "body": {}}]
    c.get("/api/health", headers={"X-Demo-Journal": header(bad)})
    statuses = {a["id"]: a["status"] for a in c.get("/api/actions").json()}
    assert statuses[first] == "executed" and statuses[second] == "pending_approval"
    assert c.get("/api/health", headers={"X-Demo-Journal": "not-base64!"}).status_code == 200
