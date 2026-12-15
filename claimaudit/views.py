"""Bound model-facing responses independently of the durable audit."""
import hashlib
import json
import re
from collections import Counter
from itertools import groupby

from claimaudit.card import q
from claimaudit.report import render_markdown, settlement_explanation

# Leave room for the MCP envelope, repeated structured content and chat output.
BUDGET = 11000
FULL_AUDIT_BUDGET = 18000  # Retain detailed cards below the 24,000-character transport limit.


def fits(payload, budget=BUDGET):
    return len(json.dumps(payload, default=str)) <= budget


def pages(text):
    """Prefer complete lines. Even an unusually long individual field must fit."""
    parts = []
    while text:
        end = min(len(text), 9000)
        while not fits({"text": text[:end]}):
            end //= 2
        if end < len(text):
            end = text.rfind("\n", 0, end) + 1 or end
        parts.append(text[:end])
        text = text[end:]
    return hashlib.sha256("".join(parts).encode()).hexdigest()[:16], parts


def _ranges(numbers):
    spans = []
    for _, group in groupby(enumerate(sorted(set(numbers))), lambda pair: pair[1] - pair[0]):
        values = [n for _, n in group]
        spans.append(str(values[0]) if len(values) == 1 else f"{values[0]}-{values[-1]}")
    return ", ".join(spans)


def compact_audit(res, out, case_id):
    report_id, parts = pages(out["report"])
    counts = Counter(out["flags"])
    flags = []
    for code, count in counts.items():
        matching = [f for f in res["flags"] if f["flag"] == code]
        rows = []
        for f in matching:
            if f.get("row"):
                rows.append(f["row"])
                continue
            match = re.search(r"\brow (\d+)", f["source"], re.I)
            if match:
                rows.append(int(match[1]))
        first = matching[0]
        detail = f"{count} occurrences" + (f" including rows {_ranges(rows)}" if rows else "")
        flags.append({**first, "detail": detail + ". First example: " + first["detail"][:140]})
    brief = {**res, "lines": [], "flags": flags,
             "settlement": None, "rebuttal": None, "rights": []}
    report = render_markdown(brief)
    statement = res.get("settlement") or res.get("rebuttal") or {}
    if statement.get("lines"):
        report += (f"\n\nThe insurer supplied an itemised breakdown with {len(statement['lines'])} entries. "
                   "The complete comparison is available on the detail pages.")
        if statement.get("reconciliation"):
            report += "\n" + settlement_explanation(statement["reconciliation"])
    elif statement.get("decision") == "rejected":
        report += "\n\nThe insurer supplied a rejection reason without a row breakdown."
    elif res["status"] == "ok":
        report += "\n\nThe insurer supplied no itemised breakdown. Its reasons are unknown."
    note = (f"Summary of {len(res['lines'])} audited rows. Full evidence in audit.json. "
            f"Request audit_page for detail (pages 1-{len(parts)}).")
    card = ('```openui\nroot = Stack([card])\ncard = Card([title, detail])\n'
            f'title = CardHeader({q("Claim audit — " + case_id)}, "Summary")\n'
            f'detail = TextContent({q(note)})\n```')
    view = {**out, "card": card, "report": report + "\n\n" + note,
            "report_id": report_id, "page_count": len(parts), "flag_counts": dict(counts),
            "flags": list(counts), "compact": True}
    if not fits(view):
        # Do not let partial dispute evidence drive a filing.
        return {"status": "stopped", "recommended_action": "human_review", "compact": True,
                "report_id": report_id, "page_count": len(parts), "card": card,
                "report": "Review the full audit before proceeding. No action authorized. " + note,
                "flags": ["REVIEW_FULL_AUDIT"], "payable": None, "shortfall": None}
    return view
