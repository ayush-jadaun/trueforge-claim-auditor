import json
from datetime import date

import pytest

from claimaudit import server
from claimaudit.escalation import check_escalation
from claimaudit.pipeline import run_case
from tests.test_review_fixes import C02, C02_CLAIM


def _reply(d, **kw):
    base = {"grievance_reference": "GRV-1", "grievance_date": "2026-04-01", "reply_date": None, "decision": "none",
            "amount_paid_on_grievance": 0, "court_case_pending": False, "as_of": "2026-04-11"}
    (d / "insurer_reply.json").write_text(json.dumps({**base, **kw}), encoding="utf-8")


def _esc(make_case, claim_over=None, **kw):
    d = make_case(C02, **{**C02_CLAIM, **(claim_over or {})})
    _reply(d, **kw)
    return check_escalation(d, run_case(d))


def _route(e, name):
    return next(r for r in e["routes"] if r["name"] == name)


def test_no_reply_within_14_days_wait(make_case):
    e = _esc(make_case)
    assert e["status"] == "wait" and e["follow_up_date"] == "2026-04-15" and e["remaining"] == 4100.0


def test_no_reply_after_14_days_bima_bharosa_only(make_case):
    e = _esc(make_case, as_of="2026-04-20")
    assert e["status"] == "bima_bharosa"
    assert _route(e, "IRDAI Bima Bharosa")["eligible"] and not _route(e, "Insurance Ombudsman")["eligible"]
    assert _route(e, "Insurance Ombudsman")["from"] == "2026-05-01"


def test_no_reply_after_one_month_ombudsman(make_case):
    e = _esc(make_case, as_of="2026-05-10")
    o = _route(e, "Insurance Ombudsman")
    assert e["status"] == "ombudsman" and o["eligible"] and o["deadline"] == "2027-05-01" and "14(3)" in o["rule"]


def test_rejected_ombudsman_deadline_from_reply(make_case):
    e = _esc(make_case, decision="rejected", reply_date="10/04/2026", as_of="2026-04-12")
    assert e["status"] == "ombudsman" and _route(e, "Insurance Ombudsman")["deadline"] == "2027-04-10"


def test_late_after_one_year(make_case):
    e = _esc(make_case, decision="rejected", reply_date="2025-01-10", grievance_date="2025-01-01", as_of="2026-04-12")
    assert e["status"] == "late" and "14(4)" in _route(e, "Insurance Ombudsman")["rule"]


def test_court_case_not_maintainable(make_case):
    e = _esc(make_case, decision="rejected", reply_date="2026-04-10", court_case_pending=True, as_of="2026-04-12")
    assert e["status"] == "not_maintainable" and "14(5)" in _route(e, "Insurance Ombudsman")["rule"]


def test_over_50_lakh_ombudsman_ineligible(make_case):
    rows = [{"description": "Surgeon Fee", "amount": 6000000}]
    d = make_case(rows, policy_id="plus", room_days=0, sum_insured=10000000, sum_insured_remaining=10000000, insurer_settled_amount=0)
    _reply(d, decision="rejected", reply_date="2026-04-10", as_of="2026-04-12")
    e = check_escalation(d, run_case(d))
    o = _route(e, "Insurance Ombudsman")
    assert not o["eligible"] and "50,00,000" in o["reason"] and _route(e, "IRDAI Bima Bharosa")["eligible"]


def test_partial_payment_covers_remaining_resolved(make_case):
    assert _esc(make_case, decision="partial", reply_date="2026-04-10", amount_paid_on_grievance=4100)["status"] == "resolved"


def test_accepted_but_short_is_partial(make_case):
    e = _esc(make_case, decision="accepted", reply_date="2026-04-10", amount_paid_on_grievance=1000, as_of="2026-04-12")
    assert e["status"] == "ombudsman" and e["remaining"] == 3100.0 and e["decision"] == "partial"


def test_nothing_to_escalate_without_shortfall(make_case):
    assert _esc(make_case, {"insurer_settled_amount": 44100})["status"] == "nothing_to_escalate"


