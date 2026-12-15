"""The insurer's settlement letter in the full format (RUBRIC §13): what the insurer paid on every bill row, with a
reason code and the clause it quoted. Compared line by line with the audit, and its reasons checked against the
policy and the regulator rules. All deterministic: the model never structures letter numbers.

Inputs (any of):
- settlement.csv with columns bill_row, description, claimed, deducted, paid, reason_code, insurer_clause
  (bill_row = bill row number by position, or CLAIM for a claim-level deduction such as co-pay);
- a "settlement" block in claim.json: {"decision": settled|partly_settled|rejected, "total_paid_stated": <₹>,
  "rejection_reason": "<code>"} (required with the CSV; enough on its own for a rejection);
- settlement.pdf with the same table, then lines "Total paid: <₹>", "Decision: <...>", "Rejection reason: <code>".
The older 4-column letter (bill_row, description, amount_deducted, reason) is handled by settlement.py.
"""
import csv
import io
import re
from pathlib import Path

import pdfplumber
from fpdf import FPDF

from claimaudit import rights
from claimaudit import reconciliation as recon
from claimaudit.loader import _read_text, parse_money, settlement_rows

TOL = 1.0
DECISIONS = ("settled", "partly_settled", "rejected")
NO_PROP = {"icu_rent": "REG-NO-PROP-ICU", "pharmacy": "REG-NO-PROP-NON-AME", "consumables": "REG-NO-PROP-NON-AME",
           "implants": "REG-NO-PROP-NON-AME", "diagnostics": "REG-NO-PROP-NON-AME"}
STOP = {"SETTLEMENT_ROW_MISMATCH", "SETTLEMENT_LINE_MISMATCH", "SETTLEMENT_TOTAL_MISMATCH", "UNKNOWN_REASON_CODE",
        "SETTLEMENT_DECISION_INVALID"}
ACTION_FLAGS = {"OVER_DEDUCTED", "WRONG_REASON", "PROPORTIONATE_NOT_ALLOWED", "BANNED_EXCLUSION", "WRONG_REJECTION"}
V2_HEADERS = {"reason_code", "paid", "claimed"}
ROW = re.compile(r"\s*(?:row\s*#?\s*)?(\d+)\s*", re.I)


def _flag(flag, detail, source, **kw):
    return {"flag": flag, "detail": detail, "source": source, **kw}


def _norm_key(k) -> str:
    return re.sub(r"[\s-]+", "_", str(k or "").strip().lower())


def _row_ref(v):
    """int bill row, None for CLAIM, False if unreadable."""
    t = str(v or "").strip()
    if t.upper() == "CLAIM":
        return None
    m = ROW.fullmatch(t)
    if not m or len(m[1]) > 10:
        return False
    return int(m[1]) or False


def _row(i, raw: dict, source: str) -> dict:
    g = lambda k: (raw.get(k) or "").strip() if isinstance(raw.get(k), str) else raw.get(k)
    return {"line": i, "bill_row": _row_ref(g("bill_row")), "bill_row_text": str(g("bill_row") or ""),
            "description": " ".join(str(g("description") or "").split()),
            "claimed": parse_money(g("claimed")) if str(g("claimed") or "").strip() else None,
            "deducted": parse_money(g("deducted")) if str(g("deducted") or "").strip() else 0.0,
            "paid": parse_money(g("paid")) if str(g("paid") or "").strip() else None,
            "reason_code": str(g("reason_code") or "").strip().upper().replace("EXCLUSION:", "EXCLUSION:"),
            "insurer_clause": " ".join(str(g("insurer_clause") or "").split()), "source": source}


def _fix_code(code: str) -> str:
    return code if not code.startswith("EXCLUSION:") else "EXCLUSION:" + code.split(":", 1)[1].lower()


def is_v2_csv(path: Path) -> bool:
    try:
        head = next(csv.reader(io.StringIO(_read_text(path)), strict=True), [])
    except (csv.Error, OSError, UnicodeError):
        return True  # the full reader will report a structured error
    return bool(V2_HEADERS & {_norm_key(h) for h in head})


