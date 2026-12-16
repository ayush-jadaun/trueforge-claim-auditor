"""The list of government rules the app shows: every rule, its issuer, reference, status and link, broken or not."""
from urllib.parse import urlparse

from claimaudit import rights, webapi
from claimaudit.policy import load_policy

GOVERNMENT_HOSTS = {"irdai.gov.in", "egazette.gov.in", "bimabharosa.irdai.gov.in", "www.cioins.co.in"}


def test_every_rule_is_listed_with_issuer_reference_and_link():
    cat = rights.catalogue()
    assert [r["rule"] for r in cat] == list(rights.rules())
    for r in cat:
        assert r["issued_by"] == "IRDAI" and r["issuer"].startswith("Insurance Regulatory")
        assert r["circular"] and r["title"] and r["summary"] and r["source_url"].startswith("https://")
        assert r["status"] in ("source_checked", "superseded")
        assert "check" not in r  # no policy given, so nothing is said about a policy


def test_rules_in_force_link_to_the_issuing_body_and_superseded_ones_do_not():
    for r in rights.catalogue():
        if r["status"] == "superseded":
            assert "official_url" not in r and r["verified"] is False
        else:
            assert urlparse(r["official_url"]).hostname in GOVERNMENT_HOSTS and r["official_source"]


def test_a_policy_gets_a_result_for_every_rule_broken_or_not():
    basic = {r["rule"]: r["check"]["result"] for r in rights.catalogue(load_policy("basic"))}
    assert set(basic) == set(rights.rules()) and "conflict" not in basic.values()
    assert basic["REG-PED-36"] == "no_conflict" and basic["REG-CRC"] == "information" and basic["REG-NO-PROP-NON-AME"] == "per_claim"
    trap = {r["rule"]: r["check"] for r in rights.catalogue(load_policy("trap"))}
    broken = {c["rule"] for c in rights.conflicts(load_policy("trap"))}
    assert broken and {k for k, v in trap.items() if v["result"] == "conflict"} == broken
    assert all(v["conflicts"][0]["detail"] for v in trap.values() if v["result"] == "conflict")


def test_the_catalogue_does_not_change_what_the_model_or_the_audit_sees():
    assert "official_url" not in rights.rule_ref("REG-PED-36")
    assert set(rights.rule_ref("REG-PED-36")) == {"rule", "title", "summary", "circular", "source_url", "verified", "status"}


def test_escalation_documents_name_who_made_them():
    docs = {d["id"]: d for d in rights.DOCUMENTS}
    assert docs["ombudsman-rules-2017"]["issued_by"] == "Government of India"
    assert docs["ppi-master-circular-2024"]["issued_by"] == "IRDAI"
    for d in rights.DOCUMENTS:
        assert urlparse(d["official_url"]).hostname in GOVERNMENT_HOSTS
    from claimaudit import escalation
    for citation in (escalation.IRDAI, escalation.R14_3, escalation.R14_4, escalation.R14_5, escalation.R17_3):
        assert any(d["match"] in citation for d in rights.DOCUMENTS), citation


def test_the_rules_route():
    code, out = webapi.route_get("/api/rules")
    assert code == 200 and out["regulator"]["name"] == "IRDAI" and len(out["rules"]) == len(rights.rules()) and out["documents"]
    code, out = webapi.route_get("/api/rules", "policy_id=trap")
    assert code == 200 and any(r["check"]["result"] == "conflict" for r in out["rules"])
    assert webapi.route_get("/api/rules", "policy_id=../x")[0] == 404
    code, pol = webapi.route_get("/api/policy/basic")
    assert code == 200 and len(pol["regulator_rules"]) == len(rights.rules())
