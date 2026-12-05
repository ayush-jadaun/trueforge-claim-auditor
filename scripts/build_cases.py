"""Write the test set (tests/cases/) and the 3 sample inputs (cases/).
Expected answers below were worked out BY HAND with RUBRIC.md, not by running the engine.
Usage: python scripts/build_cases.py"""
import csv
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from claimaudit.pdfbill import make_bill_pdf  # noqa: E402
from claimaudit.settlement import make_settlement_pdf  # noqa: E402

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
LETTER_OK = [(1, "Private Room Rent", 12000, "Room rent above 1% of sum insured"), (2, "Nursing Charges", 2000, "Proportionate deduction"),
             (3, "Surgeon Fee", 10000, "Proportionate deduction"), (4, "OT Charges", 5000, "Proportionate deduction"),
             (0, "Co-pay 10%", 4900, "Co-pay as per policy")]
LETTER_EXTRA = [(5, "Pharmacy", 7500, "Proportionate deduction"), (7, "Syringe consumables", 2000, "Consumables not payable")]

CASES = {
    "c01-normal-plus": dict(
        claim=dict(policy_id="plus", insurer_settled_amount=35000),
        rows=[r("Room Rent", 18000, 3), r("Nursing Charges", 4500, 3), r("Consultation", 3000, 3), r("Pharmacy", 12500),
              r("Blood Test CBC", 1200), r("Admission Kit", 800)],
        expected=dict(status="ok", payable=39200, shortfall=4200, action="grievance", flags=[])),
    "c02-room-rent-proportionate": dict(
        claim=dict(sum_insured=300000, sum_insured_remaining=300000, discharge_date="2026-03-14", room_days=4, insurer_settled_amount=40000),
        rows=[r("Private Room Rent", 24000, 4), r("Nursing Charges", 4000, 4), r("Surgeon Fee", 20000), r("OT Charges", 10000),
              r("Pharmacy", 15000), r("Ultrasound Abdomen", 3000), r("Syringe consumables", 2000)],
        expected=dict(status="ok", payable=44100, shortfall=4100, action="grievance", flags=[])),
    "c03-icu-cap": dict(
        claim=dict(discharge_date="2026-03-14", room_days=2, icu_days=2, insurer_settled_amount=45000),
        rows=[r("ICU Charges", 28000, 2), r("Room Rent", 8000, 2), r("Nursing Charges", 6000), r("Pharmacy", 9000), r("MRI Brain", 7000)],
        expected=dict(status="ok", payable=45000, shortfall=0, action="none", flags=[])),
    "c04-cataract-sublimit": dict(
        claim=dict(policy_id="plus", policy_start_date="2023-01-01", procedure="cataract", discharge_date="2026-03-10",
                   room_days=0, insurer_settled_amount=40000),
        rows=[r("Surgeon Fee", 25000, date="2026-03-10"), r("OT Charges", 15000, date="2026-03-10"),
              r("Intraocular Lens implant", 30000, date="2026-03-10"), r("Consultation", 2000, date="2026-03-05"),
              r("Pharmacy", 3000, date="2026-03-10")],
        expected=dict(status="ok", payable=60000, shortfall=20000, action="grievance", flags=[])),
    "c05-senior-copay": dict(
        claim=dict(policy_id="senior", patient_age=67, sum_insured=400000, sum_insured_remaining=400000, insurer_settled_amount=24000),
        rows=[r("Room Rent", 12000, 3), r("Nursing Charges", 3000), r("Consultation", 4000), r("Pharmacy", 8000), r("Blood Test", 3000)],
        expected=dict(status="ok", payable=24000, shortfall=0, action="none", flags=[])),
    "c06-sum-insured-cap": dict(
        claim=dict(policy_id="plus", sum_insured_remaining=15000, room_days=0, insurer_settled_amount=10000),
        rows=[r("Pharmacy", 20000), r("X-Ray Chest", 5000)],
        expected=dict(status="ok", payable=15000, shortfall=5000, action="grievance", flags=[])),
    "c07-duplicate-line": dict(
        claim=dict(policy_id="plus", insurer_settled_amount=27000),
        rows=[r("Room Rent", 15000, 3), r("MRI Brain", 8000), r("MRI Brain", 8000), r("Pharmacy", 4000)],
        expected=dict(status="ok", payable=27000, shortfall=0, action="none", flags=["DUPLICATE"])),
    "c08-out-of-window": dict(
        claim=dict(insurer_settled_amount=16200),
        rows=[r("Blood Test CBC", 1500, date="2026-01-15"), r("Consultation", 1000, date="2026-03-01"), r("Room Rent", 15000, 3),
              r("Pharmacy", 2000, date="2026-04-30"), r("Physiotherapy", 6000, date="2026-06-01")],
        expected=dict(status="ok", payable=16200, shortfall=0, action="none", flags=["OUT_OF_WINDOW", "OUT_OF_WINDOW"])),
    "c09-waiting-period-overpaid": dict(
        claim=dict(policy_start_date="2026-02-25", discharge_date="2026-03-12", room_days=2, insurer_settled_amount=7000),
        rows=[r("Room Rent", 6000, 2), r("Pharmacy", 4000)],
        expected=dict(status="ok", payable=0, shortfall=-7000, action="none", flags=["WAITING_PERIOD", "OVERPAID"])),
    "c10-missing-documents": dict(
        claim=dict(documents_submitted=["claim_form", "final_bill", "payment_receipt", "id_proof"], insurer_settled_amount=12000),
        rows=[r("Room Rent", 15000, 3), r("Pharmacy", 5000)],
        expected=dict(status="ok", payable=18000, shortfall=6000, action="document_request", flags=["MISSING_DOCUMENTS"],
                      missing_documents=["discharge_summary", "investigation_reports", "pharmacy_bills"])),
    "c11-total-mismatch-stop": dict(
        claim=dict(room_days=0, insurer_settled_amount=5000, bill_total_stated=7000),
        rows=[r("Pharmacy", 5000), r("Blood Test CBC", 1000)],
        expected=dict(status="stopped", action="human_review", flags=["TOTAL_MISMATCH"])),
    "c12-pdf-with-category": dict(
        pdf=dict(with_category=True), same_as="c02-room-rent-proportionate"),
    "c13-pdf-keyword-categories": dict(
        pdf=dict(with_category=False),
        claim=dict(insurer_settled_amount=20000),
        rows=[r("Room Rent", 22500, 3), r("Nursing Charges", 3000, 3), r("Doctor Visit", 4500, 3), r("Pharmacy", 6000), r("ECG", 1000)],
        expected=dict(status="ok", payable=24300, shortfall=4300, action="grievance", flags=[])),
    "c14-pdf-unmappable-stop": dict(
        pdf=dict(with_category=False),
        claim=dict(room_days=0, insurer_settled_amount=3000),
        rows=[r("Pharmacy", 3000), r("Misc hospital service", 500)],
        expected=dict(status="stopped", action="human_review", flags=["UNCATEGORISED"], answers={"": "Stop"})),
    "c15-duplicate-copied-row-number": dict(
        claim=dict(sum_insured=300000, sum_insured_remaining=300000, discharge_date="2026-03-14", room_days=4, insurer_settled_amount=40000),
        rows=[r("Private Room Rent", 24000, 4), r("Nursing Charges", 4000, 4), r("Surgeon Fee", 20000), r("OT Charges", 10000),
              r("Pharmacy", 15000), r("Ultrasound Abdomen", 3000), r("Syringe consumables", 2000),
              {**r("Nursing Charges", 4000, 4), "row": 2}],
        expected=dict(status="ok", payable=44100, shortfall=4100, action="grievance", flags=["DUPLICATE"])),
    "c16-icu-bed-charges": dict(
        claim=dict(room_days=0, icu_days=3, insurer_settled_amount=30000),
        rows=[r("ICU Bed Charges", 36000, 3), r("Nursing Charges", 6000), r("Pharmacy", 8000)],
        expected=dict(status="ok", payable=39600, shortfall=9600, action="grievance", flags=[])),
    "c17-unknown-item-human-category": dict(
        claim=dict(room_days=0, insurer_settled_amount=3000),
        rows=[r("Pharmacy", 3000), r("Misc hospital service", 500)],
        expected=dict(status="ok", payable=3150, shortfall=150, action="grievance", flags=[],
                      answers={"Misc hospital service": "other_medical"}, approvals=2),
        overrides=[{"row": 2, "category": "other_medical", "set_by": "human"}]),
    # --- insurer settlement letters (c02 bill: policy deducts rows 1-4 by ratio 0.5 + 10% co-pay = 44,100 payable) ---
    "c18-letter-agrees": dict(
        claim=dict(C02_CLAIM, insurer_settled_amount=44100), rows=C02_ROWS, settlement=dict(lines=LETTER_OK),
        expected=dict(status="ok", payable=44100, shortfall=0, action="none", flags=[],
                      rebuttal=dict(verdicts={"1": "agreed", "2": "agreed", "3": "agreed", "4": "agreed"}, disputed_total=0, flags=[]))),
    "c19-letter-overdeducts-pdf": dict(
        claim=dict(C02_CLAIM, insurer_settled_amount=34600), rows=C02_ROWS, settlement=dict(lines=LETTER_OK + LETTER_EXTRA, pdf_paid=34600),
        expected=dict(status="ok", payable=44100, shortfall=9500, action="grievance", flags=[],
                      rebuttal=dict(verdicts={"1": "agreed", "2": "agreed", "3": "agreed", "4": "agreed", "5": "over_deducted", "7": "over_deducted"},
                                    disputed_total=9500, flags=[]))),
    "c20-letter-inconsistent": dict(
        claim=dict(C02_CLAIM, insurer_settled_amount=40000), rows=C02_ROWS,
        settlement=dict(lines=LETTER_OK + [(99, "Ghost item", 100, "Service charge")]),
        expected=dict(status="ok", payable=44100, shortfall=4100, action="grievance", flags=[],
                      rebuttal=dict(verdicts={"99": "unknown_row"}, disputed_total=100, flags=["LETTER_INCONSISTENT", "UNKNOWN_ROW"]))),
    # --- escalation after the grievance (fixed as_of so deadlines are reproducible) ---
    "c21-escalate-ombudsman": dict(
        claim=dict(C02_CLAIM, insurer_settled_amount=40000), rows=C02_ROWS,
        reply=dict(decision="rejected", grievance_date="2026-04-01", reply_date="2026-04-10", as_of="2026-04-12"),
        expected=dict(status="ok", payable=44100, shortfall=4100, action="escalate", flags=[],
                      escalation=dict(status="ombudsman", remaining=4100, deadline="2027-04-10"),
                      answers={"escalation route": "Insurance Ombudsman"}, approvals=1)),
    "c22-escalate-wait": dict(
        claim=dict(C02_CLAIM, insurer_settled_amount=40000), rows=C02_ROWS,
        reply=dict(decision="none", grievance_date="2026-04-01", reply_date=None, as_of="2026-04-11"),
        expected=dict(status="ok", payable=44100, shortfall=4100, action="escalate", flags=[],
                      escalation=dict(status="wait", remaining=4100), approvals=0)),
    "c23-escalate-late": dict(
        claim=dict(C02_CLAIM, insurer_settled_amount=40000), rows=C02_ROWS,
        reply=dict(decision="rejected", grievance_date="2025-01-01", reply_date="2025-01-10", as_of="2026-04-12"),
        expected=dict(status="ok", payable=44100, shortfall=4100, action="escalate", flags=[],
                      escalation=dict(status="late", remaining=4100), approvals=0)),
}
SAMPLES = {"sample-normal": "c01-normal-plus", "sample-pdf-bill": "c13-pdf-keyword-categories", "sample-missing-docs": "c10-missing-documents"}


