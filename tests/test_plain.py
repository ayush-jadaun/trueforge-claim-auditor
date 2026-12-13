"""plain.py: the deterministic plain-English summary behind /api/result's `plain`. Every ₹ figure must be an engine figure."""
import json
import re
import shutil
from pathlib import Path

import pytest

from claimaudit import estimate, plain, textcheck
from claimaudit.pipeline import run_case

ROOT = Path(__file__).resolve().parent.parent
CASES = {"sample-settlement-pdf": ROOT / "cases", "sample-normal": ROOT / "cases", "sample-missing-docs": ROOT / "cases",
         "sample-trap-policy": ROOT / "cases", "sample-pdf-bill": ROOT / "cases", "c11-total-mismatch-stop": ROOT / "tests" / "cases",
         "c18-letter-agrees": ROOT / "tests" / "cases", "c19-letter-overdeducts-pdf": ROOT / "tests" / "cases",
         "c28-letter-icu-proportionate": ROOT / "tests" / "cases"}
VERDICTS = {"underpaid", "paid_correctly", "overpaid", "stopped", "missing_documents", "human_review", "estimate"}
CODE = re.compile(r"\b[A-Z][A-Z0-9]*_[A-Z0-9_]+\b|\bREG-[A-Z0-9-]+\b")


def _copy(name, tmp_path) -> Path:
    src = CASES.get(name, ROOT / "cases") / name
    if not src.is_dir():
        pytest.skip(f"{name} not present")
    d = tmp_path / name
    shutil.copytree(src, d, ignore=shutil.ignore_patterns("audit.json", "insurer_reply.json", "expected*.json"))
    return d


def _plain(name, tmp_path):
    d = _copy(name, tmp_path)
    res = json.loads(json.dumps(run_case(d), default=str))
    return plain.from_audit(name, d, res), res, json.loads((d / "claim.json").read_text(encoding="utf-8"))


def _texts(p):
    yield p["headline"]
    yield p["summary"]
    for c in p["cuts"]:
        yield c["label"]
        yield c["why"]
    for n in p["next"]:
        yield n["label"]
        yield n["sub"]
    for x in p["problems"]:
        yield x["label"]


@pytest.mark.parametrize("name", sorted(CASES))
def test_shape_and_every_rupee_is_an_engine_figure(name, tmp_path):
    p, res, claim = _plain(name, tmp_path)
    assert p["verdict"] in VERDICTS and set(p) >= {"verdict", "headline", "summary", "money", "cuts", "problems", "next", "policy", "facts"}
    assert set(p["money"]) >= {"billed", "allows", "paid", "owed"}
    money, _ = textcheck.allowed_figures(res, claim)
    for t in _texts(p):
        for f in textcheck.extract_money(t):
            assert any(abs(f["value"] - a) <= 1 for a in money), (name, t)
    for c in p["cuts"]:
        assert c["verdict"] in ("too_much", "correct", "under", "info") and isinstance(c["rows"], list)
        assert not CODE.search(c["label"]), c["label"]  # flag / rule codes go in `rule`, not the label
    for n in p["next"]:
        assert len(n["instruction"]) <= 300 and name in n["instruction"]
    assert sum(1 for n in p["next"] if n["recommended"]) <= 1


def test_settlement_pdf_example(tmp_path):
    p, res, _ = _plain("sample-settlement-pdf", tmp_path)
    assert p["verdict"] == "underpaid" and p["headline"] == "The insurer underpaid you by ₹6,750."
    assert p["money"] == {"billed": 78000.0, "allows": 44100.0, "paid": 37350.0, "owed": 6750.0}
    too = [c for c in p["cuts"] if c["verdict"] == "too_much"]
    assert [(c["key"], c["amount"], c["rows"], c["rule"]) for c in too] == [("pharmacy_proportionate", 7500.0, [5], "REG-NO-PROP-NON-AME")]
    assert too[0]["label"] == "Medicines halved — not allowed"
    assert p["summary"].startswith("Three of their four cuts follow your policy. One doesn't:")
    assert {c["key"]: c["verdict"] for c in p["cuts"]} == {"room_rent_cap": "correct", "proportionate": "correct",
                                                          "pharmacy_proportionate": "too_much", "copay": "under"}
    g = p["next"][0]
    assert g["id"] == "grievance" and g["recommended"] and g["label"] == "Ask the insurer for the ₹6,750"
    assert g["instruction"] == "Draft and submit the grievance for claim sample-settlement-pdf"
    assert p["policy"] == {"id": "basic", "name": "Synthetic Shield Basic", "insurer": "DemoCare Insurance Co."}
    assert p["facts"]["days"] == 4 and p["facts"]["rows"] == 7 and "settlement.pdf" in p["facts"]["files"]
    assert sum(c["amount"] for c in too) == res["settlement"]["over_deducted_total"]


