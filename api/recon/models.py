"""Typed records shared by connectors, the engine, tools and the API.

All money fields end in `_paise` and are integers.
"""
from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class StoreRefund(BaseModel):
    refund_ref: str
    amount_paise: int
    refunded_on: date | None = None


class Order(BaseModel):
    order_id: str
    channel: Literal["store", "marketplace"]
    placed_on: date
    delivered_on: date | None
    status: Literal["delivered", "cancelled", "in_transit"]
    sku: str
    category: str
    amount_paise: int
    payment_method: Literal["prepaid", "cod"]
    refunds: list[StoreRefund] = Field(default_factory=list)


class Payment(BaseModel):
    event_id: str
    payment_id: str
    order_id: str
    amount_paise: int
    fee_paise: int
    tax_paise: int
    status: Literal["captured", "failed"]
    created_on: date


class GatewayRefund(BaseModel):
    event_id: str
    refund_id: str
    payment_id: str
    amount_paise: int
    created_on: date


class PaymentsBundle(BaseModel):
    payments: list[Payment]
    refunds: list[GatewayRefund]


class SettlementLine(BaseModel):
    line_no: int
    order_id: str
    line_type: Literal["sale", "return"]
    settlement_date: date
    payout_id: str
    sale_paise: int
    commission_rate_bps: int
    commission_paise: int
    commission_gst_paise: int
    shipping_paise: int
    shipping_gst_paise: int
    tcs_paise: int
    tds_paise: int
    net_paise: int


class Payout(BaseModel):
    payout_id: str
    amount_paise: int
    utr: str
    credited_on: date


class SettlementsBundle(BaseModel):
    lines: list[SettlementLine]
    payouts: list[Payout]


class Kind(str, Enum):
    MISSING_PAYMENT = "missing_payment"
    AMOUNT_MISMATCH = "amount_mismatch"
    DUPLICATE_WEBHOOK = "duplicate_webhook"
    GATEWAY_FEE_MISMATCH = "gateway_fee_mismatch"
    REFUND_NOT_PROCESSED = "refund_not_processed"
    REFUND_AMOUNT_MISMATCH = "refund_amount_mismatch"
    UNRECORDED_REFUND = "unrecorded_refund"
    COMMISSION_MISMATCH = "commission_mismatch"
    TCS_MISMATCH = "tcs_mismatch"
    TDS_MISMATCH = "tds_mismatch"
    SETTLEMENT_DELAYED = "settlement_delayed"
    MISSING_PAYOUT = "missing_payout"
    PAYOUT_SHORT = "payout_short"
    DUPLICATE_STORE_ORDER = "duplicate_store_order"
    PAYMENT_CAPTURED_FOR_CANCELLED_ORDER = "payment_captured_for_cancelled_order"
    PAYOUT_COMBINED_SETTLEMENTS = "payout_combined_settlements"
    UNKNOWN_CATEGORY = "unknown_category"


KIND_LABELS: dict[Kind, str] = {
    Kind.MISSING_PAYMENT: "Prepaid order with no captured payment",
    Kind.AMOUNT_MISMATCH: "Captured amount differs from order value",
    Kind.DUPLICATE_WEBHOOK: "Duplicate gateway webhook entry",
    Kind.GATEWAY_FEE_MISMATCH: "Gateway fee above contracted rate",
    Kind.REFUND_NOT_PROCESSED: "Refund promised but not processed",
    Kind.REFUND_AMOUNT_MISMATCH: "Refund amount differs between store and gateway",
    Kind.UNRECORDED_REFUND: "Gateway refund with no store record",
    Kind.COMMISSION_MISMATCH: "Marketplace commission at wrong rate",
    Kind.TCS_MISMATCH: "TCS deducted differs from expected",
    Kind.TDS_MISMATCH: "TDS deducted differs from expected",
    Kind.SETTLEMENT_DELAYED: "Marketplace settlement past SLA",
    Kind.MISSING_PAYOUT: "Settled payout never received",
    Kind.PAYOUT_SHORT: "Payout received is short of settlement",
    Kind.DUPLICATE_STORE_ORDER: "Order appears more than once in the store export",
    Kind.PAYMENT_CAPTURED_FOR_CANCELLED_ORDER: "Payment captured for a cancelled order",
    Kind.PAYOUT_COMBINED_SETTLEMENTS: "One bank payout carries more than one settlement",
    Kind.UNKNOWN_CATEGORY: "Category has no commission rate in the customer config",
}


class EvidenceRow(BaseModel):
    source: Literal["store", "marketplace", "gateway", "contract"]
    ref: str
    fields: dict[str, str | int | None]


class Discrepancy(BaseModel):
    id: str
    kind: Kind
    key: str
    order_id: str | None
    title: str
    expected_paise: int | None
    actual_paise: int | None
    money_at_risk_paise: int
    evidence: list[EvidenceRow]


class MatchResult(BaseModel):
    as_of: date
    orders_total: int
    orders_matched: int
    orders_pending: int
    orders_unchecked: int = 0  # orders whose source failed, so no check ran
    discrepancies: list[Discrepancy]
    money_at_risk_paise: int
    checked_paise: int
