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
