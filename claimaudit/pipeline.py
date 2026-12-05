"""One place that turns a case folder into the full result (audit + optional settlement rebuttal)."""
from pathlib import Path

from claimaudit.engine import audit
from claimaudit.loader import load_case
from claimaudit.policy import load_policy
from claimaudit.settlement import load_settlement, rebut


def run_case(case_dir) -> dict:
    case = load_case(Path(case_dir))
    policy = load_policy(case["claim"].get("policy_id"))
    res = audit(case, policy)
    settlement = load_settlement(case_dir)
    if settlement is not None and res["status"] == "ok":
        res["rebuttal"] = rebut(res, settlement, case["claim"], policy)
    if res["recommended_action"] == "grievance" and (Path(case_dir) / "insurer_reply.json").exists():
        res["recommended_action"] = "escalate"  # a grievance was already filed and answered: next step is the escalation ladder
    return res
