"""Money helpers. Every amount in this codebase is an integer number of paise.

Floats never touch money. Rupee strings from portals are parsed with Decimal and
converted to paise once, at the connector boundary.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

_CLEAN = re.compile(r"[₹,\s]|INR|Rs\.?", re.IGNORECASE)


def rupees_to_paise(value: str | int | Decimal) -> int:
    """Parse '₹1,23,456.50', '1234.5', '-12.00' or Decimal into paise."""
    if isinstance(value, int):
        return value * 100
    text = _CLEAN.sub("", str(value)).strip()
    if text in ("", "-"):
        return 0
    negative = text.startswith("(") and text.endswith(")")
    text = text.strip("()")
    try:
        amount = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"not a money value: {value!r}") from exc
    paise = amount * 100
    if paise != paise.to_integral_value():
        raise ValueError(f"sub-paise precision in {value!r}")
    result = int(paise)
    return -result if negative else result


def bps_of(amount_paise: int, bps: int) -> int:
    """amount * bps / 10000, rounded half away from zero, in paise."""
    sign = -1 if amount_paise < 0 else 1
    magnitude = abs(amount_paise) * bps
    return sign * ((magnitude + 5000) // 10000)


def taxable_value(gross_paise: int, gst_bps: int) -> int:
    """Value excluding GST for a GST-inclusive price, rounded half away from zero."""
    sign = -1 if gross_paise < 0 else 1
    num = abs(gross_paise) * 10000
    den = 10000 + gst_bps
    return sign * ((2 * num + den) // (2 * den))


def fmt_inr(paise: int) -> str:
    """Format paise as Indian rupees with lakh grouping: ₹1,23,456.50"""
    sign = "-" if paise < 0 else ""
    paise = abs(paise)
    rupees, rem = divmod(paise, 100)
    digits = str(rupees)
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        digits = ",".join(groups + [tail])
    return f"{sign}₹{digits}.{rem:02d}"


def paise_to_rupee_str(paise: int) -> str:
    """Plain '1234.50' string, used when mock portals emit rupee columns."""
    sign = "-" if paise < 0 else ""
    rupees, rem = divmod(abs(paise), 100)
    return f"{sign}{rupees}.{rem:02d}"
