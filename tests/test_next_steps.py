from claimaudit import server
from tests.test_review_fixes import C02, C02_CLAIM
from tests.test_escalation import _reply


def _env(d, monkeypatch, tmp_path):
    monkeypatch.setenv("CASES_DIR", str(d.parent))
    monkeypatch.setenv("OUTBOX_DIR", str(tmp_path / "outbox"))
    return d.name


def test_flow_guidance_travels_with_the_tools(make_case, monkeypatch, tmp_path):
    d = make_case([{"description": "Misc hospital service", "amount": 500}], policy_id="plus", room_days=0)
    cid = _env(d, monkeypatch, tmp_path)
    assert "ask_user_question" in server.suggest_categories(cid)["next_steps"]
    assert "save_policy_pack" in server.read_policy_pdf("metro-care.pdf")["next_steps"]
    d2 = make_case(C02, **C02_CLAIM)
    _reply(d2, decision="rejected", reply_date="2026-04-10", as_of="2026-04-12")
    assert "file_ombudsman_complaint" in server.check_escalation(d2.name)["next_steps"]


def test_instructions_are_slim():
    from pathlib import Path
    text = (Path(__file__).parent.parent / "agent" / "instructions.md").read_text(encoding="utf-8")
    assert len(text) < 5600 and "next_steps" in text
