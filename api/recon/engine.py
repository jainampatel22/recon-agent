"""Deterministic matching engine. This is the only place money math happens.

Inputs are normalised records from the three connectors. Output is a list of
discrepancies, each with the exact expected and actual paise, the money at risk
and the evidence rows from every source involved. No model is involved here.

Checks are grouped by the source they need. If a source failed to load, the
caller passes it in `skip` and those checks do not run, so a missing source can
never show up as money at risk.

RECON_BUG lets the eval prove it catches a broken engine:
  ignore-tcs           skip the TCS check
  double-count-refund  count store refunds twice when computing expected refunds
"""
from __future__ import annotations

import os
from collections import defaultdict
from itertools import combinations
from datetime import date

from recon.config import CustomerConfig
from recon.models import (
    KIND_LABELS, Discrepancy, EvidenceRow, Kind, MatchResult, Order, Payment, PaymentsBundle, SettlementLine,
    SettlementsBundle,
)
from recon.money import bps_of, taxable_value


def active_bug() -> str | None:
    return os.environ.get("RECON_BUG") or None


def expected_line(line_type: str, sale_paise: int, category: str, c: CustomerConfig) -> dict[str, int]:
    rate = c.commission_bps[category]
    commission = bps_of(sale_paise, rate)
    shipping = c.shipping_fee_paise if line_type == "sale" else 0
    taxable = taxable_value(sale_paise, c.product_gst_bps)
    out = {
        "commission_rate_bps": rate,
        "commission_paise": commission,
        "commission_gst_paise": bps_of(commission, c.gst_on_fees_bps),
        "shipping_paise": shipping,
        "shipping_gst_paise": bps_of(shipping, c.gst_on_fees_bps),
        "tcs_paise": bps_of(taxable, c.tcs_bps),
        "tds_paise": bps_of(taxable, c.tds_bps),
    }
    out["net_paise"] = sale_paise - sum(v for k, v in out.items() if k != "commission_rate_bps")
    return out


def _order_row(o: Order) -> EvidenceRow:
    return EvidenceRow(source="store", ref=o.order_id, fields={
        "status": o.status, "channel": o.channel, "payment": o.payment_method, "sku": o.sku,
        "category": o.category, "placed_on": o.placed_on.isoformat(),
        "delivered_on": o.delivered_on.isoformat() if o.delivered_on else None,
        "order_value_paise": o.amount_paise,
        "store_refunds_paise": sum(r.amount_paise for r in o.refunds),
    })


def _line_row(ln: SettlementLine) -> EvidenceRow:
    return EvidenceRow(source="marketplace", ref=f"{ln.payout_id} line {ln.line_no}", fields={
        "order_id": ln.order_id, "type": ln.line_type, "settlement_date": ln.settlement_date.isoformat(),
        "sale_paise": ln.sale_paise, "commission_rate_bps": ln.commission_rate_bps,
        "commission_paise": ln.commission_paise, "commission_gst_paise": ln.commission_gst_paise,
        "shipping_paise": ln.shipping_paise, "tcs_paise": ln.tcs_paise, "tds_paise": ln.tds_paise,
        "net_paise": ln.net_paise,
    })


class _Collector:
    def __init__(self) -> None:
        self.items: list[Discrepancy] = []

    def add(self, kind: Kind, key: str, order_id: str | None, expected: int | None, actual: int | None,
            risk: int, evidence: list[EvidenceRow]) -> None:
        self.items.append(Discrepancy(
            id=f"{kind.value}:{key}", kind=kind, key=key, order_id=order_id, title=KIND_LABELS[kind],
            expected_paise=expected, actual_paise=actual, money_at_risk_paise=risk, evidence=evidence,
        ))


def reconcile(orders: list[Order], payments: PaymentsBundle, settlements: SettlementsBundle, as_of: date,
              config: CustomerConfig, bug: str | None = None, skip: frozenset[str] = frozenset()) -> MatchResult:
    """skip: check groups not to run because their source is missing ("gateway", "marketplace")."""
    bug = bug if bug is not None else active_bug()
    found = _Collector()
    orders = _dedupe_orders(orders, found)
    if "gateway" not in skip:
        _check_gateway(orders, payments, config, bug, found)
    if "marketplace" not in skip:
        _check_marketplace(orders, settlements.lines, as_of, config, bug, found)
        _check_payouts(settlements, as_of, config, found)
    return _summary(orders, settlements.lines, as_of, found, skip)


