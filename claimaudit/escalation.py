"""Escalation ladder after a grievance: wait -> IRDAI Bima Bharosa -> Insurance Ombudsman. Deterministic; every
route cites its rule. Input: insurer_reply.json in the case folder:
  grievance_reference, grievance_date, reply_date (or null), decision (rejected|partial|accepted|none),
  amount_paid_on_grievance, court_case_pending (bool), court_decided (bool, optional: a court/commission/arbitrator has
  already decided the same matter), as_of (date the check is made; default today)

Rules (verified 2026-12-05):
- IRDAI Master Circular on Protection of Policyholders' Interests 2024 (IRDAI/PP&GR/CIR/MISC/117/9/2024):
  insurers must resolve a grievance within 14 days; unresolved/dissatisfied -> Bima Bharosa (bimabharosa.irdai.gov.in).
- Insurance Ombudsman Rules 2017, Rule 14(3): complaint once the insurer rejects, does not reply within one month,
  or replies unsatisfactorily; filed within one year of the reply (or of one month after the grievance if no reply).
  Rule 14(4): later complaints only if the Ombudsman condones the delay. Rule 14(5): not maintainable if the same
  matter is pending before (or was already decided by) a court, consumer commission or arbitrator.
  These are Ombudsman rules: they never decide the Bima Bharosa route. Bima Bharosa is IRDAI's grievance process, which
  does not take up a matter that is before (or was decided by) a court; past the Ombudsman's one year, whether to raise
  it there is left to a human (no rule of ours decides it).
- Rule 17(3) as amended 9 Nov 2023: Ombudsman awards up to Rs 50 lakh.
"""
import json
import os
import re
from datetime import date, datetime, timedelta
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
BB_COURT = "IRDAI grievance redressal (Bima Bharosa): a matter before, or already decided by, a court or consumer commission is not taken up"
BB_LATE = "No IRDAI rule applied by BimaAudit: a human decides whether to raise it on Bima Bharosa this late"
R17_3 = "Insurance Ombudsman Rules 2017, Rule 17(3) as amended 9 Nov 2023 and CIO filing guidance (limit Rs 50 lakh, https://www.cioins.co.in/Complaint/Online)"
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
         "court_decided": _parse_bool(raw.get("court_decided", False)),
         "as_of": parse_date(raw["as_of"]) if raw.get("as_of") else date.today()}
    bad = [k for k in ("grievance_date", "as_of", "amount_paid_on_grievance", "court_case_pending", "court_decided") if r[k] is None]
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


def _outbox(outbox_dir=None) -> Path:
    return Path(outbox_dir or os.getenv("OUTBOX_DIR", "outbox"))


def ref_date(reference: str) -> date | None:
    """The date in an outbox reference (PREFIX-<case_id>-<YYYYmmddHHMMSSffffff>)."""
    m = re.search(r"-(\d{14,20})$", reference or "")
    try:
        return datetime.strptime(m.group(1)[:8], "%Y%m%d").date() if m else None
    except ValueError:
        return None


def filed_refs(outbox_dir, kind: str, prefix: str, case_id: str) -> list[str]:
    """References of every <prefix>-<case_id>-<timestamp>.json in outbox/<kind>/ (oldest first). The exact case id is
    matched, so case 'a' never picks up a filing for case 'a-b'."""
    box = _outbox(outbox_dir) / kind
    if not box.is_dir():
        return []
    rx = re.compile(re.escape(f"{prefix}-{case_id}-") + r"\d{14,20}")
    refs = [f.stem for f in box.glob(f"{prefix}-*.json") if rx.fullmatch(f.stem)]
    return sorted(refs, key=lambda r: r.rsplit("-", 1)[1])


def latest_grievance(outbox_dir, case_id: str) -> dict | None:
    """{reference, date} of the latest grievance filed for the case (outbox/insurer/GRV-<case_id>-<ts>.json), or None."""
    refs = filed_refs(outbox_dir, "insurer", "GRV", case_id)
    if not refs:
        return None
    return {"reference": refs[-1], "date": ref_date(refs[-1])}


