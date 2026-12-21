"""Mock partner portals that serve a seeded dataset in each portal's own format.

- Store OMS:      JSON, rupee strings, ISO timestamps, page/per_page pagination
- Gateway:       Razorpay-style collections, amounts in paise, unix timestamps, skip/count
                 pagination, raw webhook log (so duplicates show up as they do in real life)
- Marketplace:   settlement report as CSV with "1,234.50" amounts and 02-Dec-2026 dates,
                 payouts as JSON with DD/MM/YYYY dates

Outage switch (demo and tests): app.state.outage = {"source": "gateway", "mode": "down"}
  down      every request to that portal returns 503
  error     every request to that portal returns 500 (a bug on their side)
  partial   the first page is served, later pages fail (marketplace: CSV cut off mid-row)
  timeout   requests hang longer than the client waits
Start with one already set via RECON_OUTAGE=gateway:down.

Gateway key: if MOCK_GATEWAY_KEY is set, the gateway answers 401 unless the request
carries "Authorization: Bearer <that key>", like a real gateway after a key expires.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import PlainTextResponse

SOURCES = ("store", "gateway", "marketplace")
MODES = ("down", "error", "partial", "timeout")
HANG_S = float(os.environ.get("MOCK_HANG_S", "6"))


def outage_from_env() -> dict:
    source, _, mode = os.environ.get("RECON_OUTAGE", "").partition(":")
    return {"source": source, "mode": mode or "down"} if source in SOURCES else {"source": None, "mode": None}


def create_mock_app(dataset_dir: Path) -> FastAPI:
    app = FastAPI(title="Mock partner portals")
    app.state.outage = outage_from_env()
    d = Path(dataset_dir)

    def fail_if_out(source: str, later_page: bool = False) -> str | None:
        """Apply the outage switch. Returns the mode if the caller must degrade its own answer."""
        out = app.state.outage
        if out["source"] != source:
            return None
        if out["mode"] == "down":
            raise HTTPException(503, f"{source} portal unavailable (simulated)")
        if out["mode"] == "error":
            raise HTTPException(500, f"{source} portal internal error (simulated)")
        if out["mode"] == "timeout":
            time.sleep(HANG_S)
            raise HTTPException(504, f"{source} portal timed out (simulated)")
        if out["mode"] == "partial" and later_page:
            raise HTTPException(500, f"{source} portal failed mid-export (simulated)")
        return out["mode"]

    def load(name: str) -> dict:
        return json.loads((d / name).read_text())

    @app.get("/store/orders")
    def store_orders(page: int = Query(1, ge=1), per_page: int = Query(25, ge=1, le=50)):
        fail_if_out("store", later_page=page > 1)
        rows = load("store_orders.json")["orders"]
        start = (page - 1) * per_page
        chunk = rows[start:start + per_page]
        return {"orders": chunk, "page": page, "has_more": start + per_page < len(rows)}

    def gateway_key(authorization: str | None = Header(None)) -> None:
        expected = os.environ.get("MOCK_GATEWAY_KEY")
        if expected and authorization != f"Bearer {expected}":
            raise HTTPException(401, "invalid or expired API key")

    def collection(rows: list[dict], skip: int, count: int) -> dict:
        items = rows[skip:skip + count]
        body = {"entity": "collection", "count": len(items), "items": items}
        if fail_if_out("gateway") == "partial":
            body["items"] = items[: len(items) // 2]  # page arrives cut short, count still says full
        return body

    @app.get("/gateway/v1/payments", dependencies=[Depends(gateway_key)])
    def gateway_payments(skip: int = 0, count: int = Query(10, ge=1, le=100)):
        return collection(load("gateway_events.json")["payments"], skip, count)

    @app.get("/gateway/v1/refunds", dependencies=[Depends(gateway_key)])
    def gateway_refunds(skip: int = 0, count: int = Query(10, ge=1, le=100)):
        return collection(load("gateway_events.json")["refunds"], skip, count)

    @app.get("/marketplace/reports/settlement.csv", response_class=PlainTextResponse)
    def settlement_csv():
        text = (d / "marketplace_settlement.csv").read_text()
        if fail_if_out("marketplace") == "partial":
            text = text[: int(len(text) * 0.6)]  # download cut off mid-row
        return PlainTextResponse(text, media_type="text/csv")

    @app.get("/marketplace/payouts")
    def payouts():
        fail_if_out("marketplace")
        return load("marketplace_payouts.json")

    @app.get("/meta")
    def meta():
        return load("meta.json")

    return app
