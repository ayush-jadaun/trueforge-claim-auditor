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
    if explicit and _norm(explicit) in CATEGORIES:
        return _norm(explicit)
    # blank, or a label that is not one of the 12 ("Room", "Medicines"): RUBRIC §4 stops only if the description also
    # matches no keyword, so the keyword table decides (the loader cites the ignored label)
    desc = _norm(description)
    # whole-word match (plural -s/-es allowed): "iol" must not match "Microbiology", "icu" must not match "Particulars"
    return next((cat for kw, cat in _keywords() if re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?:e?s)?(?![a-z0-9])", desc)), None)
