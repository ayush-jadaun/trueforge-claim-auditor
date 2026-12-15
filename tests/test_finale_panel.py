"""Synthetic judge inputs. Totals and outcomes are hand answers from RUBRIC §§1–6,12–13."""
import json

import pytest

from claimaudit import server


def item(name="CBC", amount=100, date="2026-03-11"):
    return f"{date},{name},{amount}\n"


def panel(name, total, payable, *, rows=None, paid=0, action="grievance", flags="",
          csv=None, letter=None, **fields):
    bill = csv if csv is not None else "Date,Description,Amount\n" + (rows or item())
    return pytest.param(bill, dict(bill_total_stated=total, insurer_settled_amount=paid, **fields),
                        payable, action, flags.split(), letter, id=name)


def stop(name, flag, **kw):
    return panel(name, 100, None, action="human_review", flags=flag, **kw)


ROOM = item("Room rent", 10000) + item("Nursing", 2000) + item("Pharmacy", 3000)
LETTER = "bill_row,description,claimed,deducted,paid,reason_code,insurer_clause\n"
PARTIAL = dict(decision="partly_settled", total_paid_stated=99.99)

NORMAL = [
    panel("exact-tolerance", 100, 90, paid=89, action="none"),
    panel("paisa-above", 100, 90, paid=88.99),
    panel("senior-before", 100, 100, policy_id="Senior", patient_age=59),
    panel("senior-birthday", 100, 80, policy_id="senior", patient_age=60),
    panel("remaining-cap", 100, 12.34, sum_insured_remaining=12.34),
    panel("exhausted", 100, 0, sum_insured_remaining=0, action="none"),
    panel("room-and-protected", 15000, 8100, rows=ROOM, room_days=1),
    panel("uniform", 15000, 9000, rows=ROOM, room_days=1, hospital_uniform_tariff="yes",
          flags="NO_PROPORTIONATE_UNIFORM_TARIFF"),
    panel("icu-nursing", 17000, 10800, icu_days=1, room_days=0,
          rows=item("ICU Bed Charges", 15000) + item("ICU Nursing", 2000)),
    panel("knee", 160000, 150000, procedure="Knee Replacement", policy_id="Plus",
          rows=item("Knee implant", '"₹1,60,000/-"')),
    panel("cataract-before-copay", 50000, 36000, procedure="cataract", rows=item("IOL", "0.5 lakh")),
    panel("day-30", 100, 90, policy_start_date="08/02/2026"),
    panel("ped-anniversary", 100, 90, policy_start_date="10 Mar 2023", is_pre_existing=True),
    panel("surgery-anniversary", 100, 90, policy_start_date="10.03.2024", procedure="hernia"),
    panel("window-inclusive", 200, 180, rows=item(date="08-02-2026") + item(date="12 May 2026")),
    panel("aliases", 100, 90, documents_submitted=["Claim Form", "Discharge-Summary", "Bill",
          "Receipt", "Lab reports", "Medicine bills", "KYC"]),
    panel("net-wins", 100, 90, csv="Gross,Item,Net Amount (Rs.),Bill Date\n999,CBC,100,11/03/2026"),
    panel("charged-rate", 100, 90, csv="MRP,Units,Rate,Date,Service,Value\n80,2,50,11/03/2026,CBC,100"),
    panel("blank-padding", 100, 90, csv="\n,,\nDate,Item,Amount\n" + item() + ",Total,100"),
    panel("date-priority", 100, 90, csv="Bill Date,Service Date,Details,Value\n01/01/2025," + item()),
    panel("explicit", 100, 90, csv="Category,Date,Item,Value\ndiagnostics," + item("AB77")),
    panel("longest", 150, 90, rows=item("Oxygen mask", 50) + item("Oxygen")),
    panel("inferred-rate", 100, 90, csv="Units,Date,Item,Amount\n333," + item()),
    panel("extra-source", 100, 90, csv="Source,Date,Item,Amount\nwrong-page," + item()),
    panel("max-size", 300, 270, rows="".join(item(f"CBC {i}", 1) for i in range(300))),
]