def _dedupe_orders(orders: list[Order], found: _Collector) -> list[Order]:
    """Paged exports can repeat a record. Keep the first copy and report the repeat."""
    by_id: dict[str, list[Order]] = defaultdict(list)
    for o in orders:
        by_id[o.order_id].append(o)
    for oid, copies in by_id.items():
        if len(copies) > 1:
            found.add(Kind.DUPLICATE_STORE_ORDER, oid, oid, copies[0].amount_paise,
                      sum(o.amount_paise for o in copies), 0, [_order_row(o) for o in copies])
    return [copies[0] for copies in by_id.values()]


def _gateway_row(ref: str, **fields) -> EvidenceRow:
    return EvidenceRow(source="gateway", ref=ref, fields=fields)


def _check_gateway(orders: list[Order], payments: PaymentsBundle, c: CustomerConfig, bug: str | None,
                   found: _Collector) -> None:
    # Webhooks can be replayed. Report each repeat once and keep one copy of each payment and refund.
    by_payment: dict[str, list[Payment]] = defaultdict(list)
    for p in payments.payments:
        if p.status == "captured":
            by_payment[p.payment_id].append(p)
    captured_by_order: dict[str, Payment] = {}
    for pid, rows in by_payment.items():
        if len(rows) > 1:
            found.add(Kind.DUPLICATE_WEBHOOK, pid, rows[0].order_id, rows[0].amount_paise,
                      rows[0].amount_paise * len(rows), 0,
                      [_gateway_row(r.event_id, payment_id=r.payment_id, order_id=r.order_id,
                                    amount_paise=r.amount_paise, created_on=r.created_on.isoformat()) for r in rows])
        captured_by_order.setdefault(rows[0].order_id, rows[0])

    refunds_by_id: dict[str, list] = defaultdict(list)
    for f in payments.refunds:
        refunds_by_id[f.refund_id].append(f)
    refunds_by_payment: dict[str, list] = defaultdict(list)
    order_of_payment = {p.payment_id: p.order_id for p in payments.payments}
    for rid, rows in refunds_by_id.items():
        if len(rows) > 1:
            found.add(Kind.DUPLICATE_WEBHOOK, rid, order_of_payment.get(rows[0].payment_id), rows[0].amount_paise,
                      rows[0].amount_paise * len(rows), 0,
                      [_gateway_row(r.event_id, refund_id=r.refund_id, payment_id=r.payment_id,
                                    amount_paise=r.amount_paise, created_on=r.created_on.isoformat()) for r in rows])
        refunds_by_payment[rows[0].payment_id].append(rows[0])

    for o in orders:
        if o.channel != "store" or o.payment_method != "prepaid":
            continue
        pay = captured_by_order.get(o.order_id)
        store_row = _order_row(o)
        if pay is None:
            if o.status != "cancelled":
                found.add(Kind.MISSING_PAYMENT, o.order_id, o.order_id, o.amount_paise, 0, o.amount_paise,
                          [store_row, _gateway_row("no captured payment", order_id=o.order_id, captured_paise=0)])
            continue
        pay_row = _gateway_row(pay.payment_id, order_id=o.order_id, amount_paise=pay.amount_paise,
                               fee_paise=pay.fee_paise, tax_paise=pay.tax_paise, created_on=pay.created_on.isoformat())
        if pay.amount_paise != o.amount_paise:
            found.add(Kind.AMOUNT_MISMATCH, o.order_id, o.order_id, o.amount_paise, pay.amount_paise,
                      abs(o.amount_paise - pay.amount_paise), [store_row, pay_row])
        _check_fee(o, pay, pay_row, c, found)
        _check_refunds(o, pay, refunds_by_payment.get(pay.payment_id, []), store_row, bug, found)


def _check_fee(o: Order, pay: Payment, pay_row: EvidenceRow, c: CustomerConfig, found: _Collector) -> None:
    exp_fee = bps_of(pay.amount_paise, c.gateway_fee_bps)
    exp_total = exp_fee + bps_of(exp_fee, c.gst_on_fees_bps)
    act_total = pay.fee_paise + pay.tax_paise
    if act_total != exp_total:
        found.add(Kind.GATEWAY_FEE_MISMATCH, o.order_id, o.order_id, exp_total, act_total, abs(act_total - exp_total),
                  [pay_row, EvidenceRow(source="contract", ref="gateway fee", fields={
                      "fee_rate_bps": c.gateway_fee_bps, "gst_on_fee_bps": c.gst_on_fees_bps,
                      "expected_fee_plus_gst_paise": exp_total})])


