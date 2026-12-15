"""Insurer settlement letter (deduction sheet): load it and rebut it line by line against the audit.

Input: settlement.csv  (bill_row,description,amount_deducted,reason)  or
       settlement.pdf  (table Bill Row | Description | Deducted | Reason, then "Amount Paid: <x>").
bill_row blank/0 = claim-level deduction (co-pay / sub-limit / sum insured, matched by keywords in reason).
"""
import csv
import re
from pathlib import Path

import pdfplumber
from fpdf import FPDF

from claimaudit import reconciliation as recon
from claimaudit.loader import parse_money, settlement_rows

TOL = 1.0
NEVER_REDUCED = {"pharmacy", "consumables", "implants", "diagnostics"}
PAID_RE = re.compile(r"amount\s+paid\s*:?\s*(?:₹|rs\.?|inr)?\s*([+-]?[\d,]+(?:\.\d+)?)", re.I)


CLAIM_LEVEL_ROW = re.compile(r"\s*(?:0|-|—|n/?a|claim)?\s*", re.I)
ROW = re.compile(r"\s*(?:row\s*#?\s*)?(\d+)\s*", re.I)


def _row_no(v):
    """int bill row, None for a claim-level line, or False when the value is ambiguous ("Rows 3-5", "-5", "3, 4")."""
    t = str(v or "")
    if CLAIM_LEVEL_ROW.fullmatch(t):
        return None
    m = ROW.fullmatch(t)
    if not m or len(m[1]) > 10:
        return False
    return int(m[1]) or False


def _line(i, bill_row, desc, amount, reason, source):
    return {"bill_row": _row_no(bill_row), "description": " ".join(str(desc or "").split()),
            "amount": parse_money(amount), "reason": " ".join(str(reason or "").split()), "source": source, "line": i}


def _read_pdf(path: Path) -> tuple[list, float | None, list]:
    lines, text, errors, idx, ncols = [], [], [], None, None
    try:
        pdf = pdfplumber.open(path)
    except Exception as e:
        return [], None, [{"flag": "SETTLEMENT_INVALID", "detail": f"unreadable settlement.pdf: {e}", "source": "settlement.pdf"}]
    with pdf:
        for p_no, page in enumerate(pdf.pages, 1):
            text.append(page.extract_text() or "")
            for table in page.extract_tables():
                header = [(c or "").strip().lower() for c in table[0]]
                if any("row" in h for h in header) and any("deduct" in h for h in header):
                    idx = {k: next(i for i, h in enumerate(header) if key in h)
                           for k, key in (("row", "row"), ("desc", "desc"), ("amt", "deduct"), ("reason", "reason"))
                           if any(key in h for h in header)}
                    ncols, body = len(header), table[1:]
                elif idx is not None and len(header) == ncols:
                    body = table
                else:
                    continue
                for cells in body:
                    if not any(cells):
                        continue
                    g = lambda k: cells[idx[k]] if k in idx else None
                    lines.append(_line(len(lines) + 1, g("row"), g("desc"), g("amt"), g("reason"),
                                       f"settlement.pdf p.{p_no} row {len(lines) + 1}"))
    paid = PAID_RE.findall("\n".join(text))
    payments = {parse_money(value) for value in paid}
    if len(payments) > 1 or None in payments:
        errors.append({"flag": "SETTLEMENT_INVALID", "detail": "Conflicting or invalid payments", "source": "settlement.pdf"})
    return lines, payments.pop() if len(payments) == 1 else None, errors


