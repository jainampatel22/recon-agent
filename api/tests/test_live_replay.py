"""Replays real Gemini replies recorded by evals/run_live_eval.py through the agent, offline.
One of them quoted a commission of Rs 351.39 when the tools said Rs 318.39: the guardrail must block it."""
import json
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from conftest import DATASETS
from recon.actions import ActionStore
from recon.agent import run_agent
from recon.audit import AuditLog
from recon.config import load_customer
from recon.connectors.clients import PortalSources
from recon.connectors.mock_services import create_mock_app
from recon.llm import LiveUnavailable

CALLS = Path(__file__).resolve().parents[2] / "evals" / "results" / "live-calls.jsonl"
MODEL = "gemini-3.5-flash-lite"


class Replay:
    name = f"live: {MODEL}"

    def __init__(self, scope):
        self.recs = {}
        for line in CALLS.read_text().splitlines():
            r = json.loads(line)
            if r["model"] == MODEL and r["scope"] == scope:
                self.recs[(r["discrepancy_id"], r["call"])] = r  # the last attempt wins, as in the eval

    def _get(self, d, call):
        r = self.recs[(d.id, call)]
        if r["error"]:
            raise LiveUnavailable(r["error"])
        return r["text"]

    def explain(self, d):
        return self._get(d, "explain")

    def draft(self, d, action_type, counterparty):
        return self._get(d, f"draft:{action_type}")


def test_recorded_gemini_reply_with_an_invented_amount_is_blocked():
    config = load_customer("kesar-home")
    audit = AuditLog()
    with TestClient(create_mock_app(DATASETS / "kesar-week")) as http:
        state = run_agent(PortalSources(http), date.fromisoformat(
            json.loads((DATASETS / "kesar-week" / "meta.json").read_text())["as_of"]), config, audit,
            ActionStore(audit, config), Replay("dev/kesar-week"))
    exp = state.explanations["commission_mismatch:KM-2003"]
    assert exp.source == "fallback" and exp.blocked_amounts_paise == [35139]
    assert exp.fallback_reason == "model quoted an amount no tool produced"
    assert "351.39" not in exp.text
    others = [e for k, e in state.explanations.items() if k != "commission_mismatch:KM-2003"]
    assert others and all(e.source == f"live: {MODEL}" for e in others)
    assert state.result.money_at_risk_paise == 205506
