"""Plain-English summary of an engine result, for the BimaAudit web app (GET /api/result/{case_id} -> "plain").

Deterministic and model-free: it only regroups and rephrases what the engine already computed (audit.json, or the
estimate). Every rupee figure here is copied from the engine result; nothing is added up except grouping the
insurer's own per-line deductions by reason. Labels are short plain English; the flag / reason code goes in `rule`.

verdict: underpaid | paid_correctly | overpaid | stopped | missing_documents | human_review | estimate
cut verdict: too_much (the insurer cut more than the policy allows) | correct (the cut matches the policy) |
             under (the insurer cut less than the policy allows) | info (a cut the policy makes; no insurer letter)
"""
import json
import re
from pathlib import Path

from claimaudit.report import inr

TOL = 1.0
INPUT_FILES = ("claim.json", "bill.csv", "bill.pdf", "bill.extracted.csv", "settlement.csv", "settlement.pdf",
               "overrides.json", "insurer_reply.json", "estimate.json", "quote.csv")
NOUN = {"room_rent": "Room rent", "icu_rent": "ICU charges", "nursing": "Nursing charges", "doctor_fee": "Doctor's fees",
        "surgeon_fee": "Surgeon's fee", "ot_charges": "Operation theatre charges", "pharmacy": "Medicines",
        "consumables": "Consumables", "implants": "Implants", "diagnostics": "Tests", "non_payable": "Non-payable items",
        "other_medical": "Other medical charges"}
# (key, label, rule code, plain reason) for the policy's own cuts, matched on the engine's line reason
GROUPS = (
    ("duplicate", "duplicate", "Items billed twice", "DUPLICATE", "These items appear twice on the bill, so the copy is not paid."),
    ("outside covered window", "out_of_window", "Dated outside the covered period", "OUT_OF_WINDOW",
     "These items are dated outside the days before and after the stay that your policy covers."),
    ("waiting period", "waiting_period", "Claim falls in a waiting period", "WAITING_PERIOD",
     "You were admitted during the policy's waiting period, so it pays nothing for this stay."),
    ("excluded by the policy", "excluded", "Condition excluded by the policy", "EXCLUDED_CONDITION",
     "The policy excludes this condition, so it pays nothing for it."),
    ("non-payable", "non_payable", "Items the policy never pays for", "NON_PAYABLE",
     "The synthetic policy excludes listed items such as admission kits and toiletries."),
    ("icu", "icu_cap", "ICU above your daily limit", "ICU_CAP", None),
    ("room rent", "room_rent_cap", "Room above your daily limit", "ROOM_RENT_CAP", None),
    ("proportionate", "proportionate", "Charges cut in proportion to the room", "PROPORTIONATE", None),
)
CLAIM_LEVEL = {"COPAY": ("copay", "Co-pay"), "SUBLIMIT": ("sub_limit", "Sub-limit for this treatment"),
               "SI_CAP": ("sum_insured_cap", "Limited to your remaining sum insured")}
PROBLEM = {
    "TOTAL_MISMATCH": "The bill's rows don't add up to the bill total",
    "LINE_MISMATCH": "A bill line's quantity times rate doesn't match its amount",
    "MISSING_FIELD": "Some required claim details are missing",
    "UNKNOWN_POLICY": "The policy isn't one I have the rules for",
    "NEEDS_EXTRACTION": "The bill is a PDF that hasn't been read yet",
    "UNCATEGORISED": "A bill item couldn't be matched to a type of charge",
    "UNKNOWN_DIAGNOSIS": "The diagnosis isn't on the list I can check",
    "BAD_OVERRIDE": "A saved category choice doesn't fit the bill",
    "FILE_TOO_LARGE": "A claim file is too large to read",
    "TOO_MANY_ROWS": "The bill has more rows than I can check",
    "SETTLEMENT_TOTAL_MISMATCH": "The insurer's letter doesn't add up to its own total",
    "SETTLEMENT_LINE_MISMATCH": "A line in the insurer's letter doesn't add up",
    "SETTLEMENT_ROW_MISMATCH": "The insurer's letter doesn't match the bill rows",
    "SETTLEMENT_DECISION_INVALID": "The insurer's letter has no clear decision",
    "SETTLEMENT_INVALID": "The insurer's letter can't be read",
    "PAID_MISMATCH": "The amount paid in the letter and in the claim details differ",
    "LETTER_INCONSISTENT": "The insurer's letter contradicts itself",
    "UNKNOWN_REASON_CODE": "The insurer used a reason I don't recognise",
    "UNMATCHED_CLAIM_LEVEL": "A claim-level cut in the letter couldn't be matched",
    "UNKNOWN_ROW": "The letter cuts a row that isn't on the bill",
}
DOC = {"claim_form": "Claim form", "discharge_summary": "Discharge summary", "final_bill": "Final hospital bill",
       "payment_receipt": "Payment receipt", "investigation_reports": "Test reports", "pharmacy_bills": "Pharmacy bills",
       "id_proof": "ID proof"}
