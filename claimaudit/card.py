"""Build TrueForge generative-UI (OpenUI) cards from engine results.

The model pastes these verbatim, so every number on the card comes from the engine.
OpenUI rules (TrueForge 0.188 OpenUI prompt): one `name = Expr` per line, `root = Stack([...])` first,
positional args, every variable referenced, strings double-quoted with backslash escapes.
"""
import re

from claimaudit.report import inr

MAX_ROWS = 25


def q(s) -> str:
    s = str(s if s is not None else "").replace("```", "'''")  # never close the ```openui fence early
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").replace("\r", " ") + '"'


def arr(items) -> str:
    return "[" + ", ".join(items) + "]"


def num(x) -> str:
    return f"{x:.2f}".rstrip("0").rstrip(".") if isinstance(x, float) else str(x)


def tag(text, variant) -> str:
    return f"Tag({q(text)}, null, \"sm\", {q(variant)})"


class _Prog:
    def __init__(self):
        self.lines = []

    def __setitem__(self, name, expr):
        self.lines.append(f"{name} = {expr}")

    def render(self) -> str:
        return "```openui\n" + "\n".join(self.lines) + "\n```"


def _kpi(label, value) -> str:
    return f"Card([TextContent({q(label)}, \"small\"), TextContent({q(value)}, \"large-heavy\")], \"sunk\")"


def _verdict(res):
    if res["status"] == "stopped":
        return "error", "Needs human review", "Input problems found — no amount computed. Fix or confirm the items below."
    s = res["summary"]
    sf, pay, paid = s["shortfall"]["value"], s["payable"]["value"], s["insurer_paid"]["value"]
    if s.get("difference_to_question", {}).get("value", 0) > 0:
        return ("warning", "Illustrative comparison subject to review",
                f"As written {inr(s['payable_as_written']['value'])}. Comparison {inr(pay)}. Insurer paid {inr(paid)}.")
    detail = f"Policy allows {inr(pay)}; insurer paid {inr(paid)}."
    if any(f["flag"] == "WAITING_PERIOD" for f in res["flags"]):
        return "info", "Claim falls in a waiting period", detail
    if sf > 1:
        return "warning", f"Insurer underpaid by {inr(sf)}", detail
    if sf < -1:
        return "info", f"Insurer paid {inr(-sf)} more than the policy allows", detail
    return "success", "Settlement matches the policy", detail


# Actions (grievance, document request) run before the final message, so buttons only offer follow-ups.
BUTTONS = {
    "grievance": [("Explain the biggest deduction", "secondary")],
    "document_request": [("Explain the biggest deduction", "secondary")],
    "none": [("Explain the biggest deduction", "secondary")],
    "escalate": [("Check escalation options", "primary"), ("Explain the biggest deduction", "secondary")],
    "human_review": [],
}

LABELS = (("duplicate", "Duplicate"), ("outside covered window", "Outside dates"), ("waiting period", "Waiting period"),
          ("non-payable", "Non-payable"), ("icu", "ICU cap"), ("room rent", "Room-rent cap"), ("proportionate", "Proportionate"))


def short_reason(reason: str) -> str:
    r = reason.lower()
    if r.startswith("proportionate"):
        return "Proportionate"
    return next((label for key, label in LABELS if key in r), reason[:30])