def load_settlement(case_dir) -> dict | None:
    d = Path(case_dir)
    if (d / "settlement.csv").exists():
        lines, paid, errors = [], None, []
        try:
            for r in settlement_rows(d / "settlement.csv", {"bill_row", "amount_deducted"}):
                lines.append(_line(len(lines) + 1, r.get("bill_row"), r.get("description"), r.get("amount_deducted"),
                                   r.get("reason"), f"settlement.csv line {len(lines) + 1}"))
        except (csv.Error, OSError, UnicodeError) as exc:
            errors.append({"flag": "SETTLEMENT_INVALID", "detail": str(exc), "source": "settlement.csv"})
    elif (d / "settlement.pdf").exists():
        try:
            lines, paid, errors = _read_pdf(d / "settlement.pdf")
        except Exception as exc:
            lines, paid = [], None
            errors = [{"flag": "SETTLEMENT_INVALID", "detail": str(exc), "source": "settlement.pdf"}]
        if paid is not None and paid < 0:
            errors.append({"flag": "SETTLEMENT_INVALID", "detail": "negative payment", "source": "settlement.pdf"})
    else:
        return None
    for l in lines:  # invalid lines are flagged and left out of the rebuttal (amount=None)
        if l["bill_row"] is False:
            errors.append({"flag": "SETTLEMENT_INVALID", "detail": f"bill row is not a single row number on {l['source']}", "source": l["source"]})
            l["bill_row"], l["amount"] = None, None
        elif l["amount"] is None:
            errors.append({"flag": "SETTLEMENT_INVALID", "detail": f"deduction amount missing/invalid on {l['source']}", "source": l["source"]})
        elif l["amount"] < 0:
            errors.append({"flag": "SETTLEMENT_INVALID", "detail": f"negative deduction on {l['source']}", "source": l["source"]})
            l["amount"] = None
    return {"lines": lines, "amount_paid": paid, "errors": errors}


def _claim_code(reason: str) -> str:
    if re.search(r"co-?\s?pay", reason, re.I):
        return "COPAY"
    if re.search(r"sub-?\s?limit", reason, re.I):
        return "SUBLIMIT"
    if "sum insured" in reason.lower():
        return "SI_CAP"
    return "OTHER"


def _our_reason(line: dict, policy_clause: str) -> tuple[str, str]:
    if line["deduction"] > TOL:
        return line["reason"], line["clause"]
    if line["category"] in NEVER_REDUCED:
        return (f"The audit allows this {line['category']} charge in full. The policy exempts it from proportionate deductions.",
                policy_clause)
    if line["category"] == "non_payable":
        return line["reason"] or "non-payable item", line["clause"]
    return "payable in full under the policy", line["clause"]


def _verdict(diff: float) -> str:
    return "agreed" if abs(diff) <= TOL else "over_deducted" if diff > 0 else "under_deducted"