WORDS = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten"]


def rupees(x) -> str:
    """inr() without the paise when they are zero: ₹6,750 / ₹58,666.67."""
    s = inr(float(x))
    return s[:-3] if s.endswith(".00") else s


def _word(n: int, lower=False) -> str:
    w = WORDS[n] if 0 <= n < len(WORDS) else str(n)
    return w.lower() if lower and w.isalpha() else w


def _v(res: dict, key: str):
    return ((res.get("summary") or {}).get(key) or {}).get("value")


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def _group(reason: str, category: str = ""):
    r = (reason or "").lower()
    if r.startswith("proportionate deduction on icu"):
        return GROUPS[7]
    for g in GROUPS:
        if g[0] in r:
            return g
    if category == "non_payable":
        return GROUPS[4]
    return None


def _group_why(g, reason: str) -> str:
    if g[4]:
        return g[4]
    m = re.search(r"([\d,.]+)/day capped at ([\d,.]+)/day", reason or "")
    if g[1] == "room_rent_cap" and m:
        return (f"Your room cost {rupees(_num(m.group(1)))} a day and your policy pays up to {rupees(_num(m.group(2)))} a day, "
                "so the difference isn't covered.")
    if g[1] == "icu_cap" and m:
        return f"ICU cost {rupees(_num(m.group(1)))} a day and your policy pays up to {rupees(_num(m.group(2)))} a day."
    m = re.search(r"paid at ([\d,.]+)/([\d,.]+)", reason or "")
    if g[1] == "proportionate" and m:
        return (f"Because the room cost more than your limit, your policy pays these charges in the same proportion "
                f"({rupees(_num(m.group(1)))} of every {rupees(_num(m.group(2)))}).")
    return {"room_rent_cap": "Your room cost more than your policy's daily limit, so the difference isn't covered.",
            "icu_cap": "ICU cost more than your policy's daily limit.",
            "proportionate": "Because the room cost more than your limit, these charges are paid in the same proportion."}[g[1]]


class _Cuts:
    """Cuts in first-seen order; cuts of the same key and verdict are merged (amounts summed, rows joined)."""

    def __init__(self):
        self.items: list[dict] = []

    def add(self, key, label, verdict, amount, rows, clause, why, rule):
        amount = round(float(amount or 0), 2)
        for c in self.items:
            if c["key"] == key and c["verdict"] == verdict:
                c["amount"] = round(c["amount"] + amount, 2)
                c["rows"] += [r for r in rows if r not in c["rows"]]
                return
        self.items.append({"key": key, "label": label, "verdict": verdict, "amount": amount, "rows": list(rows),
                           "clause": clause or "", "why": why, "rule": rule})


def _row_rules(res: dict) -> dict:
    """bill row -> regulator rule id, from the engine's flags (e.g. PROPORTIONATE_NOT_ALLOWED on row 5)."""
    out = {}
    for f in res.get("flags") or []:
        if f.get("rule") and f["flag"] != "POLICY_RULE_CONFLICT":
            m = re.search(r"\brow (\d+)", f.get("detail", "")) or re.search(r"\brow (\d+)", f.get("source", ""))
            if m:
                out.setdefault(int(m.group(1)), f["rule"])
    return out


def _rule_summary(rule: str) -> str:
    try:
        from claimaudit import rights
        return rights.rule_ref(rule)["summary"]
    except Exception:
        return ""


def _reason_words(code) -> str:
    """An insurer reason code (WAITING_PERIOD) as words ('reason given: waiting period')."""
    if not code:
        return "no reason given"
    c = str(code)
    return "reason given: " + (c.lower().replace("_", " ") if re.fullmatch(r"[A-Z0-9_:]+", c) else c)


