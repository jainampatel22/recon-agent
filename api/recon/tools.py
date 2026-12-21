"""Typed tools the agent can call. Each tool has a pydantic input and output
model, and every call is validated and written to the audit log.

Note what draft_action does NOT accept: an amount. The amount on an action is
always copied from the engine's result for that discrepancy.
"""
from __future__ import annotations

import time
import hashlib
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any, Callable, Protocol

from pydantic import BaseModel

from recon.actions import Action, ActionStore
from recon.audit import AuditLog
from recon.config import ActionType, CustomerConfig
from recon.engine import reconcile
from recon.guardrails import check_text_amounts, requires_approval
from recon.llm import LiveUnavailable, TemplateWriter, Writer
from recon.models import Discrepancy, Kind, MatchResult, Order, PaymentsBundle, SettlementsBundle


class Sources(Protocol):
    """Where the three inputs come from: partner portals over HTTP, or an uploaded import."""
    label: str

    def fetch_orders(self) -> list[Order]: ...

    def fetch_payments(self) -> PaymentsBundle: ...

    def fetch_settlements(self) -> SettlementsBundle: ...


@dataclass
class RunContext:
    run_id: str
    scope: str
    as_of: date
    config: CustomerConfig
    sources: Sources
    writer: Writer
    audit: AuditLog
    actions: ActionStore
    orders: list[Order] | None = None
    payments: PaymentsBundle | None = None
    settlements: SettlementsBundle | None = None
    skip: frozenset[str] = frozenset()  # check groups whose source failed
    result: MatchResult | None = None
    explanations: dict[str, "Explanation"] = field(default_factory=dict)

    def discrepancy(self, discrepancy_id: str) -> Discrepancy:
        if self.result is None:
            raise ValueError("run match before using a discrepancy")
        for d in self.result.discrepancies:
            if d.id == discrepancy_id:
                return d
        raise ValueError(f"unknown discrepancy {discrepancy_id}")


class NoArgs(BaseModel):
    pass


class OrdersOut(BaseModel):
    orders: list[Order]


class DiscrepancyArgs(BaseModel):
    discrepancy_id: str


class Explanation(BaseModel):
    discrepancy_id: str
    text: str
    source: str  # demo | live: <model> | fallback
    blocked_amounts_paise: list[int] = []
    fallback_reason: str | None = None  # why the template answered instead of the live model


@dataclass
class Tool:
    name: str
    description: str
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    fn: Callable[[RunContext, Any], BaseModel]
    summarize: Callable[[Any], dict]


ACTION_FOR_KIND: dict[Kind, tuple[ActionType, str]] = {
    Kind.MISSING_PAYMENT: ("flag_for_finance", "Finance team"),
    Kind.AMOUNT_MISMATCH: ("flag_for_finance", "Finance team"),
    Kind.DUPLICATE_WEBHOOK: ("flag_for_finance", "Finance team"),
    Kind.REFUND_AMOUNT_MISMATCH: ("flag_for_finance", "Finance team"),
    Kind.GATEWAY_FEE_MISMATCH: ("raise_dispute", "Payment gateway support"),
    Kind.REFUND_NOT_PROCESSED: ("mark_refund", "Customer support"),
    Kind.UNRECORDED_REFUND: ("mark_refund", "Store ledger"),
    Kind.COMMISSION_MISMATCH: ("raise_dispute", "Marketplace seller support"),
    Kind.TCS_MISMATCH: ("raise_dispute", "Marketplace seller support"),
    Kind.TDS_MISMATCH: ("raise_dispute", "Marketplace seller support"),
    Kind.SETTLEMENT_DELAYED: ("raise_dispute", "Marketplace seller support"),
    Kind.MISSING_PAYOUT: ("raise_dispute", "Marketplace seller support"),
    Kind.PAYOUT_SHORT: ("raise_dispute", "Marketplace seller support"),
    Kind.DUPLICATE_STORE_ORDER: ("flag_for_finance", "Finance team"),
    Kind.PAYMENT_CAPTURED_FOR_CANCELLED_ORDER: ("mark_refund", "Customer support"),
    Kind.PAYOUT_COMBINED_SETTLEMENTS: ("flag_for_finance", "Finance team"),
    Kind.UNKNOWN_CATEGORY: ("flag_for_finance", "Finance team"),
}


def _fetch_orders(ctx: RunContext, _: NoArgs) -> OrdersOut:
    ctx.orders = ctx.sources.fetch_orders()
    return OrdersOut(orders=ctx.orders)


def _fetch_settlements(ctx: RunContext, _: NoArgs) -> SettlementsBundle:
    ctx.settlements = ctx.sources.fetch_settlements()
    return ctx.settlements


def _fetch_payments(ctx: RunContext, _: NoArgs) -> PaymentsBundle:
    ctx.payments = ctx.sources.fetch_payments()
    return ctx.payments


def _match(ctx: RunContext, _: NoArgs) -> MatchResult:
    if ctx.orders is None or ctx.payments is None or ctx.settlements is None:
        raise ValueError("fetch all three sources before matching")
    ctx.result = reconcile(ctx.orders, ctx.payments, ctx.settlements, ctx.as_of, ctx.config, skip=ctx.skip)
    return ctx.result


