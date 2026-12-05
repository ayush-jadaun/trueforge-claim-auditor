"""Render an audit result as markdown (what the agent shows) and save audit.json."""
import json
from pathlib import Path

LABELS = {"billed": "Billed", "admissible_before_copay": "Admissible (before sub-limit/co-pay)",
          "sublimit_applied": "After sub-limit", "copay_pct": "Co-pay %", "copay_amount": "Co-pay amount",
          "payable": "Payable as per policy", "insurer_paid": "Insurer paid", "shortfall": "Shortfall"}


def inr(x: float) -> str:
    """Indian digit grouping: 1,23,456.00"""
    neg, x = x < 0, abs(x)
    whole, frac = f"{x:.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    while len(head) > 2:
        tail, head = head[-2:] + "," + tail, head[:-2]
    s = (head + "," + tail if head else tail) + "." + frac
    return ("-₹" if neg else "₹") + s


def _verdict(res: dict) -> str:
    if res["status"] == "stopped":
        return "**NEEDS HUMAN REVIEW** — input problems found; no amount computed."
    s = res["summary"]["shortfall"]["value"]
    if s > 1:
        return f"**Insurer underpaid by {inr(s)}**"
    if s < -1:
        return f"**Insurer overpaid by {inr(-s)}**"
    return "**Settlement matches the policy (within ₹1).**"


def render_markdown(res: dict) -> str:
    out = [f"## Claim audit — {res.get('case')}", "", _verdict(res), "", "| Item | Amount | Source |", "|---|---|---|"]
    for k, v in res["summary"].items():
        amt = f"{v['value']}%" if k == "copay_pct" else inr(v["value"])
        out.append(f"| {LABELS[k]} | {amt} | {v['source']} |")
    if res["lines"]:
        out += ["", "### Line by line", "| Row | Item | Category | Billed | Admissible | Deducted | Reason | Clause | Source |",
                "|---|---|---|---|---|---|---|---|---|"]
        for l in res["lines"]:
            out.append(f"| {l['row']} | {l['description']} | {l['category']} | {inr(l['billed'])} | {inr(l['admissible'])} | "
                       f"{inr(l['deduction'])} | {l['reason'] or '—'} | {l['clause'] or '—'} | {l['source']} |")
    if res["flags"]:
        out += ["", "### Flags"] + [f"- **{f['flag']}** — {f['detail']} ({f['source']})" for f in res["flags"]]
    if res["missing_documents"]:
        out += ["", "### Missing documents"] + [f"- {d}" for d in res["missing_documents"]]
    out += ["", f"Proposed action: {res['recommended_action']}"]
    return "\n".join(out)


def write_audit_json(case_dir, res: dict) -> None:
    Path(case_dir, "audit.json").write_text(json.dumps(res, indent=2, default=str, ensure_ascii=False), encoding="utf-8")
