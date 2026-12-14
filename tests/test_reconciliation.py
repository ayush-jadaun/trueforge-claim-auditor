"""Boundary checks independent of the engine's monetary helpers."""
import random
from decimal import Decimal

import pytest
from fpdf import FPDF

from claimaudit import letter, pdfbill, server
from claimaudit.pipeline import run_case


def assert_stop(result, flag):
    assert result["status"] == "stopped"
    assert result["recommended_action"] == "human_review"
    assert "payable" not in result["summary"]
    assert flag in {f["flag"] for f in result["flags"]}


@pytest.mark.parametrize("description", ["Surgical gloves", "Private Nurse"])
def test_exclusions_vs_explicit_category(make_case, description):
    row = {"description": description, "amount": 4000}
    for category, expected in [("", 0), ("consumables", 4000)]:
        result = run_case(make_case([dict(row, category=category)], policy_id="plus"))
        assert result["summary"]["payable"]["value"] == expected


@pytest.mark.parametrize("header,cells,valid", [
    ("Nos,MRP", ",3000", False), ("Nos,MRP", "2,1400", True),
    ("MRP,Rate", "3000,2800", True), ("Unit Price,MRP", "2800,3000", True),
    ("Rate,MRP", "2950,2800", False), ("Qty,Rate", "0,0", False),
])
def test_charged_rate_priority(make_case, header, cells, valid):
    d = make_case([], bill_total_stated=2800)
    (d / "bill.csv").write_text(f"Date,Treatment,{header},Total Amount\n11/03/2026,Implant,{cells},2800\n")
    result = run_case(d)
    if valid:
        assert result["status"] == "ok"
    else:
        assert_stop(result, "LINE_MISMATCH")


@pytest.mark.parametrize("delta", ["0", "-0.01", "0.01", "-1", "1", "1.01"])
@pytest.mark.parametrize("source", ["rows", "claim"])
def test_full_settlement_exact_totals(make_case, delta, source):
    total = Decimal("100.30")
    stated = total + Decimal(delta)
    d = make_case([{"description": "CBC", "amount": 100.1}, {"description": "MRI", "amount": 0.2}],
                  policy_id="plus", insurer_settled_amount=str(stated),
                  settlement={"decision": "settled", "total_paid_stated": str(stated if source == "rows" else total)})
    (d / "settlement.csv").write_text("bill_row,description,claimed,deducted,paid,reason_code,insurer_clause\n"
                                      "1,CBC,100.10,0,100.10,,\n2,MRI,0.20,0,0.20,,\n")
    result = run_case(d)
    if delta == "0":
        assert result["status"] == "ok"
    else:
        assert_stop(result, "SETTLEMENT_TOTAL_MISMATCH")


@pytest.mark.parametrize("footer,valid", [
    (["Advance 0.10", "Deposit 0.20", "Net Payable 99.70"], True),
    (["Advance 0.10", "Net Payable 99.89"], False),
    (["Advance 10", "Discount 1", "Net Payable 89"], False),
    (["Discount 0.01", "Net Payable 99.99"], False),
    (["Advance 10", "Net Payable 90.01"], False),
])
def test_footer_blocks_invalid_save(tmp_path, monkeypatch, footer, valid):
    monkeypatch.setenv("CASES_DIR", str(tmp_path))
    d = tmp_path / "billcase"
    d.mkdir()
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=10)
    for i, text in enumerate(["Date Description Qty Rate Amount", "11/03/2026 CBC 1 100 100",
                              "Grand Total 100", *footer]):
        pdf.text(10, 20 + i * 8, text)
    pdf.output(d / "bill.pdf")
    review = server.read_bill_pdf(d.name)
    saved = server.save_extracted_bill(d.name, review["review_id"], 1, 100)
    if valid:
        assert not review["problems"] and "saved" in saved
    else:
        assert "TOTAL_MISMATCH" in {p["flag"] for p in review["problems"]}
        assert "error" in saved
    assert (d / "bill.extracted.csv").exists() == valid


