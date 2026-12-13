"""Hypotheticals (claimaudit/whatif.py): what_if, compare_policies, room_limits — engine figures only, nothing written."""
import shutil
from pathlib import Path

import pytest

from claimaudit import server, webapi
from claimaudit.pipeline import run_case

ROOT = Path(__file__).resolve().parent.parent
# the committed sample cases plus the hand-worked test cases (c18 lives in tests/cases), so a fresh clone passes
SOURCES = (ROOT / "cases", ROOT / "tests" / "cases")
SKIP = shutil.ignore_patterns("expected.json", "audit.json", "overrides.offline.json")


def _src(cid: str) -> Path:
    return next(s / cid for s in SOURCES if (s / cid).is_dir())


@pytest.fixture
def real_cases(monkeypatch, tmp_path):
    root = tmp_path / "all-cases"
    for src in SOURCES:
        for d in src.iterdir():
            if d.is_dir() and not (root / d.name).exists():
                shutil.copytree(d, root / d.name, ignore=SKIP)
    monkeypatch.setenv("CASES_DIR", str(root))
    monkeypatch.setenv("OUTBOX_DIR", str(tmp_path / "outbox"))
    return root


@pytest.fixture
def copied(monkeypatch, tmp_path):
    """c18 copied into a temp cases dir (so the no-write checks never depend on the repo's files)."""
    root = tmp_path / "cases"
    root.mkdir()
    for cid in ("c18-letter-agrees", "sample-trap-policy"):
        shutil.copytree(_src(cid), root / cid, ignore=SKIP)
    monkeypatch.setenv("CASES_DIR", str(root))
    monkeypatch.setenv("OUTBOX_DIR", str(tmp_path / "outbox"))
    return root


def test_c18_cheaper_room_removes_room_and_proportionate_cuts(real_cases):
    r = server.what_if("c18-letter-agrees", {"room_rent_per_day": 3000})
    assert r["hypothetical"] is True and "not an audit of the real bill" in r["notice"]
    assert r["actual"]["payable"] == 44100.0 and r["actual"]["insurer_paid"] == 44100.0
    w = r["what_if"]
    # every row is paid in full (room is now within 1% of ₹3,00,000), then 10% co-pay — all from the engine
    assert w["billed"] == 66000.0 and w["admissible_before_copay"] == 66000.0
    assert w["copay_pct"] == 10 and w["copay_amount"] == 6600.0 and w["payable"] == 59400.0
    assert r["difference"]["payable"] == 15300.0
    room = next(l for l in r["lines"] if l["row"] == 1)
    assert room["billed_actual"] == 24000.0 and room["billed_what_if"] == 12000.0 and room["admissible_what_if"] == 12000.0
    assert room["reason_what_if"] == "" and "capped" in room["reason_actual"]
    assert not any("proportionate" in l["reason_what_if"] for l in r["lines"])
    nursing = next(l for l in r["lines"] if l["row"] == 2)
    assert nursing["admissible_actual"] == 2000.0 and nursing["admissible_what_if"] == 4000.0
    assert r["changes_applied"][0] == {"change": "room_rent_per_day", "from": 6000.0, "to": 3000.0,
                                       "detail": "row 1 re-priced as 4 days x ₹3,000 = ₹12,000"}
    assert r["plain"]["headline"].startswith("If the room cost ₹3,000 a day, your policy would allow ₹59,400 instead of ₹44,100")
    assert "what_if" in r["next_steps"] and "Action: none" in r["next_steps"] and "grievance" in r["next_steps"]


def test_settlement_pdf_case_keeps_letter_amount_paid(real_cases):
    r = server.what_if("sample-settlement-pdf", {"room_rent_per_day": 3000})
    real = run_case(real_cases / "sample-settlement-pdf")
    assert r["actual"]["payable"] == real["summary"]["payable"]["value"] == 44100.0
    assert r["actual"]["insurer_paid"] == 37350.0  # from the insurer's settlement.pdf
    assert r["what_if"]["payable"] == 59400.0
    # the insurer paid the real bill: a hypothetical must not show a shortfall that reads as money owed
    assert "shortfall" not in r["what_if"] and "insurer_paid" not in r["what_if"] and "shortfall" not in r["difference"]
    rm = server.what_if("sample-settlement-pdf", {"remove_rows": [1]})
    assert next(l for l in rm["lines"] if l["row"] == 1)["removed"] is True
    assert rm["what_if"]["billed"] == 54000.0 and rm["what_if"]["payable"] == 48600.0


