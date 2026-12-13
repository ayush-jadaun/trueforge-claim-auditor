"""Hypotheticals on a real claim: "what if the room was cheaper / I had another policy / which room can I pick?"

Every figure comes from the same engine and pipeline semantics as audit_claim (claimaudit/pipeline.py: the letter's
amount paid, the regulator-corrected policy when a clause conflicts, co-pay, sub-limits, proportionate deduction):
the case is loaded, changed IN MEMORY only, and audited again. Differences are subtracted here, never by the model.
Nothing is written: no audit.json, no outbox. A what-if is not an audit of a real bill and cannot be used for a
grievance; the send tools keep using the real audit (server._context -> run_case).
"""
import copy
import math
from pathlib import Path

from claimaudit import guidance, plain, rights
from claimaudit.engine import PROPORTIONATE, cap_per_day
from claimaudit.loader import load_case, parse_money
from claimaudit.pipeline import _attach_letter, _two_results, run_case
from claimaudit.policy import CUSTOM_DIR, POLICY_DIR, load_policy

ALLOWED = {
    "room_rent_per_day": "new room rent per day; each room-rent row is re-priced as its days x this rate",
    "room_days": "number of room days (only when the bill has one room-rent row; it is re-priced as days x its rate)",
    "icu_per_day": "new ICU charge per day; each ICU row is re-priced as its days x this rate",
    "icu_days": "number of ICU days (only when the bill has one ICU row)",
    "policy_id": "audit the same bill under another built-in or imported policy",
    "sum_insured": "another sum insured (the amount already used this year stays used)",
    "remove_rows": "bill row numbers to leave out, e.g. [3, 4]",
}
BUILT_IN = ("basic", "plus", "senior", "trap")
NEVER_CUT = ("pharmacy", "consumables", "implants", "diagnostics")
MAX_MONEY = 1e8
MAX_DAYS = 365
NOTICE = ("HYPOTHETICAL: a what-if on a changed copy of the claim, not an audit of the real bill. It cannot be used for a "
          "grievance, email or complaint; those always use the real audit (audit_claim).")
KEYS = ("billed", "admissible_before_copay", "sublimit_applied", "copay_pct", "copay_amount", "payable", "payable_as_written",
        "insurer_paid", "shortfall")


class WhatIfError(ValueError):
    pass


def _figures(res: dict) -> dict:
    s = res.get("summary") or {}
    out = {k: s[k]["value"] for k in KEYS if k in s}
    out.update(status=res["status"], policy=res.get("policy"), flags=[f["flag"] for f in res.get("flags") or []])
    return out


HYPO_DROP = ("insurer_paid", "shortfall")  # the insurer paid the REAL bill: a what-if "shortfall" is not money owed


def _hypothetical(f: dict) -> dict:
    """What-if figures without the insurer's payment and shortfall, so a hypothetical payable can't be read as owed."""
    return {k: v for k, v in f.items() if k not in HYPO_DROP}


def _difference(a: dict, w: dict) -> dict:
    return {k: round(w[k] - a[k], 2) for k in KEYS if k not in HYPO_DROP and isinstance(a.get(k), (int, float))
            and isinstance(w.get(k), (int, float))}


def _number(v, name: str, lo: float, hi: float) -> float:
    x = None if isinstance(v, bool) else parse_money(v)
    if x is None or not math.isfinite(x) or not lo < x <= hi:
        raise WhatIfError(f"'{name}' must be a number above {lo:g} and at most {hi:,.0f} (got {v!r})")
    return float(x)


