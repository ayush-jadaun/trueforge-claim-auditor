"""Regression tests for the v3 final-review findings."""
import csv
import json

from claimaudit import pdfbill, server
from claimaudit.estimate import estimate
from claimaudit.pipeline import run_case
from tests.test_estimate import EST, QUOTE, _case
from tests.test_headers import _bill, _pdf


def _quote(d, rows):
    with open(d / "quote.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date", "description", "qty", "rate", "amount"])
        w.writerows(rows)


# 1-2: estimator must stop cleanly, never crash
def test_estimate_missing_amount_stops(tmp_path):
    d = _case(tmp_path)
    _quote(d, [("2026-12-21", "Pharmacy", 1, 15000, "")])
    e = estimate(d)
    assert e["status"] == "stopped" and all(f.get("fix") for f in e["flags"])


def test_estimate_comma_money_and_non_object(tmp_path):
    d = _case(tmp_path, sum_insured="3,00,000", sum_insured_remaining="₹3,00,000")
    assert estimate(d)["you_pay"] == 33900.0
    (d / "estimate.json").write_text("[]")
    assert estimate(d)["status"] == "stopped"


# 3: service date beats bill date
def test_service_date_beats_bill_date(make_case):
    d = make_case([{"description": "x", "amount": 1}], policy_id="plus", room_days=0, bill_total_stated=4000)
    _bill(d, ["Bill Date", "Service Date", "Particulars", "Amount"],
          [("2026-03-13", "2026-03-11", "CBC Blood Test", 2000), ("2026-03-13", "2026-03-12", "CBC Blood Test", 2000)])
    assert run_case(d)["summary"]["payable"]["value"] == 4000.0


# 4: no room what-if inside a waiting period
def test_no_what_if_in_waiting_period(tmp_path):
    e = estimate(_case(tmp_path, policy_start_date="2026-12-01"))
    assert e["insurer_covers"] == 0.0 and e["what_if"] is None


# 7: what-if uses the room rows the engine actually pays
def test_what_if_ignores_out_of_window_room_row(tmp_path):
    d = _case(tmp_path)
    rows = [("2026-03-11", desc, q, r, q * r) for desc, q, r in QUOTE] + [("2026-01-01", "Room Rent", 1, 6000, 6000)]
    _quote(d, rows)
    w = estimate(d)["what_if"]
    assert w["quoted_room_per_day"] == 6000.0 and w["saving"] == 27300.0


# 5: stopped estimates get stop-specific next steps
def test_stopped_estimate_next_steps(tmp_path, monkeypatch):
    d = _case(tmp_path)
    _quote(d, [("2026-12-21", "Facility fee", 1, 750, 750)])
    monkeypatch.setenv("CASES_DIR", str(d.parent))
    out = server.estimate_out_of_pocket(d.name)
    assert out["status"] == "stopped" and "you would pay" not in out["next_steps"].lower() and "fix" in out["next_steps"].lower()


# 6: batch agent keeps preloaded tools so disable_tools is enforced without the call_tool wrapper
def test_batch_agent_preloads_tools():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import setup_agent
    assert setup_agent.manifest("x/y", "c", batch=True).mcp_servers[0].preload is True


# 8: percentages and small numbers on Total lines are not the total
def test_total_line_ignores_percent(tmp_path):
    p = tmp_path / "b.pdf"
    _pdf(p, ["Date", "Particulars", "Amount"], [("11/03/2026", "Pharmacy", "1,20,000")], "Total Amount (incl. 18% GST): 1,20,000")
    assert pdfbill.read_bill_pdf(p)["stated_total"] == 120000.0


# 10: unrecognised headers explained
def test_unrecognised_headers_flag(make_case):
    d = make_case([{"description": "x", "amount": 1}], bill_total_stated=100)
    _bill(d, ["Item Name", "Amt"], [("Pharmacy", 100)])
    res = run_case(d)
    assert res["status"] == "stopped" and any("columns" in f["detail"].lower() and "Particulars" in f.get("fix", "") for f in res["flags"])


# 11: unknown policy wording file lists the available ones
def test_unknown_wording_lists_files():
    out = server.read_policy_pdf("nope.pdf")
    assert "error" in out and "metro-care.pdf" in out["error"]
