"""Regression tests for the final-review findings (judge-style inputs)."""
import json
import os
import time

from fpdf import FPDF

from claimaudit import pdfbill, server
from claimaudit.categories import categorise
from claimaudit.engine import audit
from claimaudit.loader import load_case, parse_money
from claimaudit.policy import load_policy

C02 = [
    {"description": "Private Room Rent", "qty": 4, "rate": 6000, "amount": 24000},
    {"description": "Nursing Charges", "qty": 4, "rate": 1000, "amount": 4000},
    {"description": "Surgeon Fee", "amount": 20000}, {"description": "OT Charges", "amount": 10000},
    {"description": "Pharmacy", "amount": 15000}, {"description": "Ultrasound Abdomen", "amount": 3000},
    {"description": "Syringe consumables", "amount": 2000},
]
C02_CLAIM = dict(sum_insured=300000, sum_insured_remaining=300000, discharge_date="2026-03-14", room_days=4,
                 insurer_settled_amount=40000)


def _audit(d):
    case = load_case(d)
    return audit(case, load_policy(case["claim"].get("policy_id")))


def _payable(res):
    return res["summary"].get("payable", {}).get("value")


def test_duplicate_row_with_same_row_number(make_case):
    d = make_case(C02, **C02_CLAIM, bill_total_stated=82000)
    with open(d / "bill.csv", "a", encoding="utf-8") as f:
        f.write("2,2026-03-11,,Nursing Charges,4,1000.0,4000\n")
    res = _audit(d)
    assert _payable(res) == 44100.0
    assert any(f["flag"] == "DUPLICATE" and "row 8 duplicates row 2" in f["detail"] for f in res["flags"])


def test_is_pre_existing_string_false(make_case):
    res = _audit(make_case(C02, **C02_CLAIM, policy_start_date="2025-01-01", is_pre_existing="false"))
    assert _payable(res) == 44100.0


def test_is_pre_existing_garbage_stops(make_case):
    assert _audit(make_case(C02, **C02_CLAIM, is_pre_existing="maybe"))["status"] == "stopped"


def test_procedure_normalised_and_validated(make_case):
    res = _audit(make_case(C02, **C02_CLAIM, procedure="Cataract", policy_start_date="2026-01-01"))
    assert any(f["flag"] == "WAITING_PERIOD" for f in res["flags"])
    res = _audit(make_case(C02, **C02_CLAIM, procedure="Knee Replacement"))
    assert res["status"] == "ok"
    assert _audit(make_case(C02, **C02_CLAIM, procedure="cataract surgery"))["status"] == "stopped"


def test_claim_sanity_checks(make_case):
    assert _audit(make_case(C02, **{**C02_CLAIM, "room_days": -4}))["status"] == "stopped"
    assert _audit(make_case(C02, **C02_CLAIM, admission_date="2026-03-20"))["status"] == "stopped"  # discharge before admission
    assert _audit(make_case(C02, **{**C02_CLAIM, "insurer_settled_amount": "nan"}))["status"] == "stopped"


def test_claim_json_not_object(tmp_path):
    (tmp_path / "claim.json").write_text("[]")
    (tmp_path / "bill.csv").write_text("row,date,category,description,qty,rate,amount\n")
    assert _audit(tmp_path)["status"] == "stopped"


def test_excel_trailing_empty_rows_ignored(make_case):
    d = make_case(C02, **C02_CLAIM)
    with open(d / "bill.csv", "a", encoding="utf-8") as f:
        f.write(",,,,,,\n,,,,,,\n")
    assert _payable(_audit(d)) == 44100.0


def test_cp1252_csv(make_case):
    d = make_case(C02, **C02_CLAIM)
    text = (d / "bill.csv").read_text(encoding="utf-8").replace("Pharmacy", "Pharmacy – café")
    (d / "bill.csv").write_bytes(text.encode("cp1252"))
    assert _payable(_audit(d)) == 44100.0


def test_parse_money_slash_dash_and_nonfinite():
    assert parse_money("1,20,000/-") == 120000.0
    assert parse_money("nan") is None and parse_money("inf") is None


def test_icu_keywords_and_word_boundaries():
    assert categorise("ICU Bed Charges", None) == "icu_rent"
    assert categorise("ICU Room Rent", None) == "icu_rent"
    assert categorise("Microbiology culture", None) == "diagnostics"
    assert categorise("Particulars", None) is None