def _read_csv(path: Path) -> list[dict]:
    rows = settlement_rows(path, {"bill_row", "claimed", "deducted", "paid"})
    return [_row(i, raw, f"settlement.csv line {i}") for i, raw in enumerate(rows, 1)]


def _read_pdf(path: Path) -> dict:
    out = {"rows": [], "total_paid": None, "decision": None, "rejection_reason": "", "errors": []}
    try:
        pdf = pdfplumber.open(path)
    except Exception as e:
        out["errors"].append(_flag("SETTLEMENT_DECISION_INVALID", f"unreadable settlement.pdf: {e}", "settlement.pdf"))
        return out
    text, cols = [], None
    keys = (("bill_row", "row"), ("description", "desc"), ("claimed", "claim"), ("deducted", "deduct"),
            ("paid", "paid"), ("reason_code", "reason"), ("insurer_clause", "clause"))
    with pdf:
        for p_no, page in enumerate(pdf.pages, 1):
            text.append(page.extract_text() or "")
            for table in page.extract_tables():
                header = [(c or "").strip().lower() for c in table[0]]
                if any("reason" in h for h in header) and any("paid" in h for h in header):
                    cols = {k: next(i for i, h in enumerate(header) if key in h) for k, key in keys if any(key in h for h in header)}
                    body = table[1:]
                elif cols is not None and len(table[0]) >= len(cols):
                    body = table
                else:
                    continue
                for cells in body:
                    if not any(cells):
                        continue
                    raw = {k: (cells[i] or "") if i < len(cells) else "" for k, i in cols.items()}
                    out["rows"].append(_row(len(out["rows"]) + 1, raw, f"settlement.pdf p.{p_no} row {len(out['rows']) + 1}"))
    t = "\n".join(text)
    # Read only labelled lines. A clause inside a table must never set the decision.
    for key, label, parse in (
        ("total_paid", r"total[ \t]+paid", parse_money),
        ("decision", "decision", lambda v: re.sub(r"\s+", "_", v.strip().lower())),
        ("rejection_reason", r"rejection[ \t]+reason", lambda v: v.strip().upper()),
    ):
        values = {parse(v) for v in re.findall(rf"^[ \t]*{label}[ \t]*:[ \t]*(.*)$", t, re.I | re.M)}
        if len(values) > 1 or None in values:
            flag = "SETTLEMENT_TOTAL_MISMATCH" if key == "total_paid" else "SETTLEMENT_DECISION_INVALID"
            out["errors"].append(_flag(flag, f"Invalid or conflicting {key} in settlement.pdf", "settlement.pdf"))
        elif values:
            out[key] = values.pop()
    return out


def is_v2_pdf(path: Path) -> bool:
    try:
        with pdfplumber.open(path) as pdf:
            return bool(re.search(r"decision\s*:", "\n".join(p.extract_text() or "" for p in pdf.pages), re.I))
    except Exception:
        return False


def present(case_dir, claim: dict) -> bool:
    d = Path(case_dir)
    csv_path, pdf_path = d / "settlement.csv", d / "settlement.pdf"
    if isinstance(claim.get("settlement"), dict):
        return True
    if csv_path.exists():
        return pdf_path.exists() or is_v2_csv(csv_path)
    return pdf_path.exists() and is_v2_pdf(pdf_path)


