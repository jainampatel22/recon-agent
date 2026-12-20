from fastapi.testclient import TestClient

from recon.main import app


def test_run_review_flow():
    c = TestClient(app)
    run = c.get("/api/runs/latest").json()
    assert run["summary"]["discrepancies"] == 15
    pending = c.get("/api/actions", params={"status": "pending_approval"}).json()
    assert pending
    first = pending[0]["id"]
    assert c.post(f"/api/actions/{first}/execute").status_code == 409
    r = c.post(f"/api/actions/{first}/approve", json={"reviewer": "asha", "note": "checked"})
    assert r.json()["status"] == "executed"
    audit = c.get("/api/audit").json()
    assert audit["verified"]
    assert any(e["event"] == "approval" for e in audit["entries"])
    tools = {e["tool"] for e in audit["entries"] if e["event"] == "tool_call"}
    assert {"fetch_orders", "fetch_settlements", "fetch_payments", "match", "explain_mismatch",
            "draft_action"} <= tools
