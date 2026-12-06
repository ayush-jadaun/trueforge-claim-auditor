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
            out.append(f"| {l['row']} | {_cell(l['description'])} | {l['category']}{' (set by human)' if l.get('category_source') else ''} | {inr(l['billed'])} | {inr(l['admissible'])} | "
                       f"{inr(l['deduction'])} | {l['reason'] or '—'} | {l['clause'] or '—'} | {l['source']} |")
    if res["flags"]:
        out += ["", "### Flags"] + [f"- **{f['flag']}** — {f['detail']} ({f['source']})" + (f" — Fix: {f['fix']}" if f.get("fix") else "") for f in res["flags"]]
    rb = res.get("rebuttal")
    if rb:
        out += ["", "### Insurer letter — line by line", "| Bill row | Item | Insurer deducted | Policy allows | Verdict | Insurer's reason | Our basis | Source |",
                "|---|---|---|---|---|---|---|---|"]
        for l in rb["lines"]:
            ours = "—" if l["ours"] is None else inr(l["ours"])
            out.append(f"| {l['bill_row'] or 'claim'} | {_cell(l['description'])} | {inr(l['insurer'])} | {ours} | {_verdict_text(l)} | "
                       f"{_cell(l['insurer_reason']) or '—'} | {_cell(l['our_reason'])}{' — ' + _cell(l['clause']) if l['clause'] else ''} | {l['source']} |")
        out.append(f"\n**Disputed total: {inr(rb['disputed_total'])}** (sum of over-deductions)")
        if rb["not_deducted_by_insurer"]:
            out.append(f"Rows the policy reduces but the insurer did not: {', '.join(map(str, rb['not_deducted_by_insurer']))}")
        out += [f"- **{f['flag']}** — {f['detail']} ({f['source']})" for f in rb["flags"]]
    if res["missing_documents"]:
        out += ["", "### Missing documents"] + [f"- {d}" for d in res["missing_documents"]]
    out += ["", f"Proposed action: {res['recommended_action']}"]
    return "\n".join(out)


def _cell(t) -> str:
    return str(t or "").replace("|", "/").replace("\n", " ")


def _verdict_text(l: dict) -> str:
    v = l["verdict"]
    if v == "over_deducted":
        return f"over-deducted by {inr(l['diff'])}"
    if v == "under_deducted":
        return f"insurer deducted {inr(-l['diff'])} less than policy allows"
    return {"agreed": "agreed", "unknown_row": "row not in bill"}.get(v, v)


def write_audit_json(case_dir, res: dict) -> None:
    Path(case_dir, "audit.json").write_text(json.dumps(res, indent=2, default=str, ensure_ascii=False), encoding="utf-8")
