"""Load a claim folder: claim.json + bill.csv (or bill.pdf awaiting extraction)."""
import codecs
import csv
import hashlib
import io
import json
import math
import re
from datetime import date, datetime
from pathlib import Path

from claimaudit.categories import categorise
from claimaudit.headers import is_summary_row, map_headers

CLAIM_FIELDS = (
    "claim_id", "policy_id", "patient_age", "sum_insured", "sum_insured_remaining", "policy_start_date",
    "admission_date", "discharge_date", "room_days", "icu_days", "procedure", "is_pre_existing",
    "bill_total_stated", "insurer_settled_amount", "documents_submitted",
)
CLAIM_MONEY = ("sum_insured", "sum_insured_remaining", "bill_total_stated", "insurer_settled_amount")
CLAIM_DATES = ("policy_start_date", "admission_date", "discharge_date")
CLAIM_NUMS = ("patient_age", "room_days", "icu_days")
EXTRACTION_RECORD = "bill.extracted.json"
EXTRACTED = "bill.extracted.csv"  # written by save_extracted_bill; bill.pdf stays the source of truth
PROCEDURES = ("cataract", "knee_replacement", "hernia", "other")
BOOLS = {"true": True, "yes": True, "1": True, "false": False, "no": False, "0": False}


MONEY = re.compile(
    r"(?:₹|rs\.?|inr)?\s*([+-]?(?:(?:\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})+,\d{3}|\d+)(?:\.\d+)?|\.\d+))"
    r"\s*(?:(lakhs?|lacs?|crores?|cr)\.?)?\s*(?:/-)?", re.I,
)


def parse_money(s) -> float | None:
    """Only remove currency markers and grouping separators in valid positions."""
    if isinstance(s, bool) or s is None:
        return None
    if isinstance(s, (int, float)):
        try:
            return float(s) if math.isfinite(s) else None
        except OverflowError:
            return None
    match = MONEY.fullmatch(str(s).strip())
    if not match:
        return None
    value = float(match[1].replace(",", ""))
    if match[2]:
        value = round(value * (1e7 if match[2].lower().startswith("cr") else 1e5), 2)
    return value if math.isfinite(value) else None


def parse_date(s) -> date | None:
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y",  # numeric dates are day-first (India)
                "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%d-%B-%Y", "%d/%b/%Y", "%d %b, %Y", "%d %B, %Y", "%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(str(s).strip(), fmt).date()
        except ValueError:
            pass
    return None


def _err(flag, detail, source):
    return {"flag": flag, "detail": detail, "source": source}


FACTS = "facts.json"  # facts a human confirmed in the chat (set by the approval-gated mark_accident tool)


def load_facts(case_dir) -> dict:
    p = Path(case_dir) / FACTS
    try:
        data = json.loads(_read_text(p)) if p.exists() else {}
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


DOC_IDS = ("claim_form", "discharge_summary", "final_bill", "payment_receipt", "investigation_reports", "pharmacy_bills", "id_proof")
DOC_ALIASES = {  # common ways a person writes a document name -> the policy's document id
    "hospital_bill": "final_bill", "final_hospital_bill": "final_bill", "bill": "final_bill", "final_bills": "final_bill",
    "receipt": "payment_receipt", "payment_receipts": "payment_receipt", "receipts": "payment_receipt",
    "investigation_report": "investigation_reports", "lab_reports": "investigation_reports", "lab_report": "investigation_reports",
    "test_reports": "investigation_reports", "diagnostic_reports": "investigation_reports",
    "pharmacy_bill": "pharmacy_bills", "medicine_bills": "pharmacy_bills", "pharmacy_receipts": "pharmacy_bills",
    "id": "id_proof", "id_card": "id_proof", "identity_proof": "id_proof", "photo_id": "id_proof", "kyc": "id_proof",
    "kyc_documents": "id_proof", "claim_forms": "claim_form", "discharge_summaries": "discharge_summary",
    "discharge_card": "discharge_summary", "discharge_report": "discharge_summary",
}