def validate(changes) -> dict:
    """Clean, typed changes, or WhatIfError with a clear message."""
    if not isinstance(changes, dict) or not changes:
        raise WhatIfError("changes must be a non-empty object, e.g. {\"room_rent_per_day\": 3000}. Allowed keys: "
                          + ", ".join(ALLOWED))
    unknown = sorted(k for k in changes if k not in ALLOWED)
    if unknown:
        raise WhatIfError(f"unknown change(s): {', '.join(map(str, unknown))}. Allowed: "
                          + "; ".join(f"{k} ({v})" for k, v in ALLOWED.items()))
    out = {}
    for k in ("room_rent_per_day", "icu_per_day"):
        if k in changes:
            out[k] = _number(changes[k], k, 0, MAX_MONEY)
    for k in ("room_days", "icu_days"):
        if k in changes:
            out[k] = _number(changes[k], k, 0, MAX_DAYS)
    if "sum_insured" in changes:
        out["sum_insured"] = _number(changes["sum_insured"], "sum_insured", 0, MAX_MONEY * 10)
    if "policy_id" in changes:
        pid = changes["policy_id"]
        if not isinstance(pid, str) or not load_policy(pid):
            raise WhatIfError(f"unknown policy {pid!r}. Valid: {', '.join(policy_ids())}")
        out["policy_id"] = pid
    if "remove_rows" in changes:
        rows = changes["remove_rows"]
        if (not isinstance(rows, list) or not rows or len(rows) > 500
                or any(isinstance(r, bool) or not isinstance(r, int) for r in rows)):
            raise WhatIfError("remove_rows must be a non-empty list of bill row numbers (integers), e.g. [3, 4]")
        if len(set(rows)) != len(rows):
            raise WhatIfError("remove_rows lists the same row twice")
        out["remove_rows"] = sorted(rows)
    return out


def policy_ids() -> list[str]:
    custom = sorted(p.stem for p in CUSTOM_DIR.glob("*.yaml")) if CUSTOM_DIR.exists() else []
    return [p for p in BUILT_IN if (POLICY_DIR / f"{p}.yaml").exists()] + [p for p in custom if p not in BUILT_IN]


def _reprice(rows: list[dict], cat: str, rate: float | None, days: float | None, claim_days: float, label: str) -> str:
    """Re-price the rows of one category in place; returns a short description."""
    mine = [r for r in rows if r["category"] == cat]
    if not mine:
        raise WhatIfError(f"the bill has no {label} row, so {label} cannot be changed")
    if days is not None and len(mine) > 1:
        raise WhatIfError(f"the bill has {len(mine)} {label} rows; change the number of days only when there is one "
                          f"(use remove_rows or change only the rate)")
    parts = []
    for r in mine:
        if len(mine) == 1:
            n = days if days is not None else claim_days
            per_day = rate if rate is not None else (round(r["amount"] / claim_days, 2) if claim_days else None)
        else:
            n, per_day = r["qty"], rate
        if not n or per_day is None:
            raise WhatIfError(f"row {r['row']}: cannot tell how many days the {label} row covers")
        r["qty"], r["rate"], r["amount"] = float(n), round(per_day, 2), round(n * per_day, 2)
        parts.append(f"row {r['row']} re-priced as {n:g} days x {plain.rupees(r['rate'])} = {plain.rupees(r['amount'])}")
    return "; ".join(parts)


def _per_day(case: dict, cat: str, days_key: str) -> float | None:
    total = sum(r["amount"] or 0 for r in case["rows"] if r["category"] == cat)
    days = case["claim"].get(days_key)
    return round(total / days, 2) if total and days else None