def assumed_reply(outbox_dir, case_id: str, today: date | None = None) -> dict | None:
    """No insurer_reply.json but a grievance is in the outbox: no reply recorded means no reply (decision 'none'),
    counted from the date in the grievance reference."""
    g = latest_grievance(outbox_dir, case_id)
    if not g or not g["date"]:
        return None
    asof = today or date.today()
    return {"grievance_reference": g["reference"], "grievance_date": g["date"], "reply_date": None, "decision": "none",
            "amount_paid_on_grievance": 0.0, "court_case_pending": False, "as_of": max(asof, g["date"]), "assumed": True}


def make_reply(outbox_dir, case_id: str, decision: str, paid: float = 0.0, days_ago: int | None = None,
               reply_date: date | None = None, today: date | None = None) -> dict:
    """The insurer_reply.json content for the latest grievance of a case (shared by scripts/mock_insurer.py and the
    launcher's "Add insurer's reply"). days_ago: pretend the grievance was filed that many days ago (demo); otherwise the
    date in the grievance reference is used. Raises ValueError on invalid input."""
    if decision not in DECISIONS:
        raise ValueError(f"decision must be one of {', '.join(DECISIONS)}")
    if isinstance(paid, bool) or not isinstance(paid, (int, float)) or not 0 <= paid <= 1e9:
        raise ValueError("paid must be a number between 0 and 1,00,00,00,000")
    today = today or date.today()
    g = latest_grievance(outbox_dir, case_id)
    if days_ago is not None:
        if isinstance(days_ago, bool) or not isinstance(days_ago, int) or not 0 <= days_ago <= 3650:
            raise ValueError("days_ago must be a whole number of days between 0 and 3650")
        gdate = today - timedelta(days=days_ago)
    else:
        gdate = (g or {}).get("date") or today
    if decision == "none":
        if reply_date is not None:
            raise ValueError("a reply date only goes with a reply (decision rejected, partial or accepted)")
        rdate = None
    else:
        rdate = reply_date or min(today, gdate + timedelta(days=min(10, (today - gdate).days)))
        if rdate < gdate or rdate > today:
            raise ValueError(f"reply_date must be between the grievance date {gdate} and today {today}")
    return {"grievance_reference": g["reference"] if g else None, "grievance_date": gdate.isoformat(),
            "reply_date": rdate.isoformat() if rdate else None, "decision": decision, "amount_paid_on_grievance": float(paid),
            "court_case_pending": False, "as_of": today.isoformat()}


def write_reply(case_dir, reply: dict) -> Path:
    path = Path(case_dir) / "insurer_reply.json"
    path.write_text(json.dumps(reply, indent=2), encoding="utf-8")
    return path


def check_escalation(case_dir, res: dict, outbox_dir=None, today: date | None = None) -> dict:
    r = load_reply(case_dir)
    if r is None:
        r = assumed_reply(outbox_dir, Path(case_dir).name, today)
    if r is None:
        return {"status": "no_reply_file", "routes": [], "flags": [], "timeline": [],
                "detail": "No insurer_reply.json yet. After the insurer answers the grievance, record its reply there."}
    if "error" in r:
        return {"status": "invalid", "routes": [], "flags": ["REPLY_INVALID"], "timeline": [], "detail": r["error"]}
    s = res.get("summary", {})
    shortfall = s.get("shortfall", {}).get("value")
    out = {"as_of": r["as_of"].isoformat(), "grievance_reference": r["grievance_reference"],
           "grievance_date": r["grievance_date"].isoformat(), "decision": r["decision"], "flags": [], "routes": []}
    if r.get("assumed"):
        out["reply_assumed"] = True  # no insurer_reply.json: no reply recorded counts as no reply
    outbox = _outbox(outbox_dir) / "insurer"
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
        timeline.append({"title": "No reply from insurer", "details": f"{(as_of - g).days} days since the grievance (as of {as_of})"
                         + ("; no reply has been recorded." if r.get("assumed") else ".")})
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
    if r["court_case_pending"] or r.get("court_decided"):
        where = "pending before" if r["court_case_pending"] else "already decided by"
        omb = _route(OMB, False, f"The same matter is {where} a court/consumer commission/arbitrator", R14_5)
        bb = _route(BB, False, f"The matter is {where} a court/consumer commission/arbitrator; follow that process", BB_COURT)
        status = "not_maintainable"
    elif decision == "none" and as_of < omb_from:
        omb = _route(OMB, False, f"Insurer has one month to reply; possible from {omb_from}", R14_3, **{"from": omb_from.isoformat()})
        status = "bima_bharosa"
    elif as_of > deadline:
        omb = _route(OMB, False, f"One-year limit ended on {deadline}; only if the Ombudsman condones the delay", f"{R14_3}; {R14_4}",
                     deadline=deadline.isoformat())
        bb = _route(BB, False, "The Ombudsman's one-year window has passed; a human must decide whether to raise it on Bima Bharosa", BB_LATE)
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
           "not_maintainable": "The Ombudsman cannot hear a matter that is before, or was decided by, a court or commission; follow that process."}[status]
    timeline.append({"title": "Next step", "details": nxt})
    return {**out, "status": status, "timeline": timeline, "detail": nxt}


