"""Map real-world bill column headers ("Particulars", "Amount (Rs.)", "Units", "Sl. No.") to our canonical names,
and attach a one-line "how to fix" to every stop flag."""
import re

SYNONYMS = {
    "description": ["description", "particulars", "particular", "item", "items", "item description", "service", "services",
                    "service description", "details", "narration", "test name", "treatment"],
    "qty": ["qty", "quantity", "units", "no of units", "nos", "days", "count"],  # not "unit": often a unit of measure (Nos, ml)
    "rate": ["rate", "unit price", "price", "unit rate", "rate per unit", "unit cost", "tariff", "mrp"],
    "date": ["date", "service date", "bill date", "date of service", "txn date", "transaction date"],  # ranked below
    "category": ["category", "head", "bill head", "type"],
    "row": ["row", "sl no", "s no", "sno", "sr no", "serial no", "no", "line", "line no", "#"],
    "source": ["source"],
}
# Amount: when several columns qualify, the more final one wins (net/total over gross)
AMOUNT_PRIORITY = ["net amount", "total amount", "amount payable", "line total", "net", "total", "amount", "value", "gross amount", "gross"]
# Date: the date the service was given decides duplicates and the covered window, not the date the bill was printed
DATE_PRIORITY = ["service date", "date of service", "date", "txn date", "transaction date", "bill date"]
PRIORITY = {"amount": AMOUNT_PRIORITY, "date": DATE_PRIORITY,
            "rate": SYNONYMS["rate"], "category": SYNONYMS["category"]}
NOISE = re.compile(r"\b(rs|inr|rupees|in)\b|₹")


def _norm(h: str) -> str:
    h = NOISE.sub(" ", str(h or "").lower())
    h = re.sub(r"[^a-z0-9#]+", " ", h)
    return " ".join(h.split())


def canonical(header: str) -> str | None:
    n = _norm(header)
    if n in AMOUNT_PRIORITY:
        return "amount"
    return next((canon for canon, names in SYNONYMS.items() if n in names), None)


def map_headers(headers: list[str], *, check_duplicates=False) -> dict[str, int]:
    out: dict[str, int] = {}
    best = {}
    for i, h in enumerate(headers):
        n, c = _norm(h), canonical(h)
        # MRP is only a fallback when the bill has no charged-rate column.
        ranking = PRIORITY.get(c)
        if ranking:
            rank = ranking.index(n)
            if c not in best or rank < best[c][0]:
                best[c] = (rank, i)
        elif c and c not in out:
            out[c] = i
    out.update({c: i for c, (_, i) in best.items()})
    if check_duplicates:
        labels = [_norm(h) for h in headers]
        for field, index in out.items():
            if field not in ("row", "source") and labels.count(labels[index]) > 1:
                raise ValueError(f"Repeated {field} column. Keep a single '{headers[index]}' column.")
    return out


