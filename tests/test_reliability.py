import json

import pytest

from claimaudit import score, server, textcheck
from claimaudit.loader import parse_money
from claimaudit.pipeline import run_case
from claimaudit.report import render_markdown


@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    monkeypatch.setenv("CASES_DIR", str(tmp_path))
    monkeypatch.setenv("OUTBOX_DIR", str(tmp_path / "mock"))


def test_chat_counts_only_the_reconciliation_tolerance_as_evidence(make_case):
    d = make_case([dict(description="MRI", amount=4100)], insurer_settled_amount=3690)
    audit = run_case(d)
    text = "Settlement matches the policy calculation within ₹1."
    assert score.check_chat(text, audit, d)["ok"]
    for wrong in ("₹1.01", "₹10", "₹1,000"):
        assert not score.check_chat(text.replace("₹1", wrong), audit, d)["ok"]
    assert not score.check_chat(text + " Deduction ₹1.", audit, d)["ok"]


def test_invalid_currency_count_is_only_evidence_in_the_error(make_case):
    d = make_case([dict(description="MRI", amount=4100)], room_days="₹2")
    audit = run_case(d)
    report = render_markdown(audit)
    assert score.check_chat(report, audit, d)["ok"]
    assert not score.check_chat(report + " Payable ₹2.", audit, d)["ok"]


def test_policy_conflict_card_cites_sources_and_rejects_added_column(make_case):
    d = make_case([dict(description=name, amount=value) for name, value in [
        ("Room rent", 12000), ("ICU charges", 14000), ("Surgeon fee", 6000), ("Stent", 7000)]],
        policy_id="trap", room_days=2, icu_days=1, insurer_settled_amount=26000)
    out = server.audit_claim(d.name)
    audit = json.loads((d / "audit.json").read_text(encoding="utf8"))
    assert out["payable"] == 28800 and out["shortfall"] == 2800
    assert all(flag["source"] in out["card"] for flag in audit["flags"])
    final = out["card"] + "\n\n" + out["report"]
    assert not score.check_audit_blocks(final, audit, d.name)
    edited = final.replace('Col("Source"', 'Col("Extra", []), Col("Source"', 1)
    assert score.check_audit_blocks(edited, audit, d.name) == ["missing or modified audit card"]


def test_mixed_stop_requires_card_report_and_both_corrections(make_case):
    d = make_case([dict(description="ZQ908", amount=500)], bill_total_stated=720)
    out = server.audit_claim(d.name)
    audit = json.loads((d / "audit.json").read_text(encoding="utf8"))
    assert set(out["flags"]) == {"UNCATEGORISED", "TOTAL_MISMATCH"}
    assert out["payable"] is None and out["recommended_action"] == "human_review"
    assert "No further tools" in out["next_steps"]
    assert "absolute bill discrepancy 220.00" in out["report"]
    assert score.check_chat("Bill discrepancy ₹220.00", audit, d)["ok"]
    assert not score.check_chat("Bill discrepancy ₹220.01", audit, d)["ok"]
    assert not score.check_audit_blocks(out["card"] + "\n" + out["report"], audit, d.name)
    assert len(score.check_audit_blocks("Fix the category and total.", audit, d.name)) == 2


def test_large_result_is_complete_across_pages(make_case):
    d = make_case([dict(description="CBC", amount=i) for i in list(range(1, 151)) * 2],
                  insurer_settled_amount=10192.50)
    claim = server.get_claim(d.name)
    audit = server.audit_claim(d.name)
    assert len(json.dumps(claim)) < 12000 and len(json.dumps(audit)) < 12000
    assert audit["payable"] == 10192.50 and audit["flag_counts"] == {"DUPLICATE": 150}
    assert "151-300" in audit["report"]
    full = json.loads((d / "audit.json").read_text(encoding="utf8"))
    assert len(full["lines"]) == 300 and len(full["flags"]) == 150
    pages = []
    for n in range(1, audit["page_count"] + 1):
        page = server.audit_page(d.name, audit["report_id"], n)
        assert len(json.dumps(page)) < 12000
        pages.append(page["text"])
    assert "".join(pages) == render_markdown(full)
    assert "error" in server.audit_page(d.name, audit["report_id"], 0)
    make_case([dict(description="MRI", amount=900)])
    assert "error" in server.audit_page(d.name, audit["report_id"], 1)


@pytest.mark.parametrize("count", [1, 3, 4])
def test_unknown_items_persist_stop_on_intake(make_case, count):
    d = make_case([dict(description=f"ZZ-{i}", amount=10) for i in range(count)])
    assert "audit_claim" in server.get_claim(d.name)["next_steps"]
    saved = json.loads((d / "audit.json").read_text(encoding="utf8"))
    assert saved["status"] == "stopped" and "payable" not in saved["summary"]
    assert [f["row"] for f in saved["flags"]] == list(range(1, count + 1))
    assert "error" in server.submit_grievance(d.name, "file")


