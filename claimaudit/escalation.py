"""Escalation ladder after a grievance: wait -> IRDAI Bima Bharosa -> Insurance Ombudsman. Deterministic; every
route cites its rule. Input: insurer_reply.json in the case folder:
  grievance_reference, grievance_date, reply_date (or null), decision (rejected|partial|accepted|none),
  amount_paid_on_grievance, court_case_pending (bool), as_of (date the check is made; default today)

Rules (verified 2026-12-05):
- IRDAI Master Circular on Protection of Policyholders' Interests 2024 (IRDAI/PP&GR/CIR/MISC/117/9/2024):
  insurers must resolve a grievance within 14 days; unresolved/dissatisfied -> Bima Bharosa (bimabharosa.irdai.gov.in).
- Insurance Ombudsman Rules 2017, Rule 14(3): complaint once the insurer rejects, does not reply within one month,
  or replies unsatisfactorily; filed within one year of the reply (or of one month after the grievance if no reply).
  Rule 14(4): later complaints only if the Ombudsman condones the delay. Rule 14(5): not maintainable if the same
  matter is pending before a court, consumer commission or arbitrator.
- Rule 17(3) as amended 9 Nov 2023: Ombudsman awards up to Rs 50 lakh.
"""
import json
import os
from datetime import date, timedelta
from pathlib import Path

from claimaudit.engine import add_months
from claimaudit.loader import _parse_bool, _read_text, parse_date, parse_money
from claimaudit.report import inr

TAT_DAYS = 14
OMBUDSMAN_LIMIT = 5_000_000.0
IRDAI = "IRDAI Master Circular on Protection of Policyholders' Interests 2024 (IRDAI/PP&GR/CIR/MISC/117/9/2024): 14-day grievance resolution"
R14_3 = "Insurance Ombudsman Rules 2017, Rule 14(3)"
R14_4 = "Insurance Ombudsman Rules 2017, Rule 14(4) (delay may be condoned)"
R14_5 = "Insurance Ombudsman Rules 2017, Rule 14(5)"
R17_3 = "Insurance Ombudsman Rules 2017, Rule 17(3) as amended 9 Nov 2023 (limit Rs 50 lakh)"
BB, OMB = "IRDAI Bima Bharosa", "Insurance Ombudsman"
DECISIONS = ("rejected", "partial", "accepted", "none")


DECIDED = {"partial": "partly accepted", "accepted": "accepted only part of"}


def load_reply(case_dir) -> dict | None:
    p = Path(case_dir) / "insurer_reply.json"
    if not p.exists():
        return None
    try:
        raw = json.loads(_read_text(p))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return {"error": "insurer_reply.json is not valid JSON"}
    if not isinstance(raw, dict):
        return {"error": "insurer_reply.json must be an object"}
    r = {"grievance_reference": str(raw.get("grievance_reference") or ""),
         "grievance_date": parse_date(raw.get("grievance_date")),
         "reply_date": parse_date(raw["reply_date"]) if raw.get("reply_date") else None,
         "decision": str(raw.get("decision") or "none").strip().lower(),
         "amount_paid_on_grievance": parse_money(raw.get("amount_paid_on_grievance") or 0),
         "court_case_pending": _parse_bool(raw.get("court_case_pending", False)),
         "as_of": parse_date(raw["as_of"]) if raw.get("as_of") else date.today()}
    bad = [k for k in ("grievance_date", "as_of", "amount_paid_on_grievance", "court_case_pending") if r[k] is None]
    if r["decision"] not in DECISIONS:
        bad.append("decision")
    if r["decision"] in ("rejected", "partial", "accepted") and r["reply_date"] is None:
        bad.append("reply_date")
    if r["amount_paid_on_grievance"] is not None and r["amount_paid_on_grievance"] < 0:
        bad.append("amount_paid_on_grievance (negative)")
    g, rep, asof = r["grievance_date"], r["reply_date"], r["as_of"]
    if g and asof and asof < g:
        bad.append("as_of (before grievance_date)")
    if g and rep and rep < g:
        bad.append("reply_date (before grievance_date)")
    if rep and asof and rep > asof:
        bad.append("reply_date (after as_of)")
    if bad:
        return {"error": f"insurer_reply.json invalid or missing: {', '.join(bad)}"}
    return r


def _route(name, eligible, reason, rule, **kw) -> dict:
    return {"name": name, "eligible": eligible, "reason": reason, "rule": rule, **{k: v for k, v in kw.items() if v is not None}}