def _guarded(ctx: RunContext, d: Discrepancy, produce: Callable[[Writer], str],
             what: str) -> tuple[str, str, list, str | None]:
    """Returns (text, source, blocked amounts, fallback reason). Live text that quotes an amount no tool
    produced is replaced by the template, exactly as in demo mode."""
    template = lambda: produce(TemplateWriter(ctx.config.name))  # noqa: E731
    try:
        text = produce(ctx.writer)
    except LiveUnavailable as exc:  # cost guard: rate limit, daily cap or run time budget
        reason = str(exc)
        ctx.audit.append(actor="guardrail", event="guardrail", run_id=ctx.run_id,
                         output={"discrepancy_id": d.id, "writer": ctx.writer.name},
                         detail=f"{what}: {reason}, used template (demo fallback)")
        return template(), "fallback", [], reason
    except Exception as exc:  # network or API failure: fall back, never block the run
        reason = f"model call failed ({type(exc).__name__})"
        ctx.audit.append(actor="guardrail", event="guardrail", run_id=ctx.run_id,
                         output={"discrepancy_id": d.id, "writer": ctx.writer.name},
                         detail=f"{what}: {reason}, used template (demo fallback)")
        return template(), "fallback", [], reason
    bad = check_text_amounts(text, d)
    if bad:
        ctx.audit.append(actor="guardrail", event="guardrail", run_id=ctx.run_id,
                         output={"discrepancy_id": d.id, "blocked_amounts_paise": bad, "writer": ctx.writer.name},
                         detail=f"{what}: model quoted amounts not produced by any tool, used template")
        return template(), "fallback", bad, "model quoted an amount no tool produced"
    return text, ctx.writer.name, [], None


def _explain(ctx: RunContext, args: DiscrepancyArgs) -> Explanation:
    d = ctx.discrepancy(args.discrepancy_id)
    text, source, bad, reason = _guarded(ctx, d, lambda w: w.explain(d), "explanation")
    exp = Explanation(discrepancy_id=d.id, text=text, source=source, blocked_amounts_paise=bad,
                      fallback_reason=reason)
    ctx.explanations[d.id] = exp
    return exp


def action_id(scope: str, discrepancy_id: str) -> str:
    """One action per discrepancy per scope, so the id is derived from both. The same seed run on two
    serverless instances then gives the same ids, and an approval can land on either one."""
    return "act-" + hashlib.sha256(f"{scope}|{discrepancy_id}".encode()).hexdigest()[:10]


def _draft(ctx: RunContext, args: DiscrepancyArgs) -> Action:
    d = ctx.discrepancy(args.discrepancy_id)
    action_type, counterparty = ACTION_FOR_KIND[d.kind]
    amount = d.money_at_risk_paise
    writeoff = 0 < amount <= ctx.config.writeoff_tolerance_paise
    if writeoff:
        action_type, counterparty = "flag_for_finance", "Finance team"
    message, source, _, _ = _guarded(ctx, d, lambda w: w.draft(d, action_type, counterparty), "draft")
    needs, reason = requires_approval(action_type, amount, ctx.config)
    if writeoff:
        reason = f"within write-off tolerance of {ctx.config.writeoff_tolerance_paise} paise: ledger note, no dispute"
    return Action(
        id=action_id(ctx.scope, d.id), run_id=ctx.run_id, scope=ctx.scope, discrepancy_id=d.id, type=action_type,
        counterparty=counterparty, amount_paise=amount, amount_source="engine:money_at_risk",
        message=message, message_source=source, requires_approval=needs, approval_reason=reason,
        status="pending_approval" if needs else "drafted",
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )


TOOLS: dict[str, Tool] = {t.name: t for t in [
    Tool("fetch_orders", "Fetch all orders from the store OMS", NoArgs, OrdersOut, _fetch_orders,
         lambda o: {"orders": len(o.orders)}),
    Tool("fetch_settlements", "Fetch marketplace settlement report and payout register", NoArgs,
         SettlementsBundle, _fetch_settlements,
         lambda o: {"lines": len(o.lines), "payouts": len(o.payouts)}),
    Tool("fetch_payments", "Fetch gateway payment and refund webhook log", NoArgs, PaymentsBundle,
         _fetch_payments, lambda o: {"payment_rows": len(o.payments), "refund_rows": len(o.refunds)}),
    Tool("match", "Run the deterministic matching engine over fetched data", NoArgs, MatchResult, _match,
         lambda o: {"discrepancies": len(o.discrepancies), "money_at_risk_paise": o.money_at_risk_paise,
                    "orders_matched": o.orders_matched, "orders_unchecked": o.orders_unchecked}),
    Tool("explain_mismatch", "Write a plain-language explanation of one discrepancy", DiscrepancyArgs,
         Explanation, _explain, lambda o: {"source": o.source, "chars": len(o.text)}),
    Tool("draft_action", "Draft the follow-up action for one discrepancy (amount comes from the engine)",
         DiscrepancyArgs, Action, _draft,
         lambda o: {"action_id": o.id, "type": o.type, "amount_paise": o.amount_paise}),
]}


def call_tool(ctx: RunContext, name: str, args: dict | None = None) -> BaseModel:
    tool = TOOLS[name]
    parsed = tool.input_model.model_validate(args or {})
    started = time.perf_counter()
    try:
        out = tool.fn(ctx, parsed)
    except Exception as exc:
        ctx.audit.append(actor="agent", event="tool_call", run_id=ctx.run_id, tool=name,
                         input=parsed.model_dump(), detail=f"error: {exc}",
                         duration_ms=int((time.perf_counter() - started) * 1000))
        raise
    if not isinstance(out, tool.output_model):
        raise TypeError(f"{name} returned {type(out).__name__}, expected {tool.output_model.__name__}")
    ctx.audit.append(actor="agent", event="tool_call", run_id=ctx.run_id, tool=name, input=parsed.model_dump(),
                     output=tool.summarize(out), duration_ms=int((time.perf_counter() - started) * 1000))
    return out
