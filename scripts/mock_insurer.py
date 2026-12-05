"""Mock insurer: answer the latest grievance for a case by writing cases/<case_id>/insurer_reply.json.
Usage: python scripts/mock_insurer.py <case_id> --decision rejected|partial|accepted|none [--paid 0] [--days-ago 40]
  --days-ago N  pretend the grievance was filed N days ago (lets a demo show the 14-day / one-month rules)."""
import argparse
import json
import os
from datetime import date, timedelta
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("case_id")
ap.add_argument("--decision", choices=["rejected", "partial", "accepted", "none"], default="rejected")
ap.add_argument("--paid", type=float, default=0.0)
ap.add_argument("--days-ago", type=int, default=20)
a = ap.parse_args()
outbox = Path(os.getenv("OUTBOX_DIR", "outbox")) / "insurer"
refs = sorted(outbox.glob(f"GRV-{a.case_id}-*.json"))
ref = refs[-1].stem if refs else None
today = date.today()
g = today - timedelta(days=a.days_ago)
reply = {"grievance_reference": ref, "grievance_date": g.isoformat(),
         "reply_date": None if a.decision == "none" else (g + timedelta(days=min(10, a.days_ago))).isoformat(),
         "decision": a.decision, "amount_paid_on_grievance": a.paid, "court_case_pending": False, "as_of": today.isoformat()}
path = Path(os.getenv("CASES_DIR", "cases")) / a.case_id / "insurer_reply.json"
path.write_text(json.dumps(reply, indent=2), encoding="utf-8")
print(f"wrote {path}: {reply}")
if not ref:
    print("note: no grievance for this case in outbox/insurer (submit one first, or the check flags GRIEVANCE_NOT_IN_OUTBOX)")
