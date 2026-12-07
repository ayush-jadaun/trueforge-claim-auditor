"""Load a claim folder: claim.json + bill.csv (or bill.pdf awaiting extraction)."""
import codecs
import csv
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
EXTRACTED = "bill.extracted.csv"  # written by save_extracted_bill; bill.pdf stays the source of truth
PROCEDURES = ("cataract", "knee_replacement", "hernia", "other")
BOOLS = {"true": True, "yes": True, "1": True, "false": False, "no": False, "0": False}


def parse_money(s) -> float | None:
    if isinstance(s, (int, float)) and not isinstance(s, bool):
        return float(s) if math.isfinite(s) else None
    t = re.sub(r"[₹,\s]|INR|Rs\.?|/-$", "", str(s or "").strip(), flags=re.I)
    try:
        v = float(t)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def parse_date(s) -> date | None:
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(str(s).strip(), fmt).date()
        except ValueError:
            pass
    return None


def _err(flag, detail, source):
    return {"flag": flag, "detail": detail, "source": source}


def _parse_bool(v):
    if isinstance(v, bool):
        return v
    return BOOLS.get(str(v).strip().lower())


def _load_claim(path: Path, errors: list) -> dict:
    try:
        raw = json.loads(_read_text(path))
    except (OSError, json.JSONDecodeError) as e:
        errors.append(_err("MISSING_FIELD", f"claim.json unreadable: {e}", "claim.json"))
        return {}
    if not isinstance(raw, dict):
        errors.append(_err("MISSING_FIELD", "claim.json must be a JSON object", "claim.json"))
        return {}
    claim = dict(raw)
    for f in CLAIM_FIELDS:
        v = raw.get(f)
        if v is None or v == "":
            errors.append(_err("MISSING_FIELD", f"claim.json field '{f}' missing", f"claim.json:{f}"))
            continue
        if f in CLAIM_MONEY or f in CLAIM_NUMS:
            claim[f] = parse_money(v)
            if claim[f] is not None and claim[f] < 0:
                claim[f] = None
        elif f in CLAIM_DATES:
            claim[f] = parse_date(v)
        elif f == "is_pre_existing":
            claim[f] = _parse_bool(v)
        elif f == "procedure":
            p = re.sub(r"[\s-]+", "_", str(v).strip().lower())
            claim[f] = p if p in PROCEDURES else None
        elif f == "documents_submitted":
            claim[f] = [str(x).strip().lower() for x in v] if isinstance(v, list) else None
        if claim[f] is None:
            errors.append(_err("MISSING_FIELD", f"claim.json field '{f}' invalid: {v!r}", f"claim.json:{f}"))
    diag = re.sub(r"[\s-]+", "_", str(raw.get("diagnosis") or "other").strip().lower())
    from claimaudit.rights import conditions
    if diag not in conditions():
        errors.append(_err("UNKNOWN_DIAGNOSIS", f"diagnosis {raw.get('diagnosis')!r} is not in policies/conditions.yaml", "claim.json:diagnosis"))
    claim["diagnosis"] = diag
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


def qty_rate(qty, rate, amount) -> dict:
    """Real bills often show only an amount: blank qty -> 1; blank rate -> amount / qty (RUBRIC §1)."""
    q, r, a = parse_money(qty), parse_money(rate), parse_money(amount)
    if a is not None:
        if q is None and not str(qty or "").strip():
            q = 1.0
        if r is None and not str(rate or "").strip() and q:
            r = round(a / q, 2)
    return {"qty": q, "rate": r, "amount": a}


def load_bill_rows(path: Path, errors: list) -> list[dict]:
    """Rows are numbered by position (1 = first data row), so a copied 'row' value can never collide."""
    rows = []
    table = list(csv.reader(io.StringIO(_read_text(path))))
    if not table:
        return rows
    cols = map_headers(table[0])  # "Particulars", "Amount (Rs.)", "Units", "Sl. No." ... -> canonical names
    if "description" not in cols or "amount" not in cols:
        errors.append(_err("MISSING_FIELD", f"{path.name}: bill columns not recognised (saw {', '.join(h for h in table[0] if h)})", path.name))
        return rows
    for cells in table[1:]:
        r = {c: (cells[i].strip() if i < len(cells) else "") for c, i in cols.items()}
        if not any(r.get(k) for k in ("date", "description", "qty", "rate", "amount")):
            continue  # blank / Excel padding row
        if is_summary_row(r.get("description", ""), r.get("date", ""), parse_money(r.get("amount")),
                          sum(x["amount"] or 0 for x in rows)):
            continue  # a "Total" / "Grand Total" line (or an unlabelled running total) typed into the bill table
        n = len(rows) + 1
        src = r.get("source") or f"{path.name} row {n}"
        row = {"row": n, "description": " ".join(r.get("description", "").split()), "source": src,
               "date": parse_date(r.get("date")), **qty_rate(r.get("qty"), r.get("rate"), r.get("amount"))}
        for k in ("description", "date", "qty", "rate", "amount"):
            if row[k] in (None, ""):
                errors.append(_err("MISSING_FIELD", f"row {n}: '{k}' missing or invalid", src))
        row["category"] = categorise(row["description"], r.get("category"))
        if row["category"] is None:
            errors.append({**_err("UNCATEGORISED", f"row {n}: cannot categorise '{row['description']}'"
                               + (f" (category '{r['category']}' not valid)" if r.get("category") else ""), src), "row": n})
        rows.append(row)
    return rows


def load_case(case_dir: Path) -> dict:
    case_dir = Path(case_dir)
    errors: list = []
    claim = _load_claim(case_dir / "claim.json", errors)
    csv_path, pdf_path, ext_path = case_dir / "bill.csv", case_dir / "bill.pdf", case_dir / EXTRACTED
    rows, bill_source = [], None
    from claimaudit.security import MAX_ROWS, file_too_large
    big = [m for m in (file_too_large(case_dir / f) for f in ("claim.json", "bill.csv", "bill.pdf", "settlement.csv", "settlement.pdf")) if m]
    if big:
        return {"claim": claim, "rows": [], "bill_source": None,
                "errors": errors + [_err("FILE_TOO_LARGE", m, m.split(" ", 1)[0]) for m in big]}
    if csv_path.exists():
        bill_source = "csv"
        rows = load_bill_rows(csv_path, errors)
    elif pdf_path.exists():
        bill_source = "pdf"
        if ext_path.exists() and ext_path.stat().st_mtime >= pdf_path.stat().st_mtime:
            rows = load_bill_rows(ext_path, errors)
        else:
            errors.append(_err("NEEDS_EXTRACTION", "bill.pdf must be extracted (read_bill_pdf → save_extracted_bill)", "bill.pdf"))
    else:
        errors.append(_err("MISSING_FIELD", "no bill.csv or bill.pdf in case folder", "case folder"))
    if len(rows) > MAX_ROWS:
        errors.append(_err("TOO_MANY_ROWS", f"the bill has {len(rows)} rows; the limit is {MAX_ROWS}", bill_source and f"bill.{bill_source}" or "bill"))
    if rows:
        from claimaudit.overrides import apply_overrides  # local import: overrides imports policy, which loader must not cycle on
        apply_overrides(rows, case_dir, errors)
    return {"claim": claim, "rows": rows, "errors": errors, "bill_source": bill_source}
