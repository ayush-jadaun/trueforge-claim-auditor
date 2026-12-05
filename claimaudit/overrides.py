"""Human category overrides for bill rows the keyword table cannot categorise (overrides.json in the case folder).

Only rows that are UNCATEGORISED may be overridden, so an override can never move a categorised row out of a cap.
"""
import json
import re
from datetime import datetime
from pathlib import Path

from claimaudit.policy import CATEGORIES, load_categories

OVERRIDES = "overrides.json"
FALLBACK = ["other_medical", "pharmacy", "consumables", "non_payable"]


def load_overrides(case_dir) -> list[dict]:
    p = Path(case_dir) / OVERRIDES
    if not p.exists():
        return []
    from claimaudit.loader import _read_text
    try:
        data = json.loads(_read_text(p))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return [{"row": None, "category": None}]
    return data if isinstance(data, list) else [{"row": None, "category": None}]


def apply_overrides(rows: list[dict], case_dir, errors: list) -> None:
    by_row = {r["row"]: r for r in rows}
    for o in load_overrides(case_dir):
        n, cat = o.get("row") if isinstance(o, dict) else None, o.get("category") if isinstance(o, dict) else None
        r = by_row.get(n) if type(n) is int else None
        if r is None or cat not in CATEGORIES:
            errors.append({"flag": "BAD_OVERRIDE", "detail": f"overrides.json entry {o!r}: unknown row or invalid category", "source": OVERRIDES})
            continue
        if r["category"] is not None and r["category"] != cat:  # only uncategorised rows may be overridden
            errors.append({"flag": "BAD_OVERRIDE", "detail": f"overrides.json: row {n} ('{r['description']}') is already categorised as "
                           f"'{r['category']}' — override refused (stale or hand-edited override)", "source": OVERRIDES})
            continue
        r["category"] = cat
        r["category_source"] = "set by human (overrides.json)"
        if "category_given" in r:
            r["category_given"] = cat
        errors[:] = [e for e in errors if not (e["flag"] == "UNCATEGORISED" and e.get("row") == n)]


def save_override(case_dir, row: int, category: str) -> None:
    data = [o for o in load_overrides(case_dir) if isinstance(o, dict) and o.get("row") != row]
    data.append({"row": row, "category": category, "set_by": "human", "at": datetime.now().isoformat(timespec="seconds")})
    (Path(case_dir) / OVERRIDES).write_text(json.dumps(data, indent=2), encoding="utf-8")


def _words(s: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", (s or "").lower()))


def suggest_categories(description: str) -> list[str]:
    """Up to 4 categories ranked by keyword-word overlap with the description; ties broken by category order."""
    words = _words(description)
    scores = {c: sum(len(words & _words(k)) for k in kws) for c, kws in load_categories().items()}
    ranked = [c for c in sorted(CATEGORIES, key=lambda c: (-scores.get(c, 0), CATEGORIES.index(c))) if scores.get(c, 0) > 0]
    return (ranked + [c for c in FALLBACK if c not in ranked])[:4]
