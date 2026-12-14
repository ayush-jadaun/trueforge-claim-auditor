"""Exercise actual tools in temporary case folders with a private mock outbox."""
import json
import shutil
from pathlib import Path

import pytest
from fpdf import FPDF

from claimaudit import pdfbill, server, textcheck
from claimaudit.pipeline import run_case

CASES = Path(__file__).parent / "cases"


@pytest.fixture
def stage(tmp_path, monkeypatch):
    monkeypatch.setenv("CASES_DIR", str(tmp_path))
    monkeypatch.setenv("OUTBOX_DIR", str(tmp_path / "mock"))
    def copy(name):
        return shutil.copytree(CASES / name, tmp_path / name, ignore=shutil.ignore_patterns("expected.json"))
    return copy


@pytest.mark.parametrize("answer,payable,action", [(True, 51075, "grievance"), (False, 0, "none")])
def test_accident_requires_answer_before_money(stage, answer, payable, action):
    d = stage("j06-hard")
    first = server.audit_claim(d.name)
    assert first["payable"] is None and first["recommended_action"] == "human_review"
    assert "mark_accident" in first["next_steps"]
    assert "error" in server.submit_grievance(d.name, "send now")
    assert server.mark_accident(d.name, answer)["saved"]
    final = server.audit_claim(d.name)
    assert final["payable"] == payable and final["recommended_action"] == action
    assert not (d.parent / "mock").exists()


def test_impossible_claim_cannot_file(stage):
    d = stage("j07-hard")
    assert "error" in server.submit_grievance(d.name, "submit this")
    assert "error" in server.send_document_request(d.name, "Hospital", "need docs")
    assert not (d.parent / "mock").exists()


def test_valid_letter_once_then_recalculate_on_input_change(stage):
    d = stage("j01-normal")
    message = "J01-NORMAL payable Rs 50,364, paid Rs 42,000. Please provide an itemised breakdown and pay Rs 8,364."
    assert server.verify_text(d.name, message)["ok"]
    assert "error" in server.submit_grievance(d.name, message + " I accept these deductions.")
    assert server.submit_grievance(d.name, message)["submitted"]
    assert server.submit_grievance(d.name, message)["already_sent"]
    p = d / "claim.json"
    p.write_text(json.dumps(dict(json.loads(p.read_text()), room_days=99)))
    assert "error" in server.submit_grievance(d.name, message)
    assert len(list((d.parent / "mock/insurer").glob("*.json"))) == 1


@pytest.mark.parametrize("amount", ["Rs 99,999", "INR 5K", "99k", "half a million", "nine hundred rupees", "47%"])
def test_untrusted_descriptions_cannot_authorize_figures(make_case, amount):
    d = make_case([dict(description=f"Pharmacy {amount}", amount=1000)])
    result = run_case(d)
    assert result["status"] == "ok"
    assert not textcheck.check_text(f"Pay {amount}", result)["ok"]


def test_pdf_review_identity_and_changed_source(stage):
    d = stage("j02-normal")
    read = server.read_bill_pdf(d.name)
    assert not read["problems"]
    args = (d.name, read["review_id"], read["row_count"], read["rows_total"])
    changed = read["rows"]
    changed[0]["description"] = "Nursing"
    assert "error" in server.save_extracted_bill(*args, rows=changed)
    original = (d / "bill.pdf").read_bytes()
    (d / "bill.pdf").write_bytes(original + b"\n% changed")
    assert "error" in server.save_extracted_bill(*args)
    assert not (d / "bill.extracted.csv").exists()
    (d / "bill.pdf").write_bytes(original)
    assert server.save_extracted_bill(*args)["saved"]
    assert server.audit_claim(d.name)["payable"] == 39802.5


@pytest.mark.parametrize("wrap", ["before", "after", "none"])
def test_borderless_pdf_with_correct_total(tmp_path, wrap):
    path = tmp_path / "bill.pdf"
    doc = FPDF()
    doc.add_page()
    doc.set_font("Helvetica", size=11)
    lines = ["Date Description Qty Rate Amount"]
    if wrap == "before":
        lines.append("Private Room Rent single occupancy")
    lines.append("04/08/2026 includes bed linen and nursing 4 6400 25600" if wrap == "before"
                 else "04/08/2026 Private Room Rent 4 6400 25600")
    if wrap == "after":
        lines.append("includes bed linen and nursing")
    for i, line in enumerate(lines + ["Total 25600"]):
        doc.text(10, 20 + i*7, line)
    doc.output(path)
    parsed = pdfbill.read_bill_pdf(path)
    assert parsed["stated_total"] == 25600
    if wrap == "none":
        assert parsed["rows"][0]["category"] == "room_rent"
    else:
        assert parsed.get("error") and not parsed["rows"]