def load(case_dir, claim: dict) -> dict:
    """{decision, total_paid, rejection_reason, rows, errors, source}. errors are stop flags."""
    d, errors = Path(case_dir), []
    block = claim.get("settlement") if isinstance(claim.get("settlement"), dict) else None
    st = {"decision": None, "total_paid": None, "rejection_reason": "", "rows": [], "source": []}
    if (d / "settlement.csv").exists() and (d / "settlement.pdf").exists():
        errors.append(_flag("SETTLEMENT_DECISION_INVALID", "Two settlement files supplied.", "settlement.csv and settlement.pdf",
                            fix="Supply one settlement file so the decision and rows have one source."))
    elif (d / "settlement.csv").exists():
        st["source"] = ["settlement.csv"]
        try:
            st["rows"] = _read_csv(d / "settlement.csv")
        except (csv.Error, OSError, UnicodeError) as exc:
            errors.append(_flag("SETTLEMENT_LINE_MISMATCH", f"Unreadable settlement table: {exc}", "settlement.csv",
                                fix="Check the settlement headers, row widths and CSV quoting."))
    elif (d / "settlement.pdf").exists():
        st["source"] = ["settlement.pdf"]
        try:
            p = _read_pdf(d / "settlement.pdf")
            errors += p["errors"]
            st.update(rows=p["rows"], decision=p["decision"], total_paid=p["total_paid"], rejection_reason=p["rejection_reason"])
            if not p["errors"] and (not p["decision"] or p["total_paid"] is None):
                errors.append(_flag("SETTLEMENT_DECISION_INVALID", "Missing PDF decision or total paid.", "settlement.pdf"))
        except Exception as exc:
            errors.append(_flag("SETTLEMENT_DECISION_INVALID", f"Unreadable settlement PDF: {exc}", "settlement.pdf"))
    if block:
        st["source"].append("claim.json:settlement")
        b_dec = re.sub(r"\s+", "_", str(block.get("decision") or "").strip().lower()) or None
        b_tot = parse_money(block.get("total_paid_stated"))
        if block.get("total_paid_stated") is not None and b_tot is None:
            errors.append(_flag("SETTLEMENT_TOTAL_MISMATCH", "Invalid total_paid_stated", "claim.json:settlement"))
        b_rej = str(block.get("rejection_reason") or "").strip().upper()
        if "settlement.pdf" in st["source"]:
            if b_rej and st["rejection_reason"] and b_rej != st["rejection_reason"]:
                errors.append(_flag("SETTLEMENT_DECISION_INVALID", "Conflicting rejection reasons.",
                                    "settlement.pdf vs claim.json:settlement"))
            if (b_dec and st["decision"] and b_dec != st["decision"]) or (
                    b_tot is not None and st["total_paid"] is not None and b_tot != st["total_paid"]):
                errors.append(_flag("SETTLEMENT_TOTAL_MISMATCH", f"settlement.pdf ({st['decision']}, total paid {st['total_paid']}) and "
                                    f"claim.json settlement ({b_dec}, {b_tot}) disagree", "settlement.pdf vs claim.json:settlement"))
        st["decision"] = st["decision"] or b_dec
        st["total_paid"] = st["total_paid"] if st["total_paid"] is not None else b_tot
        st["rejection_reason"] = st["rejection_reason"] or b_rej
    st["rejection_reason"] = _fix_code(st["rejection_reason"])
    for r in st["rows"]:
        r["reason_code"] = _fix_code(r["reason_code"])
    st["errors"] = errors
    return st