def _check_refunds(o: Order, pay: Payment, gw_refunds: list, store_row: EvidenceRow, bug: str | None,
                   found: _Collector) -> None:
    store_left = [r.amount_paise for r in o.refunds]
    if bug == "double-count-refund":
        store_left = store_left * 2
    gw_left = [f.amount_paise for f in gw_refunds]
    rows = [store_row] + [_gateway_row(f.refund_id, payment_id=f.payment_id, amount_paise=f.amount_paise,
                                       created_on=f.created_on.isoformat()) for f in gw_refunds]

    if o.status == "cancelled" and not store_left:
        held = pay.amount_paise - sum(gw_left)
        if held > 0:
            found.add(Kind.PAYMENT_CAPTURED_FOR_CANCELLED_ORDER, o.order_id, o.order_id, 0, held, held,
                      rows + [_gateway_row(pay.payment_id, captured_paise=pay.amount_paise,
                                           refunded_paise=sum(gw_left))])
        return

    # Pair refunds one to one by amount, so a split refund (500 + 300) is checked part by part.
    for amount in list(store_left):
        if amount in gw_left:
            store_left.remove(amount)
            gw_left.remove(amount)
    store_sum, gw_sum = sum(store_left), sum(gw_left)
    if store_left and gw_left:
        if store_sum != gw_sum:
            found.add(Kind.REFUND_AMOUNT_MISMATCH, o.order_id, o.order_id, store_sum, gw_sum,
                      abs(store_sum - gw_sum), rows)
    elif store_left:
        found.add(Kind.REFUND_NOT_PROCESSED, o.order_id, o.order_id, store_sum, 0, store_sum, rows)
    elif gw_left:
        found.add(Kind.UNRECORDED_REFUND, o.order_id, o.order_id, 0, gw_sum, gw_sum, rows)


def _contract_row(label: str, **fields) -> EvidenceRow:
    return EvidenceRow(source="contract", ref=label, fields=fields)


def _check_marketplace(orders: list[Order], lines: list[SettlementLine], as_of: date, c: CustomerConfig,
                       bug: str | None, found: _Collector) -> None:
    lines_by_order: dict[str, list[SettlementLine]] = defaultdict(list)
    for ln in lines:
        lines_by_order[ln.order_id].append(ln)

    for o in orders:
        if o.channel != "marketplace" or o.status != "delivered":
            continue
        if o.category not in c.commission_bps:
            found.add(Kind.UNKNOWN_CATEGORY, o.order_id, o.order_id, None, None, 0,
                      [_order_row(o), _contract_row("commission", category=o.category,
                                                    known_categories=", ".join(sorted(c.commission_bps)))])
            continue
        lines = lines_by_order.get(o.order_id, [])
        if not any(ln.line_type == "sale" for ln in lines):
            days = (as_of - o.delivered_on).days
            if days > c.settlement_sla_days:
                net = expected_line("sale", o.amount_paise, o.category, c)["net_paise"]
                found.add(Kind.SETTLEMENT_DELAYED, o.order_id, o.order_id, net, 0, net,
                          [_order_row(o), EvidenceRow(source="marketplace", ref="no settlement line", fields={
                              "order_id": o.order_id, "days_since_delivery": days,
                              "sla_days": c.settlement_sla_days})])
            continue

        # Sum sale and return lines per order, so a return that did not reverse a deduction shows up.
        exp = {"comm": 0, "tcs": 0, "tds": 0}
        act = {"comm": 0, "tcs": 0, "tds": 0}
        for ln in lines:
            e = expected_line(ln.line_type, ln.sale_paise, o.category, c)
            exp["comm"] += e["commission_paise"] + e["commission_gst_paise"]
            act["comm"] += ln.commission_paise + ln.commission_gst_paise
            exp["tcs"] += e["tcs_paise"]
            act["tcs"] += ln.tcs_paise
            exp["tds"] += e["tds_paise"]
            act["tds"] += ln.tds_paise
        rows = [_order_row(o)] + [_line_row(ln) for ln in lines]

        if act["comm"] != exp["comm"]:
            found.add(Kind.COMMISSION_MISMATCH, o.order_id, o.order_id, exp["comm"], act["comm"],
                      abs(act["comm"] - exp["comm"]),
                      rows + [_contract_row("commission", category=o.category,
                                            commission_rate_bps=c.commission_bps[o.category],
                                            gst_on_commission_bps=c.gst_on_fees_bps,
                                            expected_commission_plus_gst_paise=exp["comm"])])
        if bug != "ignore-tcs" and act["tcs"] != exp["tcs"]:
            found.add(Kind.TCS_MISMATCH, o.order_id, o.order_id, exp["tcs"], act["tcs"], abs(act["tcs"] - exp["tcs"]),
                      rows + [_contract_row("GST TCS u/s 52", tcs_rate_bps=c.tcs_bps, expected_tcs_paise=exp["tcs"])])
        if act["tds"] != exp["tds"]:
            found.add(Kind.TDS_MISMATCH, o.order_id, o.order_id, exp["tds"], act["tds"], abs(act["tds"] - exp["tds"]),
                      rows + [_contract_row("TDS u/s 194-O", tds_rate_bps=c.tds_bps, expected_tds_paise=exp["tds"])])


