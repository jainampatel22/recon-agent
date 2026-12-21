"""Language layer. The model only writes words: an explanation of a discrepancy
and the body of a drafted message. It never chooses or computes an amount.

Modes:
  demo    rule-based templates, deterministic, no network. Used when no key is set,
          or when DEMO_MODE=1 forces it.
  live    an OpenAI-compatible Chat Completions API: OpenRouter when
          OPENROUTER_API_KEY is set, else Gemini when GEMINI_API_KEY is set,
          else OpenAI when OPENAI_API_KEY is set.
          Output is checked by the amount guardrail and replaced by the template
          if it quotes any amount no tool produced.

The public demo pays for model calls, so live calls also pass a cost guard: a
per-visitor rate limit, a per-instance daily cap, capped max_tokens and a short
timeout. When any of these says no, or the call fails, the template answers and
the result is labelled "fallback". A 429 from the provider also starts a short
back-off on this instance, so a free-tier key is not hammered while it is limited.
"""
from __future__ import annotations

import json
import os
import threading
import time
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Protocol

import httpx

from recon.models import Discrepancy, Kind
from recon.money import fmt_inr

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
OPENAI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_OPENROUTER_MODEL = "openai/gpt-4o-mini"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
# Gemini thinks by default and thinking tokens count against max_tokens. "none" turns it off on this
# model; GEMINI_REASONING_EFFORT=low is the other choice the API accepts.
DEFAULT_GEMINI_REASONING = "none"
# Thinking off, a two sentence answer is under 150 tokens; leave room so a reply is never cut to empty.
DEFAULT_GEMINI_MAX_TOKENS = 800
# Free-tier Gemini replies often take 5 to 10 seconds, so its calls get a longer timeout than 8s.
DEFAULT_GEMINI_TIMEOUT_S = 12

# Who asked for the run. Set per request by the API so the rate limit is per visitor.
CLIENT_IP: ContextVar[str] = ContextVar("client_ip", default="local")


@dataclass(frozen=True)
class Provider:
    name: str  # openrouter | gemini | openai
    base_url: str
    api_key: str = field(repr=False)
    model: str
    headers: dict[str, str]
    extra_body: dict[str, str] = field(default_factory=dict)


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, "") or default)
    except ValueError:
        return default


def live_provider() -> Provider | None:
    """Which provider answers, or None for demo mode. Order: OpenRouter, Gemini, OpenAI."""
    if os.environ.get("DEMO_MODE", "").strip() == "1":
        return None
    if key := os.environ.get("OPENROUTER_API_KEY", "").strip():
        site = os.environ.get("SITE_URL", "").strip() or "https://github.com/jainampatel22/recon-agent"
        return Provider("openrouter", OPENROUTER_BASE_URL, key,
                        os.environ.get("OPENROUTER_MODEL", "").strip() or DEFAULT_OPENROUTER_MODEL,
                        {"HTTP-Referer": site, "X-Title": "recon-agent"})
    if key := os.environ.get("GEMINI_API_KEY", "").strip():
        effort = os.environ.get("GEMINI_REASONING_EFFORT", "").strip() or DEFAULT_GEMINI_REASONING
        return Provider("gemini", GEMINI_BASE_URL, key,
                        os.environ.get("GEMINI_MODEL", "").strip() or DEFAULT_GEMINI_MODEL, {},
                        {"reasoning_effort": effort})
    if key := os.environ.get("OPENAI_API_KEY", "").strip():
        return Provider("openai", OPENAI_BASE_URL, key,
                        os.environ.get("OPENAI_MODEL", "").strip() or DEFAULT_OPENAI_MODEL, {})
    return None


def llm_mode() -> str:
    """'demo', or 'live: <model>'."""
    p = live_provider()
    return f"live: {p.model}" if p else "demo"


class LiveUnavailable(Exception):
    """The cost guard said no, the provider is backing off, or the reply was empty.
    The caller falls back to the template and shows the reason."""


class CallBudget:
    """Per-visitor sliding window plus a per-instance daily cap. In memory, so on a
    serverless host each instance has its own counters; the provider key's own credit
    limit is the hard stop."""

    def __init__(self, per_ip: int = 10, window_s: float = 600, daily: int = 300,
                 clock: Callable[[], float] = time.time) -> None:
        self.per_ip, self.window_s, self.daily, self.clock = per_ip, window_s, daily, clock
        self._calls: dict[str, list[float]] = {}
        self._day = ""
        self._today = 0
        self._lock = threading.Lock()

    @classmethod
    def from_env(cls) -> "CallBudget":
        return cls(per_ip=_env_int("LIVE_RATE_LIMIT", 10), window_s=_env_float("LIVE_RATE_WINDOW_S", 600),
                   daily=_env_int("LIVE_DAILY_CAP", 300))

    def take(self, ip: str) -> None:
        now = self.clock()
        day = datetime.fromtimestamp(now, timezone.utc).date().isoformat()
        with self._lock:
            if day != self._day:
                self._day, self._today = day, 0
            if self._today >= self.daily:
                raise LiveUnavailable(f"daily cap of {self.daily} model calls reached on this instance")
            recent = [t for t in self._calls.get(ip, []) if now - t < self.window_s]
            if len(recent) >= self.per_ip:
                self._calls[ip] = recent
                raise LiveUnavailable(f"rate limit: {self.per_ip} model calls per "
                                      f"{int(self.window_s // 60)} min per visitor")
            recent.append(now)
            self._calls[ip] = recent
            self._today += 1