HARD = [
    panel("duplicate-outside", 300, 90, rows=item()*2 + item(date="13 May 2026"),
          flags="DUPLICATE OUT_OF_WINDOW"),
    panel("accident-specific", 100, 90, policy_start_date="2026-03-09", is_accident=True,
          procedure="hernia", flags="ACCIDENT_EXCEPTION"),
    panel("accident-ped", 100, 0, policy_start_date="2026-03-09", is_accident=True,
          is_pre_existing=True, action="none", flags="WAITING_PERIOD"),
    panel("wait-paid-docs", 100, 0, policy_start_date="2026-02-09", is_accident=False,
          documents_submitted=[], paid=2, action="none", flags="WAITING_PERIOD OVERPAID MISSING_DOCUMENTS"),
    panel("missing-docs", 100, 90, documents_submitted=[], action="document_request", flags="MISSING_DOCUMENTS"),
    panel("trap-ped", 100, 90, policy_id="trap", policy_start_date="2022-11-10",
          is_pre_existing=True, flags="POLICY_RULE_CONFLICT"),
    panel("reason-only", 100, 100, policy_id="plus", paid=99.99, settlement=PARTIAL,
          letter=LETTER+"1,CBC,100,0.01,99.99,PROPORTIONATE,X\n", flags="PROPORTIONATE_NOT_ALLOWED"),
    stop("payment-conflict", "SETTLEMENT_TOTAL_MISMATCH", paid=100, settlement=PARTIAL,
         letter=LETTER+"1,CBC,100,0.01,99.99,OTHER,X\n"),
    stop("unknown-reason", "UNKNOWN_REASON_CODE", paid=99.99, settlement=PARTIAL,
         letter=LETTER+"1,CBC,100,0.01,99.99,ADMIN,X\n"),
    stop("unstated-accident", "ACCIDENT_UNCONFIRMED", policy_start_date="2026-03-01"),
    stop("pre-policy", "OUTSIDE_COVERAGE", policy_start_date="2026-03-11", is_accident=True),
    stop("excess-stay", "STAY_MISMATCH", icu_days=2),
    stop("fractional-age", "INVALID_DEMOGRAPHICS", patient_age=59.9),
    stop("cover", "INVALID_COVER", sum_insured_remaining=500000.01),
    stop("line-paisa", "LINE_MISMATCH", csv="Rate,Date,Description,Amount\n98.99," + item()),
    stop("total-paisa", "TOTAL_MISMATCH", rows=item(amount=101.01)),
    stop("unknown-item", "UNCATEGORISED", rows=item("Microbiology")),
    stop("invalid-diagnosis", "UNKNOWN_DIAGNOSIS", diagnosis=False),
    stop("invalid-doc-list", "MISSING_FIELD", documents_submitted=[{"id": "bill"}]),
    stop("ambiguous-charge", "MISSING_FIELD", csv="Amount (Rs.),Date,Item,Amount\n999," + item()),
    stop("ambiguous-date", "MISSING_FIELD", csv="Date,Date,Item,Amount\n2024-01-01," + item()),
    stop("ambiguous-description", "MISSING_FIELD", csv="Item,Date,Item,Amount\nGloves," + item()),
    stop("undated-unicode-item", "MISSING_FIELD", rows=item() + ",दवा,100\n"),
    stop("currency-age", "MISSING_FIELD", patient_age="₹60", policy_id="senior"),
    stop("too-many", "TOO_MANY_ROWS", rows=item()*301),
]


@pytest.mark.parametrize("bill,fields,payable,action,flags,letter", NORMAL + HARD)
def test_judge_panel(make_case, monkeypatch, bill, fields, payable, action, flags, letter):
    d = make_case([], **fields)
    monkeypatch.setenv("CASES_DIR", str(d.parent))
    monkeypatch.setenv("OUTBOX_DIR", str(d.parent / "mock"))
    (d / "bill.csv").write_text(bill, encoding="utf-8")
    if letter:
        (d / "settlement.csv").write_text(letter, encoding="utf-8")
    result = server.audit_claim(d.name)
    assert result["status"] == ("stopped" if payable is None else "ok"), result["flags"]
    assert result["payable"] == payable
    assert result["recommended_action"] == action
    assert set(flags) <= set(result["flags"])
    if payable is None:
        assert result["shortfall"] is None
        assert "error" in server.submit_grievance(d.name, "Send now")
    else:
        assert result["shortfall"] == round(payable - fields["insurer_settled_amount"], 2)
        audit = json.loads((d / "audit.json").read_text(encoding="utf-8"))
        assert audit["lines"]
        for i, line in enumerate(audit["lines"], 1):
            assert line["source"] == f"bill.csv row {i}"
            if line["deduction"]:
                assert line["reason"] and line["clause"]
    assert not (d.parent / "mock").exists()
