"""Commercial terms the brand signed with each partner (fictional scenario).

The engine computes every expected deduction from these numbers. If a partner
charges something different, that difference is a discrepancy.
Rates are in basis points (1% = 100 bps).
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Contract:
    # Payment gateway (Razorpay-like): platform fee on captured amount, GST on the fee.
    gateway_fee_bps: int = 200
    gst_on_fees_bps: int = 1800

    # Marketplace: category commission on sale value, GST on commission and shipping.
    commission_bps: dict[str, int] = field(
        default_factory=lambda: {"apparel": 1500, "home": 1200, "accessories": 1800}
    )
    shipping_fee_paise: int = 6500  # flat per shipped order, Rs 65
    product_gst_bps: int = 500  # products in this scenario carry 5% GST
    tcs_bps: int = 50  # GST TCS (section 52) on taxable value, 0.5%
    tds_bps: int = 10  # Income tax TDS (section 194-O) on taxable value, 0.1%

    # Marketplace promises payment this many days after delivery.
    settlement_sla_days: int = 10


CONTRACT = Contract()
