"""Render an audit result as markdown (what the agent shows) and save audit.json."""
import re
from claimaudit.overrides import write_json_atomic
from pathlib import Path

LABELS = {"cover_reduction": "Reduction for remaining cover", "billed": "Billed", "admissible_before_copay": "Admissible (before sub-limit/co-pay)",
          "sublimit_applied": "After sub-limit", "copay_pct": "Co-pay %", "copay_amount": "Co-pay amount",
          "payable": "Payable as per policy", "payable_as_written": "Payable if the policy is applied exactly as written",
          "difference_to_question": "Difference you can question", "insurer_paid": "Insurer paid", "shortfall": "Shortfall"}


def inr(x: float) -> str:
    """Indian digit grouping: 1,23,456.00"""
    neg, x = x < 0, abs(x)
    whole, frac = f"{x:.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    while len(head) > 2:
        tail, head = head[-2:] + "," + tail, head[:-2]
    s = (head + "," + tail if head else tail) + "." + frac
    return ("-₹" if neg else "₹") + s


def settlement_explanation(reconciliation: dict) -> str:
    """Describe signed offsets without turning a gross row total into a demand."""
    labels = {"SUBLIMIT": "sub-limit", "SI_CAP": "remaining cover", "COPAY": "co-pay",
              "OTHER": "unmatched charge",
              "UNRECONCILED": "unexplained balance"}
    parts = [f"Row shortfalls {inr(reconciliation['row_excess'])}"]
    if reconciliation["row_offset"]:
        parts.append(f"less {inr(reconciliation['row_offset'])} paid above other row allowances")
    for code, delta in reconciliation["claim_adjustments"].items():
        direction = "plus" if delta > 0 else "less"
        if code == "PAYMENT":
            parts.append(f"{direction} {inr(abs(delta))} because the payment differs from the bill less listed deductions")
        else:
            parts.append(f"{direction} {inr(abs(delta))} for the {labels.get(code, code)} difference")
    return ", ".join(parts) + f". Net audit amount minus payment is {inr(reconciliation['net'])}."


def _verdict(res: dict) -> str:
    if res["status"] == "stopped":
        return "**NEEDS HUMAN REVIEW** — input problems found; no amount computed."
    s = res["summary"]["shortfall"]["value"]
    if res["summary"].get("difference_to_question", {}).get("value", 0) > 0:
        return f"**Illustrative comparison minus insurer payment: {inr(s)} (subject to review)**"
    if s > 1:
        return f"**Insurer underpaid by {inr(s)}**"
    if s < -1:
        return f"**Insurer overpaid by {inr(-s)}**"
    return "**Settlement matches the policy (within ₹1).**"