def _too_much_label(category: str, desc: str, billed, paid, not_allowed: bool) -> str:
    noun = NOUN.get(category) or (desc or "A charge")
    verb = "halved" if billed and paid is not None and abs(float(billed) / 2 - float(paid)) <= TOL else "cut"
    return f"{noun} {verb} — {'not allowed' if not_allowed else 'more than your policy allows'}"


def _engine_cuts(res: dict, cuts: _Cuts, verdict: str = "info") -> None:
    for l in res.get("lines") or []:
        if l["deduction"] > 0.005:
            g = _group(l["reason"], l["category"])
            if g:
                cuts.add(g[1], g[2], verdict, l["deduction"], [l["row"]], l["clause"], _group_why(g, l["reason"]), g[3])
            else:
                cuts.add("other", "Other cuts by the policy", verdict, l["deduction"], [l["row"]], l["clause"], l["reason"], "OTHER")
    s = res.get("summary") or {}
    adm, sub = _v(res, "admissible_before_copay"), _v(res, "sublimit_applied")
    if adm is not None and sub is not None and adm - sub > 0.005:
        cuts.add("sub_limit", "Sub-limit for this treatment", verdict, adm - sub, [], s["sublimit_applied"]["source"],
                 "Your policy caps what it pays for this treatment.", "SUBLIMIT")
    if (_v(res, "copay_amount") or 0) > 0.005:
        cuts.add("copay", f"Co-pay of {s['copay_pct']['value']:g}%", verdict, _v(res, "copay_amount"), [], s["copay_pct"]["source"],
                 f"You pay {s['copay_pct']['value']:g}% of every admissible claim yourself, as your policy says.", "COPAY")


def _letter_cuts(res: dict, st: dict, cuts: _Cuts) -> None:
    rules = _row_rules(res)
    for l in st.get("lines") or []:
        row, ded = l["bill_row"], l["insurer_deducted"]
        if l["verdict"] == "over_deducted":
            rule = rules.get(row)
            summ = _rule_summary(rule) if rule else ""
            why = f"They paid {rupees(l['insurer_paid'])} of {rupees(l['billed'])} for row {row} ({l['description']}); the audit allows {rupees(l['ours'])}."
            cuts.add(f"{l['category']}_{(l['reason_code'] or 'cut').lower()}",
                     _too_much_label(l["category"], l["description"], l["billed"], l["insurer_paid"], bool(rule)),
                     "too_much", l["over_deducted"], [row], l["insurer_clause"] or l["our_clause"], (why + " " + summ).strip(),
                     rule or "OVER_DEDUCTED")
            fair = round(ded - l["over_deducted"], 2)
            if fair > 0.005:
                g = _group(l["our_reason"], l["category"])
                if g:
                    cuts.add(g[1], g[2], "correct", fair, [row], l["our_clause"], _group_why(g, l["our_reason"]), g[3])
        elif l["verdict"] == "under_deducted":
            cuts.add(f"{l['category']}_paid_more", f"{NOUN.get(l['category'], l['description'])} paid more than required", "under",
                     round(l["insurer_paid"] - l["ours"], 2), [row], l["our_clause"],
                     f"They paid {rupees(l['insurer_paid'])} for row {row}; your policy only requires {rupees(l['ours'])}.", "UNDER_DEDUCTED")
        elif ded > 0.005:
            g = _group(l["our_reason"], l["category"])
            if g:
                cuts.add(g[1], g[2], "correct", ded, [row], l["our_clause"], _group_why(g, l["our_reason"]), g[3])
            else:
                cuts.add(f"{l['category']}_agreed", f"{NOUN.get(l['category'], l['description'])} cut as the policy says", "correct",
                         ded, [row], l["our_clause"], "This cut matches your policy.", l["reason_code"] or "AGREED")
    for c in st.get("claim_level") or []:
        key, label = CLAIM_LEVEL.get(c["reason_code"], (c["reason_code"].lower(), c["description"]))
        if c["reason_code"] == "COPAY" and _v(res, "copay_pct") is not None:
            label = f"Co-pay of {_v(res, 'copay_pct'):g}%"
        if c["verdict"] == "over_deducted":
            cuts.add(key, f"{label} — more than your policy allows", "too_much", c["difference"], [], c["insurer_clause"],
                     f"They took {rupees(c['insurer_deducted'])}; your policy allows {rupees(c['ours'])}.", c["reason_code"])
        elif c["verdict"] == "under_deducted":
            cuts.add(key, label, "under", c["insurer_deducted"], [], c["insurer_clause"],
                     f"They took {rupees(c['insurer_deducted'])}, less than the {rupees(c['ours'])} your policy allows.", c["reason_code"])
        else:
            cuts.add(key, label, "correct", c["insurer_deducted"], [], c["insurer_clause"], "This matches your policy.", c["reason_code"])
    if st.get("decision") == "rejected" and not st.get("lines"):
        wrong = any(f["flag"] == "WRONG_REJECTION" for f in res.get("flags") or [])
        reason = _reason_words(st.get("rejection_reason"))
        cuts.add("rejected", "Whole claim rejected" + (" — not allowed" if wrong else ""), "too_much" if wrong else "correct",
                 _v(res, "payable") if wrong else 0, [], "",
                 f"They rejected the whole claim ({reason}), but the audit gives {rupees(_v(res, 'payable'))}." if wrong
                 else f"They rejected the whole claim ({reason}).", "WRONG_REJECTION" if wrong else "REJECTED")
        _engine_cuts(res, cuts)


