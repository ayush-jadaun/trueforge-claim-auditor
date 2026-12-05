import json

from claimaudit.engine import audit
from claimaudit.loader import load_case
from claimaudit.policy import load_policy
from claimaudit.report import render_markdown, write_audit_json
from tests.test_engine import BASE_ROWS


def _res(make_case, **over):
    case = load_case(make_case(BASE_ROWS, **over))
    return audit(case, load_policy(case["claim"]["policy_id"]))


def test_report_verdict_and_sources(make_case):
    md = render_markdown(_res(make_case, insurer_settled_amount=30000))
    assert "Insurer underpaid by ₹2,625.00" in md
    assert "₹32,625.00" in md and "after sub-limit minus co-pay" in md
    assert "bill.csv row 2" in md and "BASIC §4.3" in md
    assert "Proposed action: grievance" in md


def test_report_overpaid_and_stopped(make_case):
    assert "Insurer overpaid" in render_markdown(_res(make_case, policy_start_date="2026-03-01", insurer_settled_amount=500))
    md = render_markdown(_res(make_case, bill_total_stated=1))
    assert "NEEDS HUMAN REVIEW" in md and "TOTAL_MISMATCH" in md and "Payable" not in md


def test_write_audit_json(make_case, tmp_path):
    res = _res(make_case)
    write_audit_json(tmp_path, res)
    assert json.loads((tmp_path / "audit.json").read_text(encoding="utf-8"))["summary"]["payable"]["value"] == 32625.0