def rebut(res: dict, settlement: dict, claim: dict, policy: dict) -> dict:
    flags = list(settlement["errors"])
    by_row = {l["row"]: l for l in res["lines"]}
    out, matched_rows = [], set()
    per_row: dict[int, list] = {}
    for l in settlement["lines"]:
        if l["amount"] is not None and l["bill_row"] is not None:
            per_row.setdefault(l["bill_row"], []).append(l)
    for row, ls in per_row.items():  # several insurer lines for one bill row are summed
        insurer = round(sum(x["amount"] for x in ls), 2)
        src = "; ".join(x["source"] for x in ls)
        reason = " / ".join(x["reason"] for x in ls if x["reason"])
        ours_line = by_row.get(row)
        if not ours_line:
            out.append({"bill_row": row, "description": ls[0]["description"], "insurer": insurer, "ours": None, "diff": insurer,
                        "verdict": "unknown_row", "insurer_reason": reason, "our_reason": "no such row in the hospital bill",
                        "clause": "", "source": src})
            flags.append({"flag": "UNKNOWN_ROW", "detail": f"letter deducts from bill row {row}, which does not exist", "source": src})
            continue
        matched_rows.add(row)
        ours = ours_line["deduction"]
        why, clause = _our_reason(ours_line, policy["proportionate_clause"])
        out.append({"bill_row": row, "description": ours_line["description"], "insurer": insurer, "ours": ours,
                    "diff": round(insurer - ours, 2), "verdict": _verdict(insurer - ours), "insurer_reason": reason,
                    "our_reason": why, "clause": clause, "source": f"{src}; {ours_line['source']}"})
    cuts = recon.claim_cuts(res["summary"])
    names = {"COPAY": "co-pay", "SUBLIMIT": "sub-limit", "SI_CAP": "sum insured cap"}
    groups, taken = {}, {}
    for l in settlement["lines"]:
        if l["amount"] is None or l["bill_row"] is not None:
            continue
        code = _claim_code(l["reason"] + " " + l["description"])
        # Keep unrelated unexplained charges separate. Each policy cut applies only once.
        groups.setdefault((code, l["source"] if code == "OTHER" else ""), []).append(l)
        taken[code] = taken.get(code, 0) + recon.money(l["amount"])
    for (code, _), group in groups.items():
        kind, ours = names.get(code), cuts.get(code, 0)
        l = {k: " / ".join(item[k] for item in group) for k in ("description", "reason", "source")}
        l["amount"] = float(recon.total(item["amount"] for item in group))
        if kind is None:
            flags.append({"flag": "UNMATCHED_CLAIM_LEVEL", "detail": f"claim-level deduction '{l['description']}' ({l['reason']}) has no basis in the policy",
                          "source": l["source"]})
        diff = round(l["amount"] - ours, 2)
        out.append({"bill_row": None, "description": l["description"], "insurer": l["amount"], "ours": ours, "diff": diff,
                    "verdict": _verdict(diff) if kind else ("agreed" if abs(diff) <= TOL else "over_deducted"),
                    "insurer_reason": l["reason"], "our_reason": kind or "no matching policy deduction",
                    "clause": res["summary"]["copay_pct"]["source"] if kind == "co-pay" else (res["summary"]["sublimit_applied"]["source"] if kind == "sub-limit" else ""),
                    "source": l["source"]})
    not_by_insurer = [l["row"] for l in res["lines"] if l["deduction"] > TOL and l["row"] not in matched_rows]

    total = claim.get("bill_total_stated") or res["summary"]["billed"]["value"]
    stated_cuts = recon.total(l["amount"] for l in settlement["lines"] if l["amount"] is not None)
    implied = recon.money(total) - stated_cuts
    paid = claim["insurer_settled_amount"]
    if recon.outside_tolerance(implied, paid):
        flags.append({"flag": "LETTER_INCONSISTENT", "detail": f"bill {total:,.2f} − letter deductions {stated_cuts:,.2f} = {implied:,.2f}, "
                      f"but insurer paid {paid:,.2f}", "source": "settlement letter totals vs claim.json:insurer_settled_amount"})
    if settlement["amount_paid"] is not None and recon.outside_tolerance(settlement["amount_paid"], paid):
        flags.append({"flag": "PAID_MISMATCH", "detail": f"letter says Amount Paid {settlement['amount_paid']:,.2f}, claim.json says {paid:,.2f} (claim.json used)",
                      "source": "settlement.pdf Amount Paid"})
    disputed = round(sum(l["diff"] for l in out if l["verdict"] in ("over_deducted", "unknown_row")), 2)
    # The original sheet may omit rows, include unknown rows or disagree with the payment.
    s = res["summary"]
    differences = [recon.total(x["amount"] for x in per_row.get(row, [])) - recon.money(by_row.get(row, {}).get("deduction", 0))
                   for row in by_row.keys() | per_row.keys()]
    taken["PAYMENT"] = recon.money(s["billed"]["value"]) - stated_cuts - recon.money(paid)
    return {"lines": out, "not_deducted_by_insurer": not_by_insurer, "disputed_total": disputed, "flags": flags,
            "listed_deductions": float(stated_cuts), "implied_payment": float(implied), "letter_paid": settlement["amount_paid"],
            "reconciliation": recon.reconcile(s, differences, taken)}


def make_settlement_pdf(lines, amount_paid, pdf_path, insurer: str = "DemoCare Insurance Co. (fictional)") -> None:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 13)
    pdf.cell(0, 9, f"{insurer} - Claim Settlement Letter", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=9)
    pdf.cell(0, 6, "Deductions applied to your claim:", new_x="LMARGIN", new_y="NEXT")
    with pdf.table(col_widths=(18, 60, 28, 84), text_align="LEFT") as t:
        t.row(["Bill Row", "Description", "Deducted", "Reason"])
        for row, desc, amt, reason in lines:
            t.row([str(row) if row else "-", desc, f"{float(amt):.2f}", reason])
    pdf.ln(4)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(0, 8, f"Amount Paid: {amount_paid:.2f}", new_x="LMARGIN", new_y="NEXT")
    pdf.output(str(pdf_path))
