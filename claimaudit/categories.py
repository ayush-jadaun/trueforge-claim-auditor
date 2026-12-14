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


def unwrap_pdf_description(text: str) -> str:
    """Rejoin a split word only inside one PDF cell and only for a known term."""
    if "\n" not in text:
        return text
    words = {kw for kw, _ in _keywords() if kw.isalpha()}

    def join(match):
        word = match[1] + match[2]
        return word if word.lower() in words else match[0]

    return re.sub(r"\b([A-Za-z]+)[ \t]*\r?\n[ \t]*([A-Za-z]+)\b", join, text)


def categorise(description: str, explicit: str | None) -> str | None:
    if explicit and _norm(explicit) in CATEGORIES:
        return _norm(explicit)
    # blank, or a label that is not one of the 12 ("Room", "Medicines"): RUBRIC §4 stops only if the description also
    # matches no keyword, so the keyword table decides (the loader cites the ignored label)
    desc = re.sub(r" +[-\u2013\u2014] +", " ", _norm(description))
    # whole-word match (plural -s/-es allowed): "iol" must not match "Microbiology", "icu" must not match "Particulars"
    return next((cat for kw, cat in _keywords() if re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?:e?s)?(?![a-z0-9])", desc)), None)