def validate(st: dict, bill_rows: list[dict], claim_paid) -> list[dict]:
    """Stop flags for an inconsistent letter (RUBRIC §13 validation)."""
    errs, src = list(st["errors"]), " + ".join(st["source"]) or "settlement letter"
    if st["decision"] not in DECISIONS:
        errs.append(_flag("SETTLEMENT_DECISION_INVALID", f"decision '{st['decision']}' must be settled, partly_settled or rejected", src))
        return errs
    if st["total_paid"] is None:
        errs.append(_flag("SETTLEMENT_TOTAL_MISMATCH", "the letter states no total paid (total_paid_stated / 'Total paid:')", src))
        return errs
    if st["total_paid"] < 0:
        errs.append(_flag("SETTLEMENT_TOTAL_MISMATCH", "Total paid cannot be negative", src))
    if claim_paid is not None and claim_paid != st["total_paid"]:
        errs.append(_flag("SETTLEMENT_TOTAL_MISMATCH", f"claim.json insurer_settled_amount {claim_paid:,.2f} != letter total paid "
                          f"{st['total_paid']:,.2f}", "claim.json:insurer_settled_amount vs " + src, letter_paid=st["total_paid"]))
    if st["decision"] == "rejected":
        if any(row["paid"] != 0 for row in st["rows"]):
            errs.append(_flag("SETTLEMENT_LINE_MISMATCH", "Rejected rows must show zero paid", src))
        if st["total_paid"] != 0:
            errs.append(_flag("SETTLEMENT_TOTAL_MISMATCH", f"a rejected claim must have total paid 0, letter says {st['total_paid']:,.2f}", src))
        if not st["rejection_reason"]:
            errs.append(_flag("SETTLEMENT_DECISION_INVALID", "a rejection needs a rejection_reason code", src))
        elif not rights.valid_reason_code(st["rejection_reason"]):
            errs.append(_flag("UNKNOWN_REASON_CODE", f"rejection reason '{st['rejection_reason']}' is not in policies/reason_codes.yaml", src))
        if not st["rows"]:
            return errs
    amounts = {r["row"]: r["amount"] for r in bill_rows}
    seen = {}
    for r in st["rows"]:
        if r["bill_row"] is False:
            errs.append(_flag("SETTLEMENT_ROW_MISMATCH", f"bill_row '{r['bill_row_text']}' is not a row number or CLAIM", r["source"]))
            continue
        if r["deducted"] is None or (r["bill_row"] is not None and r["paid"] is None):
            errs.append(_flag("SETTLEMENT_LINE_MISMATCH", "deducted / paid missing or not a number", r["source"]))
            continue
        if any(r.get(k) is not None and r[k] < 0 for k in ("claimed", "paid", "deducted")) or (
                r["claimed"] is not None and (r["paid"] or 0) > r["claimed"]):
            errs.append(_flag("SETTLEMENT_LINE_MISMATCH", "Negative figures or payment above claimed amount", r["source"]))
        if r["deducted"] > 0 and not r["reason_code"]:
            errs.append(_flag("UNKNOWN_REASON_CODE", f"deduction of {r['deducted']:,.2f} has no reason_code", r["source"]))
        elif r["reason_code"] and not rights.valid_reason_code(r["reason_code"]):
            errs.append(_flag("UNKNOWN_REASON_CODE", f"reason code '{r['reason_code']}' is not in policies/reason_codes.yaml", r["source"]))
        if r["bill_row"] is None:
            continue
        if r["bill_row"] not in amounts:
            errs.append(_flag("SETTLEMENT_ROW_MISMATCH", f"bill row {r['bill_row']} does not exist in the bill", r["source"]))
            continue
        if r["bill_row"] in seen:
            errs.append(_flag("SETTLEMENT_ROW_MISMATCH", f"bill row {r['bill_row']} appears twice ({seen[r['bill_row']]} and {r['source']})", r["source"]))
            continue
        seen[r["bill_row"]] = r["source"]
        if r["claimed"] is None or recon.outside_tolerance(r["claimed"], amounts[r["bill_row"]] or 0):
            errs.append(_flag("SETTLEMENT_LINE_MISMATCH", f"row {r['bill_row']}: claimed {r['claimed']} != bill amount {amounts[r['bill_row']]}", r["source"]))
        elif recon.outside_tolerance(r["claimed"], recon.total([r["deducted"], r["paid"]])):
            errs.append(_flag("SETTLEMENT_LINE_MISMATCH", f"row {r['bill_row']}: claimed {r['claimed']:,.2f} != deducted {r['deducted']:,.2f} "
                              f"+ paid {r['paid']:,.2f}", r["source"]))
    missing = [n for n in amounts if n not in seen]
    if missing:
        errs.append(_flag("SETTLEMENT_ROW_MISMATCH", f"bill rows missing from the letter: {', '.join(map(str, missing))}", src))
    if not any(e["flag"] in ("SETTLEMENT_ROW_MISMATCH", "SETTLEMENT_LINE_MISMATCH") for e in errs):
        paid = recon.total(r["paid"] for r in st["rows"] if r["bill_row"] is not None)
        deductions = recon.total(r["deducted"] for r in st["rows"] if r["bill_row"] is None)
        net = paid - deductions
        if net != recon.money(st["total_paid"]):
            errs.append(_flag("SETTLEMENT_TOTAL_MISMATCH", f"rows paid − claim-level deductions = {net:,.2f}, but the letter's total paid is "
                              f"{st['total_paid']:,.2f}", src, calculated_net=float(net)))
    return errs