def render_markdown(res: dict) -> str:
    out = [f"## Claim audit — {_cell(str(res.get('case') or ''))}", "", _verdict(res), "", "| Item | Amount | Source |", "|---|---|---|"]
    for k, v in res["summary"].items():
        amt = f"{v['value']}%" if k == "copay_pct" else inr(v["value"])
        label = LABELS.get(k, k)
        if k == "payable" and "payable_as_written" in res["summary"]:
            label = "Illustrative comparison (subject to review)"
        out.append(f"| {label} | {amt} | {v['source']} |")
    if res.get("audit_reductions"):
        out += ["", "### Audit reductions, largest first"]
        out.extend(f"- {label} {inr(amount)}" for label, amount in res["audit_reductions"].items())
        out.append("These figures explain the audit calculation. The insurer may have used a different breakdown.")
    if res["lines"]:
        out += ["", "### Line by line", "| Row | Item | Category | Billed | Admissible | Deducted | Reason | Clause | Source |",
                "|---|---|---|---|---|---|---|---|---|"]
        for l in res["lines"]:
            out.append(f"| {l['row']} | {_cell(l['description'])} | {_cat(l)} | {inr(l['billed'])} | {inr(l['admissible'])} | "
                       f"{inr(l['deduction'])} | {l['reason'] or '—'} | {l['clause'] or '—'} | {l['source']} |")
    if res["flags"]:
        out += ["", "### Flags"] + [f"- **{f['flag']}** — {_cell(f['detail'])} ({_cell(f['source'])})" + (f" — Fix: {f['fix']}" if f.get("fix") else "") for f in res["flags"]]
    rb = res.get("rebuttal")
    if rb:
        out += ["", "### Insurer letter — line by line", "| Bill row | Item | Insurer deducted | Audit allows | Verdict | Insurer's reason | Our basis | Source |",
                "|---|---|---|---|---|---|---|---|"]
        for l in rb["lines"]:
            ours = "—" if l["ours"] is None else inr(l["ours"])
            out.append(f"| {l['bill_row'] or 'claim'} | {_cell(l['description'])} | {inr(l['insurer'])} | {ours} | {_verdict_text(l)} | "
                       f"{_cell(l['insurer_reason']) or '—'} | {_cell(l['our_reason'])}{' — ' + _cell(l['clause']) if l['clause'] else ''} | {l['source']} |")
        out.append(f"\n**Disputed total: {inr(rb['disputed_total'])}** (sum of over-deductions)")
        if rb.get("reconciliation"):
            out.append("\n" + settlement_explanation(rb["reconciliation"]))
        if rb["not_deducted_by_insurer"]:
            out.append(f"Rows the policy reduces but the insurer did not: {', '.join(map(str, rb['not_deducted_by_insurer']))}")
        out += [f"- **{f['flag']}** — {_cell(f['detail'])} ({_cell(f['source'])})" for f in rb["flags"]]
    st = res.get("settlement")
    if st:
        out += ["", f"### Insurer's settlement letter — decision: {st['decision']}" + (f" ({st['rejection_reason']})" if st.get("rejection_reason") else "")]
        if st["lines"]:
            out += ["| Bill row | Item | Audit allows | Insurer paid | Over-deducted | Insurer's code | Insurer's clause | Our basis | Source |",
                    "|---|---|---|---|---|---|---|---|---|"]
            for l in st["lines"]:
                out.append(f"| {l['bill_row']} | {_cell(l['description'])} | {inr(l['ours'])} | {inr(l['insurer_paid'])} | "
                           f"{inr(l['over_deducted']) if l['verdict'] == 'over_deducted' else ('agreed' if l['verdict'] == 'agreed' else 'insurer paid more')} | "
                           f"{l['reason_code'] or '—'} | {_cell(l['insurer_clause']) or '—'} | {_cell(l['our_reason'])}"
                           f"{' — ' + _cell(l['our_clause']) if l['our_clause'] else ''} | {l['source']} |")
            for c in st["claim_level"]:
                out.append(f"| claim | {_cell(c['description'])} | {inr(c['ours'])} (ours) | {inr(c['insurer_deducted'])} (deducted) | "
                           f"{inr(c['difference']) if c['verdict'] == 'over_deducted' else c['verdict'].replace('_', ' ')} | {c['reason_code']} | "
                           f"{_cell(c['insurer_clause']) or '—'} | co-pay / sub-limit / sum-insured as computed above | {c['source']} |")
            out.append(f"\n**Over-deducted by the insurer: {inr(st['over_deducted_total'])}** (line differences; the shortfall is payable − paid)")
        if st.get("reconciliation"):
            out.append("\n" + settlement_explanation(st["reconciliation"]))
    if res.get("policy_challenge"):
        out += ["", "### Your policy vs the regulator's rules", res["policy_challenge"]]
    if res.get("rights"):
        out += ["", "### Rules you can question (possible grounds, not legal advice)"]
        out += [f"- **{r['rule']}** — {r['summary']} ([{r['circular']}]({r['source_url']})). Here: {r['why']}" for r in res["rights"]]
    if res["missing_documents"]:
        out += ["", "### Missing documents"] + [f"- {d}" for d in res["missing_documents"]]
    out += ["", f"Proposed action: {res['recommended_action']}"]
    return "\n".join(out)


MD_SPECIAL = re.compile(r"([\\`*_\[\]()~#!])")


def _cell(t) -> str:
    """Bill, letter and claim text is untrusted data: it is shown as plain text, never as markdown or HTML. No table break,
    no tags (<script>), no links or images ([x](http://...), bare http://), no emphasis."""
    s = str(t or "").replace("|", "/").replace("\r", " ").replace("\n", " ")
    s = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    s = MD_SPECIAL.sub(r"\\\1", s)
    return re.sub(r"(?i)(https?|ftp|www)(:|\.)", lambda m: m.group(1) + ("&#58;" if m.group(2) == ":" else "&#46;"), s)


def _cat(l: dict) -> str:
    src = l.get("category_source") or ""
    return l["category"] + (" (set by human)" if "set by human" in src else " (by keyword; the bill's label was not a category)" if src else "")


def _verdict_text(l: dict) -> str:
    v = l["verdict"]
    if v == "over_deducted":
        return f"over-deducted by {inr(l['diff'])}"
    if v == "under_deducted":
        return f"insurer deducted {inr(-l['diff'])} less than policy allows"
    return {"agreed": "agreed", "unknown_row": "row not in bill"}.get(v, v)


def write_audit_json(case_dir, res: dict) -> None:
    write_json_atomic(Path(case_dir, "audit.json"), res)