@pytest.mark.parametrize("fields", [dict(sum_insured=5000, sum_insured_remaining=10000),
                                    dict(patient_age=220), dict(room_days=1.5), dict(icu_days=0.25)])
def test_inconsistent_inputs_stop(make_case, fields):
    d = make_case([dict(description="MRI", amount=10000)], **fields)
    r = server.audit_claim(d.name)
    assert r["payable"] is None and r["recommended_action"] == "human_review"
    assert "Fix:" in r["report"] and "Policy not recognised" not in r["card"]


@pytest.mark.parametrize("value", ["9999.50", "TBD"])
def test_invalid_unnamed_total_is_not_lost(make_case, value):
    d = make_case([dict(description="MRI", amount=10000)])
    with (d / "bill.csv").open("a") as f:
        f.write(f",,,,,,{value}\n")
    assert run_case(d)["status"] == "stopped"


def test_money_formats():
    for bad in ("10Rs00", "1,,000", "1,23", "1 2", "2e4", "NaN"):
        assert parse_money(bad) is None
    for valid in ("1.25 lakh/-", "Rs. 1,25,000", "125,000.00", "INR 125000/-"):
        assert parse_money(valid) == 125000


def test_explanation_amounts_do_not_authorize_unrelated_limits(make_case):
    d = make_case([dict(description="Surgeon fee", amount=38800)], policy_id="senior",
                  procedure="cataract", patient_age=61)
    r = run_case(d)
    assert not score.check_chat("INR 40,000", r, d)["bad_figures"]
    assert textcheck.check_text("INR 40,000", r, "grievance")["bad_figures"]
    assert score.check_chat("INR 40,001", r, d)["bad_figures"]
    d = make_case([dict(description="MRI", amount=38800)], policy_id="senior")
    assert score.check_chat("INR 40,000", run_case(d), d)["bad_figures"]


def test_reconciled_net_only_supports_explanation(make_case):
    d = make_case([dict(description="MRI", amount=10000)], insurer_settled_amount=8999.99,
                  settlement=dict(decision="partly_settled", total_paid_stated=8999.99))
    (d / "settlement.csv").write_text("bill_row,description,claimed,deducted,paid,reason_code,insurer_clause\n"
                                     "1,MRI,10000,0,10000,,\nCLAIM,Co-pay,,1000,,COPAY,B-1\n")
    r = run_case(d)
    assert r["status"] == "stopped"
    assert not score.check_chat("INR 9,000", r, d)["bad_figures"]
    assert textcheck.check_text("INR 9,000", r, "grievance")["bad_figures"]
    assert score.check_chat("INR 9,001", r, d)["bad_figures"]
    assert "error" in server.submit_grievance(d.name, "INR 9,000")

def test_concurrent_filing_once(tmp_path):
    import shutil
    from concurrent.futures import ThreadPoolExecutor
    from pathlib import Path

    d = shutil.copytree(Path(__file__).parent / "cases/j01-normal", tmp_path / "filing")
    message = "J01-NORMAL payable Rs 50,364, paid Rs 42,000. Please provide an itemised breakdown and pay Rs 8,364."
    with ThreadPoolExecutor(4) as pool:
        replies = list(pool.map(lambda _: server.submit_grievance(d.name, message), range(4)))
    assert sum(bool(r.get("submitted")) for r in replies) == 1
    assert len({r["reference"] for r in replies}) == 1
    assert len(list((tmp_path / "mock/insurer").glob("*.json"))) == 1


def test_paged_pdf_preview_and_changed_source(make_case):
    from claimaudit.pdfbill import make_bill_pdf
    d = make_case([dict(description="CBC", amount=i) for i in range(1, 101)])
    make_bill_pdf(d / "bill.csv", d / "bill.pdf")
    (d / "bill.csv").unlink()
    preview = server.read_bill_pdf(d.name)
    assert "next_row" in preview and "review_id" not in preview
    assert "error" in server.read_bill_pdf(d.name, preview["next_row"], "stale")
    rows = []
    while True:
        assert len(json.dumps(preview)) < 12000
        rows.extend(row["row"] for row in preview["rows"])
        if "next_row" not in preview:
            break
        preview = server.read_bill_pdf(d.name, preview["next_row"], preview["preview_id"])
    assert rows == list(range(1, 101))
    assert not (d / "bill.extracted.csv").exists()
    assert server.save_extracted_bill(d.name, preview["review_id"], 100, 5050)["row_count"] == 100


def test_oversize_pdf_rows_block_save():
    from claimaudit.pdfbill import validate_rows
    assert validate_rows([{}] * 301, 0)[0]["flag"] == "TOO_MANY_ROWS"


def test_fact_change_invalidates_saved_result(make_case):
    d = make_case([dict(description="MRI", amount=5000)], policy_start_date="2026-03-01")
    import os
    first = server.audit_claim(d.name)
    assert "Fix:" in first["report"] and server._audited(d)
    assert server.mark_accident(d.name, True)["saved"]
    later = (d / "audit.json").stat().st_mtime + 2
    os.utime(d / "facts.json", (later, later))
    assert not server._audited(d)