def _rebuttal_cuts(res: dict, rb: dict, cuts: _Cuts) -> None:
    """Older 4-column letter: per line, insurer = what the insurer deducted, ours = what the policy deducts."""
    cat = {l["row"]: l["category"] for l in res.get("lines") or []}
    for l in rb.get("lines") or []:
        row, desc = l["bill_row"], l["description"]
        noun = NOUN.get(cat.get(row), desc)
        rows = [row] if row else []
        g = _group(l["our_reason"]) if row else None
        claim_key = "copay" if "co-pay" in f"{l['our_reason']} {l['insurer_reason']}".lower() else re.sub(r"\W+", "_", (desc or "claim").lower()).strip("_")
        if l["verdict"] in ("over_deducted", "unknown_row"):
            never = "never" in (l["our_reason"] or "").lower()
            label = ("Cut on a row that isn't on your bill" if l["verdict"] == "unknown_row" else
                     f"{noun} cut — {'not allowed' if never else 'more than your policy allows'}")
            allows = f"your policy allows a cut of {rupees(l['ours'])}" if (l["ours"] or 0) > 0.005 else "your policy doesn't allow a cut there"
            why = (f"The insurer deducted {rupees(l['insurer'])} for row {row} ({desc}); {allows}."
                   if l["verdict"] == "over_deducted" else f"The insurer deducted {rupees(l['insurer'])} for a row that isn't on the bill.")
            if never:
                why += " " + l["our_reason"][0].upper() + l["our_reason"][1:] + "."
            cuts.add(f"row{row}_over" if row else f"{claim_key}_over", label, "too_much", l["diff"], rows, l["clause"], why, "OVER_DEDUCTED")
            fair = l["ours"] or 0
            if fair > 0.005 and g:
                cuts.add(g[1], g[2], "correct", fair, rows, l["clause"], _group_why(g, l["our_reason"]), g[3])
        elif l["verdict"] == "under_deducted":
            cuts.add(f"row{row}_under" if row else f"{claim_key}_under", f"{noun}: cut less than your policy allows", "under",
                     l["insurer"], rows, l["clause"], f"They deducted {rupees(l['insurer'])}; the audit allows {rupees(l['ours'])}.",
                     "UNDER_DEDUCTED")
        elif l["insurer"] > 0.005:
            if g:
                cuts.add(g[1], g[2], "correct", l["insurer"], rows, l["clause"], _group_why(g, l["our_reason"]), g[3])
            elif claim_key == "copay":
                pct = _v(res, "copay_pct")
                cuts.add("copay", f"Co-pay of {pct:g}%" if pct is not None else "Co-pay", "correct", l["insurer"], [],
                         l["clause"], "This matches your policy.", "COPAY")
            else:
                cuts.add(claim_key, f"{noun} cut as the policy says", "correct", l["insurer"], rows, l["clause"],
                         "This cut matches your policy.", "AGREED")


def cuts_for(res: dict) -> list[dict]:
    if res.get("status") != "ok":
        return []
    cuts = _Cuts()
    if res.get("settlement"):
        _letter_cuts(res, res["settlement"], cuts)
    elif res.get("rebuttal"):
        _rebuttal_cuts(res, res["rebuttal"], cuts)
    else:
        _engine_cuts(res, cuts)
    return [c for c in cuts.items if c["amount"] > 0.005 or c["key"] == "rejected"]


