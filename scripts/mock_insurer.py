"""Mock insurer: answer the latest grievance for a case by writing cases/<case_id>/insurer_reply.json.
Usage: python scripts/mock_insurer.py <case_id> --decision rejected|partial|accepted|none [--paid 0] [--days-ago 40]
  --days-ago N  pretend the grievance was filed N days ago (lets a demo show the 14-day / one-month rules).
The reply is built by claimaudit.escalation.make_reply, the same code behind the web app's "Add insurer's reply"."""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from claimaudit.escalation import make_reply, write_reply  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("case_id")
ap.add_argument("--decision", choices=["rejected", "partial", "accepted", "none"], default="rejected")
ap.add_argument("--paid", type=float, default=0.0)
ap.add_argument("--days-ago", type=int, default=20)
a = ap.parse_args()
reply = make_reply(os.getenv("OUTBOX_DIR", "outbox"), a.case_id, a.decision, paid=a.paid, days_ago=a.days_ago)
path = write_reply(Path(os.getenv("CASES_DIR", "cases")) / a.case_id, reply)
print(f"wrote {path}: {reply}")
if not reply["grievance_reference"]:
    print("note: no grievance for this case in outbox/insurer (submit one first, or the check flags GRIEVANCE_NOT_IN_OUTBOX)")
