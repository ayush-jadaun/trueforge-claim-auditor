from pathlib import Path

from claimaudit.pipeline import run_case
from claimaudit.rights import rules
from claimaudit.score import check_chat, run_pipeline
from claimaudit.textcheck import check_text

CASES = Path(__file__).parent / "cases"


def test_chat_checks_category_totals_without_relaxing_letter_gate():
    d = CASES / "j07-normal"
    audit = run_pipeline(d)
    assert check_chat("Rs 14,300 and Rs 9,533.33", audit, d)["ok"]
    assert not check_chat("Rs 14,301", audit, d)["ok"]
    assert not check_text("Rs 14,300", audit, "complaint")["ok"]


def test_pdf_gap_and_stopped_case_source_rate():
    d = CASES / "j02-hard"
    result = run_pipeline(d)
    assert check_chat("The PDF differs by Rs 5,500", result, d)["ok"]
    assert not check_chat("The PDF differs by Rs 5,501", result, d)["ok"]
    d = CASES / "j07-hard"
    assert check_chat("Rs 5,000 per day", run_pipeline(d), d)["ok"]


def test_regulatory_scopes():
    assert all(r["source_url"].startswith("https://") and len(r["source_url"].split("/")) > 4
               for r in rules().values())
    assert "Schedule III" in rules()["REG-PED-36"]["circular"]
    assert "para 6" in rules()["REG-NO-PROP-UNIFORM"]["circular"]
    assert not rules()["REG-NO-PROP-UNIFORM"]["verified"]
    assert rules()["REG-NO-PROP-ICU"]["status"] == "superseded"
    assert "consolidation_url" in rules()["REG-CANNOT-EXCLUDE"]
    assert "Product Management Committee" in rules()["REG-CRC"]["summary"]


def test_specific_wait_accident_exception(make_case):
    for cause, expected in [(True, 9000), (False, 0)]:
        d = make_case([dict(description="Surgeon fee", amount=10000)],
                      procedure="knee_replacement", policy_start_date="2025-09-01", is_accident=cause)
        res = run_case(d)
        assert res["summary"]["payable"]["value"] == expected