def test_normal_without_letter_shows_policy_cuts_as_info(tmp_path):
    p, _, _ = _plain("sample-normal", tmp_path)
    assert p["verdict"] == "underpaid" and p["money"]["owed"] == 4200.0
    assert [(c["key"], c["verdict"], c["amount"]) for c in p["cuts"]] == [("non_payable", "info", 800.0)]


def test_missing_documents(tmp_path):
    p, _, _ = _plain("sample-missing-docs", tmp_path)
    assert p["verdict"] == "missing_documents" and p["next"][0]["id"] == "documents"
    assert [x["label"] for x in p["problems"]] == ["Missing document: discharge summary", "Missing document: test reports",
                                                   "Missing document: pharmacy bills"]


def test_trap_policy_wrong_rejection(tmp_path):
    p, _, _ = _plain("sample-trap-policy", tmp_path)
    rej = next(c for c in p["cuts"] if c["key"] == "rejected")
    assert p["verdict"] == "underpaid" and rej["verdict"] == "too_much" and rej["amount"] == 20700.0
    assert "WAITING_PERIOD" not in rej["why"] and "set aside" in p["summary"]


@pytest.mark.parametrize("name,first", [("c11-total-mismatch-stop", "reaudit"), ("sample-pdf-bill", "extract")])
def test_stopped(name, first, tmp_path):
    p, _, _ = _plain(name, tmp_path)
    assert p["verdict"] == "stopped" and p["cuts"] == [] and p["problems"] and p["next"][0]["id"] == first
    assert p["money"]["allows"] is None and p["money"]["owed"] is None and "Nothing has been sent" in p["summary"]


def test_letters_c18_c19_c28(tmp_path):
    p18, _, _ = _plain("c18-letter-agrees", tmp_path)
    assert p18["verdict"] == "paid_correctly" and all(c["verdict"] == "correct" for c in p18["cuts"])
    assert [n["id"] for n in p18["next"]] == ["explain"]
    p19, r19, _ = _plain("c19-letter-overdeducts-pdf", tmp_path)
    too = [c for c in p19["cuts"] if c["verdict"] == "too_much"]
    assert p19["verdict"] == "underpaid" and sum(c["amount"] for c in too) == r19["rebuttal"]["disputed_total"] == 9500.0
    assert [c["label"] for c in too] == ["Medicines cut — not allowed", "Consumables cut — not allowed"]
    p28, _, _ = _plain("c28-letter-icu-proportionate", tmp_path)
    too = [c for c in p28["cuts"] if c["verdict"] == "too_much"]
    assert [(c["label"], c["rule"], c["amount"]) for c in too] == [("ICU charges halved — not allowed", "REG-NO-PROP-ICU", 8000.0)]


def test_existing_grievance_points_to_escalation(tmp_path):
    d = _copy("sample-normal", tmp_path)
    p = plain.from_audit("sample-normal", d, run_case(d), grievance_ref="GRV-sample-normal-20260101000000000000")
    assert p["next"][0]["id"] == "escalate" and p["next"][0]["instruction"] == "Check escalation for claim sample-normal"


def test_no_audit_is_none(tmp_path):
    assert plain.from_audit("x", tmp_path, None) is None


def test_estimate(tmp_path):
    d = _copy("sample-estimate", tmp_path)
    est = estimate.estimate(d)
    p = plain.from_estimate("sample-estimate", d, est)
    assert p["verdict"] == "estimate" and p["money"]["allows"] == est["insurer_covers"] and p["money"]["you_pay"] == est["you_pay"]
    assert plain.rupees(est["you_pay"]) in p["headline"] and plain.rupees(est["what_if"]["saving"]) in p["summary"]
    assert p["next"][0]["instruction"] == "Estimate before admission sample-estimate"


def test_rupees_format():
    assert plain.rupees(6750) == "₹6,750" and plain.rupees(58666.67) == "₹58,666.67" and plain.rupees(1234567) == "₹12,34,567"