def doc_id(name) -> str:
    """'Discharge Summary', 'discharge-summary', 'Lab reports' -> the policy's id. Unknown names stay as written (normalised)."""
    k = re.sub(r"[^a-z0-9]+", "_", str(name).strip().lower()).strip("_")
    return k if k in DOC_IDS else DOC_ALIASES.get(k, k)


def procedure_id(v) -> str | None:
    """Exact procedure only ('Knee Replacement' -> knee_replacement). Free text such as 'cataract surgery' stops on
    purpose: a procedure decides a waiting period or sub-limit, so it is never guessed from words."""
    p = re.sub(r"[\s-]+", "_", str(v).strip().lower())
    return p if p in PROCEDURES else None


def _parse_bool(v):
    if isinstance(v, bool):
        return v
    return BOOLS.get(str(v).strip().lower())


def _unique_fields(pairs):
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise ValueError(f"duplicate field {key!r}")
        fields[key] = value
    return fields


def _load_claim(path: Path, errors: list) -> dict:
    try:
        raw = json.loads(_read_text(path), object_pairs_hook=_unique_fields)
    except (OSError, ValueError, RecursionError) as e:
        errors.append(_err("MISSING_FIELD", f"claim.json unreadable: {e}", "claim.json"))
        return {}
    if not isinstance(raw, dict):
        errors.append(_err("MISSING_FIELD", "claim.json must be a JSON object", "claim.json"))
        return {}
    claim = dict(raw)
    if "settlement" in raw and not isinstance(raw["settlement"], dict):
        errors.append(_err("SETTLEMENT_DECISION_INVALID", "The settlement must be a JSON object.", "claim.json:settlement"))
    for f in CLAIM_FIELDS:
        v = raw.get(f)
        if v is None or v == "":
            claim[f] = None
            errors.append(_err("MISSING_FIELD", f"claim.json field '{f}' missing", f"claim.json:{f}"))
            continue
        if f in CLAIM_NUMS and isinstance(v, str) and not re.fullmatch(r"[+-]?\d+(?:\.\d+)?", v.strip()):
            claim[f] = None  # ages and stay lengths are counts, not currency
        elif f in CLAIM_MONEY or f in CLAIM_NUMS:
            claim[f] = parse_money(v)
            if claim[f] is not None and claim[f] < 0:
                claim[f] = None
        elif f in CLAIM_DATES:
            claim[f] = parse_date(v)
        elif f == "is_pre_existing":
            claim[f] = _parse_bool(v)
        elif f == "procedure":
            claim[f] = procedure_id(v)
        elif f in ("claim_id", "policy_id"):
            claim[f] = v.strip() if isinstance(v, str) and v.strip() else None
            if f == "policy_id" and claim[f]:
                claim[f] = claim[f].lower()
        elif f == "documents_submitted":
            valid = isinstance(v, list) and all(isinstance(x, str) and x.strip() for x in v)
            claim[f] = [doc_id(x) for x in v] if valid else None
        if claim[f] is None:
            flag = "SETTLEMENT_TOTAL_MISMATCH" if f == "insurer_settled_amount" else "MISSING_FIELD"
            errors.append(_err(flag, f"claim.json field '{f}' invalid: {v!r}", f"claim.json:{f}"))
    diag = re.sub(r"[\s-]+", "_", str(raw.get("diagnosis", "other")).strip().lower())
    from claimaudit.rights import conditions
    if diag not in conditions():
        errors.append(_err("UNKNOWN_DIAGNOSIS", f"diagnosis {raw.get('diagnosis')!r} is not in policies/conditions.yaml", "claim.json:diagnosis"))
    claim["diagnosis"] = diag
    claim["is_accident"], claim["accident_source"] = None, ""  # None = not stated; only matters inside the initial wait
    if raw.get("is_accident") is not None:
        acc = _parse_bool(raw.get("is_accident"))
        if acc is None:
            errors.append(_err("MISSING_FIELD", f"claim.json field 'is_accident' invalid: {raw.get('is_accident')!r}", "claim.json:is_accident"))
        else:
            claim["is_accident"], claim["accident_source"] = acc, "claim.json:is_accident"
    claim["hospital_uniform_tariff"] = False  # the hospital charges the same rates whatever room is chosen
    if raw.get("hospital_uniform_tariff") is not None:
        u = _parse_bool(raw.get("hospital_uniform_tariff"))
        if u is None:
            errors.append(_err("MISSING_FIELD", f"claim.json field 'hospital_uniform_tariff' invalid: {raw.get('hospital_uniform_tariff')!r}",
                               "claim.json:hospital_uniform_tariff"))
        else:
            claim["hospital_uniform_tariff"] = u
    facts = load_facts(path.parent)
    if isinstance(facts.get("is_accident"), bool) and claim["is_accident"] is None:
        claim["is_accident"], claim["accident_source"] = facts["is_accident"], f"set by human ({FACTS})"
    adm, dis = claim.get("admission_date"), claim.get("discharge_date")
    if isinstance(adm, date) and isinstance(dis, date) and dis < adm:
        errors.append(_err("MISSING_FIELD", f"discharge_date {dis} is before admission_date {adm}", "claim.json:discharge_date"))
    return claim


