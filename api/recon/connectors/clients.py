"""Connector clients. Each one pages through a portal and normalises its format
into the typed records in recon.models. Money becomes integer paise here, once.
"""
from __future__ import annotations

import csv
import io
from datetime import date, datetime, timedelta, timezone

import httpx

from recon.models import (
    GatewayRefund, Order, Payment, PaymentsBundle, Payout, SettlementLine, SettlementsBundle, StoreRefund,
)
from recon.money import rupees_to_paise

IST = timezone(timedelta(hours=5, minutes=30))


def _iso_date(value: str | None) -> date | None:
    return datetime.fromisoformat(value).astimezone(IST).date() if value else None


def _unix_date(ts: int) -> date:
    return datetime.fromtimestamp(ts, IST).date()


class StoreConnector:
    def __init__(self, http: httpx.Client):
        self.http = http

    def fetch_orders(self) -> list[Order]:
        out: list[Order] = []
        page = 1
        while True:
            r = self.http.get("/store/orders", params={"page": page, "per_page": 50})
            r.raise_for_status()
            body = r.json()
            for raw in body["orders"]:
                item = raw["line_items"][0]
                out.append(Order(
                    order_id=raw["id"],
                    channel="store" if raw["source_name"] == "web" else "marketplace",
                    placed_on=_iso_date(raw["created_at"]),
                    delivered_on=_iso_date(raw["delivered_at"]),
                    status=raw["fulfillment_status"],
                    sku=item["sku"],
                    category=item["product_type"],
                    amount_paise=rupees_to_paise(raw["total_price"]),
                    payment_method="prepaid" if raw["gateway"] == "razorpay" else "cod",
                    refunds=[StoreRefund(refund_ref=f["id"], amount_paise=rupees_to_paise(f["amount"]),
                                         refunded_on=_iso_date(f["processed_at"])) for f in raw["refunds"]],
                ))
            if not body["has_more"]:
                return out
            page += 1


class GatewayConnector:
    def __init__(self, http: httpx.Client):
        self.http = http

    def _all(self, path: str) -> list[dict]:
        items: list[dict] = []
        skip = 0
        while True:
            r = self.http.get(path, params={"skip": skip, "count": 100})
            r.raise_for_status()
            batch = r.json()["items"]
            items.extend(batch)
            if len(batch) < 100:
                return items
            skip += 100

    def fetch_payments(self) -> PaymentsBundle:
        payments = [Payment(
            event_id=p["event_id"], payment_id=p["id"], order_id=p["notes"]["store_order"],
            amount_paise=int(p["amount"]), fee_paise=int(p["fee"]), tax_paise=int(p["tax"]),
            status=p["status"], created_on=_unix_date(p["created_at"]),
        ) for p in self._all("/gateway/v1/payments")]
        refunds = [GatewayRefund(
            event_id=f["event_id"], refund_id=f["id"], payment_id=f["payment_id"],
            amount_paise=int(f["amount"]), created_on=_unix_date(f["created_at"]),
        ) for f in self._all("/gateway/v1/refunds")]
        return PaymentsBundle(payments=payments, refunds=refunds)


class MarketplaceConnector:
    def __init__(self, http: httpx.Client):
        self.http = http

    def fetch_settlements(self) -> SettlementsBundle:
        r = self.http.get("/marketplace/reports/settlement.csv")
        r.raise_for_status()
        lines: list[SettlementLine] = []
        for i, row in enumerate(csv.DictReader(io.StringIO(r.text)), start=1):
            lines.append(SettlementLine(
                line_no=i,
                order_id=row["Order ID"].strip(),
                line_type=row["Type"].strip().lower(),
                settlement_date=datetime.strptime(row["Settlement Date"], "%d-%b-%Y").date(),
                payout_id=row["Payout Reference"].strip(),
                sale_paise=rupees_to_paise(row["Sale Amount (Rs.)"]),
                commission_rate_bps=rupees_to_paise(row["Commission Rate (%)"]),
                commission_paise=rupees_to_paise(row["Commission (Rs.)"]),
                commission_gst_paise=rupees_to_paise(row["GST on Commission (Rs.)"]),
                shipping_paise=rupees_to_paise(row["Shipping Fee (Rs.)"]),
                shipping_gst_paise=rupees_to_paise(row["GST on Shipping (Rs.)"]),
                tcs_paise=rupees_to_paise(row["TCS (Rs.)"]),
                tds_paise=rupees_to_paise(row["TDS (Rs.)"]),
                net_paise=rupees_to_paise(row["Net Settlement (Rs.)"]),
            ))
        p = self.http.get("/marketplace/payouts")
        p.raise_for_status()
        payouts = [Payout(payout_id=x["payout_id"], amount_paise=rupees_to_paise(x["amount"]), utr=x["utr"],
                          credited_on=datetime.strptime(x["credited_on"], "%d/%m/%Y").date())
                   for x in p.json()["payouts"]]
        return SettlementsBundle(lines=lines, payouts=payouts)
