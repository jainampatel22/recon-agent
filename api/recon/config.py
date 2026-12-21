"""Per-customer settings. Everything that differs between customers lives in
config/customers/<slug>.yaml and is validated here when the API starts.

Rates are basis points (1% = 100 bps). Money is integer paise.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

ROOT = Path(__file__).resolve().parents[2]
CUSTOMERS_DIR = ROOT / "config" / "customers"
DEFAULT_CUSTOMER = "neelgiri-threads"

ActionType = Literal["raise_dispute", "mark_refund", "flag_for_finance"]
Bps = Field(ge=0, le=10000)


class CustomerConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    slug: str
    name: str

    # Payment gateway: fee on the captured amount, GST on the fee.
    gateway_fee_bps: int = Bps
    gst_on_fees_bps: int = Bps
    payment_order_note_key: str = "store_order"  # gateway payment notes key that holds the store order id

    # Marketplace contract.
    commission_bps: dict[str, int] = Field(min_length=1)
    shipping_fee_paise: int = Field(ge=0)
    product_gst_bps: int = Bps
    settlement_sla_days: int = Field(ge=1, le=90)
    payout_grace_days: int = Field(ge=0, le=30)

    # Tax withheld by the marketplace on the GST-exclusive sale value.
    tcs_bps: int = Bps
    tds_bps: int = Bps

    # Approval policy.
    approval_threshold_paise: int = Field(ge=0)
    always_approve: list[ActionType] = ["raise_dispute"]

    # Differences at or below this are still reported, but drafted as a ledger
    # write-off for finance instead of a dispute, and need no approval.
    writeoff_tolerance_paise: int = Field(default=0, ge=0, le=10000)

    # SKU prefix -> category. Only used to read store exports that carry no category column.
    sku_categories: dict[str, str] = {}

    @model_validator(mode="after")
    def _check(self) -> "CustomerConfig":
        bad = {k: v for k, v in self.commission_bps.items() if not 0 <= v <= 10000}
        if bad:
            raise ValueError(f"commission_bps out of range: {bad}")
        unknown = set(self.sku_categories.values()) - set(self.commission_bps)
        if unknown:
            raise ValueError(f"sku_categories maps to categories with no commission rate: {sorted(unknown)}")
        return self


class ConfigError(Exception):
    pass


def load_customer(slug: str | None = None) -> CustomerConfig:
    slug = slug or os.environ.get("RECON_CUSTOMER", DEFAULT_CUSTOMER)
    path = CUSTOMERS_DIR / f"{slug}.yaml"
    if not path.exists():
        raise ConfigError(f"no customer config at {path}")
    try:
        data = yaml.safe_load(path.read_text()) or {}
        return CustomerConfig(slug=slug, **data)
    except (yaml.YAMLError, ValidationError, TypeError) as exc:
        raise ConfigError(f"invalid customer config {path.name}: {exc}") from exc


def list_customers() -> list[str]:
    return sorted(p.stem for p in CUSTOMERS_DIR.glob("*.yaml"))
