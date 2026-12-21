"""Spin up the MCP server (mcp/recon_mcp.py) over stdio, speak JSON-RPC to it like any MCP
client would, and call every tool. Also checks the read-only token on the API side."""
import json
import os
import queue
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from test_persistence import open_store, run_once

ROOT = Path(__file__).resolve().parents[2]
SERVER = ROOT / "mcp" / "recon_mcp.py"
TOOLS = {"list_mismatches", "get_mismatch", "explain_mismatch", "draft_action", "list_pending_approvals"}


class StdioClient:
    def __init__(self, env: dict):
        self.proc = subprocess.Popen([sys.executable, str(SERVER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True, env=env)
        self.lines: queue.Queue = queue.Queue()
        threading.Thread(target=lambda: [self.lines.put(line) for line in self.proc.stdout], daemon=True).start()
        self.next_id = 0

    def send(self, method: str, params: dict | None = None, notify: bool = False):
        msg = {"jsonrpc": "2.0", "method": method, **({"params": params} if params is not None else {})}
        if not notify:
            self.next_id += 1
            msg["id"] = self.next_id
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()
        if notify:
            return None
        while True:
            reply = json.loads(self.lines.get(timeout=60))
            if reply.get("id") == self.next_id:
                return reply

    def call(self, tool: str, **args) -> dict:
        return self.send("tools/call", {"name": tool, "arguments": args})["result"]

    def close(self):
        self.proc.stdin.close()
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()


@pytest.fixture
def mcp_env(tmp_path):
    db = tmp_path / "recon.db"
    audit, store = open_store(db)
    run_once(audit, store)  # a saved run for the server to read
    audit.db.conn.close()
    return {**os.environ, "RECON_API_URL": "inprocess", "MOCK_BASE_URL": "inprocess", "RECON_DB": str(db),
            "RECON_READ_TOKEN": "test-read-token", "RECON_MCP_TOKEN": "test-read-token", "DEMO_MODE": "1"}


def _data(result: dict) -> dict:
    assert not result.get("isError"), result
    return result.get("structuredContent") or json.loads(result["content"][0]["text"])


def test_every_tool_over_stdio(mcp_env):
    c = StdioClient(mcp_env)
    try:
        init = c.send("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                     "clientInfo": {"name": "pytest", "version": "1"}})
        assert init["result"]["serverInfo"]["name"] == "recon-agent"
        c.send("notifications/initialized", notify=True)

        names = {t["name"] for t in c.send("tools/list")["result"]["tools"]}
        assert names == TOOLS  # and nothing that approves, rejects, edits or executes
        assert not {n for n in names if any(w in n for w in ("approve", "reject", "execute", "edit", "run"))}

        listing = _data(c.call("list_mismatches"))
        assert listing["total"] == 15 and listing["run_status"] == "complete"
        fee = _data(c.call("list_mismatches", kind="gateway_fee_mismatch"))
        assert fee["total"] >= 1 and {m["kind"] for m in fee["mismatches"]} == {"gateway_fee_mismatch"}

        pending = _data(c.call("list_pending_approvals"))
        assert pending["pending"] >= 1
        mid = pending["approvals"][0]["mismatch_id"]

        one = _data(c.call("get_mismatch", mismatch_id=mid))
        assert one["id"] == mid and one["evidence"]
        why = _data(c.call("explain_mismatch", mismatch_id=mid))
        assert why["explanation"]["text"] and why["money_at_risk_paise"] == one["money_at_risk_paise"]
        draft = _data(c.call("draft_action", mismatch_id=mid))
        assert draft["status"] == "pending_approval" and draft["requires_approval"]
        assert draft["amount_source"].startswith("engine")

        missing = c.call("get_mismatch", mismatch_id="nope:1")
        assert missing["isError"] and "404" in missing["content"][0]["text"]
    finally:
        c.close()


def test_wrong_token_is_refused(mcp_env):
    c = StdioClient({**mcp_env, "RECON_MCP_TOKEN": "guessed"})
    try:
        c.send("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                              "clientInfo": {"name": "pytest", "version": "1"}})
        c.send("notifications/initialized", notify=True)
        r = c.call("list_pending_approvals")
        assert r["isError"] and "401" in r["content"][0]["text"]
    finally:
        c.close()


def test_server_will_not_start_without_a_token(mcp_env):
    env = {k: v for k, v in mcp_env.items() if k != "RECON_MCP_TOKEN"}
    p = subprocess.run([sys.executable, str(SERVER)], env=env, capture_output=True, text=True, timeout=60)
    assert p.returncode != 0 and "RECON_MCP_TOKEN" in p.stderr


def test_agent_routes_need_the_token_and_are_get_only(monkeypatch):
    from recon.main import app
    c = TestClient(app)
    c.get("/api/runs/latest")
    monkeypatch.delenv("RECON_READ_TOKEN", raising=False)
    assert c.get("/api/agent/approvals/pending").status_code == 503  # off unless configured
    monkeypatch.setenv("RECON_READ_TOKEN", "t0k")
    assert c.get("/api/agent/approvals/pending").status_code == 401
    assert c.get("/api/agent/approvals/pending", headers={"Authorization": "Bearer t0k"}).status_code == 200
    paths = {p: ops for p, ops in app.openapi()["paths"].items() if p.startswith("/api/agent")}
    assert len(paths) == 5 and {m for ops in paths.values() for m in ops} == {"get"}
