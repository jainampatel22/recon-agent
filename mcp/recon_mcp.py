"""MCP server for recon-agent, over stdio, built on the official `mcp` Python SDK.

It lets an assistant (any MCP client) read mismatches, explanations and drafted actions, and see
what is waiting for approval. It cannot approve, reject, edit, execute or start a
run: those stay with a person in the dashboard. See "MCP server" in the README.

It talks to the recon API over HTTP with a read-only token:
    RECON_API_URL     where the API is (default http://127.0.0.1:8201)
    RECON_MCP_TOKEN   must equal RECON_READ_TOKEN on the API

Run: .venv/bin/python mcp/recon_mcp.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

server = MCPServer(
    "recon-agent",
    instructions="Read-only access to payment reconciliation results. Amounts are integer paise "
                 "(100 paise = 1 rupee) and come from the matching engine; quote them, never recompute "
                 "them. Approving or executing an action is done by a person in the dashboard.",
)


def _client() -> httpx.Client:
    token = os.environ.get("RECON_MCP_TOKEN", "")
    if not token:
        sys.exit("RECON_MCP_TOKEN is not set: refusing to start without a read token")
    headers = {"Authorization": f"Bearer {token}"}
    url = os.environ.get("RECON_API_URL", "http://127.0.0.1:8201")
    if url == "inprocess":  # tests: call the FastAPI app directly, no port needed
        os.environ["RECON_LOG_STREAM"] = "stderr"  # stdout carries the MCP messages
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))
        from fastapi.testclient import TestClient
        from recon.main import app
        return TestClient(app, headers=headers)
    return httpx.Client(base_url=url, headers=headers, timeout=15)


HTTP = _client()


def _get(path: str, **params) -> dict:
    """The only way this server reaches the API. GET only, by design."""
    try:
        r = HTTP.get(path, params={k: v for k, v in params.items() if v is not None})
    except httpx.HTTPError as exc:
        raise ToolError(f"recon API not reachable: {exc}") from exc
    if r.status_code != 200:
        try:
            detail = r.json().get("detail", r.text)
        except ValueError:
            detail = r.text
        raise ToolError(f"recon API said {r.status_code}: {detail}")
    return r.json()


@server.tool()
def list_mismatches(kind: str | None = None, status: str | None = None, limit: int = 50) -> dict:
    """List mismatches from the latest reconciliation run.

    kind: filter by mismatch kind, e.g. gateway_fee_mismatch, refund_not_processed, tcs_mismatch.
    status: filter by the drafted action's status: pending_approval, approved, rejected, executed.
    Also says whether the run was incomplete and which source failed.
    """
    return _get("/api/agent/mismatches", kind=kind, status=status, limit=limit)


@server.tool()
def get_mismatch(mismatch_id: str) -> dict:
    """One mismatch: expected, actual and money at risk in paise, and the evidence rows from each source."""
    return _get(f"/api/agent/mismatches/{mismatch_id}")


@server.tool()
def explain_mismatch(mismatch_id: str) -> dict:
    """The plain-language explanation for a mismatch, with the engine's numbers and evidence behind it."""
    return _get(f"/api/agent/mismatches/{mismatch_id}/explanation")


@server.tool()
def draft_action(mismatch_id: str) -> dict:
    """The action drafted for a mismatch (dispute, refund or ledger flag): counterparty, amount, message,
    and whether it needs a person to approve. Read-only: this does not submit or send anything."""
    return _get(f"/api/agent/mismatches/{mismatch_id}/draft")


@server.tool()
def list_pending_approvals() -> dict:
    """Actions waiting for a human decision. Only a person can approve them, in the dashboard."""
    return _get("/api/agent/approvals/pending")


if __name__ == "__main__":
    server.run("stdio")