def test_missing_as_of_defaults_to_today(make_case):
    d = make_case(C02, **C02_CLAIM)
    _reply(d, as_of=None, grievance_date=date.today().isoformat())
    assert check_escalation(d, run_case(d))["as_of"] == date.today().isoformat()


def test_grievance_not_in_outbox_flag_and_tools(make_case, tmp_path, monkeypatch):
    d = make_case(C02, **C02_CLAIM)
    _reply(d, decision="rejected", reply_date="2026-04-10", as_of="2026-04-12")
    monkeypatch.setenv("CASES_DIR", str(d.parent))
    monkeypatch.setenv("OUTBOX_DIR", str(tmp_path / "outbox"))
    out = server.check_escalation(d.name)
    assert "GRIEVANCE_NOT_IN_OUTBOX" in out["flags"] and "```openui" in out["card"]
    assert "error" not in server.file_ombudsman_complaint(d.name, "complaint text")
    assert list((tmp_path / "outbox" / "ombudsman").glob("*.json"))
    _reply(d, as_of="2026-04-05")  # still waiting -> no ombudsman, no bima bharosa yet
    assert "error" in server.file_ombudsman_complaint(d.name, "x")
    assert "error" in server.file_bima_bharosa_complaint(d.name, "x")


@pytest.mark.parametrize("kw", [dict(), dict(as_of="2026-04-20"), dict(as_of="2026-05-10"),
                                dict(decision="rejected", reply_date="2025-01-10", grievance_date="2025-01-01", as_of="2026-04-12"),
                                dict(decision="partial", reply_date="2026-04-10", amount_paid_on_grievance=4100)])
def test_escalation_cards_are_valid(make_case, kw):
    from claimaudit.card import check_openui, render_escalation_card
    assert check_openui(render_escalation_card("c", _esc(make_case, **kw))) == []


def test_after_reply_audit_recommends_escalate_and_blocks_second_grievance(make_case, tmp_path, monkeypatch):
    d = make_case(C02, **C02_CLAIM)
    _reply(d, decision="rejected", reply_date="2026-04-10", as_of="2026-04-12")
    assert run_case(d)["recommended_action"] == "escalate"
    monkeypatch.setenv("CASES_DIR", str(d.parent))
    monkeypatch.setenv("OUTBOX_DIR", str(tmp_path / "outbox"))
    assert "error" in server.submit_grievance(d.name, "again")
    from claimaudit.card import render_card
    assert 'Button("Check escalation options"' in render_card(run_case(d))


def test_ombudsman_rules_never_decide_the_bima_bharosa_route(make_case):
    """Judge 6: Rules 14(4)/14(5) are Ombudsman rules; they were cited to block Bima Bharosa."""
    late = _esc(make_case, decision="rejected", reply_date="2025-01-10", grievance_date="2025-01-01", as_of="2026-04-12")
    court = _esc(make_case, decision="rejected", reply_date="2026-04-10", court_case_pending=True, as_of="2026-04-12")
    for e in (late, court):
        assert "Ombudsman Rules" not in _route(e, "IRDAI Bima Bharosa")["rule"]
        assert "Ombudsman Rules" in _route(e, "Insurance Ombudsman")["rule"]


def test_a_matter_already_decided_by_a_court_is_not_maintainable(make_case):
    e = _esc(make_case, decision="rejected", reply_date="2026-04-10", court_decided=True, as_of="2026-04-12")
    assert e["status"] == "not_maintainable" and "already decided" in _route(e, "Insurance Ombudsman")["reason"]
    assert not any(r["eligible"] for r in e["routes"])
    assert _esc(make_case, decision="rejected", reply_date="2026-04-10", court_decided="maybe", as_of="2026-04-12").get("error") \
        or _esc(make_case, decision="rejected", reply_date="2026-04-10", court_decided="maybe", as_of="2026-04-12")["status"] == "invalid"
