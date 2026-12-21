"""Provider switch and the public-demo cost guard, with a stubbed HTTP model. No real calls."""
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
from recon.connectors.clients import PortalSources
from recon.connectors.mock_services import create_mock_app
from recon.llm import (
    CLIENT_IP, CallBudget, LiveUnavailable, LiveWriter, Provider, TemplateWriter, live_provider, llm_mode,
    make_writer,
)

CONFIG = load_customer("neelgiri-threads")
KEYS = ("OPENROUTER_API_KEY", "OPENROUTER_MODEL", "OPENAI_API_KEY", "OPENAI_MODEL", "DEMO_MODE", "SITE_URL")


@pytest.fixture
def env(monkeypatch):
    for k in KEYS:
        monkeypatch.delenv(k, raising=False)
    return monkeypatch


def test_no_key_means_demo(env):
    assert live_provider() is None
    assert llm_mode() == "demo"
    assert isinstance(make_writer("Neelgiri Threads"), TemplateWriter)


def test_openrouter_key_switches_to_openrouter_with_default_model(env):
    env.setenv("OPENROUTER_API_KEY", "sk-or-test")
    env.setenv("SITE_URL", "https://recon.example")
    p = live_provider()
    assert p.name == "openrouter" and p.base_url == "https://openrouter.ai/api/v1"
    assert p.model == "openai/gpt-4o-mini"
    assert p.headers == {"HTTP-Referer": "https://recon.example", "X-Title": "recon-agent"}
    assert llm_mode() == "live: openai/gpt-4o-mini"
    assert "sk-or-test" not in repr(p)
    env.setenv("OPENROUTER_MODEL", "meta-llama/llama-3.1-8b-instruct")
    assert live_provider().model == "meta-llama/llama-3.1-8b-instruct"


def test_openai_key_still_works_and_openrouter_wins_when_both(env):
    env.setenv("OPENAI_API_KEY", "sk-test")
    p = live_provider()
    assert p.name == "openai" and p.base_url == "https://api.openai.com/v1" and p.model == "gpt-4o-mini"
    env.setenv("OPENROUTER_API_KEY", "sk-or-test")
    assert live_provider().name == "openrouter"


def test_demo_mode_1_forces_demo_even_with_a_key(env):
    env.setenv("OPENROUTER_API_KEY", "sk-or-test")
    env.setenv("DEMO_MODE", "1")
    assert live_provider() is None and llm_mode() == "demo"


def stub_model(reply, seen=None, status=200):
    """A Chat Completions endpoint. reply(facts) -> text, where facts is the JSON the writer sent."""
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if seen is not None:
            seen.append((request, body))
        if status != 200:
            return httpx.Response(status, json={"error": "boom"})
        user = body["messages"][-1]["content"]
        facts = json.loads(user[user.index("{"):])
        return httpx.Response(200, json={"choices": [{"message": {"content": reply(facts)}}]})
    return handler


def live_writer(handler, budget=None, model="openai/gpt-4o-mini"):
    provider = Provider("openrouter", "https://openrouter.ai/api/v1", "sk-or-test", model,
                        {"HTTP-Referer": "https://recon.example", "X-Title": "recon-agent"})
    http = httpx.Client(base_url=provider.base_url, transport=httpx.MockTransport(handler),
                        headers={"Authorization": f"Bearer {provider.api_key}", **provider.headers})
    return LiveWriter(provider, http=http, budget=budget or CallBudget(per_ip=1000, daily=1000), max_tokens=200)


def run(writer):
    audit = AuditLog()
    with TestClient(create_mock_app(DATASETS / "demo-week")) as http:
        state = run_agent(PortalSources(http), date(2026, 12, 14), CONFIG, audit, ActionStore(audit, CONFIG),
                          writer)
    return state, audit


def guardrail_events(audit):
    return [e for e in audit.entries if e.event == "guardrail"]


def test_live_request_shape_and_label():
    seen = []
    state, _ = run(live_writer(stub_model(lambda f: f"Order {f['key']} is off by {f['risk']}.", seen)))
    req, body = seen[0]
    assert str(req.url) == "https://openrouter.ai/api/v1/chat/completions"
    assert req.headers["Authorization"] == "Bearer sk-or-test"
    assert req.headers["HTTP-Referer"] == "https://recon.example" and req.headers["X-Title"] == "recon-agent"
    assert body["model"] == "openai/gpt-4o-mini" and body["max_tokens"] == 200 and body["temperature"] == 0
    assert len(state.result.discrepancies) == 15 and state.result.money_at_risk_paise == 1407528
    assert state.writer == "live: openai/gpt-4o-mini"
    assert {e.source for e in state.explanations.values()} == {"live: openai/gpt-4o-mini"}


def test_guardrail_blocks_invented_amounts_in_live_output():
    state, audit = run(live_writer(stub_model(lambda f: f"Order {f['key']} lost ₹99,999.99 this week.")))
    exps = state.explanations.values()
    assert all(e.source == "fallback" and e.blocked_amounts_paise == [9999999] for e in exps)
    assert all(e.fallback_reason == "model quoted an amount no tool produced" for e in exps)
    assert all("99,999.99" not in e.text for e in exps)
    blocked = [e for e in guardrail_events(audit) if "not produced by any tool" in (e.detail or "")]
    assert len(blocked) == 30  # 15 explanations + 15 drafts
    assert state.result.money_at_risk_paise == 1407528


def test_provider_error_falls_back_to_demo_output():
    state, audit = run(live_writer(stub_model(lambda f: "", status=500)))
    assert {e.source for e in state.explanations.values()} == {"fallback"}
    assert all(e.fallback_reason == "model call failed (HTTPStatusError)" for e in state.explanations.values())
    assert len(state.result.discrepancies) == 15


def test_rate_limit_per_visitor_then_template_for_the_rest():
    budget = CallBudget(per_ip=4, window_s=600, daily=300)
    token = CLIENT_IP.set("203.0.113.7")
    try:
        state, audit = run(live_writer(stub_model(lambda f: f"Order {f['key']} is off by {f['risk']}."), budget))
    finally:
        CLIENT_IP.reset(token)
    sources = [state.explanations[d.id].source for d in state.result.discrepancies]
    assert sources[:2] == ["live: openai/gpt-4o-mini"] * 2  # 4 calls: 2 explanations + 2 drafts
    assert set(sources[2:]) == {"fallback"}
    assert any("rate limit" in (e.detail or "") for e in guardrail_events(audit))
    assert state.result.money_at_risk_paise == 1407528


def test_call_budget_window_and_daily_cap():
    now = [1_800_000_000.0]
    b = CallBudget(per_ip=2, window_s=600, daily=3, clock=lambda: now[0])
    b.take("a")
    b.take("a")
    with pytest.raises(LiveUnavailable, match="rate limit"):
        b.take("a")
    b.take("b")  # another visitor is not limited by a's calls
    now[0] += 601  # a's window has passed, but the instance is at its daily cap
    with pytest.raises(LiveUnavailable, match="daily cap"):
        b.take("a")
    now[0] += 86400  # next day
    b.take("a")


def test_run_time_budget_stops_live_calls(monkeypatch):
    monkeypatch.setenv("LIVE_RUN_BUDGET_S", "0")
    state, audit = run(live_writer(stub_model(lambda f: "unused")))
    assert {e.source for e in state.explanations.values()} == {"fallback"}
    assert all("model time" in e.fallback_reason for e in state.explanations.values())