def fix_for(flag: dict) -> str:
    f, d = flag["flag"], flag.get("detail", "")
    if f == "MISSING_FIELD":
        if d.startswith("Repeated "):
            return d
        if "columns not recognised" in d:
            return ("Name the bill columns with accepted headers: a description column (Description / Particulars / Item / Service) "
                    "and an amount column (Amount / Net Amount / Total); optional Date, Qty, Rate, Category (RUBRIC.md §1).")
        if "no bill" in d:
            return "Add bill.csv or bill.pdf to the case folder."
        if "room_days" in d or "icu_days" in d:
            return "Set room_days / icu_days in claim.json to the number of days billed for room / ICU."
        if "discharge_date" in d:
            return "Check admission_date and discharge_date in claim.json (discharge cannot be before admission)."
        if "claim.json" in d:
            return "Fill in that claim.json field with a valid value (see RUBRIC.md §1)."
        if "Total" in d or "total" in d:
            return "Add a line 'Total: <amount>' under the bill table."
        return "Fill in the missing value on that bill row (date, description and amount are required)."
    return {
        "STAY_MISMATCH": "Check billed quantities and room and ICU days against admission and discharge.",
        "OUTSIDE_COVERAGE": "Confirm policy start and admission dates before proceeding.",
        "ACCIDENT_UNCONFIRMED": "Confirm whether the admission followed an accident.",
        "INVALID_COVER": "Check that remaining cover is between zero and the total sum insured.",
        "INVALID_DEMOGRAPHICS": "Confirm age in completed years (0 to 125) and whole room and ICU days.",
        "UNCATEGORISED": "Add a Category column (room_rent, pharmacy, ...) or use a description with a keyword from RUBRIC.md §1 — or pick the category when the agent asks.",
        "TOTAL_MISMATCH": "Make the bill total (claim.json bill_total_stated or the PDF 'Total:' line) equal the sum of the amount column, or correct the wrong row.",
        "LINE_MISMATCH": "Make amount = qty × rate on that row (or leave qty and rate blank if only the amount is known). For a discount or credit line, subtract it from the charge it belongs to instead of listing it as a negative row.",
        "UNKNOWN_POLICY": "Use policy_id basic, plus or senior — or import the policy wording first (Import policy <file>.pdf).",
        "NEEDS_EXTRACTION": "Ask the agent to audit the claim: it extracts the PDF bill first (you approve the extracted rows).",
        "FILE_TOO_LARGE": "Use a smaller file (bill.csv up to 2 MB, PDFs up to 10 MB, claim.json up to 200 KB).",
        "TOO_MANY_ROWS": "Split the bill: a case may have at most 300 bill rows.",
        "UNKNOWN_DIAGNOSIS": "Use a diagnosis id from policies/conditions.yaml (or leave it out: the default is 'other').",
        "SETTLEMENT_ROW_MISMATCH": "List every bill row exactly once in the settlement letter (bill_row = the row number by position, or CLAIM).",
        "SETTLEMENT_LINE_MISMATCH": "On each letter row: claimed must equal the bill row amount, and claimed = deducted + paid.",
        "SETTLEMENT_TOTAL_MISMATCH": "Make the letter's total paid equal the sum of 'paid' minus claim-level deductions (and equal claim.json insurer_settled_amount if both are given).",
        "UNKNOWN_REASON_CODE": "Use a reason code from policies/reason_codes.yaml (EXCLUSION:<id> with an id from conditions.yaml).",
        "SETTLEMENT_DECISION_INVALID": "Set decision to settled, partly_settled or rejected; a rejection needs a rejection_reason code.",
        "BAD_OVERRIDE": "Remove that entry from overrides.json; only rows the keyword table could not categorise can be given a category.",
    }.get(f, "")


def add_fixes(flags: list[dict]) -> list[dict]:
    for fl in flags:
        fx = fix_for(fl)
        if fx and not fl.get("fix"):
            fl["fix"] = fx
    return flags


SUMMARY = re.compile(r"^(?:sub[ -]?)?(?:grand )?total(?: amount)?|net (?:payable|amount)|amount payable|bill amount|balance(?: due| payable)?"
                     r"|(?:less:? )?(?:advance|deposit)(?: paid| received| amount| deposited)?$")


def is_summary_row(description: str, date_text: str, amount=None, running_total: float | None = None) -> bool:
    """A total line inside the bill table, not a bill item: no date AND either a total label ("Total", "Net Payable"...)
    or no description with an amount equal to the sum of the rows above it (an unlabelled total). Any other dateless
    line is kept, so it is flagged by row number (e.g. a bare test code) instead of silently disappearing."""
    if (date_text or "").strip():
        return False
    # Header normalisation strips scripts and currency words; neither makes an item blank.
    d = " ".join(re.sub(r"[^\w]+|_", " ", description or "").lower().split())
    if d and SUMMARY.fullmatch(d):
        return True
    if not (description or "").strip():
        return (amount is not None and running_total is not None
                and round(amount, 2) == round(running_total, 2))
    return False
