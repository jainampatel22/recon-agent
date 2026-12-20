"""Deterministic matching engine. This is the only place money math happens.

Inputs are normalised records from the three connectors. Output is a list of
discrepancies, each with the exact expected and actual paise, the money at risk
and the evidence rows from every source involved. No model is involved here.

RECON_BUG lets the eval prove it catches a broken engine:
  ignore-tcs           skip the TCS check
  double-count-refund  count store refunds twice when computing expected refunds
"""
from __future__ import annotations

import os
from collections import defaultdict
from datetime import date

from recon.contract import CONTRACT, Contract
from recon.models import (
    KIND_LABELS, Discrepancy, EvidenceRow, Kind, MatchResult, Order, PaymentsBundle, SettlementLine,
    SettlementsBundle,
)
from recon.money import bps_of, taxable_value

PAYOUT_GRACE_DAYS = 2


def active_bug() -> str | None:
    return os.environ.get("RECON_BUG") or None


def expected_line(line_type: str, sale_paise: int, category: str, c: Contract) -> dict[str, int]:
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
              contract: Contract = CONTRACT, bug: str | None = None) -> MatchResult:
    bug = bug if bug is not None else active_bug()
    found = _Collector()
    c = contract

    # ---------------- Gateway vs store ----------------
    by_payment: dict[str, list] = defaultdict(list)
    for p in payments.payments:
        if p.status == "captured":
            by_payment[p.payment_id].append(p)
    captured_by_order: dict[str, list] = defaultdict(list)
    for pid, rows in by_payment.items():
        if len(rows) > 1:
            found.add(Kind.DUPLICATE_WEBHOOK, pid, rows[0].order_id, rows[0].amount_paise,
                      rows[0].amount_paise * len(rows), 0,
                      [EvidenceRow(source="gateway", ref=r.event_id, fields={
                          "payment_id": r.payment_id, "order_id": r.order_id, "amount_paise": r.amount_paise,
                          "created_on": r.created_on.isoformat()}) for r in rows])
        captured_by_order[rows[0].order_id].append(rows[0])  # de-duplicated

    refunds_by_payment: dict[str, dict] = defaultdict(dict)
    for f in payments.refunds:
        refunds_by_payment[f.payment_id].setdefault(f.refund_id, f)  # de-duplicate by refund id

    for o in orders:
        if o.channel != "store" or o.payment_method != "prepaid":
            continue
        caps = captured_by_order.get(o.order_id, [])
        store_row = _order_row(o)
        if not caps:
            if o.status != "cancelled":
                found.add(Kind.MISSING_PAYMENT, o.order_id, o.order_id, o.amount_paise, 0, o.amount_paise,
                          [store_row, EvidenceRow(source="gateway", ref="no captured payment",
                                                  fields={"order_id": o.order_id, "captured_paise": 0})])
            continue
        pay = caps[0]
        pay_row = EvidenceRow(source="gateway", ref=pay.payment_id, fields={
            "order_id": o.order_id, "amount_paise": pay.amount_paise, "fee_paise": pay.fee_paise,
            "tax_paise": pay.tax_paise, "created_on": pay.created_on.isoformat()})
        if pay.amount_paise != o.amount_paise:
            found.add(Kind.AMOUNT_MISMATCH, o.order_id, o.order_id, o.amount_paise, pay.amount_paise,
                      abs(o.amount_paise - pay.amount_paise), [store_row, pay_row])

        exp_fee = bps_of(pay.amount_paise, c.gateway_fee_bps)
        exp_total = exp_fee + bps_of(exp_fee, c.gst_on_fees_bps)
        act_total = pay.fee_paise + pay.tax_paise
        if act_total != exp_total:
            found.add(Kind.GATEWAY_FEE_MISMATCH, o.order_id, o.order_id, exp_total, act_total,
                      abs(act_total - exp_total),
                      [pay_row, EvidenceRow(source="contract", ref="gateway fee", fields={
                          "fee_rate_bps": c.gateway_fee_bps, "gst_on_fee_bps": c.gst_on_fees_bps,
                          "expected_fee_plus_gst_paise": exp_total})])

        store_ref = sum(r.amount_paise for r in o.refunds)
        if bug == "double-count-refund":
            store_ref = sum(r.amount_paise for r in o.refunds) * 2 if o.refunds else 0
        gw = list(refunds_by_payment.get(pay.payment_id, {}).values())
        gw_ref = sum(f.amount_paise for f in gw)
        ref_rows = [store_row] + [EvidenceRow(source="gateway", ref=f.refund_id, fields={
            "payment_id": f.payment_id, "amount_paise": f.amount_paise, "created_on": f.created_on.isoformat()})
            for f in gw]
        if store_ref and not gw_ref:
            found.add(Kind.REFUND_NOT_PROCESSED, o.order_id, o.order_id, store_ref, 0, store_ref, ref_rows)
        elif gw_ref and not store_ref:
            found.add(Kind.UNRECORDED_REFUND, o.order_id, o.order_id, 0, gw_ref, gw_ref, ref_rows)
        elif store_ref != gw_ref:
            found.add(Kind.REFUND_AMOUNT_MISMATCH, o.order_id, o.order_id, store_ref, gw_ref,
                      abs(store_ref - gw_ref), ref_rows)

    # ---------------- Marketplace settlement vs store ----------------
    lines_by_order: dict[str, list[SettlementLine]] = defaultdict(list)
    for ln in settlements.lines:
        lines_by_order[ln.order_id].append(ln)

    for o in orders:
        if o.channel != "marketplace" or o.status != "delivered":
            continue
        lines = lines_by_order.get(o.order_id, [])
        if not any(ln.line_type == "sale" for ln in lines):
            overdue = (as_of - o.delivered_on).days > c.settlement_sla_days
            if overdue:
                exp = expected_line("sale", o.amount_paise, o.category, c)
                found.add(Kind.SETTLEMENT_DELAYED, o.order_id, o.order_id, exp["net_paise"], 0, exp["net_paise"],
                          [_order_row(o), EvidenceRow(source="marketplace", ref="no settlement line", fields={
                              "order_id": o.order_id, "days_since_delivery": (as_of - o.delivered_on).days,
                              "sla_days": c.settlement_sla_days})])
            continue

        exp_comm = act_comm = exp_tcs = act_tcs = exp_tds = act_tds = 0
        for ln in lines:
            exp = expected_line(ln.line_type, ln.sale_paise, o.category, c)
            exp_comm += exp["commission_paise"] + exp["commission_gst_paise"]
            act_comm += ln.commission_paise + ln.commission_gst_paise
            exp_tcs += exp["tcs_paise"]
            act_tcs += ln.tcs_paise
            exp_tds += exp["tds_paise"]
            act_tds += ln.tds_paise
        rows = [_order_row(o)] + [_line_row(ln) for ln in lines]

        def contract_row(label: str, **fields) -> EvidenceRow:
            return EvidenceRow(source="contract", ref=label, fields=fields)

        if act_comm != exp_comm:
            found.add(Kind.COMMISSION_MISMATCH, o.order_id, o.order_id, exp_comm, act_comm, abs(act_comm - exp_comm),
                      rows + [contract_row("commission", category=o.category,
                                           commission_rate_bps=c.commission_bps[o.category],
                                           gst_on_commission_bps=c.gst_on_fees_bps,
                                           expected_commission_plus_gst_paise=exp_comm)])
        if bug != "ignore-tcs" and act_tcs != exp_tcs:
            found.add(Kind.TCS_MISMATCH, o.order_id, o.order_id, exp_tcs, act_tcs, abs(act_tcs - exp_tcs),
                      rows + [contract_row("GST TCS u/s 52", tcs_rate_bps=c.tcs_bps, expected_tcs_paise=exp_tcs)])
        if act_tds != exp_tds:
            found.add(Kind.TDS_MISMATCH, o.order_id, o.order_id, exp_tds, act_tds, abs(act_tds - exp_tds),
                      rows + [contract_row("TDS u/s 194-O", tds_rate_bps=c.tds_bps, expected_tds_paise=exp_tds)])

    # ---------------- Payouts vs settlement report ----------------
    payout_by_id = {p.payout_id: p for p in settlements.payouts}
    lines_by_payout: dict[str, list[SettlementLine]] = defaultdict(list)
    for ln in settlements.lines:
        lines_by_payout[ln.payout_id].append(ln)
    for pid, lines in sorted(lines_by_payout.items()):
        reported = sum(ln.net_paise for ln in lines)
        settled_on = max(ln.settlement_date for ln in lines)
        summary = EvidenceRow(source="marketplace", ref=f"{pid} report total", fields={
            "lines": len(lines), "settlement_date": settled_on.isoformat(), "reported_net_paise": reported})
        payout = payout_by_id.get(pid)
        if payout is None:
            if (as_of - settled_on).days >= PAYOUT_GRACE_DAYS:
                found.add(Kind.MISSING_PAYOUT, pid, None, reported, 0, reported,
                          [summary, EvidenceRow(source="marketplace", ref="payout register",
                                                fields={"payout_id": pid, "utr": None, "credited_paise": 0})])
            continue
        if payout.amount_paise != reported:
            found.add(Kind.PAYOUT_SHORT, pid, None, reported, payout.amount_paise,
                      abs(reported - payout.amount_paise),
                      [summary, EvidenceRow(source="marketplace", ref=payout.utr, fields={
                          "payout_id": pid, "credited_on": payout.credited_on.isoformat(),
                          "credited_paise": payout.amount_paise})])

    # ---------------- Summary ----------------
    flagged_orders = {d.order_id for d in found.items if d.order_id}
    matched = pending = 0
    checked_paise = 0
    for o in orders:
        checked = (o.channel == "store" and o.payment_method == "prepaid") or bool(
            [ln for ln in lines_by_order.get(o.order_id, []) if ln.line_type == "sale"])
        if o.order_id in flagged_orders:
            checked_paise += o.amount_paise
            continue
        if checked:
            matched += 1
            checked_paise += o.amount_paise
        else:
            pending += 1
    found.items.sort(key=lambda d: (-d.money_at_risk_paise, d.id))
    return MatchResult(
        as_of=as_of, orders_total=len(orders), orders_matched=matched, orders_pending=pending,
        discrepancies=found.items, money_at_risk_paise=sum(d.money_at_risk_paise for d in found.items),
        checked_paise=checked_paise,
    )
