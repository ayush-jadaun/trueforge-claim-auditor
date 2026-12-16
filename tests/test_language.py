"""A Hindi (or other Indian-language) message changes only the reply's language: same routing, same case, same figure check."""
from pathlib import Path

from claimaudit import answer_cache, launcher, routing
from claimaudit.score import check_chat, run_pipeline

CASES = Path(__file__).parent / "cases"
NAMES = {"j01-hard": {"j01-hard"}, "j10-normal": {"j10-normal"}}


def test_hindi_instruction_routes_like_english(monkeypatch):
    hindi = "क्लेम j10-normal का ऑडिट करें और जवाब हिंदी में दें"
    assert launcher.resolve_case("j01-hard", hindi, NAMES) == ("j10-normal", "")
    assert launcher.resolve_case("j10-normal", "इस क्लेम का ऑडिट करो", NAMES) == ("j10-normal", "")
    assert routing.task(hindi) == "standard"
    for easy in ("", "some-easy-model"):
        monkeypatch.setenv("EASY_MODEL", easy)
        assert launcher.task_for(hindi, "", "j10-normal") == "standard"
    # the case is still added to what the model receives
    assert "j01-hard" in launcher.with_case_context("j01-hard", "इस क्लेम का ऑडिट करो")


def test_hindi_never_shares_the_english_cached_audit(monkeypatch):
    # only the exact English "Audit claim <id>" is the cached audit group; the key also holds the instruction text
    monkeypatch.setattr(answer_cache.backend, "enabled", lambda: True)
    monkeypatch.setattr(answer_cache.backend, "judge_mode", lambda: False)
    assert answer_cache.kind({"instruction": "Audit claim j10-normal", "case_id": "j10-normal"}) == "audit"
    assert answer_cache.kind({"instruction": "क्लेम j10-normal का ऑडिट करें", "case_id": "j10-normal"}) is None


def test_chat_check_reads_figures_in_hindi_text():
    d = CASES / "j07-normal"
    audit = run_pipeline(d)
    assert check_chat("पंक्ति 3 में ₹14,300 और Rs 9,533.33 की कटौती हुई।", audit, d)["ok"]
    assert not check_chat("कुल ₹14,301 की कटौती हुई।", audit, d)["ok"]


def test_other_indian_languages_route_and_check_like_hindi():
    d = CASES / "j07-normal"
    audit = run_pipeline(d)
    for msg in ("j10-normal க்ளெய்மை தணிக்கை செய்து தமிழில் பதில் சொல்லுங்கள்", "j10-normal क्लेमचे ऑडिट करा आणि मराठीत उत्तर द्या"):
        assert launcher.resolve_case("j01-hard", msg, NAMES) == ("j10-normal", "")
        assert routing.task(msg) == "standard"
    assert check_chat("வரிசை 3 இல் ₹14,300 குறைக்கப்பட்டது.", audit, d)["ok"]
    assert not check_chat("एकूण ₹14,301 कपात झाली.", audit, d)["ok"]