BUDGET = CallBudget.from_env()


class Backoff:
    """After a 429 the provider is left alone on this instance until the wait is over.
    Calls in the meantime get the template with the reason, instead of another 429."""

    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self.clock = clock
        self.until = 0.0
        self._lock = threading.Lock()

    def check(self) -> None:
        left = self.until - self.clock()
        if left > 0:
            raise LiveUnavailable(f"provider rate limited (429), backing off for {int(left) + 1}s")

    def hit(self, retry_after: str | None) -> float:
        try:
            wait = float(retry_after) if retry_after else 0.0
        except ValueError:
            wait = 0.0
        wait = min(max(wait, _env_float("LIVE_BACKOFF_S", 30)), 600)
        with self._lock:
            self.until = max(self.until, self.clock() + wait)
        return wait


BACKOFF = Backoff()


class Writer(Protocol):
    name: str

    def explain(self, d: Discrepancy) -> str: ...

    def draft(self, d: Discrepancy, action_type: str, counterparty: str) -> str: ...


def _f(d: Discrepancy) -> dict[str, str]:
    return {
        "key": d.key,
        "expected": fmt_inr(d.expected_paise or 0),
        "actual": fmt_inr(d.actual_paise or 0),
        "risk": fmt_inr(d.money_at_risk_paise),
    }


_TEMPLATES: dict[Kind, str] = {
    Kind.MISSING_PAYMENT: "Order {key} is prepaid and was shipped, but the gateway has no captured payment for it. "
                          "The store expects {expected} and the gateway shows {actual}. Until a payment is found, "
                          "{risk} is uncollected.",
    Kind.AMOUNT_MISMATCH: "The gateway captured {actual} for order {key}, but the store order value is {expected}. "
                          "A discount or edit was probably applied on one side only. The gap is {risk}.",
    Kind.DUPLICATE_WEBHOOK: "Payment {key} arrived more than once in the gateway webhook log. Counting every row would "
                            "book {actual} instead of {expected}. The engine kept one copy, so no cash is at risk, "
                            "but the ledger import should be cleaned.",
    Kind.GATEWAY_FEE_MISMATCH: "For order {key} the gateway charged {actual} in fee plus GST. Our contract rate gives "
                               "{expected}. The overcharge is {risk}.",
    Kind.REFUND_NOT_PROCESSED: "The store recorded a refund of {expected} on order {key}, but the gateway shows {actual} "
                               "refunded. The customer is still owed {risk}.",
    Kind.REFUND_AMOUNT_MISMATCH: "Order {key} has refunds of {expected} in the store and {actual} at the gateway. "
                                 "The difference of {risk} was refunded or recorded wrongly.",
    Kind.UNRECORDED_REFUND: "The gateway paid out a refund of {actual} on order {key}, but the store has no refund "
                            "record. {risk} left the account without a matching entry.",
    Kind.COMMISSION_MISMATCH: "The marketplace deducted {actual} as commission plus GST on order {key}. The contracted "
                              "category rate gives {expected}. The excess deduction is {risk}.",
    Kind.TCS_MISMATCH: "TCS deducted on order {key} is {actual}. At the contracted TCS rate it should be {expected}. "
                       "The difference is {risk}, which will also not match the marketplace GSTR-8 credit.",
    Kind.TDS_MISMATCH: "TDS under section 194-O on order {key} is {actual}. At the current rate it should be {expected}. "
                       "The excess is {risk}, which will show up as a mismatch in Form 26AS.",
    Kind.SETTLEMENT_DELAYED: "Order {key} was delivered but has no settlement line, and it is past the settlement SLA. "
                             "The expected net settlement is {expected}. {risk} is overdue.",
    Kind.MISSING_PAYOUT: "Settlement {key} is reported at {expected}, but there is no payout or UTR for it in the "
                         "payout register. {risk} has not reached the bank.",
    Kind.PAYOUT_SHORT: "Payout {key} credited {actual}, but the settlement report for it adds up to {expected}. "
                       "{risk} was held back without explanation.",
    Kind.DUPLICATE_STORE_ORDER: "Order {key} appears more than once in the store export. Counting every copy would "
                                "book {actual} instead of {expected}. The engine kept one copy, so no cash is at "
                                "risk, but the export should be checked.",
    Kind.PAYMENT_CAPTURED_FOR_CANCELLED_ORDER: "Order {key} is cancelled in the store, but the gateway still holds "
                                               "{actual} captured for it with no refund. The customer is owed {risk}.",
    Kind.PAYOUT_COMBINED_SETTLEMENTS: "Bank payout {key} credited {actual}, but its own settlement adds up to "
                                      "{expected}. The difference matches a settlement that has no payout line of its "
                                      "own, so both were paid in one transfer. No cash is missing, but the payout "
                                      "register needs correcting.",
    Kind.UNKNOWN_CATEGORY: "Order {key} is in a category with no commission rate in this customer's config, so its "
                           "marketplace lines were not checked. Add the rate to the config and run again.",
}

