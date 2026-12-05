import csv

from claimaudit.pdfbill import make_bill_pdf, read_bill_pdf, save_bill_csv, validate_rows
from claimaudit.loader import load_case
from tests.test_engine import BASE_ROWS


def _csv(make_case, rows=BASE_ROWS):
    return make_case(rows) / "bill.csv"


def test_round_trip_with_category(make_case, tmp_path):
    pdf = tmp_path / "bill.pdf"
    make_bill_pdf(_csv(make_case), pdf, with_category=True)
    out = read_bill_pdf(pdf)
    assert out["parsed"] and out["stated_total"] == 50000.0
    assert [r["amount"] for r in out["rows"]] == [24000.0, 6000.0, 4000.0, 10000.0, 5000.0, 1000.0]
    assert out["rows"][1]["source"] == "bill.pdf p.1 table row 2"
    assert validate_rows(out["rows"], out["stated_total"]) == []


def test_without_category_uses_keyword_table(make_case, tmp_path):
    pdf = tmp_path / "bill.pdf"
    make_bill_pdf(_csv(make_case), pdf, with_category=False)
    rows = read_bill_pdf(pdf)["rows"]
    assert [r["category"] for r in rows] == ["room_rent", "nursing", "doctor_fee", "pharmacy", "diagnostics", "non_payable"]


def test_tampered_total_and_unmapped(make_case, tmp_path):
    pdf = tmp_path / "bill.pdf"
    make_bill_pdf(_csv(make_case, [{"description": "Mystery", "amount": 100}]), pdf, with_category=False, total_override=999)
    out = read_bill_pdf(pdf)
    flags = {e["flag"] for e in validate_rows(out["rows"], out["stated_total"])}
    assert flags == {"TOTAL_MISMATCH", "UNCATEGORISED"}


def test_save_bill_csv_loads_with_pdf_sources(make_case, tmp_path):
    case = make_case(BASE_ROWS)
    pdf = case / "bill.pdf"
    make_bill_pdf(case / "bill.csv", pdf, with_category=False)
    (case / "bill.csv").unlink()
    save_bill_csv(case, read_bill_pdf(pdf)["rows"])
    loaded = load_case(case)
    assert loaded["errors"] == [] and loaded["rows"][0]["source"] == "bill.pdf p.1 table row 1"