CASE_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
FILED = {"bima_bharosa": ("BB", BB), "ombudsman": ("OMB", OMB)}


def _filed(outbox_dir, case_id: str) -> dict:
    """Escalations already filed for the case: {bima_bharosa: ref|None, ombudsman: ref|None} (outbox files, then index.json)."""
    try:
        idx = json.loads((_outbox(outbox_dir) / "index.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        idx = {}
    out = {}
    for kind, (prefix, _) in FILED.items():
        refs = filed_refs(outbox_dir, kind, prefix, case_id)
        from_index = sorted(v for k, v in (idx.items() if isinstance(idx, dict) else [])
                            if isinstance(k, str) and isinstance(v, str) and k.startswith(f"{kind}:{case_id}:"))
        out[kind] = refs[-1] if refs else (from_index[-1] if from_index else None)
    return out


def open_grievances(cases_dir, outbox_dir=None, today: date | None = None) -> dict:
    """Every case with a grievance in outbox/insurer (the latest one per case), its insurer reply (or no reply recorded),
    the escalation status by the fixed rules, the escalations already filed and whether one is due (an eligible route
    not filed yet). Read-only."""
    from claimaudit.pipeline import run_case
    today = today or date.today()
    cases_root = Path(cases_dir).resolve()
    box = _outbox(outbox_dir) / "insurer"
    case_ids = set()
    if box.is_dir():
        for f in box.glob("GRV-*.json"):
            m = re.fullmatch(r"GRV-(.+)-\d{14,20}", f.stem)
            if m and CASE_ID.fullmatch(m.group(1)):
                case_ids.add(m.group(1))
    items = []
    for cid in sorted(case_ids):
        d = cases_root / cid
        if not d.is_dir() or d.is_symlink() or d.resolve().parent != cases_root:
            continue
        g = latest_grievance(outbox_dir, cid)
        e = check_escalation(d, run_case(d), outbox_dir, today)
        reply = load_reply(d)
        as_of = date.fromisoformat(e["as_of"]) if e.get("as_of") else today
        gdate = date.fromisoformat(e["grievance_date"]) if e.get("grievance_date") else g["date"]
        filed = _filed(outbox_dir, cid)
        status = e["status"]
        days_left = None
        if status == "wait" and e.get("follow_up_date"):
            days_left = (date.fromisoformat(e["follow_up_date"]) - as_of).days
        else:
            dl = next((r["deadline"] for r in e.get("routes", []) if r["name"] == OMB and r.get("deadline")), None)
            if dl:
                days_left = (date.fromisoformat(dl) - as_of).days
        due = any(r["eligible"] and not filed[k] for k, (_, name) in FILED.items() for r in e.get("routes", []) if r["name"] == name)
        items.append({"case_id": cid, "reference": g["reference"], "filed_at": g["date"].isoformat() if g["date"] else None,
                      "age_days": (as_of - gdate).days if gdate else None,
                      "reply": ({"decision": reply["decision"], "reply_date": reply["reply_date"].isoformat() if reply["reply_date"] else None,
                                 "paid": reply["amount_paid_on_grievance"]} if reply and "error" not in reply else None),
                      "status": status, "days_left_in_window": days_left, "follow_up_date": e.get("follow_up_date"),
                      "amount_in_dispute": e.get("remaining"), "routes": e.get("routes", []), "filed": filed, "due": due,
                      "detail": e.get("detail", "")})
    return {"as_of": today.isoformat(), "items": items}