def _policy(policy_id) -> dict | None:
    from claimaudit.policy import load_policy
    pol = load_policy(policy_id) if policy_id else None
    if not pol:
        return None
    name, insurer = str(pol.get("name") or policy_id), None
    m = re.match(r"\s*(.*?)\s*\((?:fictional insurer:\s*)?([^)]*)\)", name)
    if m and "insurer" in name:
        name, insurer = m.group(1), m.group(2).strip()
    elif m:
        name = m.group(1)
    return {"id": policy_id, "name": name, "insurer": insurer}


def _claim(d: Path, name: str = "claim.json") -> dict:
    try:
        j = json.loads((d / name).read_text(encoding="utf-8-sig"))
        return j if isinstance(j, dict) else {}
    except (OSError, ValueError):
        return {}


def _facts(d: Path, claim: dict, rows: int) -> dict:
    from claimaudit.loader import parse_date
    days = None
    a, b = parse_date(claim.get("admission_date")), parse_date(claim.get("discharge_date"))
    if a and b and b >= a:
        days = (b - a).days or 1
    return {"days": days, "rows": rows, "files": [f for f in INPUT_FILES if (d / f).exists()]}


OWN_DOCS = {"id_proof", "claim_form"}  # the policyholder holds these, not the hospital


def _problems(res: dict) -> list[dict]:
    out = []
    for f in res.get("flags") or []:
        if res.get("status") == "stopped" or f["flag"] in PROBLEM:
            label = PROBLEM.get(f["flag"], "Something in the claim files needs checking")
            m = re.search(r"\brows? (\d+)", f.get("detail", ""))
            if m and f["flag"] in ("UNCATEGORISED", "LINE_MISMATCH", "UNKNOWN_ROW", "SETTLEMENT_LINE_MISMATCH"):
                label += f" (row {m.group(1)})"
            out.append({"label": label, "source": f.get("source", ""),
                        "fix": f.get("fix") or "Check this in the claim files, then audit the claim again."})
    for doc in res.get("missing_documents") or []:
        out.append({"label": f"Missing document: {DOC.get(doc, doc.replace('_', ' ')).lower()}", "source": "claim.json documents_submitted",
                    "fix": "This is your own document: add a copy to the claim." if doc in OWN_DOCS
                    else "Get it from the hospital and add it to the claim."})
    return out


def _verdict(res: dict) -> str:
    if res.get("status") != "ok":
        flags = {f["flag"] for f in res.get("flags") or []}
        return "human_review" if flags == {"UNCATEGORISED"} else "stopped"
    if res.get("recommended_action") == "document_request":
        return "missing_documents"
    sf = _v(res, "shortfall") or 0
    return "underpaid" if sf > TOL else "overpaid" if sf < -TOL else "paid_correctly"