def render_card(res: dict) -> str:
    p = _Prog()
    kind, title, detail = _verdict(res)
    top = ["hdr", "verdict"]
    p["root"] = "Stack([card])"
    p["hdr"] = f"CardHeader({q('Claim audit — ' + str(res.get('case') or ''))}, {q(res.get('policy') or 'Policy not recognised')})"
    p["verdict"] = f"Callout({q(kind)}, {q(title)}, {q(detail)})"
    if res["status"] == "stopped":
        top.append("problems")
        p["problems"] = "Table([Col(\"Flag\", " + arr(tag(f["flag"], "danger") for f in res["flags"]) + "), Col(\"Detail\", " + \
            arr(q(f["detail"]) for f in res["flags"]) + "), Col(\"Source\", " + arr(q(f["source"]) for f in res["flags"]) + "), Col(\"How to fix\", " + arr(q(f.get("fix", "")) for f in res["flags"]) + ")])"
        p["card"] = f"Card({arr(top)})"
        return p.render()

    s = res["summary"]
    top.append("kpis")
    p["kpis"] = "Stack([k1, k2, k3, k4], \"row\", \"m\", \"stretch\", \"start\", true)"
    p["k1"] = _kpi("Billed", inr(s["billed"]["value"]))
    p["k2"] = _kpi("Illustrative comparison" if "payable_as_written" in s else "Payable per policy", inr(s["payable"]["value"]))
    p["k3"] = _kpi("Insurer paid", inr(s["insurer_paid"]["value"]))
    p["k4"] = _kpi("Shortfall", inr(s["shortfall"]["value"]))

    tabs = ["t1"]
    # deductions tab: chart by category + table of rows with a deduction
    cats = {}
    for l in res["lines"]:
        c = cats.setdefault(l["category"], [0.0, 0.0])
        c[0] += l["billed"]
        c[1] += l["admissible"]
    ded = [l for l in res["lines"] if l["deduction"] > 0][:MAX_ROWS]
    p["t1"] = "TabItem(\"deductions\", \"Deductions\", [chart, dedtbl])"
    p["chart"] = (f"BarChart({arr(q(c) for c in cats)}, [Series(\"Billed\", {arr(num(round(v[0], 2)) for v in cats.values())}), "
                  f"Series(\"Allowed\", {arr(num(round(v[1], 2)) for v in cats.values())})], \"grouped\", \"Category\", \"INR\")")
    if ded:
        p["dedtbl"] = ("Table([" + ", ".join([
            f"Col(\"Row\", {arr(str(l['row']) for l in ded)}, \"number\")",
            f"Col(\"Item\", {arr(q(l['description']) for l in ded)})",
            f"Col(\"Billed\", {arr(q(inr(l['billed'])) for l in ded)})",
            f"Col(\"Allowed\", {arr(q(inr(l['admissible'])) for l in ded)})",
            f"Col(\"Why\", {arr(tag(short_reason(l['reason']), 'warning') for l in ded)})",
            f"Col(\"Clause\", {arr(q(l['clause'][:80]) for l in ded)})"]) + "])")
    else:
        p["dedtbl"] = "TextContent(\"No line was reduced — every billed item is payable.\")"

    rb = res.get("rebuttal")
    if rb:
        tabs.append("t2")
        lines = rb["lines"][:MAX_ROWS]
        colour = {"agreed": "success", "over_deducted": "danger", "under_deducted": "info", "unknown_row": "danger"}
        def vtext(l):
            return {"agreed": "agreed", "over_deducted": f"over-deducted {inr(l['diff'])}",
                    "under_deducted": f"under-deducted {inr(-l['diff'])}", "unknown_row": "row not in bill"}.get(l["verdict"], l["verdict"])
        p["t2"] = "TabItem(\"letter\", \"Insurer letter\", [rbsum, rbtbl])"
        p["rbsum"] = f"TextContent({q('Disputed total: ' + inr(rb['disputed_total']) + ' (insurer deducted more than the policy allows)')}, \"large-heavy\")"
        p["rbtbl"] = ("Table([" + ", ".join([
            f"Col(\"Bill row\", {arr(q(l['bill_row'] or 'claim') for l in lines)})",
            f"Col(\"Item\", {arr(q(l['description']) for l in lines)})",
            f"Col(\"Insurer deducted\", {arr(q(inr(l['insurer'])) for l in lines)})",
            f"Col(\"Audit allows\", {arr(q('—' if l['ours'] is None else inr(l['ours'])) for l in lines)})",
            f"Col(\"Verdict\", {arr(tag(vtext(l), colour.get(l['verdict'], 'neutral')) for l in lines)})",
            f"Col(\"Insurer's reason\", {arr(q(l['insurer_reason'][:60]) for l in lines)})",
            f"Col(\"Our basis\", {arr(q(l['our_reason'][:90]) for l in lines)})"]) + "])")

    st = res.get("settlement")
    if st and not rb:
        tabs.append("t2")
        parts = "[stsum, stcuts, sttbl]" if st.get("claim_level") else "[stsum, sttbl]"
        p["t2"] = f'TabItem("letter", "Insurer letter", {parts})'
        if st["decision"] == "rejected":
            p["stsum"] = f"TextContent({q('Insurer rejected the claim (' + (st['rejection_reason'] or 'no reason') + '). ' + detail)}, \"large-heavy\")"
        else:
            p["stsum"] = f"TextContent({q('Over-deducted by the insurer: ' + inr(st['over_deducted_total']))}, \"large-heavy\")"
        if not st["lines"]:
            p["sttbl"] = 'TextContent("No itemised settlement rows were supplied.")'
        else:
            if st.get("claim_level"):
                details = " | ".join(f"{cut['reason_code']}: {cut['verdict'].replace('_', ' ')} "
                                     f"{inr(abs(cut['difference']))}" for cut in st["claim_level"])
                p["stcuts"] = f"TextContent({q(details)})"
            ls = st["lines"][:MAX_ROWS]
            col = {"agreed": "success", "over_deducted": "danger", "under_deducted": "info"}
            vt = lambda l: "agreed" if l["verdict"] == "agreed" else (f"over-deducted {inr(l['over_deducted'])}" if l["verdict"] == "over_deducted" else "insurer paid more")
            p["sttbl"] = ("Table([" + ", ".join([
                f"Col(\"Bill row\", {arr(str(l['bill_row']) for l in ls)}, \"number\")",
                f"Col(\"Item\", {arr(q(l['description']) for l in ls)})",
                f"Col(\"Audit allows\", {arr(q(inr(l['ours'])) for l in ls)})",
                f"Col(\"Insurer paid\", {arr(q(inr(l['insurer_paid'])) for l in ls)})",
                f"Col(\"Verdict\", {arr(tag(vt(l), col[l['verdict']]) for l in ls)})",
                f"Col(\"Insurer's code\", {arr(q(l['reason_code'] or '—') for l in ls)})"]) + "])")
    if res.get("policy_challenge"):
        top.insert(2, "chal")
        p["chal"] = f"Callout(\"warning\", \"Review these clauses against the cited guidance\", {q(res['policy_challenge'])})"
    if res.get("rights"):
        tabs.append("t5")
        rr = res["rights"]
        p["t5"] = "TabItem(\"rights\", \"Rules you can question\", [rtbl])"
        p["rtbl"] = ("Table([" + ", ".join([f"Col(\"Rule\", {arr(tag(r['rule'], 'info') for r in rr)})",
                                            f"Col(\"What it says\", {arr(q(r['summary']) for r in rr)})",
                                            f"Col(\"Source\", {arr(q(r['circular']) for r in rr)})"]) + "])")

    flags = res["flags"] + (rb["flags"] if rb else [])
    if flags:
        tabs.append("t3")
        p["t3"] = "TabItem(\"flags\", \"Flags\", [flagtbl])"
        # Keep the clause beside the finding. The full rule commentary is in the report.
        details = [f["detail"].partition(f" ({f['rule']}:")[0] if f.get("rule") else f["detail"] for f in flags]
        p["flagtbl"] = ("Table([Col(\"Flag\", " + arr(tag(f["flag"], "warning") for f in flags) + "), Col(\"Detail\", "
                        + arr(q(detail) for detail in details) + "), Col(\"Source\", "
                        + arr(q(f["source"]) for f in flags) + ")])")
    if res["missing_documents"]:
        tabs.append("t4")
        p["t4"] = "TabItem(\"docs\", \"Missing documents\", [docs])"
        p["docs"] = f"TagBlock({arr(q(d) for d in res['missing_documents'])})"
    top.append("tabs")
    if "t2" in tabs:  # the insurer-letter rebuttal is the headline: make it the tab TrueForge opens
        tabs.remove("t2")
        tabs.append("t2")  # TrueForge opens the last tab (and the last one to stream in)
        # TrueForge's Tabs follows whichever tab's content grew last while streaming (until the user clicks),
        # so the letter tab's lines go at the very end (OpenUI allows forward references)
        last = [l for l in p.lines if l.split(" = ", 1)[0] in ("t2", "rbsum", "rbtbl", "stsum", "sttbl")]
        p.lines = [l for l in p.lines if l not in last]
        p.lines += last
    p["tabs"] = f"Tabs({arr(tabs)})"

    buttons = BUTTONS.get(res["recommended_action"], [])
    if buttons:
        top.append("btns")
        p["btns"] = "Buttons([" + ", ".join(
            f"Button({q(t)}, Action([@ToAssistant({q(t)})]), {q(v)})" for t, v in buttons) + "])"
    p["card"] = f"Card({arr(top)})"
    return p.render()


