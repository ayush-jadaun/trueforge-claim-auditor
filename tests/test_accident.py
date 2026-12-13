"""Judge 10: an accident inside the 30-day initial waiting period is covered (IRDAI standard exclusion Excl03)."""
import json

from claimaudit import guidance, server
from claimaudit.pipeline import run_case

ROWS = [{"description": "Room Rent", "amount": 7500, "qty": 3, "rate": 2500}, {"description": "Pharmacy", "amount": 5000}]
DAY10 = dict(policy_id="basic", sum_insured=300000, sum_insured_remaining=300000, policy_start_date="2026-03-01",
             admission_date="2026-03-11", discharge_date="2026-03-14", room_days=3, insurer_settled_amount=0)


def _env(d, monkeypatch, tmp_path):
    monkeypatch.setenv("CASES_DIR", str(d.parent))
    monkeypatch.setenv("OUTBOX_DIR", str(tmp_path / "outbox"))
    return d.name


def test_accident_inside_initial_wait_is_covered(make_case):
    res = run_case(make_case(ROWS, is_accident=True, **DAY10))
    flags = {f["flag"]: f for f in res["flags"]}
    assert "WAITING_PERIOD" not in flags and "Excl03" in flags["ACCIDENT_EXCEPTION"]["detail"]
    assert flags["ACCIDENT_EXCEPTION"]["source"] == "claim.json:is_accident"
    assert res["summary"]["payable"]["value"] == 11250.0 and res["recommended_action"] == "grievance"
    assert "ask_accident" not in res


def test_unstated_cause_zeroes_it_and_asks(make_case, monkeypatch, tmp_path):
    d = make_case(ROWS, **DAY10)
    res = run_case(d)
    assert res["summary"]["payable"]["value"] == 0 and res["ask_accident"] is True
    assert "accident" in next(f["detail"] for f in res["flags"] if f["flag"] == "WAITING_PERIOD")
    out = server.audit_claim(_env(d, monkeypatch, tmp_path))
    assert out["next_steps"] == guidance.ACCIDENT_CHECK and "ask_user_question" in out["next_steps"]


def test_illness_stated_is_not_asked_and_stays_zero(make_case):
    res = run_case(make_case(ROWS, is_accident=False, **DAY10))
    assert res["summary"]["payable"]["value"] == 0 and "ask_accident" not in res


def test_accident_does_not_lift_the_pre_existing_wait(make_case):
    res = run_case(make_case(ROWS, is_accident=True, is_pre_existing=True, **DAY10))
    assert {f["flag"] for f in res["flags"]} >= {"ACCIDENT_EXCEPTION", "WAITING_PERIOD"}
    assert res["summary"]["payable"]["value"] == 0


def test_mark_accident_records_the_humans_answer(make_case, monkeypatch, tmp_path):
    d = make_case(ROWS, **DAY10)
    cid = _env(d, monkeypatch, tmp_path)
    out = server.mark_accident(cid)
    assert out["saved"] is True and json.loads((d / "facts.json").read_text(encoding="utf-8"))["set_by"] == "human"
    res = run_case(d)
    assert res["summary"]["payable"]["value"] == 11250.0
    assert next(f for f in res["flags"] if f["flag"] == "ACCIDENT_EXCEPTION")["source"] == "set by human (facts.json)"
    assert "next_steps" not in server.audit_claim(cid) or server.audit_claim(cid)["next_steps"] != guidance.ACCIDENT_CHECK


def test_mark_accident_is_refused_where_it_changes_nothing_or_contradicts(make_case, monkeypatch, tmp_path):
    d = make_case(ROWS, **{**DAY10, "policy_start_date": "2025-01-01"})  # long after the initial wait
    assert "error" in server.mark_accident(_env(d, monkeypatch, tmp_path))
    d.joinpath("claim.json").write_text(json.dumps({**json.loads(d.joinpath("claim.json").read_text()), "policy_start_date": "2026-03-01",
                                                    "is_accident": False}), encoding="utf-8")
    assert "error" in server.mark_accident(d.name) and not (d / "facts.json").exists()
    assert "error" in server.mark_accident("..")


def test_a_bad_is_accident_value_stops(make_case):
    res = run_case(make_case(ROWS, is_accident="maybe", **DAY10))
    assert res["status"] == "stopped" and "MISSING_FIELD" in {f["flag"] for f in res["flags"]}


def test_uniform_tariff_hospital_gets_no_proportionate_cut(make_case):
    """Judge 10: a hospital that bills every room category alike cannot have the other charges cut proportionately
    (REG-NO-PROP-UNIFORM); the room rent is still capped."""
    rows = [{"description": "Room Rent", "amount": 18000, "qty": 3, "rate": 6000}, {"description": "Consultation", "amount": 6000},
            {"description": "Pharmacy", "amount": 5000}]
    claim = dict(policy_id="basic", sum_insured=300000, sum_insured_remaining=300000, room_days=3, insurer_settled_amount=0)
    normal = run_case(make_case(rows, **claim))
    lines = {l["row"]: l["admissible"] for l in normal["lines"]}
    assert lines == {1: 9000.0, 2: 3000.0, 3: 5000.0}  # room 3,000/6,000 = 0.5: room and consultation halved
    uniform = run_case(make_case(rows, hospital_uniform_tariff=True, **claim))
    lines = {l["row"]: l["admissible"] for l in uniform["lines"]}
    assert lines == {1: 9000.0, 2: 6000.0, 3: 5000.0}  # only the room rent is capped
    assert "NO_PROPORTIONATE_UNIFORM_TARIFF" in {f["flag"] for f in uniform["flags"]}
    assert uniform["summary"]["payable"]["value"] == 18000.0  # (9,000 + 6,000 + 5,000) - 10% co-pay
