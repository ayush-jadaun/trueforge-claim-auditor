"""Regression tests for the v2 final-review findings."""
import codecs
import csv
import json

import pytest

from claimaudit import policy_ingest as pi
from claimaudit.card import check_openui, q
from claimaudit.escalation import check_escalation
from claimaudit.pipeline import run_case
from claimaudit.policy import load_policy
from claimaudit.settlement import load_settlement
from tests.test_escalation import _reply
from tests.test_review_fixes import C02, C02_CLAIM


# --- 1. overrides may only touch uncategorised rows -------------------------------------------
def test_override_on_categorised_row_is_bad(make_case):
    d = make_case(C02, **C02_CLAIM)
    (d / "overrides.json").write_text(json.dumps([{"row": 1, "category": "pharmacy"}]))
    res = run_case(d)
    assert res["status"] == "stopped" and "BAD_OVERRIDE" in {f["flag"] for f in res["flags"]}


def test_override_row_must_be_int(make_case):
    d = make_case([{"description": "Misc hospital service", "amount": 500}], policy_id="plus", room_days=0)
    (d / "overrides.json").write_text(json.dumps([{"row": True, "category": "pharmacy"}]))
    assert run_case(d)["status"] == "stopped"


# --- 2. policy validator ranges, clause numbers, short quotes, wrong-rule quotes ---------------
@pytest.fixture
def senior(tmp_path):
    pdf = tmp_path / "senior.pdf"
    clauses = pi.wording_for(load_policy("senior"))
    pi.make_policy_pdf("Senior wording", clauses, pdf)
    return pi.read_policy_lines(pdf), clauses


def _errs(senior, mutate):
    lines, clauses = senior
    pack = pi.reference_pack(clauses)
    mutate(pack["rules"])
    return pi.validate_pack("senior-x", pack, lines)


def test_reference_pack_still_valid(senior):
    assert _errs(senior, lambda r: None) == []


@pytest.mark.parametrize("mutate", [
    lambda r: r["copay"].__setitem__(0, {**r["copay"][0], "pct": 40000, "quote": "Expenses for cataract are limited to INR 40,000 per eye."}),
    lambda r: r["copay"].__setitem__(0, {**r["copay"][0], "min_age": 0}),
    lambda r: r.__setitem__("initial_waiting_days", {**r["ped_waiting_months"], "value": 36}),
    lambda r: r.__setitem__("room_cap_pct", {**r["room_cap_pct"], "value": 4.1, "quote": "4.1 " + r["room_cap_pct"]["quote"]}),
    lambda r: r.__setitem__("proportionate", {"quote": " ", "source": "x"}),
    lambda r: r.__setitem__("proportionate", {"quote": "the", "source": "x"}),
    lambda r: r.__setitem__("pre_hospitalisation_days", {**r["pre_hospitalisation_days"],
                            "quote": r["pre_hospitalisation_days"]["quote"] + " 2.4 " + r["post_hospitalisation_days"]["quote"]}),
])
def test_bad_packs_rejected(senior, mutate):
    assert _errs(senior, mutate)


# --- 3. BOM / UTF-16 JSON from Windows editors ------------------------------------------------
@pytest.mark.parametrize("enc", ["utf-8-sig", "utf-16"])
def test_reply_and_overrides_with_bom_or_utf16(make_case, enc):
    d = make_case(C02, **C02_CLAIM)
    _reply(d, decision="rejected", reply_date="2026-04-10", as_of="2026-04-12")
    raw = (d / "insurer_reply.json").read_text(encoding="utf-8")
    (d / "insurer_reply.json").write_bytes(raw.encode(enc))
    (d / "overrides.json").write_bytes("[]".encode(enc))
    res = run_case(d)
    assert res["status"] == "ok"
    assert check_escalation(d, res)["status"] == "ombudsman"


# --- settlement letter robustness ---------------------------------------------------------------
def _letter(d, header, rows):
    with open(d / "settlement.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def test_settlement_headers_with_spaces(make_case):
    d = make_case(C02, **C02_CLAIM)
    _letter(d, ["Bill Row", "Description", "Amount Deducted", "Reason"], [(1, "Room", 12000, "cap")])
    s = load_settlement(d)
    assert s["errors"] == [] and s["lines"][0]["amount"] == 12000.0


def test_settlement_negative_or_ambiguous_rows_flagged(make_case):
    d = make_case(C02, **C02_CLAIM)
    _letter(d, ["bill_row", "description", "amount_deducted", "reason"], [("Rows 3-5", "x", 100, "y"), (2, "Nursing", -50, "z")])
    flags = [e["flag"] for e in load_settlement(d)["errors"]]
    assert flags.count("SETTLEMENT_INVALID") == 2


def test_claim_level_matched_by_reason_or_description(make_case):
    d = make_case(C02, **{**C02_CLAIM, "insurer_settled_amount": 44100})
    _letter(d, ["bill_row", "description", "amount_deducted", "reason"],
            [(1, "Room", 12000, "cap"), (2, "N", 2000, "p"), (3, "S", 10000, "p"), (4, "O", 5000, "p"), (0, "Co-payment", 4900, "Policy condition 6.1")])
    rb = run_case(d)["rebuttal"]
    assert rb["disputed_total"] == 0 and rb["flags"] == []


# --- escalation sanity and boundaries -----------------------------------------------------------
@pytest.mark.parametrize("kw", [dict(decision="rejected", reply_date="2026-03-01"),                       # reply before grievance
                                dict(decision="rejected", reply_date="2026-05-01", as_of="2026-04-12"),  # reply after as_of
                                dict(amount_paid_on_grievance=-100)])
def test_reply_sanity_checks(make_case, kw):
    d = make_case(C02, **C02_CLAIM)
    _reply(d, **kw)
    assert check_escalation(d, run_case(d))["status"] == "invalid"


@pytest.mark.parametrize("kw,status", [
    (dict(as_of="2026-04-14"), "wait"), (dict(as_of="2026-04-15"), "bima_bharosa"),        # day 13 / day 14 exactly
    (dict(as_of="2026-04-30"), "bima_bharosa"), (dict(as_of="2026-05-01"), "ombudsman"),   # day before / exactly one month
    (dict(decision="rejected", reply_date="2026-04-10", as_of="2027-04-10"), "ombudsman"),  # exactly on the deadline
    (dict(decision="rejected", reply_date="2026-04-10", as_of="2027-04-11"), "late"),
])
def test_escalation_boundaries(make_case, kw, status):
    d = make_case(C02, **C02_CLAIM)
    _reply(d, **kw)
    assert check_escalation(d, run_case(d))["status"] == status


@pytest.mark.parametrize("kw", [dict(decision="rejected", reply_date="2025-01-10", grievance_date="2025-01-01", as_of="2026-04-12"),
                                dict(decision="rejected", reply_date="2026-04-10", court_case_pending=True, as_of="2026-04-12")])
def test_no_route_open_when_late_or_in_court(make_case, kw):
    d = make_case(C02, **C02_CLAIM)
    _reply(d, **kw)
    assert not any(r["eligible"] for r in check_escalation(d, run_case(d))["routes"])


# --- card fence safety ------------------------------------------------------------------------
def test_backticks_cannot_close_the_card_fence():
    assert "```" not in q("evil ``` description")
