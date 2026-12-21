"""Connector clients. Each one pages through a portal and normalises its format
into the typed records in recon.models. Money becomes integer paise here, once.

A source either loads completely or raises SourceError. Timeouts, 5xx and dropped
connections are retried with backoff; after the last attempt we give up. Half a
source is never returned: a page that fails mid-way fails the whole source.
"""
from __future__ import annotations

import csv
import io
import os
import time
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from typing import Callable

import httpx
from pydantic import ValidationError

from recon.models import (
    GatewayRefund, Order, Payment, PaymentsBundle, Payout, SettlementLine, SettlementsBundle, StoreRefund,
)
from recon.money import rupees_to_paise
from recon.obs import REQUEST_ID

IST = timezone(timedelta(hours=5, minutes=30))


ATTEMPTS = 3
# Which env var holds each source's credential, so an auth failure can say what to rotate.
CREDENTIAL_ENV = {"gateway": "GATEWAY_API_KEY"}


class SourceError(Exception):
    """kind: auth | client | server | timeout | connection | partial | bad_data.
    "auth" never fixes itself, so it gets its own alert; the others may clear on the next run."""

    def __init__(self, source: str, reason: str, attempts: int = 1, kind: str = "server") -> None:
        super().__init__(f"{source}: {reason}")
        self.source, self.reason, self.attempts, self.kind = source, reason, attempts, kind

    def as_dict(self) -> dict:
        return {"source": self.source, "reason": self.reason, "attempts": self.attempts, "kind": self.kind}


def _client_error(source: str, path: str, r: httpx.Response, attempt: int) -> SourceError:
    try:
        said = str(r.json().get("detail", ""))[:120]
    except ValueError:
        said = r.text[:120]
    if r.status_code in (401, 403):
        env = CREDENTIAL_ENV.get(source, "the source credential")
        return SourceError(source, f"credential rejected (HTTP {r.status_code} from {path}: {said}). "
                                   f"Rotate {env} in the env file and restart the API", attempt, "auth")
    return SourceError(source, f"HTTP {r.status_code} from {path}: {said}", attempt, "client")


def get_with_retry(http: httpx.Client, source: str, path: str, params: dict | None = None,
                   check: Callable[[httpx.Response], str | None] | None = None,
                   headers: dict | None = None) -> httpx.Response:
    """GET with retries. `check` looks for partial data and returns a problem string, or None if complete."""
    delay = float(os.environ.get("SOURCE_BACKOFF_S", "0.5"))
    # Send our request id, so the source's logs (and ours, for the mocks) join up with the run.
    headers = {**(headers or {}), **({"X-Request-ID": REQUEST_ID.get()} if REQUEST_ID.get() else {})}
    for attempt in range(1, ATTEMPTS + 1):
        try:
            r = http.get(path, params=params, headers=headers)
            if 400 <= r.status_code < 500:  # a 4xx will not fix itself; do not retry
                raise _client_error(source, path, r, attempt)
            if r.status_code >= 500:
                problem, kind = f"HTTP {r.status_code} from {path}", "server"
            else:
                problem, kind = (check(r) if check else None), "partial"
            if problem is None:
                return r
        except httpx.TimeoutException:
            problem, kind = f"timed out on {path}", "timeout"
        except httpx.TransportError as exc:
            problem, kind = f"connection failed on {path} ({type(exc).__name__})", "connection"
        if attempt < ATTEMPTS:
            time.sleep(delay)
            delay *= 2
    raise SourceError(source, f"{problem}, gave up after {ATTEMPTS} attempts", ATTEMPTS, kind)


def _full_page(r: httpx.Response) -> str | None:
    body = r.json()
    if body.get("count") != len(body.get("items", [])):
        return f"partial page: count says {body.get('count')}, got {len(body.get('items', []))} items"
    return None


