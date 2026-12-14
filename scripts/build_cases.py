"""Rebuild the five generated demo inputs. Regression fixtures are maintained separately."""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from claimaudit.pdfbill import make_bill_pdf  # noqa: E402
from claimaudit.letter import make_pdf as make_letter_pdf  # noqa: E402

ALL_DOCS = ["claim_form", "discharge_summary", "final_bill", "payment_receipt", "investigation_reports", "pharmacy_bills", "id_proof"]
CLAIM = {"policy_id": "basic", "patient_age": 45, "sum_insured": 500000, "sum_insured_remaining": 500000,
         "policy_start_date": "2022-01-01", "admission_date": "2026-03-10", "discharge_date": "2026-03-13",
         "room_days": 3, "icu_days": 0, "procedure": "other", "is_pre_existing": False, "documents_submitted": ALL_DOCS}
D = "2026-03-11"


def r(desc, amount, qty=1, date=D, cat=""):
    return {"date": date, "category": cat, "description": desc, "qty": qty, "rate": round(amount / qty, 2), "amount": amount}


C02_CLAIM = dict(sum_insured=300000, sum_insured_remaining=300000, discharge_date="2026-03-14", room_days=4)
C02_ROWS = [r("Private Room Rent", 24000, 4), r("Nursing Charges", 4000, 4), r("Surgeon Fee", 20000), r("OT Charges", 10000),
            r("Pharmacy", 15000), r("Ultrasound Abdomen", 3000), r("Syringe consumables", 2000)]
V2_OK = [(1, "Private Room Rent", 24000, 12000, 12000, "ROOM_RENT_CAP", "Clause 4.1 room rent above 1% of SI"),
         (2, "Nursing Charges", 4000, 2000, 2000, "PROPORTIONATE", "Clause 4.3 proportionate deduction"),
         (3, "Surgeon Fee", 20000, 10000, 10000, "PROPORTIONATE", "Clause 4.3 proportionate deduction"),
         (4, "OT Charges", 10000, 5000, 5000, "PROPORTIONATE", "Clause 4.3 proportionate deduction")]
V2_PHARM = V2_OK + [(5, "Pharmacy", 15000, 7500, 7500, "PROPORTIONATE", "Clause 4.3 proportionate deduction"),
                    (6, "Ultrasound Abdomen", 3000, 0, 3000, "", ""), (7, "Syringe consumables", 2000, 0, 2000, "", ""),
                    ("CLAIM", "Co-payment 10%", "", 4150, "", "COPAY", "Clause 6.1 co-payment")]
TRAP_ROWS = [r("Room Rent", 15000, 3), r("Consultation", 3000), r("Pharmacy", 5000)]

SAMPLES = {
    "sample-normal": dict(
        claim=dict(policy_id="plus", insurer_settled_amount=35000),
        rows=[r("Room Rent", 18000, 3), r("Nursing Charges", 4500, 3), r("Consultation", 3000, 3), r("Pharmacy", 12500),
              r("Blood Test CBC", 1200), r("Admission Kit", 800)]),
    "sample-pdf-bill": dict(
        pdf=dict(with_category=False),
        claim=dict(insurer_settled_amount=20000),
        rows=[r("Room Rent", 22500, 3), r("Nursing Charges", 3000, 3), r("Doctor Visit", 4500, 3), r("Pharmacy", 6000), r("ECG", 1000)]),
    "sample-missing-docs": dict(
        claim=dict(documents_submitted=["claim_form", "final_bill", "payment_receipt", "id_proof"], insurer_settled_amount=12000),
        rows=[r("Room Rent", 15000, 3), r("Pharmacy", 5000)]),
    "sample-settlement-pdf": dict(
        claim=dict(C02_CLAIM, insurer_settled_amount=None), rows=C02_ROWS,
        letter=dict(rows=V2_PHARM, pdf=dict(total=37350, decision="partly_settled"))),
    "sample-trap-policy": dict(
        claim=dict(policy_id="trap", is_pre_existing=True, policy_start_date="2022-11-01", insurer_settled_amount=None,
                   settlement={"decision": "rejected", "total_paid_stated": 0, "rejection_reason": "WAITING_PERIOD"}),
        rows=TRAP_ROWS),
}


def write_case(d: Path, cid: str, spec: dict):
    d.mkdir(parents=True, exist_ok=True)
    rows = spec["rows"]
    claim = {"claim_id": cid.upper(), **CLAIM, "bill_total_stated": round(sum(x["amount"] for x in rows), 2), **spec["claim"]}
    claim = {k: v for k, v in claim.items() if v is not None}  # insurer_settled_amount=None: the letter states what was paid
    (d / "claim.json").write_text(json.dumps(claim, indent=2), encoding="utf-8", newline="\n")
    csv_path = d / "bill.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["row", "date", "category", "description", "qty", "rate", "amount"], lineterminator="\n")
        w.writeheader()
        for i, x in enumerate(rows, 1):
            w.writerow({"row": i, **x})
    if spec.get("pdf"):
        make_bill_pdf(csv_path, d / "bill.pdf", with_category=spec["pdf"]["with_category"])
        csv_path.unlink()
    if spec.get("letter"):
        letter = spec["letter"]
        make_letter_pdf(letter["rows"], letter["pdf"]["total"], letter["pdf"]["decision"], d / "settlement.pdf")


def main():
    for name, sample in SAMPLES.items():
        write_case(ROOT / "cases" / name, name, sample)
    print(f"Wrote {len(SAMPLES)} samples")


if __name__ == "__main__":
    main()
