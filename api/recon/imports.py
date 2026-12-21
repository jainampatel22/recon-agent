"""Read real export files instead of the mock portals.

Accepted shapes (detected from the header row, not the file name):
  razorpay_payments       Razorpay dashboard Payments report (amounts in rupees)
  razorpay_refunds        Razorpay dashboard Refunds report
  razorpay_settlements    Razorpay dashboard Settlements report (checked and counted, not reconciled yet)
  shopify_orders          Shopify Orders export (one row per line item)
  marketplace_settlement  the marketplace settlement report
  marketplace_payouts     the marketplace payout register

Each bad row is reported with its file, line number and reason. A source with any
rejected row, or a missing file, counts as failed for the run (same rule as a portal
that returns half its data), so a skipped row can never turn into a wrong mismatch.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
from dataclasses import dataclass, field
from datetime import date, datetime

from pydantic import BaseModel

from recon.config import CustomerConfig
from recon.connectors.clients import SETTLEMENT_COLUMNS, SourceError, settlement_line
from recon.models import (
    GatewayRefund, Order, Payment, PaymentsBundle, Payout, SettlementLine, SettlementsBundle, StoreRefund,
)
from recon.money import rupees_to_paise

REQUIRED: dict[str, list[str]] = {
    "razorpay_payments": ["id", "amount", "currency", "status", "method", "notes", "fee", "tax", "created_at"],
    "razorpay_refunds": ["id", "amount", "currency", "payment_id", "created_at"],
    "razorpay_settlements": ["id", "amount", "status", "fees", "tax", "utr", "created_at"],
    "shopify_orders": ["Name", "Financial Status", "Fulfillment Status", "Fulfilled at", "Total", "Created at",
                       "Lineitem sku", "Cancelled at", "Payment Method", "Refunded Amount", "Source"],
    "marketplace_settlement": SETTLEMENT_COLUMNS,
    "marketplace_payouts": ["Payout ID", "Amount", "UTR", "Credited On"],
}
# The files each source needs before its checks can run.
SOURCE_FILES = {
    "store": ["shopify_orders"],
    "gateway": ["razorpay_payments", "razorpay_refunds"],
    "marketplace": ["marketplace_settlement", "marketplace_payouts"],
}


class BadRow(BaseModel):
    file: str
    line: int
    error: str


class FileReport(BaseModel):
    name: str
    kind: str | None
    rows: int = 0
    accepted: int = 0
    error: str | None = None  # file-level problem, e.g. unknown or incomplete header
    bad_rows: list[BadRow] = []


class ImportReport(BaseModel):
    import_id: str
    as_of: date
    files: list[FileReport]
    failed_sources: dict[str, str]  # source -> why it cannot be used

    @property
    def ok(self) -> bool:
        return not self.failed_sources


def detect(header: list[str]) -> tuple[str | None, str | None]:
    """Return (kind, error). The kind whose required columns are all present wins."""
    cols = {h.strip() for h in header}
    for kind, required in REQUIRED.items():
        if set(required) <= cols:
            return kind, None
    best = max(REQUIRED, key=lambda k: len(set(REQUIRED[k]) & cols) / len(REQUIRED[k]))
    missing = [c for c in REQUIRED[best] if c not in cols]
    return None, f"unrecognised header; closest match {best} is missing {', '.join(missing)}"


def _date(text: str) -> date:
    """Dates as the exports write them: 2026-12-01 10:00:00, 01/12/2026 10:00:00, 2026-12-01 10:00:00 +0530."""
    text = text.strip()
    for fmt in ("%Y-%m-%d %H:%M:%S %z", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"unreadable date {text!r}")


def _category(sku: str, config: CustomerConfig) -> str:
    for prefix in sorted(config.sku_categories, key=len, reverse=True):
        if sku.startswith(prefix):
            return config.sku_categories[prefix]
    raise ValueError(f"SKU {sku!r} has no category in sku_categories")


def _payment(row: dict, config: CustomerConfig) -> Payment:
    notes = json.loads(row["notes"] or "{}")
    order_id = notes.get(config.payment_order_note_key) if isinstance(notes, dict) else None
    if not order_id:
        raise ValueError(f"notes has no {config.payment_order_note_key!r}, cannot link to a store order")
    return Payment(event_id=row["id"], payment_id=row["id"], order_id=order_id,
                   amount_paise=rupees_to_paise(row["amount"]), fee_paise=rupees_to_paise(row["fee"]),
                   tax_paise=rupees_to_paise(row["tax"]),
                   status="captured" if row["status"].strip() in ("captured", "refunded") else "failed",
                   created_on=_date(row["created_at"]))


def _refund(row: dict) -> GatewayRefund:
    if not row["payment_id"].strip():
        raise ValueError("refund has no payment_id")
    return GatewayRefund(event_id=row["id"], refund_id=row["id"], payment_id=row["payment_id"].strip(),
                         amount_paise=rupees_to_paise(row["amount"]), created_on=_date(row["created_at"]))


def _payout(row: dict) -> Payout:
    return Payout(payout_id=row["Payout ID"].strip(), amount_paise=rupees_to_paise(row["Amount"]),
                  utr=row["UTR"].strip(), credited_on=_date(row["Credited On"]))


def _settlement_batch(row: dict) -> dict:
    return {"id": row["id"], "amount_paise": rupees_to_paise(row["amount"]), "utr": row["utr"]}


def _shopify_order(row: dict, config: CustomerConfig) -> Order:
    """First row of a Shopify order. Later rows of the same order only add line items."""
    cancelled = bool(row["Cancelled at"].strip())
    fulfilled = row["Fulfillment Status"].strip().lower() == "fulfilled"
    refunded = rupees_to_paise(row["Refunded Amount"] or "0")
    method = row["Payment Method"].lower()
    sku = row["Lineitem sku"].strip()
    return Order(
        order_id=row["Name"].strip().lstrip("#"),
        channel="store" if row["Source"].strip() == "web" else "marketplace",
        placed_on=_date(row["Created at"]),
        delivered_on=_date(row["Fulfilled at"]) if fulfilled and not cancelled else None,
        status="cancelled" if cancelled else ("delivered" if fulfilled else "in_transit"),
        sku=sku, category=_category(sku, config), amount_paise=rupees_to_paise(row["Total"]),
        payment_method="cod" if "cash on delivery" in method or "cod" in method.split() else "prepaid",
        # Shopify exports the refunded total, not each refund, so split refunds arrive as one.
        refunds=[StoreRefund(refund_ref=f"{row['Name'].strip()}-refunds", amount_paise=refunded)] if refunded else [],
    )


@dataclass
class Parsed:
    orders: list[Order] = field(default_factory=list)
    payments: list[Payment] = field(default_factory=list)
    refunds: list[GatewayRefund] = field(default_factory=list)
    lines: list[SettlementLine] = field(default_factory=list)
    payouts: list[Payout] = field(default_factory=list)
    gateway_settlements: list[dict] = field(default_factory=list)


def _read_file(name: str, text: str, config: CustomerConfig, out: Parsed) -> FileReport:
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    kind, error = detect(reader.fieldnames or [])
    report = FileReport(name=name, kind=kind, error=error)
    if kind is None:
        return report
    seen_orders: set[str] = set()
    for line, row in enumerate(reader, start=2):  # line 1 is the header
        report.rows += 1
        try:
            if None in row or any(v is None for v in row.values()):
                raise ValueError("wrong number of columns")
            if kind == "razorpay_payments":
                out.payments.append(_payment(row, config))
            elif kind == "razorpay_refunds":
                out.refunds.append(_refund(row))
            elif kind == "razorpay_settlements":
                out.gateway_settlements.append(_settlement_batch(row))
            elif kind == "shopify_orders":
                name_ = row["Name"].strip()
                if name_ in seen_orders and not row["Total"].strip():
                    report.accepted += 1  # extra line item of an order already read
                    continue
                seen_orders.add(name_)
                out.orders.append(_shopify_order(row, config))
            elif kind == "marketplace_settlement":
                out.lines.append(settlement_line(line - 1, row))
            elif kind == "marketplace_payouts":
                out.payouts.append(_payout(row))
            report.accepted += 1
        except (ValueError, KeyError, AttributeError, TypeError) as exc:
            report.bad_rows.append(BadRow(file=name, line=line, error=str(exc).splitlines()[0][:200]))
    return report


def read_files(files: dict[str, bytes], config: CustomerConfig, as_of: date) -> tuple[ImportReport, Parsed]:
    out = Parsed()
    reports = []
    for name, raw in sorted(files.items()):
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            reports.append(FileReport(name=name, kind=None, error="not UTF-8 text"))
            continue
        reports.append(_read_file(name, text, config, out))

    by_kind: dict[str, list[FileReport]] = {}
    for r in reports:
        if r.kind:
            by_kind.setdefault(r.kind, []).append(r)
    failed: dict[str, str] = {}
    for source, kinds in SOURCE_FILES.items():
        missing = [k for k in kinds if k not in by_kind]
        bad = sum(len(r.bad_rows) for k in kinds for r in by_kind.get(k, []))
        if missing:
            failed[source] = f"missing file: {', '.join(missing)}"
        elif bad:
            failed[source] = f"{bad} row(s) rejected; fix them and import again"

    digest = hashlib.sha256(b"".join(n.encode() + b"\0" + files[n] for n in sorted(files)) + as_of.isoformat().encode())
    return ImportReport(import_id=digest.hexdigest()[:12], as_of=as_of, files=reports, failed_sources=failed), out


class ImportedSources:
    """Parsed files behind the same interface as the portals. A failed source raises, like a portal would."""

    def __init__(self, report: ImportReport, parsed: Parsed) -> None:
        self.label = f"import:{report.import_id}"
        self.report = report
        self.parsed = parsed

    def _check(self, source: str) -> None:
        if source in self.report.failed_sources:
            raise SourceError(source, self.report.failed_sources[source], attempts=1, kind="bad_data")

    def fetch_orders(self) -> list[Order]:
        self._check("store")
        return self.parsed.orders

    def fetch_payments(self) -> PaymentsBundle:
        self._check("gateway")
        return PaymentsBundle(payments=self.parsed.payments, refunds=self.parsed.refunds)

    def fetch_settlements(self) -> SettlementsBundle:
        self._check("marketplace")
        return SettlementsBundle(lines=self.parsed.lines, payouts=self.parsed.payouts)


def import_and_run(files: dict[str, bytes], as_of: date, config: CustomerConfig, audit, actions):
    """Validate the files, keep a copy, and reconcile them. Same files and date give the same
    import id, so importing twice re-runs one period instead of creating a second one."""
    from recon.agent import run_agent  # here to keep imports.py free of the agent at module load

    report, parsed = read_files(files, config, as_of)
    audit.db.run("INSERT OR IGNORE INTO imports (id, created_at, report, data) VALUES (?, ?, ?, ?)",
                 (report.import_id, datetime.now().isoformat(timespec="seconds"), report.model_dump_json(),
                  json.dumps({n: b.decode("utf-8", "replace") for n, b in files.items()})))
    audit.append(actor="operator", event="import", output={
        "import_id": report.import_id, "files": {f.name: f.kind for f in report.files},
        "bad_rows": sum(len(f.bad_rows) for f in report.files), "failed_sources": report.failed_sources})
    run = run_agent(ImportedSources(report, parsed), as_of, config, audit, actions)
    return report, run


def load_import_files(db, import_id: str) -> tuple[dict[str, bytes], date] | None:
    row = db.one("SELECT report, data FROM imports WHERE id = ?", (import_id,))
    if row is None:
        return None
    files = {n: t.encode() for n, t in json.loads(row["data"]).items()}
    return files, ImportReport.model_validate_json(row["report"]).as_of