def _next(r: dict) -> str:
    if "error" in r:
        return "—"
    if r["status"] == "stopped" and r["flags"] == ["NEEDS_EXTRACTION"]:
        return "extract the PDF bill in claim-auditor"
    return {"grievance": "grievance (in claim-auditor)", "document_request": "document request (in claim-auditor)",
            "human_review": "fix the inputs", "none": "none"}.get(r["action"], r["action"])


def render_batch_card(rows: list[dict], total: float, headline: str | None = None) -> str:
    p = _Prog()
    ok = [r for r in rows if "error" not in r]
    act = [r for r in ok if r["action"] in ("grievance", "document_request")]
    review = [r for r in ok if r["status"] == "stopped"]
    p["root"] = "Stack([card])"
    p["card"] = "Card([hdr, head, note, kpis, tbl])" if headline else "Card([hdr, note, kpis, tbl])"
    p["hdr"] = f"CardHeader(\"Batch audit\", {q(f'{len(ok)} claim(s) audited')})"
    if headline:  # portfolio.headline: every number from the engine
        p["head"] = f"TextContent({q(headline)}, \"large-heavy\")"
    p["note"] = ("Callout(\"info\", \"No action was taken\", \"Batch mode only audits. Open a case in the claim-auditor agent "
                 "to submit a grievance or document request (each needs your approval).\")")
    p["kpis"] = "Stack([k1, k2, k3], \"row\", \"m\", \"stretch\", \"start\", true)"
    p["k1"] = _kpi("Recoverable shortfall", inr(total))
    p["k2"] = _kpi("Claims needing action", str(len(act)))
    p["k3"] = _kpi("Need human review", str(len(review)))
    def verdict(r):
        if "error" in r:
            return tag("unknown case", "danger")
        if r["status"] == "stopped":
            return tag("PDF bill to extract", "warning") if r["flags"] == ["NEEDS_EXTRACTION"] else tag("needs review", "danger")
        sf = r["shortfall"]
        return tag(f"underpaid {inr(sf)}", "warning") if sf > 1 else tag(f"overpaid {inr(-sf)}", "info") if sf < -1 else tag("correct", "success")
    p["tbl"] = ("Table([" + ", ".join([
        f"Col(\"Case\", {arr(q(r['case_id']) for r in rows)})",
        f"Col(\"Verdict\", {arr(verdict(r) for r in rows)})",
        f"Col(\"Payable\", {arr(q('—' if r.get('payable') is None else inr(r['payable'])) for r in rows)})",
        f"Col(\"Insurer paid\", {arr(q('—' if r.get('paid') is None else inr(r['paid'])) for r in rows)})",
        f"Col(\"Next step\", {arr(q(_next(r)) for r in rows)})"]) + "])")
    return p.render()


