"""Seeded dataset generator for the fictional brand "Neelgiri Threads".

Writes portal-native raw files (the way each partner really exports data) plus a
truth.json listing every discrepancy that was injected on purpose and the exact
money at risk. The truth is computed here from the injected deltas, separately
from the matching engine, so the eval can score the engine against it.

Usage: python -m recon.seed            (rebuilds every dataset under evals/datasets)
"""
from __future__ import annotations

import csv
import io
import json
import random
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATASETS_DIR = ROOT / "evals" / "datasets"
IST = timezone(timedelta(hours=5, minutes=30))

# Contract terms, restated here on purpose (independent oracle for the eval).
FEE_BPS, GST_FEE_BPS = 200, 1800
COMMISSION_BPS = {"apparel": 1500, "home": 1200, "accessories": 1800}
SHIP_PAISE = 6500
PRODUCT_GST_BPS, TCS_BPS, TDS_BPS = 500, 50, 10
SLA_DAYS, PAYOUT_GRACE_DAYS, SETTLE_AFTER_DAYS = 10, 2, 7

CATALOG = [
    ("NT-KUR-01", "apparel", 129900),
    ("NT-KUR-07", "apparel", 189900),
    ("NT-SAR-03", "apparel", 349900),
    ("NT-DUP-02", "apparel", 79900),
    ("NT-BED-04", "home", 249900),
    ("NT-CUS-11", "home", 99900),
    ("NT-TOT-05", "accessories", 59900),
    ("NT-SCF-09", "accessories", 44900),
]


