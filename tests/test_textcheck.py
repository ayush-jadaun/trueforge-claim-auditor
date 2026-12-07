import json

from claimaudit import server
from claimaudit.textcheck import check_text, extract_money, extract_pcts
from tests.test_engine import BASE_ROWS


def test_extract_money_formats():
    t = "Pay ₹44,100 now. Rs. 44100 and INR 44,100.00 and 44,100/- and Rs 1,50,000 and ₹4.41 lakh and 3,900 rupees."
    assert [f["value"] for f in extract_money(t)] == [44100, 44100, 44100, 44100, 150000, 441000, 3900]


def test_dates_rows_clauses_and_ids_are_not_money():
    t = "Claim C02-2026 admitted 2026-03-10 (10/03/2026), row 7, clause BASIC §6.1, policy 1234567, call 9876543210."
    assert extract_money(t) == []


def test_percentages():
    assert [p["value"] for p in extract_pcts("co-pay 10% and 1 per cent cap")] == [10, 1]


RES = {"case": "C1", "status": "ok", "recommended_action": "grievance", "missing_documents": [],
       "summary": {"billed": {"value": 77000.0, "source": "x"}, "payable": {"value": 44100.0, "source": "x"},
                   "insurer_paid": {"value": 40000.0, "source": "x"}, "shortfall": {"value": 4100.0, "source": "x"},
                   "copay_pct": {"value": 10, "source": "BASIC §6.1"}},
       "lines": [{"row": 1, "billed": 24000.0, "admissible": 12000.0, "deduction": 12000.0,
                  "reason": "room rent 6,000.00/day capped at 3,000.00/day (4 days)"}]}


def test_good_grievance_passes():
    t = "Claim C1: payable ₹44,100.00, you paid Rs. 40,000, please pay the shortfall of ₹4,100 (co-pay 10% applied; room capped at ₹3,000/day)."
    assert check_text(t, RES, "grievance")["ok"]


def test_wrong_figure_refused():
    c = check_text("Claim C1: payable ₹44,100, paid ₹40,000, shortfall ₹4,100, plus ₹9,999 interest.", RES, "grievance")
    assert not c["ok"] and c["bad_figures"] == ["₹9,999"]


def test_missing_shortfall_refused():
    c = check_text("Claim C1: payable ₹44,100, paid ₹40,000. Please review.", RES, "grievance")
    assert not c["ok"] and any("shortfall" in m for m in c["missing"])


def test_missing_claim_id_and_bad_pct_and_promise():
    c = check_text("Payable ₹44,100, paid ₹40,000, shortfall ₹4,100, co-pay 15%. You will win this.", RES, "grievance")
    assert any("claim id" in m for m in c["missing"]) and c["bad_percentages"] == ["15%"] and c["promises"]


def test_document_request_must_name_every_missing_document():
    res = {**RES, "recommended_action": "document_request", "missing_documents": ["discharge_summary", "pharmacy_bills"]}
    assert check_text("Please send the discharge summary and pharmacy bills.", res, "document_request")["ok"]
    c = check_text("Please send the discharge summary.", res, "document_request")
    assert not c["ok"] and "pharmacy_bills" in c["missing"][0]


# ---- server integration
def _env(make_case, tmp_path, monkeypatch, **over):
    d = make_case(BASE_ROWS, **over)
    monkeypatch.setenv("CASES_DIR", str(d.parent))
    monkeypatch.setenv("OUTBOX_DIR", str(tmp_path / "outbox"))
    return d.name


def test_grievance_with_wrong_figure_writes_nothing(make_case, tmp_path, monkeypatch):
    cid = _env(make_case, tmp_path, monkeypatch, insurer_settled_amount=30000)
    out = server.submit_grievance(cid, "Claim T-1: payable ₹32,625, paid ₹30,000, shortfall ₹2,625 and ₹1,00,000 damages.")
    assert "error" in out and "₹1,00,000" in out["error"] and not (tmp_path / "outbox" / "insurer").exists()
    assert server.verify_text(cid, "Claim T-1: payable ₹32,625, paid ₹30,000, shortfall ₹2,625.")["ok"]


def test_same_grievance_is_never_sent_twice(make_case, tmp_path, monkeypatch):
    cid = _env(make_case, tmp_path, monkeypatch, insurer_settled_amount=30000)
    text = "Claim T-1: payable ₹32,625, paid ₹30,000, shortfall ₹2,625."
    first = server.submit_grievance(cid, text)
    again = server.submit_grievance(cid, text)
    assert first["submitted"] and again == {**again, "already_sent": True, "reference": first["reference"]}
    assert len(list((tmp_path / "outbox" / "insurer").glob("*.json"))) == 1
    assert json.loads((tmp_path / "outbox" / "index.json").read_text(encoding="utf-8"))


def test_file_text_tools_carry_untrusted_notice(make_case, tmp_path, monkeypatch):
    cid = _env(make_case, tmp_path, monkeypatch, insurer_settled_amount=30000)
    assert "_untrusted_notice" in server.get_claim(cid) and "_untrusted_notice" in server.audit_claim(cid)