def test_regulator_conflict_policy_stays_corrected(real_cases):
    r = server.what_if("sample-trap-policy", {"room_rent_per_day": 3000})
    # trap policy: PED 48 months breaks REG-PED-36, so payable is the regulator-corrected figure, as in audit_claim
    assert r["actual"]["payable"] == 20700.0 and r["actual"]["payable_as_written"] == 0.0
    assert r["what_if"]["payable"] == 15300.0 and r["what_if"]["payable_as_written"] == 0.0
    assert "POLICY_RULE_CONFLICT" in r["what_if"]["flags"]
    b = server.what_if("sample-trap-policy", {"policy_id": "basic"})
    assert b["what_if"]["policy"].startswith("Synthetic Shield Basic") and "payable_as_written" not in b["what_if"]
    assert b["plain"]["headline"] == "If the claim were under Synthetic Shield Basic, your policy would allow the same ₹20,700."


def test_room_days_sum_insured_and_icu(real_cases):
    r = server.what_if("c18-letter-agrees", {"room_days": 2})
    assert r["changes_applied"][0]["from"] == 4 and r["changes_applied"][0]["to"] == 2.0
    assert next(l for l in r["lines"] if l["row"] == 1)["billed_what_if"] == 12000.0  # 2 days x the same ₹6,000
    s = server.what_if("c18-letter-agrees", {"sum_insured": 600000})
    assert s["what_if"]["payable"] == 70200.0 and s["what_if"]["admissible_before_copay"] == 78000.0  # 1% of ₹6,00,000 = ₹6,000 room limit: no room or proportionate cut
    assert "error" in server.what_if("c18-letter-agrees", {"icu_per_day": 5000})  # the bill has no ICU row


@pytest.mark.parametrize("changes, msg", [
    ({}, "non-empty"),
    ("room 3000", "non-empty"),
    ({"room_rent": 3000}, "unknown change"),
    ({"room_rent_per_day": -5}, "must be a number"),
    ({"room_rent_per_day": "lots"}, "must be a number"),
    ({"room_rent_per_day": True}, "must be a number"),
    ({"room_days": 400}, "must be a number"),
    ({"policy_id": "gold"}, "unknown policy"),
    ({"policy_id": "glossary"}, "unknown policy"),
    ({"remove_rows": [99]}, "no row"),
    ({"remove_rows": [1, 1]}, "same row twice"),
    ({"remove_rows": "1"}, "list of bill row numbers"),
    ({"remove_rows": [1, 2, 3, 4, 5, 6, 7]}, "every bill row"),
])
def test_validation_errors(real_cases, changes, msg):
    r = server.what_if("c18-letter-agrees", changes)
    assert msg in r["error"]


def test_unknown_or_stopped_case(real_cases):
    assert "unknown case" in server.what_if("../etc", {"room_rent_per_day": 3000})["error"]
    assert "stopped" in server.what_if("edge-02-total-mismatch", {"room_rent_per_day": 3000})["error"]


def _snapshot(root: Path) -> dict:
    return {str(p.relative_to(root)): p.stat().st_mtime_ns for p in root.rglob("*")}


def test_hypotheticals_write_nothing_and_send_tools_use_the_real_audit(copied, tmp_path):
    before = _snapshot(copied)
    server.what_if("c18-letter-agrees", {"room_rent_per_day": 3000})
    server.compare_policies("c18-letter-agrees")
    server.room_limits(case_id="c18-letter-agrees")
    server.explain("co-pay", "basic")
    server.search_policy("basic", "room rent")
    assert _snapshot(copied) == before and not (tmp_path / "outbox").exists()
    # the real audit says paid correctly: a grievance stays refused whatever a what-if said
    assert "grievance not allowed" in server.submit_grievance("c18-letter-agrees", "Payable ₹59,400, shortfall ₹15,300")["error"]
    chk = server.verify_text("c18-letter-agrees", "Claim C18-LETTER-AGREES: payable ₹59,400, paid ₹44,100, shortfall ₹15,300.")
    assert chk["ok"] is False and chk["bad_figures"]


def test_compare_policies_ordering(real_cases):
    r = server.compare_policies("c18-letter-agrees")
    ids = [p["policy_id"] for p in r["policies"]]
    assert ids[:5] == ["basic", "plus", "senior", "trap", "metro-care"] and r["policies"][0]["current"] is True
    pay = {p["policy_id"]: p["payable"] for p in r["policies"]}
    assert pay["basic"] == r["actual_payable"] == 44100.0
    assert pay["plus"] == 78000.0 and pay["senior"] == 49000.0  # no room limit / no co-pay under 60
    assert r["ranking_by_payable"][0] == "plus" and r["ranking_by_payable"].index("senior") < r["ranking_by_payable"].index("basic")
    plus = next(p for p in r["policies"] if p["policy_id"] == "plus")
    assert plus["difference_vs_current"] == 33900.0 and plus["main_deductions"] == []
    trap = next(p for p in r["policies"] if p["policy_id"] == "trap")
    assert "payable_as_written" in trap and "REG-NO-PROP-ICU" in trap["regulator_conflicts"]
    basic = r["policies"][0]
    assert [d["label"] for d in basic["main_deductions"]][0] == "Charges cut in proportion to the room"
    t = server.compare_policies("sample-trap-policy", ["plus", "trap"])
    assert [p["policy_id"] for p in t["policies"]] == ["plus", "trap"] and t["current_policy"] == "trap"
    assert "unknown policy" in server.compare_policies("c18-letter-agrees", ["gold"])["error"]
    assert "error" in server.compare_policies("c18-letter-agrees", [])