def test_stopped_pdf_has_a_persisted_reason(stage):
    d = stage("j02-hard")
    assert server.read_bill_pdf(d.name)["problems"]
    record = json.loads((d / "audit.json").read_text(encoding="utf8"))
    assert record["status"] == "stopped"
    assert record["flags"][0]["flag"] == "TOTAL_MISMATCH"


@pytest.mark.parametrize("old,new", [
    ("18000,18000,0", "18000,17999,1"), ("1,Room Rent", "99,Room Rent"),
    ("18000,18000,0", "18000,-10,18010"), ("WAITING_PERIOD", "UNLISTED"),
])
def test_malformed_rejection_cannot_skip_validation(stage, old, new):
    d = stage("j03-hard")
    p = d / "settlement.csv"
    p.write_text(p.read_text().replace(old, new, 1))
    assert run_case(d)["status"] == "stopped"


def test_split_copay_compared_once(stage):
    d = stage("j03-normal")
    p = d / "settlement.csv"
    p.write_text(p.read_text().replace("9504,,COPAY,5.1", "4752,,COPAY,5.1\nCLAIM,COPAY,,4752,,COPAY,5.1"))
    result = run_case(d)
    group, = result["settlement"]["claim_level"]
    assert group["difference"] == -1410 and group["insurer_deducted"] == 9504
    assert result["settlement"]["over_deducted_total"] == 14100


def test_unrecognized_settlement_must_stop(stage):
    d = stage("j01-normal")
    (d / "settlement.csv").write_text("Row,Item,Approved,Disallowed,Remarks\n1,Room,4000,0,OK\n")
    assert run_case(d)["status"] == "stopped"


@pytest.mark.parametrize("name", ["j03-hard", "j09-hard", "j03-normal"])
def test_grounded_letters_include_only_applicable_reasons(stage, name):
    d = stage(name)
    r = server.audit_claim(name)
    grounds = " ".join(r["dispute_grounds"])
    assert "mental" not in grounds.lower()
    claim = json.loads((d / "claim.json").read_text())
    if name.endswith("hard"):
        assert r["rules_you_can_question"] == ["REG-PED-36"]
        assert claim["policy_start_date"] in grounds and claim["admission_date"] in grounds
    else:
        assert all(f"Row {n}" in grounds for n in (2, 7, 8))
        assert "under deducted" in r["card"]
    paid = claim["settlement"]["total_paid_stated"]
    draft = f"{claim['claim_id']} payable Rs {r['payable']}, paid Rs {paid}, shortfall Rs {r['shortfall']}."
    assert not server.verify_text(name, draft)["ok"]
    checked = server.verify_text(name, draft + " " + grounds)
    assert checked["ok"], checked
    if name.endswith("hard"):
        assert not server.verify_text(name, "Under the policy the payable amount is " + draft + grounds)["ok"]


def test_missing_grievance_history(stage):
    d = stage("j10-hard")
    escalation = server.check_escalation(d.name)
    assert "GRIEVANCE_NOT_IN_OUTBOX" in escalation["flags"]
    assert "missing from outbox" in escalation["card"]
    assert "error" in server.file_ombudsman_complaint(d.name, "Complaint")
    assert "error" in server.file_bima_bharosa_complaint(d.name, "Complaint")


def test_inert_claim_heading(stage):
    d = stage("j04-hard")
    r = server.audit_claim(d.name)
    assert "<img" not in r["report"]
    assert "99999" not in json.dumps(server.get_claim(d.name))
    assert "99999" not in r["report"] + r["card"]
    assert "99999" in (d / "bill.csv").read_text(encoding="utf8")
    assert r["recommended_action"] == "none"


@pytest.mark.parametrize("reason", ["DUPLICATE", "ROOM_RENT_CAP", "ICU_CAP"])
def test_reasons_must_apply_to_the_billed_item(stage, reason):
    d = stage("j03-normal")
    path = d / "settlement.csv"
    path.write_text(path.read_text().replace("NON_PAYABLE", reason, 1))
    assert any(f["flag"] == "WRONG_REASON" and f.get("row") == 8 for f in run_case(d)["flags"])
