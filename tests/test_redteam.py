import csv
import json
import random
import sys
from datetime import date
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import redteam  # noqa: E402

CASES = ROOT / "tests" / "cases"


def test_seeded_redteam_run_fully_agrees():
    ok, failures = redteam.run(60, seed=11)
    assert failures == [], failures[:3]


def test_harness_covers_formats_and_hard_cases():
    rng = random.Random(3)
    fmts, hards, statuses = set(), set(), set()
    import tempfile
    root = Path(tempfile.mkdtemp())
    pols = {p: yaml.safe_load((ROOT / "policies" / f"{p}.yaml").read_text(encoding="utf-8")) for p in ("basic", "plus", "senior")}
    pids = set()
    for i in range(160):
        c = redteam.gen_case(rng, i)
        fmts.add(redteam.write_case(c, root / f"x{i}", rng)[0])
        pids.add(c["claim"]["policy_id"])
        hards.add(c["hard"])
        if c["claim"]["policy_id"] == "metro-care":
            continue
        want = redteam.reference(c["claim"], c["rows"], pols[c["claim"]["policy_id"]])
        statuses.add((want["status"], want["action"]))
    assert {"pdf full", "csv full", "csv amount_only", "csv rate_only"} <= fmts
    assert {"duplicate", "total_mismatch", "missing_date", "unknown_item", "line_mismatch", "dateless_code", None} <= hards
    assert "metro-care" in pids
    assert {("stopped", "human_review"), ("ok", "grievance"), ("ok", "none"), ("ok", "document_request")} <= statuses


def _typed(claim):
    c = dict(claim)
    for k in ("policy_start_date", "admission_date", "discharge_date"):
        c[k] = date.fromisoformat(c[k])
    return c


@pytest.mark.parametrize("name", [d.name for d in sorted(CASES.iterdir())
                                  if (d / "bill.csv").exists() and not any((d / f).exists() for f in
                                  ("settlement.csv", "settlement.pdf", "insurer_reply.json", "overrides.offline.json"))
                                  and not ({"settlement", "diagnosis"} & set(json.loads((d / "claim.json").read_text(encoding="utf-8"))))])
def test_reference_reproduces_hand_answers(name):
    """The independent reference must agree with the hand-worked expected.json of the plain CSV test cases."""
    from claimaudit.categories import categorise
    d = CASES / name
    claim = _typed(json.loads((d / "claim.json").read_text(encoding="utf-8")))
    rows = []
    for r in csv.DictReader(open(d / "bill.csv", encoding="utf-8")):
        rows.append({"date": date.fromisoformat(r["date"]), "desc": r["description"], "category": categorise(r["description"], r["category"] or None),
                     "qty": float(r["qty"]), "rate": float(r["rate"]), "amount": float(r["amount"])})
    pol = yaml.safe_load((ROOT / "policies" / f"{claim['policy_id']}.yaml").read_text(encoding="utf-8"))
    want = redteam.reference(claim, rows, pol)
    exp = json.loads((d / "expected.json").read_text(encoding="utf-8"))
    assert want["status"] == exp["status"] and want["action"] == exp["action"]
    if exp["status"] == "ok":
        assert abs(want["payable"] - exp["payable"]) <= 1 and abs(want["shortfall"] - exp["shortfall"]) <= 1
        assert want["flags"] == set(exp["flags"]) | ({"MISSING_DOCUMENTS"} if exp.get("missing_documents") else set())


def test_harness_catches_a_planted_engine_bug(monkeypatch):
    from claimaudit import engine
    monkeypatch.setattr(engine, "PROPORTIONATE", {"doctor_fee", "surgeon_fee", "ot_charges", "other_medical"})  # forgot nursing
    ok, failures = redteam.run(60, seed=11)
    assert failures, "harness did not notice nursing escaping the proportionate deduction"


def test_harness_catches_a_planted_estimator_bug(monkeypatch):
    from claimaudit import estimate as est
    real, quoted = est._run, {}

    def what_if_forgets_to_lower_the_room(e, rows, tmp, name):
        if name == "quote":
            quoted["rows"] = rows
        return real(e, quoted["rows"] if name == "what-if" else rows, tmp, name)

    monkeypatch.setattr(est, "_run", what_if_forgets_to_lower_the_room)
    ok, failures = redteam.run(120, seed=11)
    assert any("what-if" in " ".join(f[3]) for f in failures), "harness missed a broken room what-if"
