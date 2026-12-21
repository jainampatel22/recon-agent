import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from conftest import DATASETS
from recon.connectors.clients import GatewayConnector, MarketplaceConnector, StoreConnector
from recon.connectors.mock_services import create_mock_app
from recon.engine import expected_line, reconcile
from recon.config import load_customer
from recon.models import (
    GatewayRefund, Kind, Order, Payment, PaymentsBundle, Payout, SettlementLine, SettlementsBundle, StoreRefund,
)

AS_OF = date(2026, 12, 14)
CONFIG = load_customer("neelgiri-threads")


def order(oid="NT-1", amount=129900, refunds=(), **kw):
    base = dict(order_id=oid, channel="store", placed_on=date(2026, 12, 1), delivered_on=date(2026, 12, 3),
                status="delivered", sku="NT-KUR-01", category="apparel", amount_paise=amount,
                payment_method="prepaid",
                refunds=[StoreRefund(refund_ref=f"RF-{i}", amount_paise=a, refunded_on=date(2026, 12, 4))
                         for i, a in enumerate(refunds)])
    base.update(kw)
    return Order(**base)


def pay(oid="NT-1", amount=129900, pid="pay_1", event="evt_1", fee_bps=200):
    fee = (amount * fee_bps + 5000) // 10000
    return Payment(event_id=event, payment_id=pid, order_id=oid, amount_paise=amount, fee_paise=fee,
                   tax_paise=(fee * 1800 + 5000) // 10000, status="captured", created_on=date(2026, 12, 1))


def run(orders, payments, refunds=(), bug=None):
    return reconcile(orders, PaymentsBundle(payments=payments, refunds=list(refunds)),
                     SettlementsBundle(lines=[], payouts=[]), AS_OF, CONFIG, bug=bug)


def kinds(result):
    return {(d.kind, d.key): d.money_at_risk_paise for d in result.discrepancies}


def test_clean_order_matches():
    r = run([order()], [pay()])
    assert r.discrepancies == [] and r.orders_matched == 1


def test_duplicate_webhook_is_flagged_but_counted_once():
    r = run([order()], [pay(), pay(event="evt_2")])
    assert kinds(r) == {(Kind.DUPLICATE_WEBHOOK, "pay_1"): 0}


def test_partial_refund_that_matches_is_not_a_mismatch():
    refund = GatewayRefund(event_id="e", refund_id="rfnd_1", payment_id="pay_1", amount_paise=30000,
                           created_on=date(2026, 12, 4))
    assert run([order(refunds=[30000])], [pay()], [refund]).discrepancies == []


def test_refund_kinds_and_exact_amounts():
    rf = lambda a, oid: GatewayRefund(event_id=f"e{oid}", refund_id=f"r{oid}", payment_id=f"pay_{oid}",  # noqa
                                       amount_paise=a, created_on=date(2026, 12, 4))
    orders = [order("A", refunds=[30000]), order("B", refunds=[30000]), order("C")]
    pays = [pay("A", pid="pay_A"), pay("B", pid="pay_B"), pay("C", pid="pay_C")]
    r = run(orders, pays, [rf(50000, "B"), rf(25000, "C")])
    assert kinds(r) == {
        (Kind.REFUND_NOT_PROCESSED, "A"): 30000,
        (Kind.REFUND_AMOUNT_MISMATCH, "B"): 20000,
        (Kind.UNRECORDED_REFUND, "C"): 25000,
    }


def test_fee_overcharge_is_exact():
    r = run([order()], [pay(fee_bps=300)])
    # 3% of 1299 = 38.97 + GST 7.01 = 45.98; 2% = 25.98 + 4.68 = 30.66; diff 15.32
    assert kinds(r) == {(Kind.GATEWAY_FEE_MISMATCH, "NT-1"): 1532}


def test_cancelled_prepaid_without_payment_is_not_missing():
    assert run([order(status="cancelled", delivered_on=None)], []).discrepancies == []


def test_marketplace_return_line_math_mirrors_sale():
    sale = expected_line("sale", 129900, "apparel", CONFIG)
    ret = expected_line("return", -129900, "apparel", CONFIG)
    assert ret["commission_paise"] == -sale["commission_paise"]
    assert ret["tcs_paise"] == -sale["tcs_paise"]
    assert ret["shipping_paise"] == 0


def refund(amount, rid="rfnd_1", event="e1", pid="pay_1"):
    return GatewayRefund(event_id=event, refund_id=rid, payment_id=pid, amount_paise=amount,
                         created_on=date(2026, 12, 4))


def test_duplicate_store_order_counts_once():
    r = run([order(), order()], [pay()])
    assert kinds(r) == {(Kind.DUPLICATE_STORE_ORDER, "NT-1"): 0}
    assert r.orders_total == 1


def test_split_refund_checks_each_part():
    r = run([order(refunds=[50000, 30000])], [pay()], [refund(50000)])
    assert kinds(r) == {(Kind.REFUND_NOT_PROCESSED, "NT-1"): 30000}
    both = run([order(refunds=[50000, 30000])], [pay()], [refund(50000), refund(30000, rid="rfnd_2")])
    assert both.discrepancies == []


def test_replayed_refund_webhook_is_flagged_and_counted_once():
    r = run([order(refunds=[50000])], [pay()], [refund(50000), refund(50000, event="e2")])
    assert kinds(r) == {(Kind.DUPLICATE_WEBHOOK, "rfnd_1"): 0}


def test_cancelled_order_with_captured_payment_is_owed_back():
    cancelled = order(status="cancelled", delivered_on=None)
    assert kinds(run([cancelled], [pay()])) == {(Kind.PAYMENT_CAPTURED_FOR_CANCELLED_ORDER, "NT-1"): 129900}
    refunded = order(status="cancelled", delivered_on=None, refunds=[129900])
    assert run([refunded], [pay()], [refund(129900)]).discrepancies == []


def _line(oid, payout, net, day=5):
    return SettlementLine(line_no=1, order_id=oid, line_type="sale", settlement_date=date(2026, 12, day),
                          payout_id=payout, sale_paise=0, commission_rate_bps=0, commission_paise=0,
                          commission_gst_paise=0, shipping_paise=0, shipping_gst_paise=0, tcs_paise=0, tds_paise=0,
                          net_paise=net)


def test_payout_that_carries_two_settlements_is_not_a_missing_payout():
    lines = [_line("A", "PO-1", 100000), _line("B", "PO-2", 50000, day=6)]
    payouts = [Payout(payout_id="PO-1", amount_paise=150000, utr="U1", credited_on=date(2026, 12, 7))]
    r = reconcile([], PaymentsBundle(payments=[], refunds=[]), SettlementsBundle(lines=lines, payouts=payouts),
                  AS_OF, CONFIG)
    assert kinds(r) == {(Kind.PAYOUT_COMBINED_SETTLEMENTS, "PO-1"): 0}


def test_unknown_category_is_reported_not_guessed():
    o = order(channel="marketplace", category="garden")
    r = reconcile([o], PaymentsBundle(payments=[], refunds=[]), SettlementsBundle(lines=[], payouts=[]),
                  AS_OF, CONFIG)
    assert kinds(r) == {(Kind.UNKNOWN_CATEGORY, "NT-1"): 0}


def _load(name):
    d = DATASETS / name
    with TestClient(create_mock_app(d)) as c:
        data = (StoreConnector(c).fetch_orders(), GatewayConnector(c).fetch_payments(),
                MarketplaceConnector(c).fetch_settlements())
    return data, date.fromisoformat(json.loads((d / "meta.json").read_text())["as_of"]), \
        {(t["kind"], t["key"]): t["money_at_risk_paise"] for t in json.loads((d / "truth.json").read_text())}


@pytest.mark.parametrize("name", ["demo-week", "dense", "clean"])
def test_seeded_datasets_match_truth_exactly(name):
    (o, p, s), as_of, truth = _load(name)
    r = reconcile(o, p, s, as_of, CONFIG)
    assert {(d.kind.value, d.key): d.money_at_risk_paise for d in r.discrepancies} == truth


@pytest.mark.parametrize("bug", ["ignore-tcs", "double-count-refund"])
def test_seeded_bugs_change_the_answer(bug):
    (o, p, s), as_of, truth = _load("demo-week")
    r = reconcile(o, p, s, as_of, CONFIG, bug=bug)
    assert {(d.kind.value, d.key): d.money_at_risk_paise for d in r.discrepancies} != truth
