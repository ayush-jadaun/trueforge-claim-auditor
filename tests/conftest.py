import csv
import json
import os
import tempfile

import pytest

from claimaudit.loader import parse_money

# A launcher started by a test saves its runs here, never into the repo's .cache/ (claimaudit/launcher.py runs_file).
os.environ.setdefault("RUNS_FILE", os.path.join(tempfile.mkdtemp(prefix="bimaaudit-runs-"), "runs.json"))

CLAIM = {
    "claim_id": "T-1", "policy_id": "basic", "patient_age": 45,
    "sum_insured": 500000, "sum_insured_remaining": 500000,
    "policy_start_date": "2022-01-01", "admission_date": "2026-03-10", "discharge_date": "2026-03-13",
    "room_days": 3, "icu_days": 0, "procedure": "other", "is_pre_existing": False,
    "bill_total_stated": 0, "insurer_settled_amount": 0,
    "documents_submitted": ["claim_form", "discharge_summary", "final_bill", "payment_receipt",
                            "investigation_reports", "pharmacy_bills", "id_proof"],
}
FIELDS = ["row", "date", "category", "description", "qty", "rate", "amount"]


@pytest.fixture
def make_case(tmp_path):
    """make_case(rows, **claim_overrides) -> case dir. rows: list of dicts (row numbers auto)."""
    def _make(rows, **over):
        d = tmp_path / "case"
        d.mkdir(exist_ok=True)
        claim = {**CLAIM, **over}
        if "bill_total_stated" not in over:
            claim["bill_total_stated"] = round(sum(parse_money(r.get("amount")) or 0 for r in rows), 2)
        (d / "claim.json").write_text(json.dumps(claim), encoding="utf-8")
        with open(d / "bill.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            w.writeheader()
            for i, r in enumerate(rows, 1):
                w.writerow({"row": i, "date": "2026-03-11", "category": "", "qty": 1, **r,
                            "rate": r.get("rate", r.get("amount"))})
        return d
    return _make
