"""Mock partner portals that serve a seeded dataset in each portal's own format.

- Store OMS:      JSON, rupee strings, ISO timestamps, page/per_page pagination
- Gateway:       Razorpay-style collections, amounts in paise, unix timestamps, skip/count
                 pagination, raw webhook log (so duplicates show up as they do in real life)
- Marketplace:   settlement report as CSV with "1,234.50" amounts and 02-Dec-2026 dates,
                 payouts as JSON with DD/MM/YYYY dates
"""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, Query
from fastapi.responses import PlainTextResponse


def create_mock_app(dataset_dir: Path) -> FastAPI:
    app = FastAPI(title="Mock partner portals")
    d = Path(dataset_dir)

    def load(name: str) -> dict:
        return json.loads((d / name).read_text())

    @app.get("/store/orders")
    def store_orders(page: int = Query(1, ge=1), per_page: int = Query(25, ge=1, le=50)):
        rows = load("store_orders.json")["orders"]
        start = (page - 1) * per_page
        chunk = rows[start:start + per_page]
        return {"orders": chunk, "page": page, "has_more": start + per_page < len(rows)}

    def collection(rows: list[dict], skip: int, count: int) -> dict:
        items = rows[skip:skip + count]
        return {"entity": "collection", "count": len(items), "items": items}

    @app.get("/gateway/v1/payments")
    def gateway_payments(skip: int = 0, count: int = Query(10, ge=1, le=100)):
        return collection(load("gateway_events.json")["payments"], skip, count)

    @app.get("/gateway/v1/refunds")
    def gateway_refunds(skip: int = 0, count: int = Query(10, ge=1, le=100)):
        return collection(load("gateway_events.json")["refunds"], skip, count)

    @app.get("/marketplace/reports/settlement.csv", response_class=PlainTextResponse)
    def settlement_csv():
        return PlainTextResponse((d / "marketplace_settlement.csv").read_text(), media_type="text/csv")

    @app.get("/marketplace/payouts")
    def payouts():
        return load("marketplace_payouts.json")

    @app.get("/meta")
    def meta():
        return load("meta.json")

    return app
