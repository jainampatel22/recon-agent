"""Real export shapes: header checks, row-level errors, and the same rules as a portal."""
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from recon.actions import ActionStore
from recon.audit import AuditLog
from recon.config import load_customer
from recon.imports import detect, import_and_run

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
CONFIG = load_customer("neelgiri-threads")
AS_OF = date(2026, 12, 14)


def files(folder):
    return {p.name: p.read_bytes() for p in sorted((FIXTURES / folder).glob("*.csv"))}


def run(folder, audit=None):
    audit = audit or AuditLog()
    store = ActionStore(audit, CONFIG)
    report, result = import_and_run(files(folder), AS_OF, CONFIG, audit, store)
    return report, result, store


def test_real_shapes_are_detected_and_reconciled():
    report, result, _ = run("real-shapes")
    assert {f.kind for f in report.files} == {"razorpay_payments", "razorpay_refunds", "razorpay_settlements",
                                              "shopify_orders", "marketplace_settlement", "marketplace_payouts"}
    assert report.ok and result.status == "complete"
    assert {(d.kind.value, d.key): d.money_at_risk_paise for d in result.result.discrepancies} == {
        ("refund_not_processed", "NT-30004"): 40000,
        ("settlement_delayed", "OD3330003"): 39165,
        ("gateway_fee_mismatch", "NT-30003"): 1532,
        ("tcs_mismatch", "OD3330002"): 952,
    }


def test_bad_rows_are_reported_and_their_source_is_not_used():
    report, result, _ = run("real-shapes-bad")
    bad = {(b.file, b.line) for f in report.files for b in f.bad_rows}
    assert bad == {("razorpay_payments_report.csv", 3), ("razorpay_payments_report.csv", 5),
                   ("shopify_orders_export.csv", 5)}
    refunds = next(f for f in report.files if f.name == "razorpay_refunds_report.csv")
    assert refunds.kind is None and "razorpay_refunds is missing payment_id" in refunds.error
    assert result.status == "incomplete"
    assert {f.source for f in result.failed_sources} == {"store", "gateway"}
    assert result.result.money_at_risk_paise == 0


def test_unknown_header_names_the_closest_shape():
    kind, error = detect(["Order", "Amount", "Date"])
    assert kind is None and "missing" in error


def test_importing_the_same_files_twice_is_one_period():
    audit = AuditLog()
    first, _, store = run("real-shapes", audit)
    second, _, _ = run("real-shapes", audit)
    assert first.import_id == second.import_id
    assert len(store.all()) == 4


def test_upload_through_the_api():
    from recon.main import app
    c = TestClient(app)
    upload = [("files", (name, body, "text/csv")) for name, body in files("real-shapes").items()]
    r = c.post("/api/imports", params={"as_of": "2026-12-14"}, files=upload)
    assert r.status_code == 200
    body = r.json()
    assert body["run"]["status"] == "complete" and body["run"]["summary"]["discrepancies"] == 4
    assert c.get("/api/runs/latest").json()["dataset"].startswith("import:")
    again = c.post("/api/runs", json={"source": body["run"]["dataset"]}).json()
    assert again["summary"]["discrepancies"] == 4
    c.post("/api/runs")  # leave the portal run as latest for other tests
