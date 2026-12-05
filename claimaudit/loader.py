"""Load a claim folder: claim.json + bill.csv (or bill.pdf awaiting extraction)."""
import csv
import json
import re
from datetime import date, datetime
from pathlib import Path

from claimaudit.categories import categorise

CLAIM_FIELDS = (
    "claim_id", "policy_id", "patient_age", "sum_insured", "sum_insured_remaining", "policy_start_date",
    "admission_date", "discharge_date", "room_days", "icu_days", "procedure", "is_pre_existing",
    "bill_total_stated", "insurer_settled_amount", "documents_submitted",
)
CLAIM_MONEY = ("sum_insured", "sum_insured_remaining", "bill_total_stated", "insurer_settled_amount")
CLAIM_DATES = ("policy_start_date", "admission_date", "discharge_date")
CLAIM_NUMS = ("patient_age", "room_days", "icu_days")


def parse_money(s) -> float | None:
    if isinstance(s, (int, float)) and not isinstance(s, bool):
        return float(s)
    t = re.sub(r"[₹,\s]|INR|Rs\.?", "", str(s or ""), flags=re.I)
    try:
        return float(t)
    except ValueError:
        return None


def parse_date(s) -> date | None:
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(str(s).strip(), fmt).date()
        except ValueError:
            pass
    return None


def _err(flag, detail, source):
    return {"flag": flag, "detail": detail, "source": source}


def _load_claim(path: Path, errors: list) -> dict:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        errors.append(_err("MISSING_FIELD", f"claim.json unreadable: {e}", "claim.json"))
        return {}
    claim = dict(raw)
    for f in CLAIM_FIELDS:
        v = raw.get(f)
        if v is None or v == "":
            errors.append(_err("MISSING_FIELD", f"claim.json field '{f}' missing", f"claim.json:{f}"))
            continue
        if f in CLAIM_MONEY or f in CLAIM_NUMS:
            claim[f] = parse_money(v)
        elif f in CLAIM_DATES:
            claim[f] = parse_date(v)
        if claim[f] is None:
            errors.append(_err("MISSING_FIELD", f"claim.json field '{f}' invalid: {v!r}", f"claim.json:{f}"))
    return claim


def load_bill_rows(path: Path, errors: list) -> list[dict]:
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for i, r in enumerate(csv.DictReader(f), 1):
            r = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items()}
            n = int(parse_money(r.get("row")) or i)
            src = r.get("source") or f"bill.csv row {n}"
            row = {"row": n, "description": r.get("description", ""), "source": src,
                   "date": parse_date(r.get("date")), "qty": parse_money(r.get("qty")),
                   "rate": parse_money(r.get("rate")), "amount": parse_money(r.get("amount"))}
            for k in ("description", "date", "qty", "rate", "amount"):
                if row[k] in (None, ""):
                    errors.append(_err("MISSING_FIELD", f"row {n}: '{k}' missing or invalid", src))
            row["category"] = categorise(row["description"], r.get("category"))
            if row["category"] is None:
                errors.append(_err("UNCATEGORISED", f"row {n}: cannot categorise '{row['description']}'"
                                   + (f" (category '{r['category']}' not valid)" if r.get("category") else ""), src))
            rows.append(row)
    return rows


def load_case(case_dir: Path) -> dict:
    case_dir = Path(case_dir)
    errors: list = []
    claim = _load_claim(case_dir / "claim.json", errors)
    csv_path, pdf_path = case_dir / "bill.csv", case_dir / "bill.pdf"
    rows, bill_source = [], None
    if csv_path.exists():
        bill_source = "csv"
        rows = load_bill_rows(csv_path, errors)
    elif pdf_path.exists():
        bill_source = "pdf"
        errors.append(_err("NEEDS_EXTRACTION", "bill.pdf must be extracted (read_bill_pdf → save_extracted_bill)", "bill.pdf"))
    else:
        errors.append(_err("MISSING_FIELD", "no bill.csv or bill.pdf in case folder", "case folder"))
    return {"claim": claim, "rows": rows, "errors": errors, "bill_source": bill_source}