MAX_PICK = 6


def pick_message(case_ids: list[str]) -> str:
    """The message a picker button sends back to the watcher (the same words the web/ Escalations page uses)."""
    return "Escalate only: " + ", ".join(case_ids) if case_ids else "Escalate none"


def render_escalation_picker(due: list[dict], as_of: str) -> str:
    """'Pick claims to escalate': every due grievance (amount in dispute, route, deadline from the escalation rules) and
    buttons whose click is sent to the agent as a message (OpenUI Action @ToAssistant). Filing stays approval-gated."""
    p = _Prog()
    p["root"] = "Stack([card])"
    n = len(due)
    p["hdr"] = f"CardHeader(\"Pick claims to escalate\", {q(f'{n} grievance(s) due · as of {as_of}')})"
    if not due:
        p["card"] = "Card([hdr, none])"
        p["none"] = "Callout(\"success\", \"No escalations due\", \"Every open grievance is still within the insurer's time, or already escalated.\")"
        return p.render()
    p["card"] = "Card([hdr, note, tbl, btns])"
    p["note"] = ("Callout(\"info\", \"Choose which complaints to draft\", \"I draft only the ones you pick. You still read and approve "
                 "each complaint before it is filed.\")")
    p["tbl"] = ("Table([" + ", ".join([
        f"Col(\"Case\", {arr(q(r['case_id']) for r in due)})",
        f"Col(\"In dispute\", {arr(q('—' if r.get('amount_in_dispute') is None else inr(r['amount_in_dispute'])) for r in due)})",
        f"Col(\"Route\", {arr(tag(r.get('route') or '—', 'warning') for r in due)})",
        f"Col(\"Deadline\", {arr(q(r.get('deadline') or '—') for r in due)})",
        f"Col(\"Grievance\", {arr(q(r['reference']) for r in due)})"]) + "])")
    ids = [r["case_id"] for r in due]
    choices = []
    if n > 1:
        choices.append((f"Escalate all {n}", pick_message(ids), "primary"))
    choices += [(f"Only {cid}", pick_message([cid]), "secondary" if n > 1 else "primary") for cid in ids[:MAX_PICK]]
    choices.append(("Don't escalate now", pick_message([]), "secondary"))
    p["btns"] = "Buttons([" + ", ".join(f"Button({q(t)}, Action([@ToAssistant({q(m)})]), {q(v)})" for t, m, v in choices) + "])"
    return p.render()