def _apply(case: dict, ch: dict) -> list[dict]:
    claim, applied = case["claim"], []
    if "remove_rows" in ch:
        have = {r["row"] for r in case["rows"]}
        missing = [r for r in ch["remove_rows"] if r not in have]
        if missing:
            raise WhatIfError(f"the bill has no row(s) {', '.join(map(str, missing))} (rows are 1 to {max(have) if have else 0})")
        if set(ch["remove_rows"]) >= have:
            raise WhatIfError("remove_rows would remove every bill row")
        gone = [r for r in case["rows"] if r["row"] in ch["remove_rows"]]
        case["rows"][:] = [r for r in case["rows"] if r["row"] not in ch["remove_rows"]]
        applied.append({"change": "remove_rows", "from": None, "to": ch["remove_rows"],
                        "detail": "left out: " + "; ".join(f"row {r['row']} {r['description']} ({plain.rupees(r['amount'])})" for r in gone)})
    if "policy_id" in ch:
        applied.append({"change": "policy_id", "from": claim.get("policy_id"), "to": ch["policy_id"], "detail": load_policy(ch["policy_id"])["name"]})
        claim["policy_id"] = ch["policy_id"]
    if "sum_insured" in ch:
        old, rem = claim["sum_insured"], claim["sum_insured_remaining"]
        used = max(0.0, old - rem)
        claim["sum_insured"], claim["sum_insured_remaining"] = ch["sum_insured"], round(max(0.0, ch["sum_insured"] - used), 2)
        applied.append({"change": "sum_insured", "from": old, "to": ch["sum_insured"],
                        "detail": f"sum insured remaining {plain.rupees(rem)} -> {plain.rupees(claim['sum_insured_remaining'])}"})
    for cat, rate_k, days_k, label in (("room_rent", "room_rent_per_day", "room_days", "room-rent"),
                                       ("icu_rent", "icu_per_day", "icu_days", "ICU")):
        if rate_k in ch or days_k in ch:
            before_rate, before_days = _per_day(case, cat, days_k), claim.get(days_k)
            detail = _reprice(case["rows"], cat, ch.get(rate_k), ch.get(days_k), claim.get(days_k) or 0, label)
            if days_k in ch:
                claim[days_k] = ch[days_k]
                applied.append({"change": days_k, "from": before_days, "to": ch[days_k], "detail": detail})
            if rate_k in ch:
                applied.append({"change": rate_k, "from": before_rate, "to": ch[rate_k], "detail": detail})
    claim["bill_total_stated"] = round(sum(r["amount"] or 0 for r in case["rows"]), 2)  # the changed bill's own total
    return applied


def _base(d: Path) -> tuple[dict, dict]:
    """(real audit, the loaded case with the letter's amount paid attached) — the starting point of every what-if."""
    actual = run_case(d)
    if actual["status"] != "ok":
        raise WhatIfError("the real audit of this claim stopped (" + ", ".join(f["flag"] for f in actual["flags"])
                          + "); fix that first with audit_claim. A what-if needs a claim that audits.")
    case = load_case(d)
    _attach_letter(case, d)
    return actual, case


def _hypo(case: dict, ch: dict) -> tuple[dict, list[dict]]:
    case = copy.deepcopy(case)
    applied = _apply(case, ch)
    pol = load_policy(case["claim"].get("policy_id"))
    res, _ = _two_results(case, pol)
    return res, applied


def _words(applied: list[dict]) -> str:
    out = []
    for a in applied:
        c, to = a["change"], a["to"]
        out.append({"room_rent_per_day": lambda: f"the room cost {plain.rupees(to)} a day",
                    "room_days": lambda: f"the stay was {to:g} room day{'s' if to != 1 else ''}",
                    "icu_per_day": lambda: f"ICU cost {plain.rupees(to)} a day",
                    "icu_days": lambda: f"ICU was {to:g} day{'s' if to != 1 else ''}",
                    "policy_id": lambda: f"the claim were under {(plain._policy(to) or {}).get('name', to)}",
                    "sum_insured": lambda: f"the sum insured were {plain.rupees(to)}",
                    "remove_rows": lambda: f"bill row{'s' if len(to) > 1 else ''} {', '.join(map(str, to))} "
                                           f"{'were' if len(to) > 1 else 'was'} not on the bill"}[c]())
    return out[0] if len(out) == 1 else ", ".join(out[:-1]) + " and " + out[-1]


def _plain(applied: list[dict], a: dict, w: dict, res: dict) -> dict:
    cond = _words(applied)
    if w["status"] != "ok":
        return {"headline": f"If {cond}, the audit could not run.", "summary": NOTICE, "cuts": []}
    d = round(w["payable"] - a["payable"], 2)
    if abs(d) <= 0.005:
        head = f"If {cond}, your policy would allow the same {plain.rupees(w['payable'])}."
    else:
        tail = f"That is {plain.rupees(d)} more." if d > 0 else f"That is {plain.rupees(-d)} less."
        head = f"If {cond}, your policy would allow {plain.rupees(w['payable'])} instead of {plain.rupees(a['payable'])}. {tail}"
    cuts = plain.cuts_for(res)
    parts = [head]
    if cuts:
        parts.append("Cuts in the what-if: " + "; ".join(f"{c['label'].lower()} {plain.rupees(c['amount'])}" for c in cuts) + ".")
    else:
        parts.append("In the what-if the policy makes no cuts.")
    parts.append("This is a what-if, not an audit of your real bill, so it can't be used for a grievance.")
    return {"headline": head, "summary": " ".join(parts), "cuts": cuts}