@pytest.mark.parametrize("pid, room, icu, copay, prop", [
    ("basic", 3000.0, 6000.0, [10], True),
    ("plus", None, None, [], False),
    ("senior", 3000.0, 6000.0, [20], True),
])
def test_room_limits(real_cases, pid, room, icu, copay, prop):
    r = server.room_limits(pid, 300000)
    assert r["room_rent"]["limit_per_day"] == room and r["icu"]["limit_per_day"] == icu
    assert [c["pct"] for c in r["copay"]] == copay and r["proportionate_deduction"]["applies"] is prop
    if prop:
        assert "nursing" in r["proportionate_deduction"]["categories_cut"]
        assert {"pharmacy", "diagnostics", "icu_rent"} <= set(r["proportionate_deduction"]["never_cut"])
        assert "§4.1" in r["room_rent"]["clause"]


def test_room_limits_from_case_and_without_si(real_cases):
    r = server.room_limits(case_id="c18-letter-agrees")
    assert r["policy_id"] == "basic" and r["sum_insured"] == 300000.0 and r["room_rent"]["limit_per_day"] == 3000.0
    assert r["this_claim"]["room_rent_per_day_billed"] == 6000.0 and r["this_claim"]["within_limit"] is False
    assert r["copay_for_this_patient"]["pct"] == 10
    s = server.room_limits(case_id="c18-letter-agrees", policy_id="senior")
    assert s["copay_for_this_patient"]["pct"] == 0  # patient is 45; senior co-pay starts at 60
    n = server.room_limits("basic")
    assert n["room_rent"]["limit_per_day"] is None and "sum_insured" in n["room_rent"]["note"]
    assert server.room_limits("metro-care")["room_rent"]["limit_per_day"] == 4000.0  # fixed cap needs no sum insured
    t = server.room_limits("trap", 500000)
    assert "icu_rent" in t["proportionate_deduction"]["categories_cut"] and t["proportionate_deduction"]["regulator"]["rule"] == "REG-NO-PROP-ICU"
    assert "unknown policy" in server.room_limits("gold")["error"]
    assert "must be a number" in server.room_limits("basic", -1)["error"]


def test_new_tools_are_read_only():
    tools = {t.name: t for t in server.mcp._tool_manager.list_tools()}
    for name in ("what_if", "compare_policies", "room_limits", "explain", "search_policy"):
        assert tools[name].annotations.read_only_hint is True and tools[name].annotations.destructive_hint is False


def test_watcher_does_not_get_the_new_tools():
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    import setup_agent
    assert not {"what_if", "compare_policies", "room_limits", "explain", "search_policy"} & set(setup_agent.WATCHER_TOOLS)


def test_webapi_what_if_and_room_limits(real_cases):
    code, body = webapi.route_post("/api/what-if", {"case_id": "c18-letter-agrees", "changes": {"room_rent_per_day": 3000}})
    assert code == 200 and body["hypothetical"] is True and body["what_if"]["payable"] == 59400.0
    assert webapi.route_post("/api/what-if", {"case_id": "nope", "changes": {"room_days": 2}})[0] == 404
    assert webapi.route_post("/api/what-if", {"case_id": "c18-letter-agrees"})[0] == 400
    code, body = webapi.route_post("/api/what-if", {"case_id": "c18-letter-agrees", "changes": {"colour": "blue"}})
    assert code == 400 and "unknown change" in body["error"]
    code, body = webapi.route_get("/api/room-limits/basic", "sum_insured=300000")
    assert code == 200 and body["room_rent"]["limit_per_day"] == 3000.0
    code, body = webapi.route_get("/api/room-limits/basic", "case_id=c18-letter-agrees")
    assert code == 200 and body["this_claim"]["within_limit"] is False
    assert webapi.route_get("/api/room-limits/gold", "")[0] == 404
    assert webapi.route_get("/api/room-limits/basic", "sum_insured=abc")[0] == 400
    assert webapi.route_get("/api/room-limits/basic", "case_id=nope")[0] == 404
