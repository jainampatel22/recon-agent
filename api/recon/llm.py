"""Language layer. The model only writes words: an explanation of a discrepancy
and the body of a drafted message. It never chooses or computes an amount.

Modes:
  demo    rule-based templates, deterministic, no network (default)
  openai  OpenAI Chat Completions; output is checked by the amount guardrail and
          replaced by the template if it quotes any amount no tool produced
"""
from __future__ import annotations

import json
import os
from typing import Protocol

import httpx

from recon.models import Discrepancy, Kind
from recon.money import fmt_inr


def llm_mode() -> str:
    if os.environ.get("DEMO_MODE", "1") != "0" or not os.environ.get("OPENAI_API_KEY"):
        return "demo"
    return "openai"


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

    def __init__(self, signature: str = "Neelgiri Threads") -> None:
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


class OpenAIWriter:
    name = "openai"

    def __init__(self, api_key: str, model: str | None = None, http: httpx.Client | None = None) -> None:
        self.model = model or os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
        self.http = http or httpx.Client(base_url="https://api.openai.com/v1", timeout=30,
                                         headers={"Authorization": f"Bearer {api_key}"})

    def _complete(self, user: str) -> str:
        r = self.http.post("/chat/completions", json={
            "model": self.model, "temperature": 0,
            "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}],
        })
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"].strip()

    def _facts(self, d: Discrepancy) -> str:
        return json.dumps({"kind": d.title, **_f(d), "evidence_sources": sorted({e.source for e in d.evidence})})

    def explain(self, d: Discrepancy) -> str:
        return self._complete(f"Explain this mismatch:\n{self._facts(d)}")

    def draft(self, d: Discrepancy, action_type: str, counterparty: str) -> str:
        return self._complete(
            f"Draft a short {action_type.replace('_', ' ')} message to {counterparty} about this mismatch. "
            f"Quote the amount at risk exactly as given.\n{self._facts(d)}")


def make_writer(signature: str = "Neelgiri Threads") -> Writer:
    if llm_mode() == "openai":
        return OpenAIWriter(os.environ["OPENAI_API_KEY"])
    return TemplateWriter(signature)