def _pdf(path, rows, total, repeat_header=True):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=9)
    from fpdf.enums import TableHeadingsDisplay
    with pdf.table(col_widths=(24, 90, 14, 30, 32), repeat_headings=TableHeadingsDisplay.ON_TOP_OF_EVERY_PAGE if repeat_header else TableHeadingsDisplay.NONE) as t:
        t.row(["Date", "Description", "Qty", "Rate", "Amount"])
        for r in rows:
            t.row(r)
    pdf.cell(0, 8, f"Total: {total:.2f}")
    pdf.output(str(path))


def test_pdf_total_knee_row_kept(tmp_path):
    p = tmp_path / "bill.pdf"
    _pdf(p, [["11/03/2026", "Total Knee Replacement implant", "1", "90000.00", "90000.00"],
             ["11/03/2026", "Pharmacy", "1", "5000.00", "5000.00"]], 95000)
    out = pdfbill.read_bill_pdf(p)
    assert len(out["rows"]) == 2 and pdfbill.validate_rows(out["rows"], out["stated_total"]) == []


def test_pdf_multipage_without_repeated_header(tmp_path):
    p = tmp_path / "bill.pdf"
    rows = [["11/03/2026", f"Pharmacy item {i}", "1", "100.00", "100.00"] for i in range(120)]
    _pdf(p, rows, 12000, repeat_header=False)
    out = pdfbill.read_bill_pdf(p)
    assert len(out["rows"]) == 120


def test_pdf_unreadable(tmp_path):
    p = tmp_path / "bill.pdf"
    p.write_bytes(b"not a pdf")
    out = pdfbill.read_bill_pdf(p)
    assert any("unreadable" in e["detail"] for e in pdfbill.validate_rows(out["rows"], out["stated_total"], out.get("error")))


def _pdf_case(make_case, monkeypatch, tmp_path):
    d = make_case(C02, **C02_CLAIM)
    pdfbill.make_bill_pdf(d / "bill.csv", d / "bill.pdf", with_category=False)
    (d / "bill.csv").unlink()
    monkeypatch.setenv("CASES_DIR", str(d.parent))
    monkeypatch.setenv("OUTBOX_DIR", str(tmp_path / "outbox"))
    return d


def test_agent_cannot_choose_category(make_case, monkeypatch, tmp_path):
    d = _pdf_case(make_case, monkeypatch, tmp_path)
    rows = pdfbill.read_bill_pdf(d / "bill.pdf")["rows"]
    rows = [{**r, "category": "pharmacy", "category_given": "pharmacy"} for r in rows]
    assert "error" not in server.save_extracted_bill(d.name, len(rows), sum(r["amount"] for r in rows), rows=rows)
    assert _payable(_audit(d)) == 44100.0


def test_extraction_is_separate_file_and_refreshes(make_case, monkeypatch, tmp_path):
    d = _pdf_case(make_case, monkeypatch, tmp_path)
    p = server.read_bill_pdf(d.name)
    assert "row_count=" in server.save_extracted_bill(d.name)["error"]                   # the card must show what is saved
    assert "error" in server.save_extracted_bill(d.name, p["row_count"] + 1, p["rows_total"])  # and it must be the truth
    assert "error" in server.save_extracted_bill(d.name, p["row_count"], p["rows_total"] + 500)
    assert not (d / "bill.extracted.csv").exists()
    assert "error" not in server.save_extracted_bill(d.name, p["row_count"], p["rows_total"])
    assert not (d / "bill.csv").exists() and (d / "bill.extracted.csv").exists()
    assert _payable(_audit(d)) == 44100.0
    time.sleep(0.05)
    os.utime(d / "bill.pdf")  # judge regenerated the PDF -> must re-extract
    assert any(e["flag"] == "NEEDS_EXTRACTION" for e in load_case(d)["errors"])


def test_document_request_refused_in_waiting_period(make_case, monkeypatch, tmp_path):
    d = make_case(C02, **C02_CLAIM, policy_start_date="2026-03-01", documents_submitted=["claim_form"])
    monkeypatch.setenv("CASES_DIR", str(d.parent))
    monkeypatch.setenv("OUTBOX_DIR", str(tmp_path / "outbox"))
    assert "error" in server.send_document_request(d.name, "x", "y")


def test_total_regex_does_not_cross_lines():
    assert pdfbill.TOTAL_RE.findall("Total\n12,000.00") == []
