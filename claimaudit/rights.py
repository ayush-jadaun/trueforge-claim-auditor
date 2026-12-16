"""Regulator rules (policies/regulator_rules.yaml) and the diagnosis list (policies/conditions.yaml).

- conflicts(policy): every policy clause that breaks a regulator rule (POLICY_RULE_CONFLICT).
- corrected(policy): the same policy with each conflicting clause replaced by the regulator limit.
Deterministic: the model never decides whether a clause conflicts.
"""
import copy
import re
from functools import cache

import yaml

from claimaudit.policy import POLICY_DIR

MAX_WAIT_MONTHS = 36
EXCLUSION = re.compile(r"EXCLUSION:([a-z0-9_]+)")


@cache
def rules() -> dict:
    return yaml.safe_load((POLICY_DIR / "regulator_rules.yaml").read_text(encoding="utf-8"))["rules"]


@cache
def conditions() -> dict:
    return yaml.safe_load((POLICY_DIR / "conditions.yaml").read_text(encoding="utf-8"))["conditions"]


@cache
def reason_codes() -> set[str]:
    return {c for c in yaml.safe_load((POLICY_DIR / "reason_codes.yaml").read_text(encoding="utf-8"))["codes"] if ":" not in c}


def valid_reason_code(code: str) -> bool:
    m = EXCLUSION.fullmatch(code or "")
    return code in reason_codes() or bool(m and m.group(1) in conditions())


def rule_ref(rule_id: str) -> dict:
    r = rules()[rule_id]
    return {"rule": rule_id, "title": r["title"], "summary": r["summary"], "circular": r["circular"], "source_url": r["source_url"],
            "verified": r.get("verified", False), "status": r["status"],
            **{k: r[k] for k in ("supersession_url", "consolidation_url") if k in r}}


# Who makes these rules. Shown next to every rule in the app, so a person can tell a government rule from a policy term.
IRDAI = {"name": "IRDAI", "full_name": "Insurance Regulatory and Development Authority of India",
         "about": "India's insurance regulator, set up by Parliament under the IRDA Act, 1999",
         "site": "https://irdai.gov.in/"}
# The documents the escalation steps cite (claimaudit/escalation.py). `match` is the wording those citations use.
DOCUMENTS = [
    {"id": "ppi-master-circular-2024", "match": "Protection of Policyholders",
     "title": "Master Circular on Protection of Policyholders' Interests, 2024",
     "reference": "IRDAI/PP&GR/CIR/MISC/117/9/2024, 5 September 2024", "issued_by": IRDAI["name"],
     "issuer": IRDAI["full_name"], "about": IRDAI["about"], "status": "in_force",
     "official_url": "https://irdai.gov.in/web/guest/document-detail?documentId=5625747"},
    {"id": "ombudsman-rules-2017", "match": "Insurance Ombudsman Rules",
     "title": "Insurance Ombudsman Rules, 2017 (as amended up to 9 November 2023)",
     "reference": "G.S.R. 413(E), 25 April 2017; last amended by G.S.R. 828(E), 9 November 2023",
     "issued_by": "Government of India", "issuer": "Central Government (Ministry of Finance)",
     "about": "Rules made by the Central Government under section 24 of the IRDA Act, 1999", "status": "in_force",
     "official_url": "https://www.cioins.co.in/notification/Insurance%20Ombudsman%20Rules,%202017%28%20as%20amended%20till%2009.11.2023%29.pdf"},
    {"id": "bima-bharosa", "match": "Bima Bharosa", "title": "Bima Bharosa, IRDAI's grievance portal",
     "reference": "bimabharosa.irdai.gov.in", "issued_by": IRDAI["name"], "issuer": IRDAI["full_name"],
     "about": IRDAI["about"], "status": "in_force", "official_url": "https://bimabharosa.irdai.gov.in/"},
]


def _policy_level() -> set[str]:
    """Rules that conflicts() can test against a policy's wording. The rest are tested on each claim or are process rules."""
    return {"REG-PED-36", "REG-SPECIFIC-36", "REG-NO-PROP-ICU"} | {c["rule"] for c in conditions().values() if not c["can_exclude"]}


def catalogue(policy: dict | None = None) -> list[dict]:
    """Every regulator rule this project checks, for the app: who issued it, its reference, whether it is in force, where
    to read it, and (given a policy) whether that policy's wording conflicts with it. A rule is listed whether or not
    anything breaks it. Display only: the model never receives this, and nothing here changes an audit."""
    found: dict[str, list[dict]] = {}
    for c in conflicts(policy) if policy else []:
        found.setdefault(c["rule"], []).append({"clause": c.get("clause", ""), "detail": c.get("detail", "")})
    out = []
    for rid, r in rules().items():
        item = {**rule_ref(rid), "type": r.get("type"), "applies_from": r.get("applies_from"), "issued_by": IRDAI["name"],
                "issuer": IRDAI["full_name"], "about": IRDAI["about"]}
        for k in ("official_url", "official_source"):
            if r.get(k):
                item[k] = r[k]
        if policy:
            if rid in found:
                item["check"] = {"result": "conflict", "conflicts": found[rid]}
            elif rid in _policy_level():
                item["check"] = {"result": "no_conflict"}
            else:
                item["check"] = {"result": "per_claim" if r.get("type") == "no_proportionate" else "information"}
        out.append(item)
    return out


def conflicts(policy: dict) -> list[dict]:
    """[{rule, clause, detail, ...rule_ref}] — one per conflicting clause, in a fixed order."""
    out = []
    w = policy.get("waiting") or {}
    if (w.get("ped_months") or 0) > MAX_WAIT_MONTHS:
        out.append({**rule_ref("REG-PED-36"), "clause": w.get("clause", ""),
                    "detail": f"pre-existing disease waiting period is {w['ped_months']} months; the regulator allows at most {MAX_WAIT_MONTHS}"})
    for proc, months in sorted((w.get("specific") or {}).items()):
        if months > MAX_WAIT_MONTHS:
            out.append({**rule_ref("REG-SPECIFIC-36"), "clause": w.get("clause", ""),
                        "detail": f"'{proc}' waiting period is {months} months; the regulator allows at most {MAX_WAIT_MONTHS}"})
    for cid in policy.get("excluded_conditions") or []:
        c = conditions().get(cid)
        if c and not c["can_exclude"]:
            out.append({**rule_ref(c["rule"]), "clause": policy.get("exclusions_clause", ""),
                        "detail": f"the policy excludes {c['label'].lower()}, which the demo comparison includes"})
    if policy.get("proportionate_includes_icu"):
        out.append({**rule_ref("REG-NO-PROP-ICU"), "clause": policy.get("proportionate_clause", ""),
                    "detail": "the policy cuts ICU charges in proportion to the room-rent excess"})
    return out


def corrected(policy: dict) -> dict:
    """The policy with every conflicting clause replaced by the regulator limit."""
    p = copy.deepcopy(policy)
    w = p.get("waiting") or {}
    if (w.get("ped_months") or 0) > MAX_WAIT_MONTHS:
        w["ped_months"] = MAX_WAIT_MONTHS
    for proc, months in list((w.get("specific") or {}).items()):
        w["specific"][proc] = min(months, MAX_WAIT_MONTHS)
    if p.get("excluded_conditions"):
        p["excluded_conditions"] = [c for c in p["excluded_conditions"] if conditions().get(c, {}).get("can_exclude", True)]
    p.pop("proportionate_includes_icu", None)
    return p