def _check_payouts(settlements: SettlementsBundle, as_of: date, c: CustomerConfig, found: _Collector) -> None:
    payout_by_id = {p.payout_id: p for p in settlements.payouts}
    lines_by_payout: dict[str, list[SettlementLine]] = defaultdict(list)
    for ln in settlements.lines:
        lines_by_payout[ln.payout_id].append(ln)
    reported = {pid: sum(ln.net_paise for ln in lines) for pid, lines in lines_by_payout.items()}
    settled_on = {pid: max(ln.settlement_date for ln in lines) for pid, lines in lines_by_payout.items()}

    def summary(pid: str) -> EvidenceRow:
        return EvidenceRow(source="marketplace", ref=f"{pid} report total", fields={
            "lines": len(lines_by_payout[pid]), "settlement_date": settled_on[pid].isoformat(),
            "reported_net_paise": reported[pid]})

    def register(p) -> EvidenceRow:
        return EvidenceRow(source="marketplace", ref=p.utr, fields={
            "payout_id": p.payout_id, "credited_on": p.credited_on.isoformat(), "credited_paise": p.amount_paise})

    missing = sorted(pid for pid in reported if pid not in payout_by_id)
    covered: set[str] = set()
    for pid in sorted(reported):
        p = payout_by_id.get(pid)
        if p is None or p.amount_paise == reported[pid]:
            continue
        combined = _combined_with(p.amount_paise - reported[pid], [m for m in missing if m not in covered
                                                                     and settled_on[m] <= p.credited_on], reported)
        if combined:
            covered.update(combined)
            found.add(Kind.PAYOUT_COMBINED_SETTLEMENTS, pid, None, reported[pid], p.amount_paise, 0,
                      [summary(pid), *[summary(m) for m in combined], register(p)])
        else:
            found.add(Kind.PAYOUT_SHORT, pid, None, reported[pid], p.amount_paise,
                      abs(reported[pid] - p.amount_paise), [summary(pid), register(p)])

    for pid in missing:
        if pid in covered or (as_of - settled_on[pid]).days < c.payout_grace_days:
            continue
        found.add(Kind.MISSING_PAYOUT, pid, None, reported[pid], 0, reported[pid],
                  [summary(pid), EvidenceRow(source="marketplace", ref="payout register",
                                             fields={"payout_id": pid, "utr": None, "credited_paise": 0})])


def _combined_with(excess: int, candidates: list[str], reported: dict[str, int]) -> tuple[str, ...]:
    """Settlements with no payout line of their own whose totals add up exactly to an over-credit."""
    if excess <= 0:
        return ()
    for size in (1, 2, 3):
        for combo in combinations(candidates, size):
            if sum(reported[m] for m in combo) == excess:
                return combo
    return ()


def _summary(orders: list[Order], lines: list[SettlementLine], as_of: date, found: _Collector,
             skip: frozenset[str]) -> MatchResult:
    sold = {ln.order_id for ln in lines if ln.line_type == "sale"}
    flagged = {d.order_id for d in found.items if d.order_id}
    matched = pending = unchecked = 0
    checked_paise = 0
    for o in orders:
        group = "gateway" if o.channel == "store" else "marketplace"
        if group in skip:
            unchecked += 1
            continue
        checked = (o.channel == "store" and o.payment_method == "prepaid") or o.order_id in sold
        if o.order_id in flagged or checked:
            checked_paise += o.amount_paise
            matched += o.order_id not in flagged
        else:
            pending += 1
    found.items.sort(key=lambda d: (-d.money_at_risk_paise, d.id))
    return MatchResult(
        as_of=as_of, orders_total=len(orders), orders_matched=matched, orders_pending=pending,
        orders_unchecked=unchecked, discrepancies=found.items,
        money_at_risk_paise=sum(d.money_at_risk_paise for d in found.items), checked_paise=checked_paise,
    )