def pct(amount: int, bps: int) -> int:
    s = -1 if amount < 0 else 1
    return s * ((abs(amount) * bps + 5000) // 10000)


def ex_gst(gross: int) -> int:
    s = -1 if gross < 0 else 1
    num, den = abs(gross) * 10000, 10000 + PRODUCT_GST_BPS
    return s * ((2 * num + den) // (2 * den))


def rs(paise: int) -> str:
    sign = "-" if paise < 0 else ""
    r, p = divmod(abs(paise), 100)
    return f"{sign}{r}.{p:02d}"


def rs_grouped(paise: int) -> str:
    r, p = divmod(abs(paise), 100)
    return f"{'-' if paise < 0 else ''}{r:,}.{p:02d}"


@dataclass
class Line:
    order_id: str
    line_type: str
    settlement_date: date
    sale: int
    rate: int
    commission: int = 0
    commission_gst: int = 0
    shipping: int = 0
    shipping_gst: int = 0
    tcs: int = 0
    tds: int = 0
    payout_id: str = ""

    def compute(self, tcs_bps: int = TCS_BPS, tds_bps: int = TDS_BPS) -> None:
        self.commission = pct(self.sale, self.rate)
        self.commission_gst = pct(self.commission, GST_FEE_BPS)
        self.shipping = SHIP_PAISE if self.line_type == "sale" else 0
        self.shipping_gst = pct(self.shipping, GST_FEE_BPS)
        taxable = ex_gst(self.sale)
        self.tcs = pct(taxable, tcs_bps)
        self.tds = pct(taxable, tds_bps)

    @property
    def deductions(self) -> int:
        return self.commission + self.commission_gst + self.shipping + self.shipping_gst + self.tcs + self.tds

    @property
    def net(self) -> int:
        return self.sale - self.deductions


@dataclass
class Spec:
    name: str
    seed: int
    as_of: date
    n_store: int
    n_marketplace: int
    issues: dict[str, int] = field(default_factory=dict)


SPECS = [
    Spec("demo-week", 7, date(2026, 12, 14), 46, 34, {
        "missing_payment": 1, "amount_mismatch": 1, "duplicate_webhook": 2, "gateway_fee_mismatch": 1,
        "refund_not_processed": 1, "refund_amount_mismatch": 1, "unrecorded_refund": 1,
        "commission_mismatch": 2, "tcs_mismatch": 1, "tds_mismatch": 1, "settlement_delayed": 1,
        "missing_payout": 1, "payout_short": 1,
    }),
    Spec("dense", 21, date(2026, 12, 14), 90, 70, {
        "missing_payment": 3, "amount_mismatch": 3, "duplicate_webhook": 3, "gateway_fee_mismatch": 3,
        "refund_not_processed": 3, "refund_amount_mismatch": 3, "unrecorded_refund": 3,
        "commission_mismatch": 3, "tcs_mismatch": 3, "tds_mismatch": 3, "settlement_delayed": 2,
        "missing_payout": 2, "payout_short": 2,
    }),
    Spec("clean", 99, date(2026, 12, 14), 40, 30, {}),
]


def _ts(d: date, rng: random.Random) -> datetime:
    return datetime.combine(d, time(rng.randint(8, 22), rng.randint(0, 59)), IST)


def build(spec: Spec) -> dict:
    rng = random.Random(spec.seed)
    as_of = spec.as_of
    start = as_of - timedelta(days=19)
    truth: list[dict] = []
    orders: list[dict] = []

    def make_order(i: int, channel: str) -> dict:
        sku, cat, price = rng.choice(CATALOG)
        qty = rng.choice([1, 1, 1, 2])
        placed = start + timedelta(days=rng.randint(0, 17))
        roll = rng.random()
        if roll < 0.07:
            status, delivered = "cancelled", None
        else:
            delivered = placed + timedelta(days=rng.randint(2, 4))
            status = "delivered" if delivered <= as_of else "in_transit"
            if status == "in_transit":
                delivered = None
        if channel == "store":
            oid = f"NT-{10400 + i}"
            method = "cod" if rng.random() < 0.18 else "prepaid"
        else:
            oid = f"OD{3318400 + i * 7}"
            method = "prepaid"
        return {"order_id": oid, "channel": channel, "placed_on": placed, "delivered_on": delivered,
                "status": status, "sku": sku, "category": cat, "amount": price * qty,
                "payment_method": method, "refunds": []}

    for i in range(spec.n_store):
        orders.append(make_order(i, "store"))
    for i in range(spec.n_marketplace):
        orders.append(make_order(i, "marketplace"))

    # Normal business noise: cancellations refunded in full, some partial refunds.
    rf_counter = 0

    def add_store_refund(o: dict, amount: int, on: date) -> None:
        nonlocal rf_counter
        rf_counter += 1
        o["refunds"].append({"refund_ref": f"RF-{o['order_id']}-{rf_counter}", "amount": amount, "on": on})

    for o in orders:
        if o["status"] == "cancelled" and o["payment_method"] == "prepaid":
            add_store_refund(o, o["amount"], o["placed_on"] + timedelta(days=1))
        elif o["status"] == "delivered" and rng.random() < 0.12:
            part = rng.choice([25000, 30000, 45000, o["amount"] // 2 // 100 * 100])
            on = min(o["delivered_on"] + timedelta(days=rng.randint(1, 3)), as_of)
            add_store_refund(o, min(part, o["amount"]), on)

    store_prepaid = [o for o in orders if o["channel"] == "store" and o["payment_method"] == "prepaid"]
    used: set[str] = set()

    def pick(pool: list[dict], cond) -> dict:
        cands = [o for o in pool if o["order_id"] not in used and cond(o)]
        if not cands:
            raise RuntimeError(f"{spec.name}: no candidate left for injection")
        o = rng.choice(cands)
        used.add(o["order_id"])
        return o

    # ---------- Gateway (Razorpay-like) ----------
    payments: list[dict] = []
    refunds: list[dict] = []
    pay_of: dict[str, dict] = {}
    seq = [0]

    def nid(prefix: str) -> str:
        seq[0] += 1
        return f"{prefix}_{spec.seed:02d}{seq[0]:05d}{rng.choice('ABCDEFGHJKLMNPQRSTUVWXYZ')}"

    gw_plan = {o["order_id"]: {"skip": False, "captured": o["amount"], "fee_bps": FEE_BPS,
                               "refund_override": None, "extra_refund": 0}
               for o in store_prepaid}
    delivered_prepaid = lambda o: o["status"] == "delivered" and not o["refunds"]  # noqa: E731

    for _ in range(spec.issues.get("missing_payment", 0)):
        o = pick(store_prepaid, delivered_prepaid)
        gw_plan[o["order_id"]]["skip"] = True
        truth.append({"kind": "missing_payment", "key": o["order_id"], "money_at_risk_paise": o["amount"],
                      "story": "Order shipped but the gateway never captured payment"})
    for _ in range(spec.issues.get("amount_mismatch", 0)):
        o = pick(store_prepaid, delivered_prepaid)
        short = rng.choice([10000, 20000, 15000])
        gw_plan[o["order_id"]]["captured"] = o["amount"] - short
        truth.append({"kind": "amount_mismatch", "key": o["order_id"], "money_at_risk_paise": short,
                      "story": "Coupon applied at checkout page but not on the order"})
    for _ in range(spec.issues.get("gateway_fee_mismatch", 0)):
        o = pick(store_prepaid, delivered_prepaid)
        gw_plan[o["order_id"]]["fee_bps"] = 300
        right = pct(o["amount"], FEE_BPS)
        wrong = pct(o["amount"], 300)
        risk = (wrong + pct(wrong, GST_FEE_BPS)) - (right + pct(right, GST_FEE_BPS))
        truth.append({"kind": "gateway_fee_mismatch", "key": o["order_id"], "money_at_risk_paise": risk,
                      "story": "Charged corporate-card rate 3% instead of contracted 2%"})
    for _ in range(spec.issues.get("refund_not_processed", 0)):
        o = pick(store_prepaid, lambda o: o["status"] == "delivered")
        if not o["refunds"]:
            add_store_refund(o, 30000, min(o["delivered_on"] + timedelta(days=1), as_of))
        gw_plan[o["order_id"]]["refund_override"] = 0
        truth.append({"kind": "refund_not_processed", "key": o["order_id"],
                      "money_at_risk_paise": sum(r["amount"] for r in o["refunds"]),
                      "story": "Support promised a refund, nobody triggered it at the gateway"})
    for _ in range(spec.issues.get("refund_amount_mismatch", 0)):
        o = pick(store_prepaid, delivered_prepaid)
        add_store_refund(o, 30000, min(o["delivered_on"] + timedelta(days=1), as_of))
        gw_plan[o["order_id"]]["refund_override"] = 50000
        truth.append({"kind": "refund_amount_mismatch", "key": o["order_id"], "money_at_risk_paise": 20000,
                      "story": "Partial refund keyed as 500 at gateway instead of 300"})
    for _ in range(spec.issues.get("unrecorded_refund", 0)):
        o = pick(store_prepaid, delivered_prepaid)
        gw_plan[o["order_id"]]["extra_refund"] = 25000
        truth.append({"kind": "unrecorded_refund", "key": o["order_id"], "money_at_risk_paise": 25000,
                      "story": "Refund issued from gateway dashboard, never logged in the store"})

    for o in store_prepaid:
        plan = gw_plan[o["order_id"]]
        if plan["skip"]:
            continue
        if rng.random() < 0.15:  # failed attempt before success, realistic noise
            payments.append({"entity": "payment", "event_id": nid("evt"), "id": nid("pay"),
                             "amount": o["amount"], "currency": "INR", "status": "failed",
                             "notes": {"store_order": o["order_id"]}, "fee": 0, "tax": 0,
                             "created_at": int(_ts(o["placed_on"], rng).timestamp())})
        fee = pct(plan["captured"], plan["fee_bps"])
        p = {"entity": "payment", "event_id": nid("evt"), "id": nid("pay"), "amount": plan["captured"],
             "currency": "INR", "status": "captured", "notes": {"store_order": o["order_id"]},
             "fee": fee, "tax": pct(fee, GST_FEE_BPS), "created_at": int(_ts(o["placed_on"], rng).timestamp())}
        payments.append(p)
        pay_of[o["order_id"]] = p
        gw_refunds = [r["amount"] for r in o["refunds"]]
        if plan["refund_override"] is not None:
            gw_refunds = [plan["refund_override"]] if plan["refund_override"] else []
        if plan["extra_refund"]:
            gw_refunds.append(plan["extra_refund"])
        for amt in gw_refunds:
            on = o["refunds"][0]["on"] if o["refunds"] else min(o["delivered_on"] + timedelta(days=2), as_of)
            refunds.append({"entity": "refund", "event_id": nid("evt"), "id": nid("rfnd"), "payment_id": p["id"],
                            "amount": amt, "currency": "INR", "created_at": int(_ts(on, rng).timestamp())})

    for _ in range(spec.issues.get("duplicate_webhook", 0)):
        cands = [p for p in payments if p["status"] == "captured" and p["notes"]["store_order"] not in used]
        p = rng.choice(cands)
        used.add(p["notes"]["store_order"])
        dup = dict(p, event_id=nid("evt"))
        payments.insert(payments.index(p) + rng.randint(1, 4), dup)
        truth.append({"kind": "duplicate_webhook", "key": p["id"], "money_at_risk_paise": 0,
                      "story": "payment.captured webhook replayed after a timeout"})

    # ---------- Marketplace settlement report ----------
    mkt = [o for o in orders if o["channel"] == "marketplace"]
    lines: list[Line] = []
    delayed_ids: set[str] = set()
    for _ in range(spec.issues.get("settlement_delayed", 0)):
        o = pick(mkt, lambda o: o["status"] == "delivered" and not o["refunds"]
                 and (as_of - o["delivered_on"]).days > SLA_DAYS)
        delayed_ids.add(o["order_id"])
        ln = Line(o["order_id"], "sale", o["delivered_on"], o["amount"], COMMISSION_BPS[o["category"]])
        ln.compute()
        truth.append({"kind": "settlement_delayed", "key": o["order_id"], "money_at_risk_paise": ln.net,
                      "story": "Marketplace skipped this order in its settlement cycle"})

    for o in mkt:
        if o["status"] != "delivered" or o["order_id"] in delayed_ids:
            continue
        sd = o["delivered_on"] + timedelta(days=SETTLE_AFTER_DAYS)
        if sd <= as_of:
            ln = Line(o["order_id"], "sale", sd, o["amount"], COMMISSION_BPS[o["category"]])
            ln.compute()
            lines.append(ln)
        for r in o["refunds"]:
            rsd = r["on"] + timedelta(days=SETTLE_AFTER_DAYS)
            if rsd <= as_of:
                ln = Line(o["order_id"], "return", rsd, -r["amount"], COMMISSION_BPS[o["category"]])
                ln.compute()
                lines.append(ln)

    for ln in lines:
        ln.payout_id = f"PO-{ln.settlement_date:%Y%m%d}"
    payout_ids = sorted({ln.payout_id for ln in lines})
    due = [p for p in payout_ids
           if (as_of - datetime.strptime(p[3:], "%Y%m%d").date()).days >= PAYOUT_GRACE_DAYS]

    missing_payouts = set(rng.sample(due, spec.issues.get("missing_payout", 0)))
    remaining_due = [p for p in due if p not in missing_payouts]
    short_payouts = set(rng.sample(remaining_due, spec.issues.get("payout_short", 0)))

    sale_lines = [ln for ln in lines if ln.line_type == "sale" and ln.payout_id not in missing_payouts]
    line_used: set[str] = set()

    def pick_line() -> Line:
        cands = [ln for ln in sale_lines if ln.order_id not in line_used and ln.order_id not in used]
        ln = rng.choice(cands)
        line_used.add(ln.order_id)
        return ln

    for _ in range(spec.issues.get("commission_mismatch", 0)):
        ln = pick_line()
        before = ln.commission + ln.commission_gst
        wrong = {"apparel": 2000, "home": 1500, "accessories": 2200}[
            next(o["category"] for o in mkt if o["order_id"] == ln.order_id)]
        ln.rate = wrong
        ln.compute()
        truth.append({"kind": "commission_mismatch", "key": ln.order_id,
                      "money_at_risk_paise": ln.commission + ln.commission_gst - before,
                      "story": "Category mapped to a higher commission slab"})
    for _ in range(spec.issues.get("tcs_mismatch", 0)):
        ln = pick_line()
        before = ln.tcs
        ln.compute(tcs_bps=100)
        truth.append({"kind": "tcs_mismatch", "key": ln.order_id, "money_at_risk_paise": ln.tcs - before,
                      "story": "TCS deducted at the old 1% rate instead of 0.5%"})
    for _ in range(spec.issues.get("tds_mismatch", 0)):
        ln = pick_line()
        before = ln.tds
        ln.compute(tds_bps=100)
        truth.append({"kind": "tds_mismatch", "key": ln.order_id, "money_at_risk_paise": ln.tds - before,
                      "story": "TDS 194-O deducted at the old 1% rate instead of 0.1%"})

    payouts: list[dict] = []
    for pid in payout_ids:
        sd = datetime.strptime(pid[3:], "%Y%m%d").date()
        total = sum(ln.net for ln in lines if ln.payout_id == pid)
        credited = sd + timedelta(days=1)
        if credited > as_of:
            continue
        if pid in missing_payouts:
            truth.append({"kind": "missing_payout", "key": pid, "money_at_risk_paise": total,
                          "story": "Settlement marked paid, no bank credit or UTR"})
            continue
        amount = total
        if pid in short_payouts:
            hold = rng.choice([125000, 87550, 42000])
            amount = total - hold
            truth.append({"kind": "payout_short", "key": pid, "money_at_risk_paise": hold,
                          "story": "Undisclosed reserve held back from the payout"})
        payouts.append({"payout_id": pid, "amount": rs_grouped(amount),
                        "utr": f"UTIB{sd:%y%m%d}{rng.randint(10**7, 10**8 - 1)}",
                        "credited_on": credited.strftime("%d/%m/%Y")})

    # ---------- Store OMS export ----------
    store_export = []
    for o in orders:
        store_export.append({
            "id": o["order_id"],
            "source_name": "web" if o["channel"] == "store" else "marketplace",
            "created_at": _ts(o["placed_on"], rng).isoformat(),
            "delivered_at": _ts(o["delivered_on"], rng).isoformat() if o["delivered_on"] else None,
            "fulfillment_status": o["status"],
            "line_items": [{"sku": o["sku"], "product_type": o["category"]}],
            "total_price": rs(o["amount"]),
            "gateway": "razorpay" if o["payment_method"] == "prepaid" else "cash_on_delivery",
            "refunds": [{"id": r["refund_ref"], "amount": rs(r["amount"]),
                         "processed_at": _ts(r["on"], rng).isoformat()} for r in o["refunds"]],
        })

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Order ID", "Type", "Settlement Date", "Payout Reference", "Sale Amount (Rs.)",
                "Commission Rate (%)", "Commission (Rs.)", "GST on Commission (Rs.)", "Shipping Fee (Rs.)",
                "GST on Shipping (Rs.)", "TCS (Rs.)", "TDS (Rs.)", "Net Settlement (Rs.)"])
    for ln in sorted(lines, key=lambda x: (x.settlement_date, x.order_id)):
        w.writerow([ln.order_id, ln.line_type.capitalize(), ln.settlement_date.strftime("%d-%b-%Y"),
                    ln.payout_id, rs_grouped(ln.sale), f"{ln.rate / 100:.2f}", rs(ln.commission),
                    rs(ln.commission_gst), rs(ln.shipping), rs(ln.shipping_gst), rs(ln.tcs), rs(ln.tds),
                    rs_grouped(ln.net)])

    truth.sort(key=lambda t: (t["kind"], t["key"]))
    return {
        "meta": {"name": spec.name, "seed": spec.seed, "as_of": as_of.isoformat(),
                 "brand": "Neelgiri Threads (fictional)", "orders": len(orders)},
        "orders": {"orders": store_export},
        "payments": {"payments": payments, "refunds": refunds},
        "settlement_csv": buf.getvalue(),
        "payouts": {"payouts": payouts},
        "truth": truth,
    }


def write(spec: Spec, out_dir: Path = DATASETS_DIR) -> Path:
    data = build(spec)
    d = out_dir / spec.name
    d.mkdir(parents=True, exist_ok=True)
    (d / "meta.json").write_text(json.dumps(data["meta"], indent=2) + "\n")
    (d / "store_orders.json").write_text(json.dumps(data["orders"], indent=2) + "\n")
    (d / "gateway_events.json").write_text(json.dumps(data["payments"], indent=2) + "\n")
    (d / "marketplace_settlement.csv").write_text(data["settlement_csv"])
    (d / "marketplace_payouts.json").write_text(json.dumps(data["payouts"], indent=2) + "\n")
    (d / "truth.json").write_text(json.dumps(data["truth"], indent=2) + "\n")
    return d


if __name__ == "__main__":
    for s in SPECS:
        path = write(s)
        print(f"wrote {path.relative_to(ROOT)}")
