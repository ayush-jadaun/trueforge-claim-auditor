"""Judge 4's messy inputs: lakh amounts, month-name dates, a category label that is not one of the 12, policy id case."""
from datetime import date

from claimaudit.categories import categorise
from claimaudit.loader import parse_date, parse_money
from claimaudit.pipeline import run_case


def test_lakh_and_crore_amounts():
    assert parse_money("1.25 lakh") == 125000.0 and parse_money("2 Lakhs") == 200000.0 and parse_money("₹1.5 lac") == 150000.0
    assert parse_money("1 crore") == 10000000.0 and parse_money("1,25,000") == 125000.0 and parse_money("lakh") is None


def test_month_name_dates_are_read_day_first():
    assert parse_date("05 Mar 2026") == parse_date("5 March 2026") == parse_date("Mar 5, 2026") == date(2026, 3, 5)
    assert parse_date("05/03/2026") == date(2026, 3, 5) and parse_date("05.03.2026") == date(2026, 3, 5)
    assert parse_date("31 Feb 2026") is None and parse_date("someday") is None


def test_an_invalid_category_label_falls_back_to_the_keyword_table():
    assert categorise("Room Rent", "Room") == "room_rent" and categorise("Admission Kit", "Misc") == "non_payable"
    assert categorise("Zorvex wrap", "Misc") is None          # still unknown -> stops and asks
    assert categorise("Room Rent", "pharmacy") == "pharmacy"  # a valid label is used as given


def test_invalid_label_is_cited_and_the_audit_runs(make_case):
    res = run_case(make_case([{"description": "Pharmacy", "amount": 3000, "category": "Medicines"}],
                             policy_id="Plus", room_days=0, insurer_settled_amount=3000))
    assert res["status"] == "ok" and res["summary"]["payable"]["value"] == 3000.0
    assert "'Medicines' is not one of the 12" in res["lines"][0]["category_source"]