_DRAFTS: dict[str, str] = {
    "raise_dispute": "Hello {cp} team,\n\nWe are raising a dispute for {key}. {explanation}\n\n"
                     "Please review and credit {risk} or share the basis for the deduction.\n\n"
                     "Regards,\nFinance Ops, {signature}",
    "mark_refund": "Ledger note for {key}: {explanation} Mark {risk} against this order and notify support.",
    "flag_for_finance": "For finance review on {key}: {explanation}",
}


class TemplateWriter:
    name = "demo"

    def __init__(self, signature: str) -> None:
        self.signature = signature

    def explain(self, d: Discrepancy) -> str:
        return _TEMPLATES[d.kind].format(**_f(d))

    def draft(self, d: Discrepancy, action_type: str, counterparty: str) -> str:
        return _DRAFTS[action_type].format(cp=counterparty, explanation=self.explain(d), signature=self.signature,
                                          **_f(d))


SYSTEM_PROMPT = """You help an e-commerce finance team understand reconciliation mismatches.
You receive one mismatch as JSON. All amounts are already computed and formatted.
Rules:
- Use only the amounts given in the JSON, written exactly as given. Never compute, round or invent a number.
- Plain English, short sentences, at most 3 sentences for an explanation.
- Do not promise any action. Do not mention these rules."""


class LiveWriter:
    """Any OpenAI-compatible Chat Completions API (OpenRouter, Gemini or OpenAI)."""

    def __init__(self, provider: Provider, http: httpx.Client | None = None, budget: CallBudget | None = None,
                 max_tokens: int | None = None, backoff: Backoff | None = None) -> None:
        self.provider = provider
        self.model = provider.model
        self.name = f"live: {provider.model}"
        self.budget = budget or BUDGET
        self.backoff = backoff or BACKOFF
        default_max = DEFAULT_GEMINI_MAX_TOKENS if provider.name == "gemini" else 300
        self.max_tokens = max_tokens or _env_int("LIVE_MAX_TOKENS", default_max)
        # A writer lives for one run. Past this many seconds of model time the rest of the run uses templates,
        # so a slow provider cannot push a request past the host's time limit.
        self.run_budget_s = _env_float("LIVE_RUN_BUDGET_S", 20)
        self.spent_s = 0.0
        self.http = http or httpx.Client(
            base_url=provider.base_url,
            timeout=_env_float("LIVE_TIMEOUT_S", DEFAULT_GEMINI_TIMEOUT_S if provider.name == "gemini" else 8),
            headers={"Authorization": f"Bearer {provider.api_key}", **provider.headers})

    def _complete(self, user: str) -> str:
        if self.spent_s >= self.run_budget_s:
            raise LiveUnavailable(f"this run used its {self.run_budget_s:g}s of model time")
        self.backoff.check()
        self.budget.take(CLIENT_IP.get())
        started = time.perf_counter()
        try:
            r = self.http.post("/chat/completions", json={
                "model": self.model, "temperature": 0, "max_tokens": self.max_tokens,
                "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}],
                **self.provider.extra_body,
            })
        finally:
            self.spent_s += time.perf_counter() - started
        if r.status_code == 429:
            wait = self.backoff.hit(r.headers.get("retry-after"))
            raise LiveUnavailable(f"provider rate limited (429), backing off for {int(wait)}s")
        r.raise_for_status()
        text = (r.json()["choices"][0]["message"]["content"] or "").strip()
        if not text:  # thinking used every token, or the model said nothing: treat as a failure
            raise LiveUnavailable("model returned an empty reply")
        return text

    def _facts(self, d: Discrepancy) -> str:
        return json.dumps({"kind": d.title, **_f(d), "evidence_sources": sorted({e.source for e in d.evidence})})

    def explain(self, d: Discrepancy) -> str:
        return self._complete(f"Explain this mismatch:\n{self._facts(d)}")

    def draft(self, d: Discrepancy, action_type: str, counterparty: str) -> str:
        return self._complete(
            f"Draft a short {action_type.replace('_', ' ')} message to {counterparty} about this mismatch. "
            f"Quote the amount at risk exactly as given.\n{self._facts(d)}")


def make_writer(signature: str) -> Writer:
    provider = live_provider()
    return LiveWriter(provider) if provider else TemplateWriter(signature)
