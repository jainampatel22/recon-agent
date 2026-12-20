"""Guardrails that sit between the language model and anything involving money."""
from __future__ import annotations

import os
import re
from typing import Iterable

from recon.models import Discrepancy
from recon.money import rupees_to_paise

_CURRENCY = re.compile(r"(?:₹|\bRs\.?|\bINR)\s*(-?[\d,]+(?:\.\d{1,2})?)", re.IGNORECASE)
_GROUPED = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?)(?![\w])")


class GuardrailError(Exception):
    pass


def approval_threshold_paise() -> int:
    return int(os.environ.get("APPROVAL_THRESHOLD_INR", "2000")) * 100


def amounts_in_text(text: str) -> set[int]:
    found: set[int] = set()
    for m in _CURRENCY.finditer(text):
        found.add(abs(rupees_to_paise(m.group(1))))
    for m in _GROUPED.finditer(text):
        found.add(abs(rupees_to_paise(m.group(1))))
    return found


def allowed_amounts(d: Discrepancy) -> set[int]:
    allowed = {abs(v) for v in (d.expected_paise, d.actual_paise, d.money_at_risk_paise) if v is not None}
    for row in d.evidence:
        for k, v in row.fields.items():
            if k.endswith("_paise") and isinstance(v, int):
                allowed.add(abs(v))
    return allowed


def check_text_amounts(text: str, d: Discrepancy, extra: Iterable[int] = ()) -> list[int]:
    """Return amounts (paise) quoted in model text that no tool result produced."""
    allowed = allowed_amounts(d) | {abs(x) for x in extra}
    return sorted(a for a in amounts_in_text(text) if a not in allowed)


def requires_approval(action_type: str, amount_paise: int, threshold_paise: int | None = None) -> tuple[bool, str]:
    threshold = approval_threshold_paise() if threshold_paise is None else threshold_paise
    if action_type == "raise_dispute":
        return True, "every dispute needs a human"
    if amount_paise > threshold:
        return True, f"amount above approval threshold of {threshold // 100} rupees"
    return False, "under threshold and not a dispute"