def _read_text(path: Path) -> str:
    data = path.read_bytes()
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):  # UTF-16 (PowerShell 5.1 ">" default)
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")  # Excel "CSV" on Windows


def settlement_rows(path: Path, required: set[str]):
    """Reject ambiguous columns before constructing a dict can discard a value."""
    table = csv.reader(io.StringIO(_read_text(path)), strict=True)
    header = [re.sub(r"[\s-]+", "_", k.strip().lower()) for k in next(table, [])]
    named = [k for k in header if k]
    if len(set(named)) != len(named) or not required.issubset(header):
        raise csv.Error("missing or repeated settlement column names")
    for cells in table:
        if any(v.strip() for v in cells[len(header):]):
            raise csv.Error(f"extra cells on line {table.line_num}, check CSV quoting")
        if any(v.strip() for v in cells):
            yield {k: v.strip() for k, v in zip(header, cells) if k}


def qty_rate(qty, rate, amount) -> dict:
    """Real bills often show only an amount: blank qty -> 1; blank rate -> amount / qty (RUBRIC §1)."""
    q, r, a = parse_money(qty), parse_money(rate), parse_money(amount)
    if a is not None:
        if q is None and not str(qty or "").strip():
            q = 1.0
        if r is None and not str(rate or "").strip() and q:
            # Premature rounding can invent a mismatch for large quantities.
            inferred = a / q
            r = inferred if math.isfinite(inferred) else None
    return {"qty": q, "rate": r, "amount": a}


def load_bill_rows(path: Path, errors: list, *, text: str | None = None) -> list[dict]:
    """Rows are numbered by position (1 = first data row), so a copied 'row' value can never collide."""
    rows = []
    try:
        table = list(csv.reader(io.StringIO(_read_text(path) if text is None else text), strict=True))
    except (csv.Error, UnicodeError, OSError) as exc:
        errors.append(_err("MISSING_FIELD", f"Unreadable bill table: {exc}", path.name))
        return []
    first = next((i for i, cells in enumerate(table) if any(x.strip() for x in cells)), len(table))
    table = table[first:]
    if not table:
        return rows
    try:
        cols = map_headers(table[0], check_duplicates=True)
    except ValueError as exc:
        errors.append(_err("MISSING_FIELD", str(exc), path.name))
        return rows
    if "description" not in cols or "amount" not in cols:
        errors.append(_err("MISSING_FIELD", f"{path.name}: bill columns not recognised (saw {', '.join(h for h in table[0] if h)})", path.name))
        return rows
    from claimaudit.security import MAX_ROWS
    for cells in table[1:]:
        if len(rows) > MAX_ROWS:
            break
        if len(cells) > len(table[0]) and any(x.strip() for x in cells[len(table[0]):]):
            errors.append(_err("MISSING_FIELD", f"row {len(rows)+1}: extra cells, check CSV quoting", path.name))
        r = {c: (cells[i].strip() if i < len(cells) else "") for c, i in cols.items()}
        if not any(r.get(k) for k in ("date", "description", "qty", "rate", "amount")):
            continue  # blank / Excel padding row
        if is_summary_row(r.get("description", ""), r.get("date", ""), parse_money(r.get("amount")),
                          sum(x["amount"] or 0 for x in rows)):
            continue  # a "Total" / "Grand Total" line (or an unlabelled running total) typed into the bill table
        n = len(rows) + 1
        # Only a verified PDF extraction carries its own page citations.
        src = r.get("source") if path.name == EXTRACTED and text is not None else None
        src = src or f"{path.name} row {n}"
        row = {"row": n, "description": " ".join(r.get("description", "").split()), "source": src,
               "date": parse_date(r.get("date")), **qty_rate(r.get("qty"), r.get("rate"), r.get("amount"))}
        for k in ("description", "date", "qty", "rate", "amount"):
            if row[k] in (None, ""):
                errors.append(_err("MISSING_FIELD", f"row {n}: '{k}' missing or invalid", src))
        row["category"] = categorise(row["description"], r.get("category"))
        given = (r.get("category") or "").strip()
        if row["category"] is not None and given and categorise("", given) is None:
            row["category_source"] = f"keyword table (the bill's category '{given}' is not one of the 12)"
        if row["category"] is None:
            errors.append({**_err("UNCATEGORISED", f"row {n}: cannot categorise '{row['description']}'"
                               + (f" (category '{r['category']}' not valid)" if r.get("category") else ""), src), "row": n})
        rows.append(row)
    return rows