def _exclusion(cid: str, claim: dict, written_policy: dict, source: str) -> list[dict]:
    c = rights.conditions()[cid]
    if not c["can_exclude"]:
        ref = rights.rule_ref(c["rule"])
        return [_flag("BANNED_EXCLUSION", f"insurer excluded {c['label'].lower()}, which the demo comparison includes ({c['rule']}: {ref['summary']})",
                      source, rule=c["rule"])]
    if cid in (written_policy.get("excluded_conditions") or []) and claim.get("diagnosis") == cid:
        return [_flag("EXCLUSION_PERMITTED", f"{c['label']} may lawfully be excluded and the policy excludes it "
                      f"({written_policy.get('exclusions_clause', '')}); no challenge", source)]
    why = "the policy does not exclude it" if cid not in (written_policy.get("excluded_conditions") or []) else \
        f"the claim's diagnosis is '{claim.get('diagnosis')}'"
    return [_flag("WRONG_REASON", f"insurer cited exclusion of {c['label'].lower()}, but {why}", source)]


def _reason_flags(code: str, line: dict | None, claim: dict, written: dict, written_policy: dict, source: str) -> list[dict]:
    if not code:
        return []
    written_waiting = any(f["flag"] == "WAITING_PERIOD" for f in written["flags"])
    if code == "WAITING_PERIOD" and not written_waiting:
        return [_flag("WRONG_REASON", "insurer cited a waiting period, but no waiting period applies to this claim", source)]
    if line and ((code == "ROOM_RENT_CAP" and line["category"] != "room_rent")
                 or (code == "ICU_CAP" and line["category"] != "icu_rent")
                 or (code == "DUPLICATE" and not line["reason"].startswith("duplicate of row"))):
        return [_flag("WRONG_REASON", f"row {line['row']} does not qualify for {code}", source, row=line["row"])]
    if code == "NON_PAYABLE" and line and line["category"] != "non_payable":
        return [_flag("WRONG_REASON", f"row {line['row']} is classified as {line['category']} and requires a different basis", source)]
    if code == "PROPORTIONATE" and line and line["category"] in NO_PROP:
        rule = NO_PROP[line["category"]]
        return [_flag("PROPORTIONATE_NOT_ALLOWED", f"row {line['row']} ({line['category']}) may not be cut proportionately "
                      f"({rule}: {rights.rule_ref(rule)['summary']})", source, rule=rule)]
    if code == "PROPORTIONATE" and line and line["category"] != "room_rent" and claim.get("hospital_uniform_tariff"):
        return [_flag("PROPORTIONATE_NOT_ALLOWED", f"row {line['row']} ({line['category']}) may not be cut proportionately: the "
                      f"hospital does not bill by room category (REG-NO-PROP-UNIFORM: {rights.rule_ref('REG-NO-PROP-UNIFORM')['summary']})",
                      source, rule="REG-NO-PROP-UNIFORM")]
    if code.startswith("EXCLUSION:"):
        return _exclusion(code.split(":", 1)[1], claim, written_policy, source)
    if code == "OTHER":
        return [_flag("UNCLEAR_REASON", "the insurer gave no standard reason for this cut: ask the insurer to explain it", source)]
    return []


