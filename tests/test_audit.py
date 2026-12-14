"""Independent arithmetic and transformations of bills, with no model or network."""
import json
from decimal import Decimal
from itertools import product
from pathlib import Path

import pytest

from claimaudit.categories import categorise
from claimaudit.pipeline import run_case
from claimaudit.score import compare, run_pipeline, score
from scripts.sync_rubric import RUBRIC, render

CASES = Path(__file__).parent / "cases"


@pytest.mark.parametrize("folder", sorted(CASES.iterdir()), ids=lambda d: d.name)
def test_scenario(folder):
    expected = json.loads((folder / "expected.json").read_text(encoding="utf8"))
    result = run_pipeline(folder)
    assert compare(result, expected) == []
    if result["status"] == "stopped":
        assert "payable" not in result["summary"]
        return
    summary = result["summary"]
    assert sum(Decimal(str(line["admissible"])) for line in result["lines"]) == Decimal(
        str(summary["admissible_before_copay"]["value"]))
    for line in result["lines"]:
        assert 0 <= line["admissible"] <= line["billed"]
        assert round(line["admissible"] + line["deduction"], 2) == line["billed"]


def test_harness_detects_one_paisa_and_missing_evidence(tmp_path):
    assert score(tmp_path) != 0
    d = CASES / "j07-normal"
    exp = json.loads((d / "expected.json").read_text(encoding="utf8"))
    res = run_pipeline(d)
    res["summary"]["payable"]["value"] += 0.01
    res["lines"][0]["admissible"] -= 1
    exp["escalation"] = {}
    assert len(compare(res, exp)) == 3


def test_published_keywords():
    source = RUBRIC.read_text(encoding="utf8")
    assert render(source) == source


@pytest.mark.parametrize("description,expected", [
    ("Inj. Meropenem", "pharmacy"), ("Tab. ABC", "pharmacy"), ("IVF NS", "pharmacy"),
    ("General Ward Nursing", "nursing"), ("MICU Charges", "icu_rent"), ("SICU", "icu_rent"),
    ("Bed Charges - ICU", "icu_rent"), ("ICU Nursing", "nursing"), ("OT Rent", "ot_charges"),
    ("Anaesthesia Drugs", "pharmacy"), ("Anaesthesia Charges", "doctor_fee"),
    ("Surgical gloves", "non_payable"), ("Chest X Ray", "diagnostics"),
    ("Lab Investigation", "diagnostics"), ("Cath Lab", "ot_charges"),
    ("Microbiology", None), ("Particulars", None), ("Tabletop", None), ("Injustice", None),
    ("Unlisted package", None),
])
def test_whole_words_and_priority(description, expected):
    assert categorise(description.upper(), None) == expected
    assert categorise(description, "implants") == "implants"


@pytest.mark.parametrize("days,rate,remaining,uniform", list(product(
    [1, 2, 3], [2500, 5000, 6250, 10000], [0, 500, 500000], [True, False])))
def test_basic_policy_against_independent_formula(make_case, days, rate, remaining, uniform):
    # Basic SI 500k. Room cap 5k/day. Only the nursing fee can be scaled.
    rows = [dict(description="Room rent", rate=rate, qty=days, amount=days * rate),
            dict(description="Nursing", amount=3000), dict(description="Anaesthesia Drugs", amount=777),
            dict(description="Surgical gloves", amount=123)]
    terms = dict(room_days=days, hospital_uniform_tariff=uniform, sum_insured_remaining=remaining)
    nursing = 3000 if uniform or rate <= 5000 else 15000000 // rate
    net = min(remaining, (days * min(rate, 5000) + nursing + 777) * 9 / 10)
    for order in (rows, rows[::-1]):
        res = run_case(make_case(order, **terms))
        assert res["status"] == "ok", res["flags"]
        assert res["summary"]["payable"]["value"] == net
        assert res["recommended_action"] == ("grievance" if net else "none")


@pytest.mark.parametrize("qty,room,icu,discharge,valid", [
    (1, 1, 0, "2026-03-10", True), (2, 2, 0, "2026-03-10", False),
    (3, 3, 1, "2026-03-13", True), (3, 3, 2, "2026-03-13", False),
    (6, 2, 0, "2026-03-12", False), (2, 6, 0, "2026-03-12", False),
])
def test_stay_bounds_and_duplicate_handling(make_case, qty, room, icu, discharge, valid):
    item = dict(date="2026-03-10", description="Room rent", qty=qty, rate=1000, amount=qty*1000)
    rows = [item, item]
    if icu:
        rows.append(dict(description="ICU", qty=icu, rate=2000, amount=2000*icu))
    res = run_case(make_case(rows, room_days=room, icu_days=icu, discharge_date=discharge))
    assert res["status"] == ("ok" if valid else "stopped")
    assert ("DUPLICATE" if valid else "STAY_MISMATCH") in [f["flag"] for f in res["flags"]]


@pytest.mark.parametrize("accident", [True, False, None])
def test_future_policy_always_stops(make_case, accident):
    res = run_case(make_case([dict(description="MRI", amount=10000)],
                             is_accident=accident, policy_start_date="2026-03-11"))
    assert res["recommended_action"] == "human_review"
    assert any(f["flag"] == "OUTSIDE_COVERAGE" for f in res["flags"])