def _summary(res: dict, verdict: str, cuts: list[dict], money: dict) -> str:
    theirs = [c for c in cuts if c["verdict"] in ("too_much", "correct", "under")]
    wrong = [c for c in theirs if c["verdict"] == "too_much"]
    ok_n = len(theirs) - len(wrong)
    waiting = any(f["flag"] in ("WAITING_PERIOD", "EXCLUDED_CONDITION") for f in res.get("flags") or [])
    if verdict == "stopped":
        n = len(res.get("flags") or [])
        return (f"I stopped before working out any amounts: {_word(n, True)} thing{'s' if n != 1 else ''} in the claim files "
                "need{s} fixing first. Nothing has been sent.".replace("need{s}", "needs" if n == 1 else "need"))
    if verdict == "human_review":
        n = len(res.get("flags") or [])
        return (f"{_word(n)} bill item{'s' if n != 1 else ''} couldn't be matched to a type of charge. Tell me what "
                f"{'it is' if n == 1 else 'they are'} and I'll finish the audit. Nothing has been sent.")
    parts = []
    if verdict == "missing_documents":
        docs = [DOC.get(d, d.replace("_", " ")).lower() for d in res.get("missing_documents") or []]
        parts.append(f"Your claim is missing {_word(len(docs), True)} document{'s' if len(docs) != 1 else ''} the policy asks for: "
                     f"{', '.join(docs)}.")
        if money.get("owed"):
            parts.append(f"Once they are in, you can request a review of the {rupees(money['owed'])} gap.")
        return " ".join(parts)
    if waiting:
        parts.append(next(g[4] for g in GROUPS if g[1] == ("waiting_period" if any(f["flag"] == "WAITING_PERIOD" for f in res["flags"]) else "excluded")))
    if (_v(res, "difference_to_question") or 0) > 0:
        return f"{res['policy_challenge']} The insurer paid {rupees(money['paid'])}."
    if theirs and wrong:
        if ok_n:
            parts.append(f"{_word(ok_n)} of their {_word(len(theirs), True)} cuts follow{'s' if ok_n == 1 else ''} your policy.")
        if len(wrong) == 1:
            why = wrong[0]["why"]
            lead = "The other doesn't: " if ok_n == 1 else "One doesn't: " if ok_n else ""
            parts.append(lead + (why[:1].lower() + why[1:] if lead else why))
        else:
            parts.append(f"{_word(len(wrong))} don't: " + "; ".join(c["label"] for c in wrong) + ".")
    elif theirs:
        parts.append("Every cut they made follows your policy." if len(theirs) > 1 else "Their cut follows your policy.")
    elif money.get("allows") is not None and money.get("paid") is not None:
        mine = [c["label"].lower() for c in cuts if c["verdict"] == "info"]
        if verdict == "underpaid":
            parts.append(f"Your policy allows {rupees(money['allows'])} for this claim, but the insurer paid {rupees(money['paid'])}.")
        elif verdict == "overpaid" and not waiting:
            parts.append(f"Your policy allows {rupees(money['allows'])}, and the insurer paid {rupees(money['paid'])}.")
        elif verdict == "paid_correctly":
            exact = abs(money["allows"] - money["paid"]) < 0.005
            parts.append(f"Your policy allows {rupees(money['allows'])} and the insurer paid exactly that." if exact else
                         f"Your policy allows {rupees(money['allows'])} and the insurer paid {rupees(money['paid'])}, within ₹1 of it.")
        if mine and not waiting:
            parts.append("The policy's own cuts (" + ", ".join(mine) + ") are already counted.")
    if verdict == "overpaid":
        parts.append("You don't need to do anything.")
    return " ".join(parts)


def _headline(res: dict, verdict: str, money: dict) -> str:
    waiting = any(f["flag"] == "WAITING_PERIOD" for f in res.get("flags") or [])
    if verdict == "underpaid" and (_v(res, "difference_to_question") or 0) > 0:
        return f"The illustrative comparison exceeds the payment by {rupees(money['owed'])}, subject to review."
    return {
        "underpaid": f"The insurer underpaid you by {rupees(money['owed'] or 0)}.",
        "paid_correctly": "The insurer paid what your policy allows.",
        "overpaid": ("Your claim falls in a waiting period, so the policy pays nothing." if waiting else
                     f"The insurer paid {rupees(-(_v(res, 'shortfall') or 0))} more than your policy allows."),
        "missing_documents": "Some documents are missing from your claim.",
        "stopped": "I can't check this claim yet: something in the files needs fixing.",
        "human_review": "I need your help with a few bill items.",
    }[verdict]


def _next(case_id: str, res: dict, verdict: str, money: dict, grievance_ref: str | None) -> list[dict]:
    act = res.get("recommended_action")
    explain = {"id": "explain", "label": "Explain the biggest cut", "sub": "In plain words, with the bill row and the policy clause.",
               "recommended": False, "instruction": f"Explain the biggest deduction for claim {case_id}"}
    if verdict == "stopped":
        if any(f["flag"] == "NEEDS_EXTRACTION" for f in res.get("flags") or []):
            return [{"id": "extract", "label": "Read the PDF bill", "sub": "I'll show you the rows. You approve before they are saved.",
                     "recommended": True, "instruction": f"Audit claim {case_id}"}]
        return [{"id": "reaudit", "label": "I've fixed the files — audit again", "sub": "Nothing is sent; I only check the claim.",
                 "recommended": True, "instruction": f"Audit claim {case_id}"}]
    if verdict == "human_review":
        return [{"id": "categories", "label": "Help me sort the unknown items", "sub": "I'll ask you about each one. You approve each choice.",
                 "recommended": True, "instruction": f"Audit claim {case_id}"}]
    if act == "escalate" or (act == "grievance" and grievance_ref):
        return [{"id": "escalate", "label": "Check what to do next with the insurer",
                 "sub": "I'll check the 14-day and one-month rules. You read any complaint before it is filed.",
                 "recommended": True, "instruction": f"Check escalation for claim {case_id}"}, explain]
    if act == "grievance":
        return [{"id": "grievance", "label": f"Ask the insurer for the {rupees(money['owed'] or 0)}",
                 "sub": "I'll draft a grievance. You read it before anything is sent.", "recommended": True,
                 "instruction": f"Draft and submit the grievance for claim {case_id}"}, explain]
    if act == "document_request":
        return [{"id": "documents", "label": "Ask the hospital for the missing documents",
                 "sub": "I'll draft the email. You read it before anything is sent.", "recommended": True,
                 "instruction": f"Draft and send the document request for claim {case_id}"}, explain]
    return [explain]