def _full_csv(r: httpx.Response) -> str | None:
    try:
        rows = [row for row in csv.reader(io.StringIO(r.text)) if row]
    except csv.Error:
        rows = [[], []]
    if rows and any(len(row) != len(rows[0]) for row in rows[1:]):
        return "partial file: settlement CSV has a row cut short"
    return None


@contextmanager
def parsing(source: str):
    """Turn a malformed record into a SourceError instead of a crash or a silent skip."""
    try:
        yield
    except (KeyError, ValueError, TypeError, AttributeError, IndexError, ValidationError) as exc:
        raise SourceError(source, f"bad data: {type(exc).__name__} {exc}", kind="bad_data") from exc


def _iso_date(value: str | None) -> date | None:
    return datetime.fromisoformat(value).astimezone(IST).date() if value else None


def _unix_date(ts: int) -> date:
    return datetime.fromtimestamp(ts, IST).date()


class StoreConnector:
    def __init__(self, http: httpx.Client):
        self.http = http

    def fetch_orders(self) -> list[Order]:
        with parsing("store"):
            return self._orders()

    def _orders(self) -> list[Order]:
        out: list[Order] = []
        page = 1
        while True:
            body = get_with_retry(self.http, "store", "/store/orders", {"page": page, "per_page": 50}).json()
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
        key = os.environ.get("GATEWAY_API_KEY")
        self.headers = {"Authorization": f"Bearer {key}"} if key else None

    def _all(self, path: str) -> list[dict]:
        items: list[dict] = []
        skip = 0
        while True:
            batch = get_with_retry(self.http, "gateway", path, {"skip": skip, "count": 100}, _full_page,
                                   self.headers).json()["items"]
            items.extend(batch)
            if len(batch) < 100:
                return items
            skip += 100

    def fetch_payments(self) -> PaymentsBundle:
        with parsing("gateway"):
            return self._payments()

    def _payments(self) -> PaymentsBundle:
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
        with parsing("marketplace"):
            return self._settlements()

    def _settlements(self) -> SettlementsBundle:
        r = get_with_retry(self.http, "marketplace", "/marketplace/reports/settlement.csv", check=_full_csv)
        lines = [settlement_line(i, row) for i, row in enumerate(csv.DictReader(io.StringIO(r.text)), start=1)]
        p = get_with_retry(self.http, "marketplace", "/marketplace/payouts")
        payouts = [Payout(payout_id=x["payout_id"], amount_paise=rupees_to_paise(x["amount"]), utr=x["utr"],
                          credited_on=datetime.strptime(x["credited_on"], "%d/%m/%Y").date())
                   for x in p.json()["payouts"]]
        return SettlementsBundle(lines=lines, payouts=payouts)


SETTLEMENT_COLUMNS = ["Order ID", "Type", "Settlement Date", "Payout Reference", "Sale Amount (Rs.)",
                      "Commission Rate (%)", "Commission (Rs.)", "GST on Commission (Rs.)", "Shipping Fee (Rs.)",
                      "GST on Shipping (Rs.)", "TCS (Rs.)", "TDS (Rs.)", "Net Settlement (Rs.)"]


def settlement_line(line_no: int, row: dict) -> SettlementLine:
    """One row of the marketplace settlement report. Used by the portal connector and by imports."""
    return SettlementLine(
        line_no=line_no,
        order_id=row["Order ID"].strip(),
        line_type=row["Type"].strip().lower(),
        settlement_date=datetime.strptime(row["Settlement Date"].strip(), "%d-%b-%Y").date(),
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
    )


class PortalSources:
    """The three partner portals, reached over HTTP."""

    def __init__(self, http: httpx.Client, label: str = "portal") -> None:
        self.label = label
        self.store = StoreConnector(http)
        self.gateway = GatewayConnector(http)
        self.marketplace = MarketplaceConnector(http)

    def fetch_orders(self) -> list[Order]:
        return self.store.fetch_orders()

    def fetch_payments(self) -> PaymentsBundle:
        return self.gateway.fetch_payments()

    def fetch_settlements(self) -> SettlementsBundle:
        return self.marketplace.fetch_settlements()