def write_case(d: Path, cid: str, spec: dict):
    if "same_as" in spec:
        spec = {**CASES[spec["same_as"]], "pdf": spec["pdf"]}
    d.mkdir(parents=True, exist_ok=True)
    rows = spec["rows"]
    claim = {"claim_id": cid.upper(), **CLAIM, "bill_total_stated": round(sum(x["amount"] for x in rows), 2), **spec["claim"]}
    (d / "claim.json").write_text(json.dumps(claim, indent=2), encoding="utf-8", newline="\n")
    csv_path = d / "bill.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["row", "date", "category", "description", "qty", "rate", "amount"], lineterminator="\n")
        w.writeheader()
        for i, x in enumerate(rows, 1):
            w.writerow({"row": i, **x})  # a case may repeat a row number on purpose (c15)
    if spec.get("pdf"):
        make_bill_pdf(csv_path, d / "bill.pdf", with_category=spec["pdf"]["with_category"])
        csv_path.unlink()
    if spec.get("settlement"):
        st = spec["settlement"]
        if "pdf_paid" in st:
            make_settlement_pdf(st["lines"], st["pdf_paid"], d / "settlement.pdf")
        else:
            with open(d / "settlement.csv", "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f, lineterminator="\n")
                w.writerow(["bill_row", "description", "amount_deducted", "reason"])
                w.writerows(st["lines"])
    if spec.get("reply"):
        (d / "insurer_reply.json").write_text(json.dumps({"grievance_reference": f"GRV-{cid}", "amount_paid_on_grievance": 0,
                                                          "court_case_pending": False, **spec["reply"]}, indent=2), encoding="utf-8", newline="\n")
    if spec.get("overrides"):  # offline scorer applies the human's answer the way set_row_category would
        (d / "overrides.offline.json").write_text(json.dumps(spec["overrides"], indent=2), encoding="utf-8")
    if "expected" in spec:
        (d / "expected.json").write_text(json.dumps(spec["expected"], indent=2), encoding="utf-8", newline="\n")


def main():
    tests = ROOT / "tests" / "cases"
    shutil.rmtree(tests, ignore_errors=True)
    for cid, spec in CASES.items():
        write_case(tests / cid, cid, spec)
    for sid, src in SAMPLES.items():
        write_case(ROOT / "cases" / sid, sid, CASES[src])
        (ROOT / "cases" / sid / "expected.json").unlink(missing_ok=True)
    print(f"wrote {len(CASES)} test cases and {len(SAMPLES)} samples")


if __name__ == "__main__":
    main()
