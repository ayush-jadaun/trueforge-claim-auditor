import csv

from claimaudit.pipeline import run_case
from claimaudit.settlement import load_settlement, make_settlement_pdf
from tests.test_review_fixes import C02, C02_CLAIM

AGREED = [(1, "Private Room Rent", 12000, "Room rent above 1% of SI"), (2, "Nursing", 2000, "Proportionate deduction"),
          (3, "Surgeon Fee", 10000, "Proportionate deduction"), (4, "OT Charges", 5000, "Proportionate deduction"),
          (0, "Co-pay 10%", 4900, "Co-pay as per policy")]
EXTRA = [(5, "Pharmacy", 7500, "Proportionate deduction"), (7, "Syringe", 2000, "Consumables not payable")]


def _write(d, lines, name="settlement.csv"):
    with open(d / name, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["bill_row", "description", "amount_deducted", "reason"])
        for r in lines:
            w.writerow(r)


def _verdicts(res):
    return {(l["bill_row"], l["verdict"]) for l in res["rebuttal"]["lines"]}


def test_letter_agrees(make_case):
    d = make_case(C02, **{**C02_CLAIM, "insurer_settled_amount": 44100})
    _write(d, AGREED)
    res = run_case(d)
    assert all(l["verdict"] == "agreed" for l in res["rebuttal"]["lines"])
    assert res["rebuttal"]["disputed_total"] == 0 and res["rebuttal"]["flags"] == []


def test_letter_over_deducts_pharmacy_and_consumables(make_case):
    d = make_case(C02, **{**C02_CLAIM, "insurer_settled_amount": 34600})
    _write(d, AGREED + EXTRA)
    rb = run_case(d)["rebuttal"]
    assert (5, "over_deducted") in _verdicts({"rebuttal": rb}) and (7, "over_deducted") in _verdicts({"rebuttal": rb})
    over = {l["bill_row"]: l["diff"] for l in rb["lines"] if l["verdict"] == "over_deducted"}
    assert over == {5: 7500.0, 7: 2000.0}
    assert rb["disputed_total"] == 9500.0
    line5 = next(l for l in rb["lines"] if l["bill_row"] == 5)
    assert line5["insurer_reason"] == "Proportionate deduction" and "never" in line5["our_reason"].lower()


def test_letter_inconsistent_and_unknown_row(make_case):
    d = make_case(C02, **{**C02_CLAIM, "insurer_settled_amount": 40000})
    _write(d, AGREED + [(99, "Ghost item", 100, "?")])
    rb = run_case(d)["rebuttal"]
    flags = {f["flag"] for f in rb["flags"]}
    assert {"LETTER_INCONSISTENT", "UNKNOWN_ROW"} <= flags
    assert (99, "unknown_row") in _verdicts({"rebuttal": rb})


def test_under_deducted_and_claim_level_unknown(make_case):
    d = make_case(C02, **{**C02_CLAIM, "insurer_settled_amount": 46600})
    _write(d, [(1, "Room", 12000, "room cap"), (2, "Nursing", 2000, "prop"), (3, "Surgeon", 10000, "prop"),
               (4, "OT", 2500, "prop"), (0, "Co-pay", 4900, "copay"), ("", "Service charge", 0, "admin")])
    rb = run_case(d)["rebuttal"]
    line4 = next(l for l in rb["lines"] if l["bill_row"] == 4)
    assert line4["verdict"] == "under_deducted" and line4["diff"] == -2500.0


def test_bill_row_text_and_blank_parsed(make_case):
    d = make_case(C02, **C02_CLAIM)
    _write(d, [("Row 3", "Surgeon", 10000, "prop"), ("", "Co-pay", 4900, "co-pay")])
    s = load_settlement(d)
    assert [l["bill_row"] for l in s["lines"]] == [3, None]


def test_paid_mismatch_and_pdf_round_trip(make_case):
    d = make_case(C02, **{**C02_CLAIM, "insurer_settled_amount": 34600})
    make_settlement_pdf(AGREED + EXTRA, 34000, d / "settlement.pdf")
    s = load_settlement(d)
    assert s["amount_paid"] == 34000.0 and len(s["lines"]) == 7 and s["lines"][4]["bill_row"] is None
    rb = run_case(d)["rebuttal"]
    assert rb["disputed_total"] == 9500.0
    assert "PAID_MISMATCH" in {f["flag"] for f in rb["flags"]}


def test_no_settlement_no_rebuttal(make_case):
    assert "rebuttal" not in run_case(make_case(C02, **C02_CLAIM))


def test_report_has_rebuttal_section(make_case):
    from claimaudit.report import render_markdown
    d = make_case(C02, **{**C02_CLAIM, "insurer_settled_amount": 34600})
    _write(d, AGREED + EXTRA)
    md = render_markdown(run_case(d))
    assert "Insurer letter — line by line" in md and "over-deducted by ₹7,500.00" in md
