import csv

from fpdf import FPDF

from claimaudit import pdfbill
from claimaudit.headers import canonical, map_headers
from claimaudit.pipeline import run_case
from tests.test_review_fixes import C02_CLAIM

C02_LINES = [("Private Room Rent", 4, 6000, 24000), ("Nursing Charges", 4, 1000, 4000), ("Surgeon Fee", 1, 20000, 20000),
             ("OT Charges", 1, 10000, 10000), ("Pharmacy", 1, 15000, 15000), ("Ultrasound Abdomen", 1, 3000, 3000),
             ("Syringe consumables", 1, 2000, 2000)]


def test_canonical_synonyms():
    assert canonical("Particulars") == "description"
    assert canonical("Amount (Rs.)") == "amount"
    assert canonical(" Units ") == "qty"
    assert canonical("Unit Price") == "rate"
    assert canonical("Date of Service") == "date"
    assert canonical("Sl. No.") == "row"
    assert canonical("GST %") is None


def test_amount_prefers_net_or_total():
    assert map_headers(["Particulars", "Amount", "Net Amount"])["amount"] == 2
    assert map_headers(["Particulars", "Gross", "Total"])["amount"] == 2


def _bill(d, header, rows):
    (d / "bill.csv").unlink()
    with open(d / "bill.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def test_csv_with_synonym_headers_and_extra_columns(make_case):
    d = make_case([{"description": "x", "amount": 1}], **{**C02_CLAIM, "bill_total_stated": 78000})
    _bill(d, ["Sl. No.", "Date", "Particulars", "HSN Code", "Units", "Unit Price", "Amount (Rs.)"],
          [(i, "11/03/2026", desc, "9993", q, f"{r:,}", f"₹{a:,}") for i, (desc, q, r, a) in enumerate(C02_LINES, 1)])
    assert run_case(d)["summary"]["payable"]["value"] == 44100.0


def test_amount_only_bill(make_case):
    d = make_case([{"description": "x", "amount": 1}], **{**C02_CLAIM, "bill_total_stated": 78000, "room_days": 4})
    _bill(d, ["Date", "Particulars", "Amount"], [("2026-03-11", desc, a) for desc, q, r, a in C02_LINES])
    res = run_case(d)
    assert res["status"] == "ok" and res["summary"]["payable"]["value"] == 44100.0


def test_rate_without_qty_must_match_amount(make_case):
    d = make_case([{"description": "x", "amount": 1}], **{**C02_CLAIM, "bill_total_stated": 24000})
    _bill(d, ["Date", "Particulars", "Rate", "Amount"], [("2026-03-11", "Private Room Rent", 6000, 24000)])
    res = run_case(d)
    flag = next(f for f in res["flags"] if f["flag"] == "LINE_MISMATCH")
    assert res["status"] == "stopped" and flag["fix"]


def test_every_stop_flag_has_a_fix(make_case):
    d = make_case([{"description": "Mystery", "amount": 5}], policy_id="gold", bill_total_stated=99)
    res = run_case(d)
    assert res["status"] == "stopped" and all(f.get("fix") for f in res["flags"])


def _pdf(path, header, rows, total_line):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=9)
    with pdf.table() as t:
        t.row(header)
        for r in rows:
            t.row([str(c) for c in r])
    pdf.cell(0, 8, total_line)
    pdf.output(str(path))


def test_pdf_with_alt_headers_and_net_payable(tmp_path):
    p = tmp_path / "bill.pdf"
    _pdf(p, ["S.No", "Date", "Particulars", "Amount (Rs.)"], [(i, "11/03/2026", d, f"{a:,}") for i, (d, q, r, a) in enumerate(C02_LINES, 1)],
         "Net Payable: Rs. 78,000/-")
    out = pdfbill.read_bill_pdf(p)
    assert out["stated_total"] == 78000.0 and len(out["rows"]) == 7
    assert pdfbill.validate_rows(out["rows"], out["stated_total"]) == []


def test_fix_shown_in_report_and_card(make_case):
    from claimaudit.card import check_openui, render_card
    from claimaudit.report import render_markdown
    res = run_case(make_case([{"description": "Pharmacy", "amount": 100}], bill_total_stated=5))
    assert "Fix:" in render_markdown(res)
    card = render_card(res)
    assert '"How to fix"' in card and check_openui(card) == []


def test_total_row_inside_table_skipped_whatever_column(tmp_path):
    p = tmp_path / "bill.pdf"
    rows = [("11/03/2026", d, f"{r:,}", f"{a:,}", q) for d, q, r, a in C02_LINES] + [("", "Total", "78,000", "", "")]
    _pdf(p, ["Date", "Particulars", "Rate", "Amount", "Qty"], rows, "Total: 78,000")
    out = pdfbill.read_bill_pdf(p)
    assert len(out["rows"]) == 7 and pdfbill.validate_rows(out["rows"], out["stated_total"]) == []
    p2 = tmp_path / "b2.pdf"
    _pdf(p2, ["Date", "Amount", "Particulars"], [("11/03/2026", f"{a:,}", d) for d, q, r, a in C02_LINES] + [("", "", "78,000.00")], "Total: 78,000")
    out2 = pdfbill.read_bill_pdf(p2)  # a bare number in the description column is not a labelled total: flagged by row
    assert len(out2["rows"]) == 8 and any("row 8" in e["detail"] for e in pdfbill.validate_rows(out2["rows"], out2["stated_total"]))


def test_csv_total_row_skipped(make_case):
    d = make_case([{"description": "x", "amount": 1}], **{**C02_CLAIM, "bill_total_stated": 78000})
    _bill(d, ["Date", "Particulars", "Amount"], [("2026-03-11", desc, a) for desc, q, r, a in C02_LINES] + [("", "Grand Total", 78000)])
    assert run_case(d)["summary"]["payable"]["value"] == 44100.0