def what_if(case_dir, changes) -> dict:
    ch = validate(changes)
    d = Path(case_dir)
    actual, case = _base(d)
    res, applied = _hypo(case, ch)
    a, w = _figures(actual), _hypothetical(_figures(res))
    act_lines = {l["row"]: l for l in actual["lines"]}
    hyp_lines = {l["row"]: l for l in res.get("lines") or []}
    lines = []
    for row, al in act_lines.items():
        hl = hyp_lines.get(row)
        lines.append({"row": row, "description": al["description"], "category": al["category"],
                      "billed_actual": al["billed"], "billed_what_if": hl["billed"] if hl else None,
                      "admissible_actual": al["admissible"], "admissible_what_if": hl["admissible"] if hl else None,
                      "difference": round(hl["admissible"] - al["admissible"], 2) if hl else None,
                      "reason_actual": al["reason"], "reason_what_if": hl["reason"] if hl else "left out of the what-if",
                      "clause_what_if": hl["clause"] if hl else "", "removed": hl is None})
    out = {"hypothetical": True, "notice": NOTICE, "case_id": d.name, "changes_applied": applied, "actual": a, "what_if": w,
           "difference": _difference(a, w) if w["status"] == "ok" else {}, "lines": lines,
           "plain": _plain(applied, a, w, res), "next_steps": guidance.WHAT_IF}
    if w["status"] != "ok":
        out["what_if_flags"] = res["flags"]
    return out


def compare_policies(case_dir, ids=None) -> dict:
    d = Path(case_dir)
    if ids is not None:
        if not isinstance(ids, list) or not ids or len(ids) > 12 or not all(isinstance(p, str) for p in ids):
            raise WhatIfError("policy_ids must be a non-empty list of policy ids (at most 12), or left out for all")
        bad = [p for p in ids if not load_policy(p)]
        if bad:
            raise WhatIfError(f"unknown policy id(s): {', '.join(bad)}. Valid: {', '.join(policy_ids())}")
        ids = list(dict.fromkeys(ids))
    actual, case = _base(d)
    current = case["claim"].get("policy_id")
    order = ids or [current] + [p for p in policy_ids() if p != current]
    a = _figures(actual)
    rows = []
    for pid in order:
        res, _ = _hypo(case, {"policy_id": pid})
        f = _figures(res)
        pol = load_policy(pid)
        row = {"policy_id": pid, "name": (plain._policy(pid) or {}).get("name", pid), "current": pid == current,
               "status": f["status"]}
        if f["status"] == "ok":
            cuts = sorted(plain.cuts_for(res), key=lambda c: -c["amount"])
            row.update(payable=f["payable"], copay_pct=f["copay_pct"], copay_amount=f["copay_amount"],
                       admissible_before_copay=f["admissible_before_copay"],
                       difference_vs_current=round(f["payable"] - a["payable"], 2),
                       main_deductions=[{"label": c["label"], "amount": c["amount"], "clause": c["clause"]} for c in cuts[:3]],
                       blocked=[x for x in f["flags"] if x in ("WAITING_PERIOD", "EXCLUDED_CONDITION")])
            if "payable_as_written" in f:
                row.update(payable_as_written=f["payable_as_written"],
                           note="figures use the regulator-corrected policy; 'payable_as_written' is the policy exactly as written",
                           regulator_conflicts=[c["rule"] for c in rights.conflicts(pol)])
        else:
            row["flags"] = f["flags"]
        rows.append(row)
    ranking = [r["policy_id"] for r in sorted((r for r in rows if r["status"] == "ok"), key=lambda r: -r["payable"])]
    return {"hypothetical": True, "notice": NOTICE, "case_id": d.name, "current_policy": current,
            "actual_payable": a["payable"], "insurer_paid": a.get("insurer_paid"), "policies": rows,
            "ranking_by_payable": ranking, "next_steps": guidance.WHAT_IF}