ESC_CALLOUT = {"wait": ("info", "Wait for the insurer"), "bima_bharosa": ("warning", "Escalate on Bima Bharosa"),
               "ombudsman": ("warning", "Eligible for the Insurance Ombudsman"), "late": ("error", "Ombudsman deadline passed"),
               "not_maintainable": ("error", "Ombudsman cannot hear this"), "resolved": ("success", "Resolved"),
               "nothing_to_escalate": ("success", "Nothing to escalate")}


def render_escalation_card(case_id: str, e: dict) -> str:
    p = _Prog()
    kind, title = ESC_CALLOUT.get(e["status"], ("info", e["status"]))
    top = ["hdr", "call"]
    p["root"] = "Stack([card])"
    p["hdr"] = f"CardHeader({q('Escalation — ' + case_id)}, {q('as of ' + str(e.get('as_of', '')))})"
    remaining = e.get("remaining")
    p["call"] = f"Callout({q(kind)}, {q(title)}, {q((f'Still in dispute: {inr(remaining)}. ' if remaining else '') + e.get('detail', ''))})"
    if "GRIEVANCE_NOT_IN_OUTBOX" in e.get("flags", []):
        top.append("history")
        p["history"] = 'Callout("warning", "Grievance missing from outbox", "Verify the original filing before escalation.")'
    if e.get("timeline"):
        top.append("steps")
        p["steps"] = "Steps(" + arr(f"StepsItem({q(t['title'])}, {q(t['details'])})" for t in e["timeline"]) + ")"
    if e.get("routes"):
        top.append("routes")
        rs = e["routes"]
        p["routes"] = ("Table([" + ", ".join([
            f"Col(\"Route\", {arr(q(r['name']) for r in rs)})",
            f"Col(\"Eligible now\", {arr(tag('yes', 'success') if r['eligible'] else tag('not now', 'neutral') for r in rs)})",
            f"Col(\"Why\", {arr(q(r['reason']) for r in rs)})",
            f"Col(\"Deadline / from\", {arr(q(r.get('deadline') or r.get('from') or '—') for r in rs)})",
            f"Col(\"Rule\", {arr(q(r['rule'][:90]) for r in rs)})"]) + "])")
    p["card"] = f"Card({arr(top)})"
    return p.render()