def from_audit(case_id: str, case_dir, res: dict | None, grievance_ref: str | None = None) -> dict | None:
    """plain for an audit result (audit.json). None when there is no audit."""
    if not res:
        return None
    d = Path(case_dir)
    verdict = _verdict(res)
    ok = res.get("status") == "ok"
    sf = _v(res, "shortfall")
    money = {"billed": _v(res, "billed"), "allows": _v(res, "payable") if ok else None, "paid": _v(res, "insurer_paid") if ok else None,
             "owed": (round(sf, 2) if sf > TOL else 0.0) if ok and sf is not None else None}
    cuts = cuts_for(res)
    claim = _claim(d)
    return {"verdict": verdict, "headline": _headline(res, verdict, money), "summary": _summary(res, verdict, cuts, money),
            "money": money, "cuts": cuts, "problems": _problems(res), "next": _next(case_id, res, verdict, money, grievance_ref),
            "policy": _policy(claim.get("policy_id")), "facts": _facts(d, claim, len(res.get("lines") or []))}


def from_estimate(case_id: str, case_dir, est: dict) -> dict:
    """plain for a pre-admission estimate (claimaudit.estimate)."""
    d = Path(case_dir)
    claim = _claim(d, "estimate.json")
    if est.get("status") != "ok":
        res = {"status": "stopped", "flags": est.get("flags") or []}
        n = len(res["flags"])
        return {"verdict": "stopped", "headline": "I can't make the estimate yet: something in the files needs fixing.",
                "summary": f"{_word(n)} thing{'s' if n != 1 else ''} in the estimate files need{'s' if n == 1 else ''} fixing first.",
                "money": {"billed": None, "allows": None, "paid": None, "owed": None}, "cuts": [], "problems": _problems(res),
                "next": [{"id": "reestimate", "label": "I've fixed the files — estimate again", "sub": "Nothing is sent.",
                          "recommended": True, "instruction": f"Estimate before admission {case_id}"}],
                "policy": _policy(claim.get("policy_id")), "facts": _facts(d, claim, 0)}
    cuts = _Cuts()
    _engine_cuts({"status": "ok", "lines": est.get("lines") or [], "summary": {}}, cuts)
    parts = [f"Your insurer would cover {rupees(est['insurer_covers'])} of the {rupees(est['quote_total'])} quote."]
    w = est.get("what_if")
    if w:
        parts.append(f"A room within your limit ({rupees(w['room_cap_per_day'])} a day instead of {rupees(w['quoted_room_per_day'])}) "
                     f"would bring your share down to {rupees(w['you_pay'])}, saving {rupees(w['saving'])}.")
    parts += est.get("warnings") or []
    nxt = [{"id": "estimate", "label": "Explain the estimate", "sub": "Why the insurer wouldn't pay in full, and the room tip.",
            "recommended": True, "instruction": f"Estimate before admission {case_id}"}]
    return {"verdict": "estimate", "headline": f"You would pay {rupees(est['you_pay'])} of the {rupees(est['quote_total'])} quote.",
            "summary": " ".join(parts),
            "money": {"billed": est["quote_total"], "allows": est["insurer_covers"], "paid": None, "owed": None, "you_pay": est["you_pay"]},
            "cuts": cuts.items, "problems": [], "next": nxt, "policy": _policy(claim.get("policy_id")),
            "facts": _facts(d, claim, len(est.get("lines") or []))}