def room_limits(policy_id: str | None, sum_insured=None, case_dir=None) -> dict:
    claim, actual = None, None
    if case_dir is not None:
        d = Path(case_dir)
        case = load_case(d)
        claim = case["claim"]
        policy_id = policy_id or claim.get("policy_id")
    pol = load_policy(policy_id) if isinstance(policy_id, str) else None
    if not pol:
        raise WhatIfError(f"unknown policy {policy_id!r}. Valid: {', '.join(policy_ids())}")
    si, si_src = None, None
    if sum_insured is not None:
        si, si_src = _number(sum_insured, "sum_insured", 0, MAX_MONEY * 10), "given"
    elif claim and isinstance(claim.get("sum_insured"), (int, float)):
        si, si_src = float(claim["sum_insured"]), "claim.json:sum_insured"

    def limit(key: str, label: str) -> dict:
        cfg = pol.get(key)
        if not cfg:
            return {"limit_per_day": None, "basis": f"no {label} limit in this policy", "clause": pol.get("proportionate_clause", "")}
        basis = f"fixed {plain.rupees(cfg['fixed'])} per day" if "fixed" in cfg else f"{cfg['pct_of_si']:g}% of sum insured per day"
        per_day = round(cap_per_day(cfg, si), 2) if ("fixed" in cfg or si is not None) else None
        out = {"limit_per_day": per_day, "basis": basis, "clause": cfg["clause"]}
        if per_day is None:
            out["note"] = "give sum_insured or case_id to get the rupee limit"
        return out

    room, icu = limit("room_cap", "room-rent"), limit("icu_cap", "ICU")
    cut = sorted(PROPORTIONATE) + (["icu_rent"] if pol.get("proportionate_includes_icu") else [])
    prop = {"applies": bool(pol.get("room_cap")), "clause": pol.get("proportionate_clause", ""),
            "categories_cut": cut if pol.get("room_cap") else [],
            "never_cut": list(NEVER_CUT) + ([] if pol.get("proportionate_includes_icu") else ["icu_rent"]),
            "how": "if the room's rent per day is above the limit, these charges are paid at limit / actual room rent per day"
            if pol.get("room_cap") else "no room-rent limit, so no proportionate deduction"}
    conflicts = rights.conflicts(pol)
    if pol.get("proportionate_includes_icu"):
        prop["regulator"] = {**rights.rule_ref("REG-NO-PROP-ICU"),
                             "effect": "the audit uses the regulator-corrected policy: ICU is not cut in proportion"}
    out = {"policy_id": policy_id, "policy": pol["name"], "sum_insured": si, "sum_insured_source": si_src,
           "room_rent": room, "icu": icu, "proportionate_deduction": prop,
           "copay": [{"min_age": c["min_age"], "pct": c["pct"], "clause": c["clause"]} for c in pol.get("copay") or []],
           "sub_limits": {k: {"amount": v["amount"], "clause": v["clause"]} for k, v in (pol.get("sub_limits") or {}).items()},
           "regulator_conflicts": [c["rule"] for c in conflicts], "next_steps": guidance.WHAT_IF}
    if claim:
        age = claim.get("patient_age")
        if isinstance(age, (int, float)):
            c = max((c for c in pol.get("copay") or [] if age >= c["min_age"]), key=lambda c: c["pct"], default=None)
            out["copay_for_this_patient"] = {"pct": c["pct"] if c else 0, "clause": c["clause"] if c else "no co-pay applies",
                                             "patient_age": age}
        try:
            actual = run_case(Path(case_dir))
        except Exception:  # noqa: BLE001 - the limits above stand on their own
            actual = None
        if actual and actual["status"] == "ok":
            counted = [l for l in actual["lines"] if l["category"] == "room_rent" and not l["reason"].startswith(("duplicate", "dated"))]
            days = claim.get("room_days")
            if counted and days:
                billed = round(sum(l["billed"] for l in counted) / days, 2)
                lim = room["limit_per_day"]
                out["this_claim"] = {"room_rent_per_day_billed": billed, "room_days": days,
                                     "within_limit": True if lim is None else billed <= lim + 0.005,
                                     "source": "bill room-rent rows / claim.json:room_days"}
    return out