def render_estimate_card(case_id: str, e: dict) -> str:
    p = _Prog()
    p["root"] = "Stack([card])"
    if e["status"] != "ok":
        p["card"] = "Card([hdr, call, probs])"
        p["hdr"] = f"CardHeader({q('Pre-admission estimate — ' + case_id)}, \"Needs input fixes\")"
        p["call"] = "Callout(\"error\", \"Cannot estimate yet\", \"Fix the items below and ask again.\")"
        p["probs"] = ("Table([Col(\"Problem\", " + arr(q(f["detail"]) for f in e["flags"]) + "), Col(\"How to fix\", "
                      + arr(q(f.get("fix", "")) for f in e["flags"]) + ")])")
        return p.render()
    top = ["hdr", "kpis"]
    p["hdr"] = f"CardHeader({q('Pre-admission estimate — ' + case_id)}, {q(e.get('policy') or '')})"
    p["kpis"] = "Stack([k1, k2, k3], \"row\", \"m\", \"stretch\", \"start\", true)"
    p["k1"] = _kpi("Hospital quote", inr(e["quote_total"]))
    p["k2"] = _kpi("Insurer would pay", inr(e["insurer_covers"]))
    p["k3"] = _kpi("You would pay", inr(e["you_pay"]))
    for i, w in enumerate(e["warnings"]):
        top.append(f"w{i}")
        p[f"w{i}"] = f"Callout(\"warning\", \"Before you get admitted\", {q(w)})"
    w = e.get("what_if")
    if w:
        top += ["wi", "wichart"]
        p["wi"] = (f"Callout(\"success\", {q('Choose a room ≤ ' + inr(w['room_cap_per_day']) + '/day and save ' + inr(w['saving']))}, "
                   f"{q('The quoted room costs ' + inr(w['quoted_room_per_day']) + '/day, above your limit, so other charges are cut in proportion. ' + w['clause'])})")
        p["wichart"] = (f"BarChart([\"Quoted room\", \"Room within limit\"], [Series(\"Insurer pays\", {arr([num(e['insurer_covers']), num(w['insurer_covers'])])}), "
                        f"Series(\"You pay\", {arr([num(e['you_pay']), num(w['you_pay'])])})], \"stacked\", \"Option\", \"INR\")")
    ded = [l for l in e["lines"] if l["deduction"] > 0][:MAX_ROWS]
    if ded:
        top.append("tbl")
        p["tbl"] = ("Table([" + ", ".join([
            f"Col(\"Item\", {arr(q(l['description']) for l in ded)})",
            f"Col(\"Quoted\", {arr(q(inr(l['billed'])) for l in ded)})",
            f"Col(\"Covered\", {arr(q(inr(l['admissible'])) for l in ded)})",
            f"Col(\"Why not fully\", {arr(tag(short_reason(l['reason']), 'warning') for l in ded)})"]) + "])")
    if e["tips"]:
        top.append("tips")
        p["tips"] = f"TagBlock({arr(q(t) for t in e['tips'])})"
    p["card"] = f"Card({arr(top)})"
    return p.render()


_STMT = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+)$")


def check_openui(src: str) -> list[str]:
    """Static checks for the OpenUI rules TrueForge's renderer relies on."""
    errors = []
    body = src.strip()
    if not (body.startswith("```openui") and body.endswith("```")):
        errors.append("not fenced as ```openui")
    lines = [l for l in body.removeprefix("```openui").removesuffix("```").strip().splitlines() if l.strip()]
    names, exprs = [], {}
    for l in lines:
        m = _STMT.match(l.strip())
        if not m:
            errors.append(f"not a statement: {l[:60]}")
            continue
        names.append(m.group(1))
        exprs[m.group(1)] = m.group(2)
    if not names or names[0] != "root" or not exprs.get("root", "").startswith("Stack("):
        errors.append("first statement must be root = Stack(...)")
    for n, e in exprs.items():
        stripped = re.sub(r'"(?:\\.|[^"\\])*"', '""', e)
        if stripped.count('"') % 2:
            errors.append(f"{n}: unbalanced quotes")
        for o, c in ("()", "[]", "{}"):
            if stripped.count(o) != stripped.count(c):
                errors.append(f"{n}: unbalanced {o}{c}")
    code = " ".join(re.sub(r'"(?:\\.|[^"\\])*"', '""', e) for e in exprs.values())
    for n in names:
        if n != "root" and not re.search(rf"(?<![A-Za-z0-9_@$]){n}(?![A-Za-z0-9_(])", code):
            errors.append(f"{n} is never referenced")
    return errors
