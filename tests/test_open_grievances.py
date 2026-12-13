"""list_open_grievances / escalation.open_grievances, the no-reply fallback and the shared insurer-reply builder."""
import json
import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

from claimaudit import escalation, server
from claimaudit.escalation import check_escalation, make_reply, open_grievances
from claimaudit.pipeline import run_case
from tests.test_review_fixes import C02, C02_CLAIM

TODAY = date(2026, 6, 1)
ROOT = Path(__file__).resolve().parent.parent


def _ts(day: date) -> str:
    return day.strftime("%Y%m%d") + "120000000000"


def _file(outbox: Path, kind: str, prefix: str, case_id: str, day: date) -> str:
    ref = f"{prefix}-{case_id}-{_ts(day)}"
    (outbox / kind).mkdir(parents=True, exist_ok=True)
    (outbox / kind / f"{ref}.json").write_text(json.dumps({"reference": ref, "case_id": case_id, "text": "x"}), encoding="utf-8")
    return ref


@pytest.fixture
def setup(make_case, tmp_path):
    """(case dir, outbox) with the C02 claim (shortfall 4,100)."""
    d = make_case(C02, **C02_CLAIM)
    return d, tmp_path / "outbox"


def _item(d, outbox, today=TODAY):
    out = open_grievances(d.parent, outbox, today)
    assert out["as_of"] == today.isoformat()
    return next(i for i in out["items"] if i["case_id"] == d.name)


def test_no_grievance_no_items_and_check_keeps_no_reply_file(setup):
    d, outbox = setup
    assert open_grievances(d.parent, outbox, TODAY)["items"] == []
    assert check_escalation(d, run_case(d), outbox, TODAY)["status"] == "no_reply_file"


def test_wait_inside_14_days_with_no_reply_recorded(setup):
    d, outbox = setup
    ref = _file(outbox, "insurer", "GRV", d.name, TODAY - timedelta(days=5))
    i = _item(d, outbox)
    assert i["reference"] == ref and i["status"] == "wait" and not i["due"] and i["reply"] is None
    assert i["age_days"] == 5 and i["days_left_in_window"] == 9 and i["follow_up_date"] == (TODAY + timedelta(days=9)).isoformat()
    assert i["amount_in_dispute"] == 4100.0 and i["filed"] == {"bima_bharosa": None, "ombudsman": None}


def test_silence_after_14_days_is_due_for_bima_bharosa(setup):
    d, outbox = setup
    _file(outbox, "insurer", "GRV", d.name, TODAY - timedelta(days=20))
    i = _item(d, outbox)
    bb = next(r for r in i["routes"] if r["name"] == escalation.BB)
    omb = next(r for r in i["routes"] if r["name"] == escalation.OMB)
    assert i["status"] == "bima_bharosa" and i["due"] and bb["eligible"] and not omb["eligible"]


def test_silence_after_one_month_is_due_for_ombudsman(setup):
    d, outbox = setup
    _file(outbox, "insurer", "GRV", d.name, TODAY - timedelta(days=40))
    i = _item(d, outbox)
    assert i["status"] == "ombudsman" and i["due"] and i["days_left_in_window"] > 300


def test_filed_already_is_not_due(setup):
    d, outbox = setup
    day = TODAY - timedelta(days=40)
    _file(outbox, "insurer", "GRV", d.name, day)
    bb = _file(outbox, "bima_bharosa", "BB", d.name, TODAY - timedelta(days=10))
    assert _item(d, outbox)["due"]  # Ombudsman still open
    omb = _file(outbox, "ombudsman", "OMB", d.name, TODAY - timedelta(days=1))
    i = _item(d, outbox)
    assert i["filed"] == {"bima_bharosa": bb, "ombudsman": omb} and not i["due"]


def test_filed_from_index_only(setup):
    d, outbox = setup
    _file(outbox, "insurer", "GRV", d.name, TODAY - timedelta(days=20))
    (outbox / "index.json").write_text(json.dumps({f"bima_bharosa:{d.name}:abc": "BB-x-1"}), encoding="utf-8")
    i = _item(d, outbox)
    assert i["filed"]["bima_bharosa"] == "BB-x-1" and not i["due"]


def test_resolved_after_reply_pays_the_shortfall(setup):
    d, outbox = setup
    ref = _file(outbox, "insurer", "GRV", d.name, TODAY - timedelta(days=12))
    reply = make_reply(outbox, d.name, "partial", paid=4100, today=TODAY)
    escalation.write_reply(d, reply)
    i = _item(d, outbox)
    assert reply["grievance_reference"] == ref and i["status"] == "resolved" and not i["due"]
    assert i["reply"] == {"decision": "partial", "reply_date": reply["reply_date"], "paid": 4100.0}


def test_latest_grievance_wins_and_case_ids_match_exactly(setup):
    d, outbox = setup
    _file(outbox, "insurer", "GRV", d.name, TODAY - timedelta(days=40))
    newer = _file(outbox, "insurer", "GRV", d.name, TODAY - timedelta(days=3))
    _file(outbox, "insurer", "GRV", d.name + "-other", TODAY - timedelta(days=90))  # another case; not a case folder here
    out = open_grievances(d.parent, outbox, TODAY)
    assert [i["case_id"] for i in out["items"]] == [d.name] and out["items"][0]["reference"] == newer
    assert out["items"][0]["status"] == "wait"


