"""Fixes for the three deferred v3 minors."""
import csv

from claimaudit import pdfbill
from claimaudit.estimate import estimate
from claimaudit.pipeline import run_case
from tests.test_estimate import _case
from tests.test_headers import C02_CLAIM, C02_LINES, _bill, _pdf


# 1. dateless rows: only labelled totals or unlabelled running totals are skipped; anything else is flagged by row
def test_dateless_code_row_is_flagged_by_row(make_case):
    d = make_case([{"description": "x", "amount": 1}], **{**C02_CLAIM, "bill_total_stated": 78500})
    _bill(d, ["Date", "Particulars", "Amount"], [("2026-03-11", desc, a) for desc, q, r, a in C02_LINES] + [("", "80053", 500)])
    res = run_case(d)
    assert res["status"] == "stopped"
    assert any(f["flag"] == "MISSING_FIELD" and "row 8" in f["detail"] and "date" in f["detail"] for f in res["flags"])


def test_unlabelled_running_total_is_skipped(make_case):
    d = make_case([{"description": "x", "amount": 1}], **{**C02_CLAIM, "bill_total_stated": 78000})
    _bill(d, ["Date", "Particulars", "Amount"], [("2026-03-11", desc, a) for desc, q, r, a in C02_LINES] + [("", "", 78000)])
    assert run_case(d)["summary"]["payable"]["value"] == 44100.0


def test_pdf_unlabelled_total_skipped_but_odd_row_kept(tmp_path):
    p = tmp_path / "b.pdf"
    _pdf(p, ["Date", "Particulars", "Amount"], [("11/03/2026", d, f"{a:,}") for d, q, r, a in C02_LINES] + [("", "", "78,000")], "Total: 78,000")
    assert len(pdfbill.read_bill_pdf(p)["rows"]) == 7
    p2 = tmp_path / "b2.pdf"
    _pdf(p2, ["Date", "Particulars", "Amount"], [("11/03/2026", d, f"{a:,}") for d, q, r, a in C02_LINES] + [("", "80053", "500")], "Total: 78,500")
    out = pdfbill.read_bill_pdf(p2)
    assert len(out["rows"]) == 8 and any("row 8" in e["detail"] for e in pdfbill.validate_rows(out["rows"], out["stated_total"]))


# 2. what-if lowers each room row's per-day rate to the limit separately
def test_what_if_mixed_room_types(tmp_path):
    d = _case(tmp_path)  # basic, SI 3,00,000 -> cap 3,000/day, room_days 4
    with open(d / "quote.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date", "description", "qty", "rate", "amount"])
        w.writerows([("2026-03-11", "General Ward Charges", 2, 2000, 4000), ("2026-03-12", "Private Room Charges", 2, 10000, 20000),
                     ("2026-03-11", "Pharmacy", 1, 10000, 10000)])
    e = estimate(d)
    # as quoted: room 24,000 / 4 days = 6,000/day -> ratio 0.5 on room; pharmacy full -> admissible 22,000, co-pay 2,200 -> covers 19,800
    assert (e["quote_total"], e["insurer_covers"], e["you_pay"]) == (34000.0, 19800.0, 14200.0)
    # what-if: ward stays 2,000/day, private lowered to 3,000/day -> room 10,000; ratio 1 -> admissible 20,000, co-pay 2,000
    w = e["what_if"]
    assert (w["quote_total"], w["insurer_covers"], w["you_pay"], w["saving"]) == (20000.0, 18000.0, 2000.0, 12200.0)


# 3. ambiguous headers no longer hijack columns
def test_type_mrp_unit_columns_are_ignored(make_case):
    d = make_case([{"description": "x", "amount": 1}], **{**C02_CLAIM, "bill_total_stated": 78000})
    _bill(d, ["Type", "Date", "Particulars", "MRP", "Unit", "Qty", "Rate", "Amount"],
          [("IPD", "2026-03-11", desc, round(r * 1.1, 2), "Nos", q, r, a) for desc, q, r, a in C02_LINES])
    assert run_case(d)["summary"]["payable"]["value"] == 44100.0