@pytest.mark.parametrize("paid", ["invalid", -1, True])
def test_letter_cannot_replace_invalid_claim_total(make_case, paid):
    d = make_case([{"description": "CBC", "amount": 100}], insurer_settled_amount=paid)
    letter.make_pdf([(1, "CBC", 100, 0, 100, "", "")], 100, "settled", d / "settlement.pdf")
    assert_stop(run_case(d), "SETTLEMENT_TOTAL_MISMATCH")


def test_pdf_and_json_disagree_by_one_paisa(make_case):
    d = make_case([{"description": "CBC", "amount": 100}], insurer_settled_amount=100,
                  settlement={"decision": "settled", "total_paid_stated": 99.99})
    letter.make_pdf([(1, "CBC", 100, 0, 100, "", "")], 100, "settled", d / "settlement.pdf")
    assert_stop(run_case(d), "SETTLEMENT_TOTAL_MISMATCH")


def test_inferred_rate_and_type_fallback(make_case):
    d = make_case([], policy_id="plus", bill_total_stated=123.45)
    (d / "bill.csv").write_text("Date,Description,Type,Qty,Amount\n11/03/2026,Unlisted,diagnostics,999,123.45\n")
    assert run_case(d)["summary"]["payable"]["value"] == 123.45


def test_wrapped_table_words_and_rate_precedence(tmp_path):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=9)
    with pdf.table() as table:
        table.row(["Date", "Service", "MRP", "Rate", "Amount"])
        for desc in ["PHYSIOTHERA\nPY", "Room\nRent", "Unknown\nPackage"]:
            table.row(["11/03/2026", desc, "3000", "2500", "2500"])
    pdf.cell(0, 8, "Grand Total 7500")
    pdf.output(tmp_path / "bill.pdf")
    parsed = pdfbill.read_bill_pdf(tmp_path / "bill.pdf")
    rows = parsed["rows"]
    assert [r["description"] for r in rows] == ["PHYSIOTHERAPY", "Room Rent", "Unknown Package"]
    assert [r["category"] for r in rows] == ["other_medical", "room_rent", None]
    assert [e["flag"] for e in pdfbill.validate_rows(rows, parsed["stated_total"])] == ["UNCATEGORISED"]


def test_integer_paisa_oracle(make_case):
    """500 synthetic claims. Separate tolerated bill rounding from exact settlement checks."""
    rng = random.Random(4651)
    for i in range(500):
        qty = rng.randint(1, 12)
        rate = rng.randint(500, 50000)
        line_delta = rng.choice([-101, -100, -1, 0, 1, 100, 101])
        amount = qty * rate + line_delta
        claim_cut = rng.randint(101, amount - 1)
        paid = amount - claim_cut
        total_delta = rng.choice([-1, 0, 0, 0, 1])
        d = make_case([{"description": "CBC", "qty": qty, "rate": rate / 100, "amount": amount / 100}],
                      policy_id="plus", insurer_settled_amount=(paid + total_delta) / 100,
                      settlement={"decision": "partly_settled", "total_paid_stated": (paid + total_delta) / 100})
        (d / "settlement.csv").write_text(
            "bill_row,description,claimed,deducted,paid,reason_code,insurer_clause\n"
            f"1,CBC,{amount / 100:.2f},0,{amount / 100:.2f},,\n"
            f"CLAIM,Copay,,{claim_cut / 100:.2f},,COPAY,Clause 3\n")
        result = run_case(d)
        if abs(line_delta) > 100:
            assert_stop(result, "LINE_MISMATCH")
        if total_delta:
            assert_stop(result, "SETTLEMENT_TOTAL_MISMATCH")
        if abs(line_delta) <= 100 and not total_delta:
            assert result["status"] == "ok", i
            assert result["summary"]["payable"]["value"] == amount / 100, i
            assert result["summary"]["shortfall"]["value"] == claim_cut / 100, i
