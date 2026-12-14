"""One place that turns a case folder into the full result.

1. Load the claim and bill; load the insurer's settlement letter (full format: claimaudit/letter.py) if there is one.
   A letter's total paid stands in for claim.json insurer_settled_amount; if both exist they must agree.
2. Audit against the policy. If the policy has clauses that break regulator rules (claimaudit/rights.py), audit twice:
   "as written" and "demo comparison". The corrected result drives payable, shortfall and the action; both payables
   and the difference are reported (RUBRIC §12).
3. Compare the letter line by line and check the insurer's reasons (RUBRIC §13); the older 4-column letter keeps its
   rebuttal (settlement.py, RUBRIC §7).
"""
import re
from pathlib import Path

from claimaudit import letter, rights
from claimaudit.engine import TOL, audit
from claimaudit.loader import load_case
from claimaudit.policy import load_policy
from claimaudit.report import inr
from claimaudit.settlement import load_settlement, rebut

PAID_SRC = "claim.json:insurer_settled_amount"


def _attach_letter(case: dict, d: Path) -> dict | None:
    claim = case["claim"]
    if not claim or not letter.present(d, claim):
        return None
    st = letter.load(d, claim)
    claim_paid = claim.get("insurer_settled_amount")
    if claim_paid is None and st["total_paid"] is not None:  # the letter is where the amount paid comes from
        claim["insurer_settled_amount"] = st["total_paid"]
        case["errors"][:] = [e for e in case["errors"]
                             if not (e.get("source") == PAID_SRC and e["flag"] == "MISSING_FIELD")]
    if case["rows"] and not any(e["flag"] == "NEEDS_EXTRACTION" for e in case["errors"]):
        case["errors"] += letter.validate(st, case["rows"], claim_paid)
    else:  # no bill rows yet (e.g. a PDF bill awaiting extraction): check everything except the row-by-row match
        case["errors"] += [f for f in letter.validate(st, [], claim_paid) if f["flag"] != "SETTLEMENT_ROW_MISMATCH"]
    return st


def _two_results(case: dict, policy: dict) -> tuple[dict, dict]:
    conflicts = rights.conflicts(policy)
    written = audit(case, policy)
    if not conflicts or written["status"] != "ok":
        return written, written
    res = audit(case, rights.corrected(policy))
    pw, pc = written["summary"]["payable"]["value"], res["summary"]["payable"]["value"]
    diff = round(pc - pw, 2)
    summary = {}
    for k, v in res["summary"].items():
        summary[k] = v
        if k == "payable":
            v["source"] = "demo comparison: " + v["source"]
            summary["payable_as_written"] = {"value": pw, "source": "the same audit with the policy exactly as written"}
            summary["difference_to_question"] = {"value": diff, "source": "demo comparison payable minus payable as written"}
    res["summary"] = summary
    res["flags"] = [{"flag": "POLICY_RULE_CONFLICT", "detail": c["detail"] + f" ({c['rule']}: {c['summary']})",
                     "source": c["clause"], "rule": c["rule"]} for c in conflicts] + res["flags"]
    res["as_written"] = {"payable": pw, "flags": written["flags"], "recommended_action": written["recommended_action"],
                         "lines": [{"row": l["row"], "admissible": l["admissible"], "reason": l["reason"]} for l in written["lines"]]}
    res["policy_challenge"] = (f"Your policy as written allows {inr(pw)}. In the synthetic comparison, {inr(pc)}. "
                               f"You can question the difference of {inr(diff)}. This depends on the insurer or the "
                               "Insurance Ombudsman accepting the challenge.")
    return res, written


def _rights(res: dict, policy: dict, cmp: dict | None) -> list[dict]:
    out, seen = [], set()
    for f in res["flags"] + ((cmp or {}).get("flags") or []):
        rid = f.get("rule")
        if rid and rid not in seen:
            seen.add(rid)
            out.append({**rights.rule_ref(rid), "why": re.sub(r"\s*\(REG-[A-Z0-9-]+: .*\)$", "", f["detail"])})
    if cmp and cmp["decision"] == "rejected":
        out.append({**rights.rule_ref("REG-CRC"), "why": "You can ask the insurer to confirm that its Product Management Committee or Claims Review Committee "
                    "approved this rejection (information only; it does not change any amount)."})
    return out


def _grounds(res, claim):
    """Facts relevant to this dispute, separate from policy-wide observations."""
    grounds = []
    summary = res["summary"]
    if summary.get("difference_to_question", {}).get("value", 0) > 0:
        grounds.append(f"The policy as written allows {inr(summary['payable_as_written']['value'])}. "
                       f"The illustrative comparison gives {inr(summary['payable']['value'])}, subject to review.")
    st = res.get("settlement") or {}
    if st.get("decision") == "rejected":
        grounds.append(f"Review the rejection under {st['rejection_reason']}.")
        if st["rejection_reason"] == "WAITING_PERIOD":
            grounds.append(f"Coverage began {claim['policy_start_date']}. Admission was {claim['admission_date']}.")
            if claim.get("is_pre_existing") and any(f.get("rule") == "REG-PED-36" for f in res["flags"]):
                grounds.append("Review the pre-existing condition waiting period under REG-PED-36.")
    for line in st.get("lines", []):
        if line["verdict"] == "over_deducted":
            grounds.append(f"Row {line['bill_row']} ({line['reason_code']}): insurer paid {inr(line['insurer_paid'])}, "
                           f"audit allows {inr(line['ours'])}.")
    for cut in st.get("claim_level", []):
        if cut["verdict"] == "over_deducted":
            grounds.append(f"{cut['reason_code']} exceeds the audit deduction by {inr(cut['difference'])}.")
    grounds.append("Please provide an itemised breakdown of the difference with the applicable policy clauses.")
    return grounds


def run_case(case_dir) -> dict:
    d = Path(case_dir)
    case = load_case(d)
    policy = load_policy(case["claim"].get("policy_id"))
    if any(e["flag"] in {"FILE_TOO_LARGE", "TOO_MANY_ROWS"} for e in case["errors"]):
        return audit(case, policy)
    st = _attach_letter(case, d)
    old = load_settlement(d) if st is None else None
    if old is not None and (old["errors"] or not old["lines"]):
        case["errors"].append({"flag": "SETTLEMENT_LINE_MISMATCH", "detail": "Check settlement format and deductions",
                               "source": "settlement.csv" if (d / "settlement.csv").exists() else "settlement.pdf"})
    res, written = _two_results(case, policy) if policy else (audit(case, policy),) * 2
    cmp = None
    if st is not None and res["status"] == "ok":
        cmp = letter.compare(res, st, case["claim"], written, policy)
        res["settlement"] = cmp
        res["flags"] += cmp["flags"]
        blocked = any(f["flag"] in ("WAITING_PERIOD", "EXCLUDED_CONDITION") for f in res["flags"])
        if res["recommended_action"] == "none" and not blocked and any(f["flag"] in letter.ACTION_FLAGS for f in cmp["flags"]):
            res["recommended_action"] = "grievance"
    elif st is None and res["status"] == "ok":
        if old is not None:
            res["rebuttal"] = rebut(res, old, case["claim"], policy)
    if res["status"] == "ok" and policy:
        res["rights"] = _rights(res, policy, cmp)
    if res["recommended_action"] == "grievance":
        res["dispute_grounds"] = _grounds(res, case["claim"])
    if res["recommended_action"] == "grievance" and (d / "insurer_reply.json").exists():
        res["recommended_action"] = "escalate"  # a grievance was already filed and answered: next step is the escalation ladder
    return res