def check_escalation(case_dir, res: dict, outbox_dir=None) -> dict:
    r = load_reply(case_dir)
    if r is None:
        return {"status": "no_reply_file", "routes": [], "flags": [], "timeline": [],
                "detail": "No insurer_reply.json yet. After the insurer answers the grievance, record its reply there."}
    if "error" in r:
        return {"status": "invalid", "routes": [], "flags": ["REPLY_INVALID"], "timeline": [], "detail": r["error"]}
    s = res.get("summary", {})
    shortfall = s.get("shortfall", {}).get("value")
    out = {"as_of": r["as_of"].isoformat(), "grievance_reference": r["grievance_reference"],
           "grievance_date": r["grievance_date"].isoformat(), "decision": r["decision"], "flags": [], "routes": []}
    outbox = Path(outbox_dir or os.getenv("OUTBOX_DIR", "outbox")) / "insurer"
    if not r["grievance_reference"] or not (outbox / f"{r['grievance_reference']}.json").exists():
        out["flags"].append("GRIEVANCE_NOT_IN_OUTBOX")
    if res.get("status") != "ok" or shortfall is None or shortfall <= 1:
        return {**out, "status": "nothing_to_escalate", "remaining": 0.0, "timeline": [],
                "detail": "The audit shows no underpayment, so there is nothing to escalate."}
    remaining = round(shortfall - r["amount_paid_on_grievance"], 2)
    out["remaining"] = remaining
    decision = "partial" if r["decision"] == "accepted" and remaining > 1 else r["decision"]
    out["decision"] = decision
    timeline = [{"title": "Claim settled", "details": f"Insurer paid {inr(s['insurer_paid']['value'])}; policy allows {inr(s['payable']['value'])}."},
                {"title": "Grievance filed", "details": f"{r['grievance_date']} · reference {r['grievance_reference'] or '—'}"}]
    if remaining <= 1:
        timeline.append({"title": "Insurer paid the difference", "details": f"{inr(r['amount_paid_on_grievance'])} after the grievance."})
        return {**out, "status": "resolved", "timeline": timeline, "detail": "The shortfall has been paid; nothing to escalate."}

    as_of, g = r["as_of"], r["grievance_date"]
    tat_end = g + timedelta(days=TAT_DAYS)
    if decision == "none":
        timeline.append({"title": "No reply from insurer", "details": f"{(as_of - g).days} days since the grievance (as of {as_of})."})
        start = add_months(g, 1)
        omb_from, deadline = start, add_months(start, 12)
    else:
        timeline.append({"title": f"Insurer reply: {decision}", "details": f"{r['reply_date']} · paid {inr(r['amount_paid_on_grievance'])} after the grievance."})
        omb_from, deadline = r["reply_date"], add_months(r["reply_date"], 12)

    if decision == "none" and as_of < tat_end:
        out["routes"] = [_route(BB, False, f"Insurer still has until {tat_end} to resolve the grievance", IRDAI, **{"from": tat_end.isoformat()}),
                         _route(OMB, False, f"Possible from {omb_from} if there is still no reply", R14_3, **{"from": omb_from.isoformat()})]
        timeline.append({"title": "Wait", "details": f"Follow up with the insurer on {tat_end}."})
        return {**out, "status": "wait", "follow_up_date": tat_end.isoformat(), "timeline": timeline,
                "detail": f"The insurer is still within the 14-day resolution window (until {tat_end})."}

    bb = _route(BB, True, "Grievance not resolved to your satisfaction within 14 days" if decision == "none" else f"Insurer {DECIDED.get(decision, decision)} the grievance", IRDAI)
    if r["court_case_pending"]:
        omb = _route(OMB, False, "The same matter is pending before a court/consumer commission/arbitrator", R14_5)
        bb = _route(BB, False, "The matter is pending before a court/consumer commission/arbitrator; follow that process", R14_5)
        status = "not_maintainable"
    elif decision == "none" and as_of < omb_from:
        omb = _route(OMB, False, f"Insurer has one month to reply; possible from {omb_from}", R14_3, **{"from": omb_from.isoformat()})
        status = "bima_bharosa"
    elif as_of > deadline:
        omb = _route(OMB, False, f"One-year limit ended on {deadline}; only if the Ombudsman condones the delay", f"{R14_3}; {R14_4}",
                     deadline=deadline.isoformat())
        bb = _route(BB, False, "Past the one-year escalation window; a human must decide how to proceed", R14_4)
        status = "late"
    elif remaining > OMBUDSMAN_LIMIT:
        omb = _route(OMB, False, f"Amount in dispute {inr(remaining)} exceeds the Ombudsman limit of ₹50,00,000", R17_3)
        status = "bima_bharosa"
    else:
        omb = _route(OMB, True, "Insurer did not reply within one month" if decision == "none" else f"Insurer {DECIDED.get(decision, decision)} the grievance",
                     f"{R14_3}; {R17_3}", deadline=deadline.isoformat())
        status = "ombudsman"
    out["routes"] = [bb, omb]
    nxt = {"ombudsman": f"File with the Insurance Ombudsman by {deadline} (and/or Bima Bharosa).",
           "bima_bharosa": "Register the complaint on Bima Bharosa." + (f" Ombudsman possible from {omb_from}." if omb.get("from") else ""),
           "late": "Ombudsman window has passed; a human must decide whether to seek condonation of delay.",
           "not_maintainable": "Ombudsman cannot hear a matter pending in court; follow the court/commission process."}[status]
    timeline.append({"title": "Next step", "details": nxt})
    return {**out, "status": status, "timeline": timeline, "detail": nxt}