def compare(res: dict, st: dict, claim: dict, written: dict, written_policy: dict) -> dict:
    """Line-by-line comparison and reason checks. `res` is the (regulator-corrected) audit, `written` the as-written one."""
    flags, lines, claim_level, s = [], [], [], res["summary"]
    if st["decision"] == "rejected":
        src = " + ".join(st["source"])
        if s["payable"]["value"] > TOL:
            basis = "illustrative comparison" if "payable_as_written" in s else "policy audit"
            flags.append(_flag("WRONG_REJECTION", f"insurer rejected the claim, but the {basis} gives {s['payable']['value']:,.2f}", src))
        flags += _reason_flags(st["rejection_reason"], None, claim, written, written_policy, src)
    by_row = {r["bill_row"]: r for r in st["rows"] if r["bill_row"]}
    for l in res["lines"]:
        r = by_row.get(l["row"])
        if not r:
            continue
        over = round(l["admissible"] - r["paid"], 2)
        verdict = "agreed" if abs(over) <= TOL else "over_deducted" if over > 0 else "under_deducted"
        lines.append({"bill_row": l["row"], "description": l["description"], "category": l["category"], "billed": l["billed"],
                      "ours": l["admissible"], "insurer_paid": r["paid"], "insurer_deducted": r["deducted"], "over_deducted": max(over, 0.0),
                      "verdict": verdict, "reason_code": r["reason_code"], "insurer_clause": r["insurer_clause"],
                      "our_reason": l["reason"] or "allowed in full by the audit", "our_clause": l["clause"],
                      "source": f"{r['source']}; {l['source']}"})
        if over > TOL:
            flags.append(_flag("OVER_DEDUCTED", f"row {l['row']} ('{l['description']}'): insurer paid {r['paid']:,.2f}, audit allows "
                               f"{l['admissible']:,.2f} — over-deducted by {over:,.2f} (insurer: {r['reason_code'] or 'no code'})", r["source"],
                               row=l["row"], amount=over))
        if r["deducted"] > 0:
            for flag in _reason_flags(r["reason_code"], l, claim, written, written_policy, r["source"]):
                flags.append({**flag, "row": l["row"]})
    ours_claim = recon.claim_cuts(s)
    groups = {}
    for row in st["rows"]:
        if row["bill_row"] is None:
            groups.setdefault(row["reason_code"], []).append(row)
    for group in groups.values():
        r = {**group[0], "deducted": round(sum(item["deducted"] for item in group), 2),
             "source": ", ".join(item["source"] for item in group)}
        ours = ours_claim.get(r["reason_code"], 0.0)
        over = round(r["deducted"] - ours, 2)
        claim_level.append({"description": r["description"], "reason_code": r["reason_code"], "insurer_deducted": r["deducted"],
                            "ours": ours, "difference": over, "insurer_clause": r["insurer_clause"], "source": r["source"],
                            "verdict": "agreed" if abs(over) <= TOL else "over_deducted" if over > 0 else "under_deducted"})
        if over > TOL:
            flags.append(_flag("OVER_DEDUCTED", f"claim-level '{r['description']}' ({r['reason_code']}): insurer deducted {r['deducted']:,.2f}, "
                               f"policy allows {ours:,.2f} — over by {over:,.2f}", r["source"], amount=over))
        if r["deducted"] > 0 and r["reason_code"] not in ours_claim:
            flags += _reason_flags(r["reason_code"], None, claim, written, written_policy, r["source"])
    differences = (recon.money(l["ours"]) - recon.money(l["insurer_paid"]) for l in lines)
    taken = {code: recon.total(r["deducted"] for r in group) for code, group in groups.items()}
    return {"decision": st["decision"], "total_paid": st["total_paid"], "rejection_reason": st.get("rejection_reason", ""), "lines": lines,
            "reconciliation": recon.reconcile(s, differences, taken) if lines else None,
            "claim_level": claim_level, "over_deducted_total": round(sum(f.get("amount", 0) for f in flags if f["flag"] == "OVER_DEDUCTED"), 2),
            "flags": flags}


def make_pdf(rows: list[tuple], total_paid: float, decision: str, pdf_path, rejection_reason: str = "",
             insurer: str = "DemoCare Insurance Co. (fictional)") -> None:
    """rows: (bill_row or 'CLAIM', description, claimed, deducted, paid, reason_code, insurer_clause)."""
    pdf = FPDF(orientation="L")
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 13)
    pdf.cell(0, 9, f"{insurer} - Claim Settlement Letter", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=8)
    if rows:
        with pdf.table(col_widths=(16, 48, 24, 24, 24, 34, 100), text_align="LEFT") as t:
            t.row(["Bill Row", "Description", "Claimed", "Deducted", "Paid", "Reason Code", "Insurer Clause"])
            for br, desc, claimed, ded, paid, code, clause in rows:
                f = lambda x: "" if x in (None, "") else f"{float(x):.2f}"
                t.row([str(br), desc, f(claimed), f(ded), f(paid), code, clause])
    pdf.ln(4)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(0, 7, f"Total paid: {total_paid:.2f}", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 7, f"Decision: {decision}", new_x="LMARGIN", new_y="NEXT")
    if rejection_reason:
        pdf.cell(0, 7, f"Rejection reason: {rejection_reason}", new_x="LMARGIN", new_y="NEXT")
    pdf.output(str(pdf_path))
