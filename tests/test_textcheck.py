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


def test_unmarked_and_worded_amounts_are_checked():
    """Judge 5: 'demand 99999 ... 1,00,000 total' and 'twelve thousand rupees' passed the figure check."""
    good = "Claim C1: payable ₹44,100, insurer paid ₹40,000, shortfall ₹4,100."
    for slipped in ("We demand 99999 immediately.", "That is 1,00,000 in total.", "Please pay thirteen thousand rupees.",
                    "Rupees Forty Three Thousand Eight Hundred Fifty Only.", "a further four lakh"):
        chk = check_text(good + " " + slipped, RES, "grievance", {"claim_id": "C1"})
        assert not chk["ok"] and chk["bad_figures"], slipped
    # figures from the audit may be written without a marker, in figures or in words
    assert check_text(good + " Row 1 was billed 24,000 and allowed 12000.", RES, "grievance", {"claim_id": "C1"})["ok"]
    assert check_text(good + " Forty four thousand one hundred is payable.", RES, "grievance", {"claim_id": "C1"})["ok"]


def test_ids_dates_phones_and_years_are_still_not_money():
    t = ("Claim C1 (policy 1234567), admitted 2026-03-10, 10/03/2026, March 2026, row 7, clause BASIC §6.1, "
         "call 9876543210. Payable ₹44,100, insurer paid ₹40,000, shortfall ₹4,100. One copy, twenty-four hours.")
    chk = check_text(t, RES, "grievance", {"claim_id": "C1"})
    assert chk["ok"], chk


def test_invented_deadlines_and_promises_are_refused():
    good = "Claim C1: payable ₹44,100, insurer paid ₹40,000, shortfall ₹4,100."
    for bad in ("The Ombudsman will surely rule in our favour.", "You are legally bound to pay within 7 days.",
                "Please settle within 7 days.", "There is no doubt this will be paid."):
        chk = check_text(good + " " + bad, RES, "grievance", {"claim_id": "C1"})
        assert not chk["ok"] and (chk["promises"] or chk["bad_deadlines"]), bad
    # a deadline a tool returned may be quoted
    res = {**RES, "escalation": {"rule": "insurers must resolve a grievance within 14 days"}}
    assert check_text(good + " Please reply within 14 days.", res, "grievance", {"claim_id": "C1"})["ok"]
