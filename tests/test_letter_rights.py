import csv
import json

from claimaudit import letter, rights
from claimaudit.pipeline import run_case
from claimaudit.policy import load_policy
from tests.test_engine import BASE_ROWS

HEAD = ["bill_row", "description", "claimed", "deducted", "paid", "reason_code", "insurer_clause"]
# BASE_ROWS on basic (SI 5,00,000, 3 room days): room 8,000/day vs cap 5,000 -> ratio 0.625. Ours: room 15,000,
# nursing 3,750, doctor 2,500, pharmacy 10,000, CBC 5,000, admission kit 0 = 36,250; co-pay 3,625; payable 32,625.
OURS = [15000, 3750, 2500, 10000, 5000, 0]


def _letter(d, rows, block):
    with open(d / "settlement.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(HEAD)
        w.writerows(rows)
    c = json.loads((d / "claim.json").read_text(encoding="utf-8"))
    c.pop("insurer_settled_amount", None)
    c["settlement"] = block
    (d / "claim.json").write_text(json.dumps(c), encoding="utf-8")
    return run_case(d)


def _agreed_rows():
    amounts = [r["amount"] for r in BASE_ROWS]
    return [(i, r["description"], a, a - o, o, "PROPORTIONATE" if a > o else "", "") for i, (r, a, o) in enumerate(zip(BASE_ROWS, amounts, OURS), 1)] + \
        [("CLAIM", "Co-pay 10%", "", 3625, "", "COPAY", "")]


def test_letter_that_agrees_gives_no_flags_and_its_total_is_the_amount_paid(make_case):
    res = _letter(make_case(BASE_ROWS), _agreed_rows(), {"decision": "partly_settled", "total_paid_stated": 32625})
    assert res["status"] == "ok" and res["flags"] == [] and res["summary"]["insurer_paid"]["value"] == 32625
    assert res["recommended_action"] == "none" and all(l["verdict"] == "agreed" for l in res["settlement"]["lines"])


def test_missing_row_and_bad_line_and_unknown_code_stop(make_case):
    rows = _agreed_rows()
    res = _letter(make_case(BASE_ROWS), rows[1:], {"decision": "partly_settled", "total_paid_stated": 32625})
    assert res["status"] == "stopped" and "SETTLEMENT_ROW_MISMATCH" in {f["flag"] for f in res["flags"]}
    bad = [list(r) for r in rows]
    bad[0][4] = 14000  # claimed != deducted + paid
    bad[1][5] = "GREED"
    res = _letter(make_case(BASE_ROWS), bad, {"decision": "partly_settled", "total_paid_stated": 32625})
    assert {"SETTLEMENT_LINE_MISMATCH", "UNKNOWN_REASON_CODE"} <= {f["flag"] for f in res["flags"]}


def test_claim_json_and_letter_totals_must_agree(make_case):
    d = make_case(BASE_ROWS, insurer_settled_amount=30000)
    assert _letter(d, _agreed_rows(), {"decision": "partly_settled", "total_paid_stated": 32625})["status"] == "ok"
    c = json.loads((d / "claim.json").read_text(encoding="utf-8"))
    c["insurer_settled_amount"] = 30000
    (d / "claim.json").write_text(json.dumps(c), encoding="utf-8")
    assert {f["flag"] for f in run_case(d)["flags"]} == {"SETTLEMENT_TOTAL_MISMATCH"}


def test_non_payable_reason_on_a_payable_row_is_a_wrong_reason(make_case):
    rows = _agreed_rows()
    rows[4] = (5, "Blood Test CBC", 5000, 5000, 0, "NON_PAYABLE", "List I")
    rows[-1] = ("CLAIM", "Co-pay 10%", "", 3125, "", "COPAY", "")
    res = _letter(make_case(BASE_ROWS), rows, {"decision": "partly_settled", "total_paid_stated": 28125})
    assert {f["flag"] for f in res["flags"]} == {"OVER_DEDUCTED", "WRONG_REASON"} and res["recommended_action"] == "grievance"


def test_rejected_needs_zero_total_and_a_reason(make_case):
    res = _letter(make_case(BASE_ROWS), [], {"decision": "rejected", "total_paid_stated": 500})
    assert {f["flag"] for f in res["flags"]} >= {"SETTLEMENT_TOTAL_MISMATCH", "SETTLEMENT_DECISION_INVALID"}


def test_reason_codes():
    assert letter.rights.valid_reason_code("COPAY") and rights.valid_reason_code("EXCLUSION:epilepsy")
    assert not rights.valid_reason_code("EXCLUSION:flu") and not rights.valid_reason_code("GREED")


def test_shipped_policies_have_no_conflicts_trap_has_three():
    assert all(rights.conflicts(load_policy(p)) == [] for p in ("basic", "plus", "senior"))
    trap = load_policy("trap")
    assert [c["rule"] for c in rights.conflicts(trap)] == ["REG-PED-36", "REG-CANNOT-EXCLUDE", "REG-NO-PROP-ICU"]
    fixed = rights.corrected(trap)
    assert fixed["waiting"]["ped_months"] == 36 and fixed["excluded_conditions"] == ["epilepsy"]
    assert "proportionate_includes_icu" not in fixed and rights.conflicts(fixed) == []
    assert trap["waiting"]["ped_months"] == 48  # the original is not modified


def test_permitted_exclusion_on_trap_pays_nothing(make_case):
    res = run_case(make_case(BASE_ROWS, policy_id="trap", diagnosis="epilepsy"))
    assert res["summary"]["payable"]["value"] == 0 and "EXCLUDED_CONDITION" in {f["flag"] for f in res["flags"]}
    assert res["recommended_action"] == "none"


def test_diagnosis_is_optional_and_normalised(make_case):
    res = run_case(make_case(BASE_ROWS, diagnosis="Mental Illness"))
    assert res["status"] == "ok" and res["summary"]["payable"]["value"] == 32625  # basic excludes nothing
