import pytest

from claimaudit import policy_ingest as pi
from claimaudit.pipeline import run_case
from claimaudit.policy import load_policy
from tests.test_review_fixes import C02, C02_CLAIM


@pytest.fixture
def custom_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(pi, "CUSTOM_DIR", tmp_path / "custom")
    import claimaudit.policy as pol
    monkeypatch.setattr(pol, "CUSTOM_DIR", tmp_path / "custom")
    return tmp_path / "custom"


def _wording(tmp_path, policy_id="basic"):
    pdf = tmp_path / f"{policy_id}.pdf"
    clauses = pi.wording_for(load_policy(policy_id))
    pi.make_policy_pdf(f"Synthetic {policy_id} wording", clauses, pdf)
    return pdf, clauses


def correct_pack(clauses):
    """What a careful extractor should submit: values + verbatim quotes from the generated wording."""
    return pi.reference_pack(clauses)


def test_number_matching_formats():
    assert pi.number_in("Cataract is limited to INR 40,000 per eye", 40000)
    assert pi.number_in("limited to Rs. 1,50,000", 150000)
    assert pi.number_in("up to 1% of the Sum Insured", 1)
    assert not pi.number_in("up to 1% of the Sum Insured", 2)


def test_correct_pack_validates_and_saves(tmp_path, custom_dir):
    pdf, clauses = _wording(tmp_path)
    lines = pi.read_policy_lines(pdf)
    pack = correct_pack(clauses)
    assert pi.validate_pack("basic-wording", pack, lines) == []
    pi.save_pack("basic-wording", pack, lines, "basic.pdf")
    p = load_policy("basic-wording")
    assert p["room_cap"]["pct_of_si"] == 1 and p["copay"][0]["pct"] == 10 and p["sub_limits"]["cataract"]["amount"] == 40000
    assert "Sum Insured" in p["room_cap"]["clause"] and "p.1" in p["room_cap"]["clause"]


def test_audit_with_ingested_pack_matches_shipped(tmp_path, custom_dir, make_case):
    pdf, clauses = _wording(tmp_path)
    lines = pi.read_policy_lines(pdf)
    pi.save_pack("basic-wording", correct_pack(clauses), lines, "basic.pdf")
    res = run_case(make_case(C02, **{**C02_CLAIM, "policy_id": "basic-wording"}))
    assert res["summary"]["payable"]["value"] == 44100.0


def test_wrong_number_and_missing_quote_rejected(tmp_path, custom_dir):
    pdf, clauses = _wording(tmp_path)
    lines = pi.read_policy_lines(pdf)
    pack = correct_pack(clauses)
    pack["rules"]["room_cap_pct"]["value"] = 2
    pack["rules"]["copay"][0]["quote"] = "A co-payment of 5% applies to every claim."
    errs = pi.validate_pack("basic-wording", pack, lines)
    assert any("room_cap_pct" in e for e in errs) and any("copay" in e and "not found" in e for e in errs)


def test_reserved_and_bad_ids(tmp_path, custom_dir):
    pdf, clauses = _wording(tmp_path)
    lines = pi.read_policy_lines(pdf)
    assert any("reserved" in e for e in pi.validate_pack("basic", correct_pack(clauses), lines))
    assert any("policy_id" in e for e in pi.validate_pack("../x", correct_pack(clauses), lines))


def test_fixed_room_cap_from_messy_wording(tmp_path, custom_dir, make_case):
    pdf = tmp_path / "metro-care.pdf"
    clauses = pi.METRO_CARE
    pi.make_policy_pdf("Metro Care Health Plan (synthetic)", clauses, pdf)
    lines = pi.read_policy_lines(pdf)
    pack = pi.reference_pack(clauses)
    assert pi.validate_pack("metro-care", pack, lines) == []
    pi.save_pack("metro-care", pack, lines, "metro-care.pdf")
    assert load_policy("metro-care")["room_cap"]["fixed"] == 4000
    # c02 bill: room 6000/day vs fixed cap 4000 -> ratio 2/3; metro-care co-pay 0 for age 45
    res = run_case(make_case(C02, **{**C02_CLAIM, "policy_id": "metro-care"}))
    adm = {l["row"]: l["admissible"] for l in res["lines"]}
    assert adm[1] == 16000.0 and adm[2] == pytest.approx(2666.67, abs=0.01)


def test_server_tools_verify_before_saving(custom_dir):
    from claimaudit import server
    clauses = pi.METRO_CARE
    bad = pi.reference_pack(clauses)
    bad["rules"]["room_cap_fixed"]["value"] = 5000
    out = server.save_policy_pack("metro-care", "metro-care.pdf", bad)
    assert "error" in out and any("room_cap_fixed" in e for e in out["problems"])
    assert not (custom_dir / "metro-care.yaml").exists()
    out = server.save_policy_pack("metro-care", "metro-care.pdf", pi.reference_pack(clauses))
    assert out["summary"]["room_cap"]["fixed"] == 4000 and (custom_dir / "metro-care.yaml").exists()
    assert "error" in server.save_policy_pack("x1", "../secret.pdf", bad)
    tools = {t.name: t for t in server.mcp._tool_manager.list_tools()}
    assert tools["save_policy_pack"].annotations.destructive_hint is True
