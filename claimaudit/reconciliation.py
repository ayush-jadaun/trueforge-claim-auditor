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
