"""Deterministic bill-line categorisation from policies/categories.yaml. The model never picks a category."""
import re
from functools import cache

from claimaudit.policy import CATEGORIES, load_categories


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").lower()).strip()


@cache
def _keywords() -> list[tuple[str, str]]:
    pairs = [(_norm(k), cat) for cat, kws in load_categories().items() for k in kws]
    return sorted(pairs, key=lambda p: -len(p[0]))  # longest keyword wins


def categorise(description: str, explicit: str | None) -> str | None:
    if explicit:
        e = _norm(explicit)
        return e if e in CATEGORIES else None
    desc = _norm(description)
    return next((cat for kw, cat in _keywords() if kw in desc), None)
