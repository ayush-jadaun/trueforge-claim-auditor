"""Shared arithmetic at the CSV, PDF and settlement validation boundaries.

Amounts arrive as parsed numbers. Convert each operand before arithmetic, so
binary summation noise never decides an exact match or a one-rupee boundary.
"""
from decimal import Decimal
from typing import Iterable

LINE_TOLERANCE = Decimal("1")


def money(value: float | Decimal) -> Decimal:
    return Decimal(str(value))


def total(values: Iterable[float]) -> Decimal:
    return sum(map(money, values), Decimal(0))


def outside_tolerance(left: float | Decimal, right: float | Decimal) -> bool:
    return abs(money(left) - money(right)) > LINE_TOLERANCE


def line_mismatch(qty: float, rate: float, amount: float) -> bool:
    return qty <= 0 or rate < 0 or amount < 0 or outside_tolerance(money(qty) * money(rate), amount)


def claim_cuts(summary: dict) -> dict:
    """Deductions after the row allowances, in audit order."""
    return {"SUBLIMIT": round(summary["admissible_before_copay"]["value"] - summary["sublimit_applied"]["value"], 2),
            "COPAY": summary["copay_amount"]["value"],
            "SI_CAP": summary.get("cover_reduction", {}).get("value", 0)}


def reconcile(summary: dict, differences: Iterable[Decimal], taken: dict) -> dict:
    """Compare the whole statement, including offsets and cuts below dispute tolerance."""
    excess = offset = Decimal(0)
    for difference in differences:
        if difference > 0:
            excess += difference
        else:
            offset -= difference
    excess, offset = round(excess, 2), round(offset, 2)
    cuts = claim_cuts(summary)
    adjustments = {}
    for code in dict.fromkeys([*cuts, *taken]):
        delta = round(money(taken.get(code, 0)) - money(cuts.get(code, 0)), 2)
        if delta:
            adjustments[code] = float(delta)
    shortfall = summary["shortfall"]["value"]
    residual = money(shortfall) - (excess - offset + total(adjustments.values()))
    if residual:
        adjustments["UNRECONCILED"] = float(residual)
    return {"row_excess": float(excess), "row_offset": float(offset),
            "claim_adjustments": adjustments, "net": shortfall}