def test_fallback_marks_the_reply_as_assumed(setup):
    d, outbox = setup
    ref = _file(outbox, "insurer", "GRV", d.name, TODAY - timedelta(days=20))
    e = check_escalation(d, run_case(d), outbox, TODAY)
    assert e["reply_assumed"] and e["decision"] == "none" and e["grievance_reference"] == ref
    assert e["grievance_date"] == (TODAY - timedelta(days=20)).isoformat() and e["as_of"] == TODAY.isoformat()
    assert "GRIEVANCE_NOT_IN_OUTBOX" not in e["flags"]


def test_fallback_lets_the_gated_filing_through_after_14_days(setup, monkeypatch):
    d, outbox = setup
    monkeypatch.setenv("CASES_DIR", str(d.parent))
    monkeypatch.setenv("OUTBOX_DIR", str(outbox))
    _file(outbox, "insurer", "GRV", d.name, date.today() - timedelta(days=5))
    assert "error" in server.file_bima_bharosa_complaint(d.name, "complaint about ₹4,100")
    for f in (outbox / "insurer").glob("*.json"):
        f.unlink()
    _file(outbox, "insurer", "GRV", d.name, date.today() - timedelta(days=20))
    out = server.file_bima_bharosa_complaint(d.name, "Complaint: the insurer has not replied; ₹4,100 is in dispute.")
    assert out.get("filed") and "error" in server.file_ombudsman_complaint(d.name, "x")
    tool = server.list_open_grievances()
    assert tool["items"][0]["filed"]["bima_bharosa"] == out["reference"] and not tool["items"][0]["due"]


def test_verify_text_complaint_accepts_the_amount_in_dispute(setup, monkeypatch):
    d, outbox = setup
    monkeypatch.setenv("CASES_DIR", str(d.parent))
    monkeypatch.setenv("OUTBOX_DIR", str(outbox))
    _file(outbox, "insurer", "GRV", d.name, date.today() - timedelta(days=20))
    reply = make_reply(outbox, d.name, "partial", paid=1000)
    escalation.write_reply(d, reply)
    assert server.verify_text(d.name, "₹3,100 remains in dispute.", "complaint")["ok"]


def test_make_reply_validation(tmp_path):
    out = tmp_path / "outbox"
    _file(out, "insurer", "GRV", "c1", TODAY - timedelta(days=30))
    r = make_reply(out, "c1", "rejected", today=TODAY)
    assert r["grievance_date"] == (TODAY - timedelta(days=30)).isoformat() and r["reply_date"] == (TODAY - timedelta(days=20)).isoformat()
    r = make_reply(out, "c1", "none", days_ago=20, today=TODAY)
    assert r["reply_date"] is None and r["grievance_date"] == (TODAY - timedelta(days=20)).isoformat() and r["as_of"] == TODAY.isoformat()
    for kw in (dict(decision="maybe"), dict(decision="none", reply_date=TODAY), dict(decision="rejected", reply_date=TODAY + timedelta(days=1)),
               dict(decision="rejected", reply_date=TODAY - timedelta(days=40)), dict(decision="partial", paid=-5),
               dict(decision="partial", paid="100"), dict(decision="none", days_ago=-1), dict(decision="none", days_ago=True)):
        with pytest.raises(ValueError):
            make_reply(out, "c1", today=TODAY, **kw)


def test_mock_insurer_script_uses_the_shared_builder(tmp_path):
    cases, outbox = tmp_path / "cases", tmp_path / "outbox"
    (cases / "c1").mkdir(parents=True)
    ref = _file(outbox, "insurer", "GRV", "c1", date.today() - timedelta(days=3))
    env = {**os.environ, "CASES_DIR": str(cases), "OUTBOX_DIR": str(outbox)}
    subprocess.run([sys.executable, str(ROOT / "scripts" / "mock_insurer.py"), "c1", "--decision", "none", "--days-ago", "20"],
                   check=True, env=env, capture_output=True)
    r = json.loads((cases / "c1" / "insurer_reply.json").read_text(encoding="utf-8"))
    assert r["grievance_reference"] == ref and r["decision"] == "none" and r["reply_date"] is None
    assert r["grievance_date"] == (date.today() - timedelta(days=20)).isoformat()
    assert set(r) == {"grievance_reference", "grievance_date", "reply_date", "decision", "amount_paid_on_grievance",
                      "court_case_pending", "as_of"}


def test_ref_date():
    assert escalation.ref_date("GRV-a-b-20261212222411313452") == date(2026, 12, 12)
    assert escalation.ref_date("GRV-x") is None and escalation.ref_date("GRV-x-20261399000000") is None


def test_every_watcher_run_ends_with_its_result_line():
    """Judge finding: a quiet run ended with 'No escalations due.' and no 'Watcher result:' line."""
    from pathlib import Path
    text = (Path(__file__).resolve().parent.parent / "agent" / "escalation_instructions.md").read_text(encoding="utf-8")
    assert "and stop." not in text.split("2. If no item has")[1].split("3.")[0].replace("`Watcher result: 0 due | 0 filed | 0 waiting`), and stop.", "")
    assert "result_line_if_none_due" in text and "even when nothing was due" in text
    from claimaudit import server
    assert server.list_open_grievances()["result_line_if_none_due"] == "Watcher result: 0 due | 0 filed | 0 waiting"