def verified_extraction(case_dir: Path) -> str | None:
    """Return the exact CSV bytes reviewed for this PDF, decoded only after both checks pass."""
    from claimaudit.security import file_too_large

    pdf, csv_path, record = (case_dir / n for n in ("bill.pdf", EXTRACTED, EXTRACTION_RECORD))
    try:
        if any(file_too_large(p) for p in (pdf, csv_path, record)):
            return None
        expected = json.loads(record.read_text(encoding="utf-8"))
        rows = csv_path.read_bytes()
        if expected == {"pdf": hashlib.sha256(pdf.read_bytes()).hexdigest(), "csv": hashlib.sha256(rows).hexdigest()}:
            return rows.decode("utf-8")
    except (ValueError, OSError, RecursionError):
        pass
    return None


def load_case(case_dir: Path) -> dict:
    case_dir = Path(case_dir)
    errors: list = []
    csv_path, pdf_path, ext_path = case_dir / "bill.csv", case_dir / "bill.pdf", case_dir / EXTRACTED
    rows, bill_source = [], None
    from claimaudit.security import MAX_ROWS, file_too_large
    big = [m for m in (file_too_large(case_dir / f) for f in ("claim.json", "bill.csv", "bill.pdf", "settlement.csv", "settlement.pdf")) if m]
    if big:
        return {"claim": {}, "rows": [], "bill_source": None,
                "errors": errors + [_err("FILE_TOO_LARGE", m, m.split(" ", 1)[0]) for m in big]}
    claim = _load_claim(case_dir / "claim.json", errors)
    if csv_path.exists():
        bill_source = "csv"
        rows = load_bill_rows(csv_path, errors)
    elif pdf_path.exists():
        bill_source = "pdf"
        reviewed = verified_extraction(case_dir)
        if reviewed is not None:
            rows = load_bill_rows(ext_path, errors, text=reviewed)
        else:
            errors.append(_err("NEEDS_EXTRACTION", "bill.pdf must be extracted (read_bill_pdf → save_extracted_bill)", "bill.pdf"))
    else:
        errors.append(_err("MISSING_FIELD", "no bill.csv or bill.pdf in case folder", "case folder"))
    if len(rows) > MAX_ROWS:
        errors.append(_err("TOO_MANY_ROWS", f"the bill has at least {len(rows)} rows; the limit is {MAX_ROWS}", bill_source and f"bill.{bill_source}" or "bill"))
    if rows:
        from claimaudit.overrides import apply_overrides  # local import: overrides imports policy, which loader must not cycle on
        apply_overrides(rows, case_dir, errors)
    return {"claim": claim, "rows": rows, "errors": errors, "bill_source": bill_source}
