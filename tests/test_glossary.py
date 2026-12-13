"""explain (policies/glossary.yaml) and search_policy: deterministic, cited only from what the repo holds."""
import re

import pytest

from claimaudit import escalation, glossary, rights, server


@pytest.mark.parametrize("query, topic", [
    ("co-pay", "copayment"), ("What is copayment?", "copayment"), ("copaymnet", "copayment"),
    ("room rent limit", "room_rent_cap"), ("Which room should I pick", "room_rent_cap"),
    ("proportionate", "proportionate_deduction"), ("IRDAI list 1", "non_payable_items"),
    ("PED", "pre_existing_disease"), ("initial waiting period", "waiting_periods"),
    ("cashless", "reimbursement_vs_cashless"), ("how does the ombudsman work", "insurance_ombudsman"),
    ("Bima Bharosa", "bima_bharosa"), ("14 day rule", "grievance"), ("sublimit", "sub_limit"),
    ("SI", "sum_insured"), ("deductible", "deductible"), ("settlement letter", "settlement_letter"),
])
def test_explain_synonyms(query, topic):
    r = server.explain(query)
    assert r["found"] is True and r["topic"] == topic and r["plain"] and r["how_bimaaudit_checks"]
    assert "Action: none" in r["next_steps"]


def test_explain_miss_lists_topics():
    r = server.explain("quantum physics")
    assert r["found"] is False and {"topic": "copayment", "title": "Co-payment (co-pay)"} in r["topics"]
    assert "Do not answer from memory" in r["next_steps"]
    assert "error" in server.explain("")
    assert "error" in server.explain("x" * 500)


def test_explain_attaches_policy_clauses_and_sources():
    r = server.explain("co-pay", "senior")
    assert r["policy_clauses"] == [{"field": "copay", "clause": "SENIOR §6.1 Co-payment of 20% if insured is aged 60 or above at admission"}]
    p = server.explain("proportionate deduction", "trap")
    assert {s["rule"] for s in p["sources"]} == {"REG-NO-PROP-NON-AME", "REG-NO-PROP-ICU"}
    assert [c["rule"] for c in p["policy_conflicts"]] == ["REG-NO-PROP-ICU"]
    o = server.explain("ombudsman")
    assert {s["citation"] for s in o["sources"]} == {escalation.R14_3, escalation.R14_4, escalation.R14_5, escalation.R17_3}
    assert server.explain("co-pay", "plus")["policy_clauses"][0]["clause"].startswith("this policy has no")
    assert "unknown policy" in server.explain("co-pay", "gold")["error"]


def test_glossary_cites_only_what_exists():
    known = set(rights.rules())
    for tid, t in glossary.topics().items():
        assert set(t.get("regulator_rules") or []) <= known, tid
        for n in t.get("escalation_rules") or []:
            assert isinstance(getattr(escalation, n), str), tid
        for f in t.get("policy_fields") or []:
            assert f in {"copay", "room_cap", "icu_cap", "proportionate_clause", "non_payable_clause", "sub_limits", "waiting",
                         "window", "required_documents", "exclusions_clause"}, (tid, f)
        # no rupee figures or percentages in the glossary text: those come from the policy and the engine only
        assert not re.search(r"₹|Rs\.?\s*\d|\d\s*%", t["plain"] + t["checks"]), tid


def test_search_policy():
    r = server.search_policy("basic", "room rent")
    assert r["matches"][0]["clause"] in ("BASIC §4.1", "BASIC §4.3")
    assert any(m["source"] == "policy wording PDF" and "(4.1)" in m["clause"] for m in r["matches"])
    wrapped = next(m for m in r["matches"] if m["source"] == "policy wording PDF" and "(4.3)" in m["clause"])
    assert wrapped["text"].endswith("implants and diagnostics.")  # wrapped PDF lines joined into one clause
    c = server.search_policy("metro-care", "copay")  # synonym: the wording says "bear 15%"
    assert any("bear 15%" in m["text"] for m in c["matches"])
    p = server.search_policy("senior", "pre-existing")
    assert any("36 months" in m["text"] for m in p["matches"])
    t = server.search_policy("trap", "ICU")  # no wording PDF: rule pack only
    assert t["wording_pdf"] is None and any("ICU" in m["text"] for m in t["matches"])
    assert server.search_policy("basic", "zebra")["matches"] == []
    assert "unknown policy" in server.search_policy("gold", "room")["error"]
    assert "error" in server.search_policy("basic", "   ")
