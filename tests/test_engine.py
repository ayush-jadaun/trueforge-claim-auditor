from claimaudit.engine import audit
from claimaudit.loader import load_case
from claimaudit.policy import load_policy

BASE_ROWS = [
    {"description": "Room Rent", "qty": 3, "rate": 8000, "amount": 24000},
    {"description": "Nursing Charges", "qty": 3, "rate": 2000, "amount": 6000},
    {"description": "Doctor Visit", "qty": 4, "rate": 1000, "amount": 4000},
    {"description": "Pharmacy", "amount": 10000},
    {"description": "Blood Test CBC", "amount": 5000},
    {"description": "Admission Kit", "amount": 1000},
]


def run(make_case, rows=BASE_ROWS, policy="basic", **over):
    case = load_case(make_case(rows, **{"policy_id": policy, **over}))
    return audit(case, load_policy(case["claim"].get("policy_id")))


def val(res, key):
    return res["summary"][key]["value"]


def flags(res):
    return {f["flag"] for f in res["flags"]}


def test_room_rent_proportionate_deduction(make_case):
    res = run(make_case, insurer_settled_amount=30000)
    adm = {l["row"]: l["admissible"] for l in res["lines"]}
    assert adm == {1: 15000.0, 2: 3750.0, 3: 2500.0, 4: 10000.0, 5: 5000.0, 6: 0.0}
    assert val(res, "billed") == 50000.0
    assert val(res, "admissible_before_copay") == 36250.0
    assert val(res, "copay_amount") == 3625.0
    assert val(res, "payable") == 32625.0
    assert val(res, "shortfall") == 2625.0
    assert res["recommended_action"] == "grievance"
    assert res["status"] == "ok"


def test_every_line_has_source_and_clause_when_deducted(make_case):
    res = run(make_case)
    for l in res["lines"]:
        assert l["source"].startswith("bill.csv row")
        if l["deduction"] > 0:
            assert l["clause"] and l["reason"]
    for k, v in res["summary"].items():
        assert v["source"], k


def test_no_room_cap_policy_pays_full_minus_non_payable(make_case):
    res = run(make_case, policy="plus", insurer_settled_amount=49000)
    assert val(res, "payable") == 49000.0
    assert val(res, "shortfall") == 0.0
    assert res["recommended_action"] == "none"


def test_icu_capped_without_ratio(make_case):
    rows = [{"description": "ICU Charges", "qty": 2, "rate": 15000, "amount": 30000},
            {"description": "Nursing Charges", "amount": 2000}]
    res = run(make_case, rows, room_days=0, icu_days=2)
    adm = {l["row"]: l["admissible"] for l in res["lines"]}
    assert adm == {1: 20000.0, 2: 2000.0}


def test_duplicate_counted_once(make_case):
    rows = [{"description": "MRI Brain", "amount": 8000}, {"description": "MRI Brain", "amount": 8000}]
    res = run(make_case, rows, policy="plus")
    assert [l["admissible"] for l in res["lines"]] == [8000.0, 0.0]
    assert "DUPLICATE" in flags(res)


def test_out_of_window_excluded(make_case):
    rows = [{"description": "CBC", "amount": 500, "date": "2026-01-01"},
            {"description": "CBC test", "amount": 700, "date": "2026-04-20"}]
    res = run(make_case, rows, policy="plus")
    assert [l["admissible"] for l in res["lines"]] == [0.0, 700.0]  # pre 30d excluded, post 60d ok
    assert "OUT_OF_WINDOW" in flags(res)


def test_waiting_period_and_overpaid(make_case):
    res = run(make_case, policy_start_date="2026-02-20", insurer_settled_amount=10000)
    assert val(res, "payable") == 0.0
    assert {"WAITING_PERIOD", "OVERPAID"} <= flags(res)
    assert res["recommended_action"] == "none"


def test_ped_and_specific_waiting(make_case):
    assert "WAITING_PERIOD" in flags(run(make_case, policy_start_date="2024-01-01", is_pre_existing=True))
    assert "WAITING_PERIOD" in flags(run(make_case, policy_start_date="2025-01-01", procedure="cataract"))
    assert "WAITING_PERIOD" not in flags(run(make_case, policy_start_date="2023-03-10", is_pre_existing=True))


def test_sub_limit(make_case):
    rows = [{"description": "Surgeon Fee", "amount": 30000}, {"description": "Intraocular Lens implant", "amount": 25000}]
    res = run(make_case, rows, policy="plus", procedure="cataract", room_days=0)
    assert val(res, "admissible_before_copay") == 55000.0
    assert val(res, "sublimit_applied") == 55000.0  # 60000 limit not hit
    res = run(make_case, rows, procedure="cataract", room_days=0)  # basic: 40000 limit, 10% copay
    assert val(res, "sublimit_applied") == 40000.0
    assert val(res, "payable") == 36000.0


def test_senior_copay_only_at_60(make_case):
    rows = [{"description": "Pharmacy", "amount": 10000}]
    assert val(run(make_case, rows, policy="senior", patient_age=60), "payable") == 8000.0
    assert val(run(make_case, rows, policy="senior", patient_age=59), "payable") == 10000.0


def test_sum_insured_remaining_cap(make_case):
    rows = [{"description": "Pharmacy", "amount": 10000}]
    res = run(make_case, rows, policy="plus", sum_insured_remaining=4000)
    assert val(res, "payable") == 4000.0


def test_missing_documents_document_request(make_case):
    res = run(make_case, insurer_settled_amount=0, documents_submitted=["claim_form", "final_bill"])
    assert res["recommended_action"] == "document_request"
    assert "discharge_summary" in res["missing_documents"]
    assert "MISSING_DOCUMENTS" in flags(res)


def _stopped(res, flag):
    assert res["status"] == "stopped"
    assert flag in flags(res)
    assert res["recommended_action"] == "human_review"
    assert "payable" not in res["summary"]


def test_stop_total_mismatch(make_case):
    _stopped(run(make_case, bill_total_stated=99999), "TOTAL_MISMATCH")


def test_stop_line_mismatch(make_case):
    _stopped(run(make_case, [{"description": "Pharmacy", "qty": 2, "rate": 100, "amount": 500}]), "LINE_MISMATCH")


def test_stop_uncategorised(make_case):
    _stopped(run(make_case, [{"description": "Mystery", "amount": 5}]), "UNCATEGORISED")


def test_stop_unknown_policy(make_case):
    _stopped(run(make_case, policy="gold"), "UNKNOWN_POLICY")


def test_stop_room_days_zero_with_room_rows(make_case):
    _stopped(run(make_case, room_days=0), "MISSING_FIELD")


def test_stop_empty_bill(make_case):
    _stopped(run(make_case, [], bill_total_stated=0), "MISSING_FIELD")


def test_negative_line_stops_instead_of_paying_more_than_billed(make_case):
    from claimaudit.pipeline import run_case
    rows = [dict(r) for r in BASE_ROWS]
    rows[-1]["amount"] = -rows[-1]["amount"]
    res = run_case(make_case(rows, bill_total_stated=sum(r["amount"] for r in rows)))
    assert res["status"] == "stopped" and [f["flag"] for f in res["flags"]] == ["LINE_MISMATCH"]
