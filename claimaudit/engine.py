"""Deterministic claim audit. Every number here is reproducible by hand from RUBRIC.md.

Order (fixed): validate -> duplicates -> date window -> waiting periods -> non-payable
-> room/ICU caps -> proportionate deduction -> sub-limit -> co-pay -> sum-insured cap
-> compare with insurer -> documents.
"""
from datetime import date, timedelta

from claimaudit.headers import add_fixes
from claimaudit import reconciliation as recon

STOP_FLAGS = {"MISSING_FIELD", "UNCATEGORISED", "NEEDS_EXTRACTION", "UNKNOWN_POLICY", "TOTAL_MISMATCH", "LINE_MISMATCH", "BAD_OVERRIDE",
              "UNKNOWN_DIAGNOSIS", "SETTLEMENT_ROW_MISMATCH", "SETTLEMENT_LINE_MISMATCH", "SETTLEMENT_TOTAL_MISMATCH",
              "UNKNOWN_REASON_CODE", "SETTLEMENT_DECISION_INVALID", "FILE_TOO_LARGE", "TOO_MANY_ROWS"}
PROPORTIONATE = {"nursing", "doctor_fee", "surgeon_fee", "ot_charges", "other_medical"}
TOL = 1.0


def _r(x: float) -> float:
    return round(x + 0.0, 2)


def add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    y, m = d.year + y, m + 1
    for day in (d.day, 30, 29, 28):
        try:
            return date(y, m, day)
        except ValueError:
            continue


def _flag(flag, detail, source):
    return {"flag": flag, "detail": detail, "source": source}


def _validate(case: dict, policy: dict | None) -> list[dict]:
    flags = [e for e in case["errors"] if e["flag"] in STOP_FLAGS]
    claim, rows = case["claim"], case["rows"]
    insured, remaining = claim.get("sum_insured"), claim.get("sum_insured_remaining")
    if insured is not None and (insured <= 0 or (remaining is not None and remaining > insured)):
        flags.append(_flag("INVALID_COVER", "Sum insured must be positive and cover remaining cannot exceed it.",
                           "claim.json:sum_insured_remaining"))
    for field in ("patient_age", "room_days", "icu_days"):
        value = claim.get(field)
        if value is not None and (not float(value).is_integer() or (field == "patient_age" and value > 125)):
            flags.append(_flag("INVALID_DEMOGRAPHICS", f"Confirm {field} before calculating benefits.", f"claim.json:{field}"))
    if policy is None and claim.get("policy_id"):
        flags.append(_flag("UNKNOWN_POLICY", f"policy '{claim.get('policy_id')}' is not one of basic/plus/senior/trap", "claim.json:policy_id"))
    if case["bill_source"] and not rows and not any(e["flag"] == "NEEDS_EXTRACTION" for e in flags):
        flags.append(_flag("MISSING_FIELD", "bill has no line items", "bill.csv"))
    for r in rows:
        if any(v is not None and v < 0 for v in (r["qty"], r["rate"], r["amount"])):
            flags.append(_flag("LINE_MISMATCH", f"row {r['row']}: negative qty, rate or amount (a discount or credit line); "
                               "the audit cannot tell which charge it reduces", r["source"]))
            continue
        if r["qty"] == 0:
            flags.append(_flag("LINE_MISMATCH", f"row {r['row']}: quantity must be positive", r["source"]))
        elif None not in (r["qty"], r["rate"], r["amount"]) and recon.line_mismatch(r["qty"], r["rate"], r["amount"]):
            flags.append(_flag("LINE_MISMATCH", f"row {r['row']}: qty {r['qty']:g} x rate {r['rate']:,.2f} != amount {r['amount']:,.2f}", r["source"]))
    total = claim.get("bill_total_stated")
    if rows and total is not None and all(r["amount"] is not None for r in rows):
        s = recon.total(r["amount"] for r in rows)
        if recon.outside_tolerance(s, total):
            gap = round(abs(s - recon.money(total)), 2)
            detail = (f"sum of bill rows {s:,.2f} != stated bill total {total:,.2f} "
                      f"(absolute bill discrepancy {gap:,.2f})")
            flags.append({**_flag("TOTAL_MISMATCH", detail, "claim.json:bill_total_stated"),
                          "row_total": float(s), "bill_discrepancy": float(gap)})
    for cat, days_key in (("room_rent", "room_days"), ("icu_rent", "icu_days")):
        if any(r["category"] == cat for r in rows) and not claim.get(days_key):
            flags.append(_flag("MISSING_FIELD", f"bill has {cat} rows but claim.json '{days_key}' is 0/missing", f"claim.json:{days_key}"))
    adm, dis, start = (claim.get(k) for k in ("admission_date", "discharge_date", "policy_start_date"))
    if adm and start and adm < start:
        flags.append(_flag("OUTSIDE_COVERAGE", "Admission predates policy start. Check coverage dates.",
                           "claim.json:policy_start_date"))
    if adm and dis and dis >= adm:
        if policy:
            waits = policy["waiting"]
            months = max(waits["ped_months"] if claim.get("is_pre_existing") else 0,
                         waits["specific"].get(claim.get("procedure"), 0))
            if ((adm - date.min).days < policy["window"]["pre_days"]
                    or (date.max - dis).days < policy["window"]["post_days"]
                    or (start and ((date.max - start).days < waits["initial_days"]
                                   or (date.max.year - start.year) * 12 + 12 - start.month < months))):
                flags.append(_flag("MISSING_FIELD", "claim.json dates place a policy boundary outside the calendar.",
                                   "claim.json:policy_start_date/admission_date/discharge_date"))
        limit = max(1, (dis - adm).days)
        # One shared calendar date is allowed on transfer between ward and ICU.
        declared = {cat: claim.get(key) or 0 for cat, key in (("room_rent", "room_days"), ("icu_rent", "icu_days"))}
        days = sum(declared.values())
        unique = {}
        quantities = dict.fromkeys(declared, 0)
        for row in rows:
            if policy and row["date"] and ((adm - row["date"]).days > policy["window"]["pre_days"]
                                           or (row["date"] - dis).days > policy["window"]["post_days"]):
                continue
            if row["category"] in ("room_rent", "icu_rent"):
                key = _duplicate_key(row)
                if key not in unique:
                    unique[key] = row["qty"] or 0
                    quantities[row["category"]] += unique[key]
        billed = sum(unique.values())
        if max(*declared.values(), *quantities.values()) > limit or max(days, billed) > (dis - adm).days + 1:
            flags.append(_flag("STAY_MISMATCH", f"Room and ICU days declared {days:g}, billed {billed:g}, "
                               f"stay allows {limit} per type and {(dis - adm).days + 1} combined. Check dates and transfers.",
                               "claim.json:admission_date/discharge_date and bill"))
    return flags


def _duplicate_key(row):
    return row["date"], " ".join((row["description"] or "").lower().split()), row["amount"]


ACCIDENT_RULE = "Synthetic accident exception based on historical Excl03: the initial waiting period does not apply to claims arising from an accident"


def in_initial_wait(claim: dict, policy: dict) -> bool:
    return claim["admission_date"] < claim["policy_start_date"] + timedelta(days=policy["waiting"]["initial_days"])


def _waiting(claim: dict, policy: dict) -> str | None:
    w, start, adm = policy["waiting"], claim["policy_start_date"], claim["admission_date"]
    if adm < start + timedelta(days=w["initial_days"]) and claim.get("is_accident") is not True:
        return (f"admitted {(adm - start).days} days after policy start (initial waiting {w['initial_days']} days); "
                f"this wait does not apply to an admission caused by an accident ({ACCIDENT_RULE})")
    if claim.get("is_pre_existing") and adm < add_months(start, w["ped_months"]):
        return f"pre-existing condition within {w['ped_months']}-month waiting period"
    months = w["specific"].get(claim.get("procedure"))
    if months and claim.get("is_accident") is not True and adm < add_months(start, months):
        return f"procedure '{claim['procedure']}' within {months}-month specific waiting period"
    return None


def cap_per_day(cap_cfg: dict, si: float) -> float:
    """The policy's per-day room / ICU limit: a fixed rupee amount, or a percentage of the sum insured."""
    return float(cap_cfg["fixed"]) if "fixed" in cap_cfg else si * cap_cfg["pct_of_si"] / 100


def _cap_ratio(rows, cat, cap_cfg, si, days):
    """ratio = min(1, cap per day / actual per day). Returns (ratio, cap_per_day, actual_per_day)."""
    total = sum(r["amount"] for r in rows if r["category"] == cat)
    if not cap_cfg or not total or not days:
        return 1.0, None, None
    cap = cap_per_day(cap_cfg, si)
    actual = total / days
    return min(1.0, cap / actual), cap, actual


def audit(case: dict, policy: dict | None) -> dict:
    claim, rows = case["claim"], case["rows"]
    stop = _validate(case, policy)
    billed = _r(sum(r["amount"] or 0 for r in rows))
    src_billed = f"sum of {len(rows)} bill rows ({case['bill_source'] or 'no bill'})"
    if stop:
        return {"status": "stopped", "case": claim.get("claim_id"), "flags": add_fixes(stop),
                "policy": (policy or {}).get("name"),
                "lines": [], "summary": {"billed": {"value": billed, "source": src_billed}},
                "missing_documents": [], "recommended_action": "human_review"}

    flags, lines = [], []
    lo = claim["admission_date"] - timedelta(days=policy["window"]["pre_days"])
    hi = claim["discharge_date"] + timedelta(days=policy["window"]["post_days"])
    waiting = _waiting(claim, policy)
    initial = in_initial_wait(claim, policy)
    if initial and claim.get("is_accident") is None:
        return {"status": "stopped", "case": claim.get("claim_id"), "ask_accident": True, "policy": policy.get("name"),
                "flags": add_fixes([_flag("ACCIDENT_UNCONFIRMED", "Confirm whether the admission followed an accident.",
                                "claim.json:is_accident")]), "lines": [], "missing_documents": [],
                "summary": {"billed": {"value": billed, "source": src_billed}}, "recommended_action": "human_review"}
    if initial and claim.get("is_accident") is True:
        flags.append(_flag("ACCIDENT_EXCEPTION", f"admitted {(claim['admission_date'] - claim['policy_start_date']).days} days after "
                           f"policy start, inside the {policy['waiting']['initial_days']}-day initial wait, but caused by an accident: "
                           f"{ACCIDENT_RULE}", claim.get("accident_source") or "claim.json:is_accident"))
    if waiting:
        flags.append(_flag("WAITING_PERIOD", waiting, policy["waiting"]["clause"]))
    elif claim.get("diagnosis") in (policy.get("excluded_conditions") or []):
        waiting = f"diagnosis '{claim['diagnosis']}' is permanently excluded by the policy"
        flags.append(_flag("EXCLUDED_CONDITION", waiting, policy.get("exclusions_clause", "policy exclusions")))

    seen, counted = {}, []
    for r in rows:
        line = {"row": r["row"], "description": r["description"], "category": r["category"], "billed": _r(r["amount"]),
                "admissible": _r(r["amount"]), "deduction": 0.0, "reason": "", "clause": "", "source": r["source"], "category_source": r.get("category_source", "")}
        key = _duplicate_key(r)
        if key in seen:
            line.update(admissible=0.0, reduction_group="duplicates", reason=f"duplicate of row {seen[key]}", clause="Duplicate billing is not payable")
            flags.append(_flag("DUPLICATE", f"row {r['row']} duplicates row {seen[key]} (same date, description, amount)", r["source"]))
        elif not lo <= r["date"] <= hi:
            seen[key] = r["row"]
            line.update(admissible=0.0, reduction_group="outside coverage window", reason=f"dated {r['date']} outside covered window {lo} to {hi}", clause=policy["window"]["clause"])
            flags.append(_flag("OUT_OF_WINDOW", f"row {r['row']} dated {r['date']} outside {lo}..{hi}", r["source"]))
        elif waiting:
            seen[key] = r["row"]
            excluded = any(f["flag"] == "EXCLUDED_CONDITION" for f in flags)
            line.update(admissible=0.0, reduction_group="exclusion or waiting period", reason="condition excluded by the policy" if excluded else "claim within waiting period",
                        clause=policy.get("exclusions_clause", "") if excluded else policy["waiting"]["clause"])
        elif r["category"] == "non_payable":
            seen[key] = r["row"]
            line.update(admissible=0.0, reduction_group="non-payable items", reason="non-payable item under the synthetic policy", clause=policy["non_payable_clause"])
        else:
            seen[key] = r["row"]
            counted.append(r)
        lines.append(line)

    si = claim["sum_insured"]
    room_ratio, room_cap, room_actual = _cap_ratio(counted, "room_rent", policy.get("room_cap"), si, claim["room_days"])
    icu_ratio, icu_cap, icu_actual = _cap_ratio(counted, "icu_rent", policy.get("icu_cap"), si, claim["icu_days"])
    by_row = {l["row"]: l for l in lines}
    # REG-NO-PROP-UNIFORM: a hospital that bills every room category at the same rates gives no reason to scale the other
    # charges down; the room rent itself is still capped
    prop_ratio = 1.0 if claim.get("hospital_uniform_tariff") else room_ratio
    if room_ratio < 1 and claim.get("hospital_uniform_tariff"):
        flags.append(_flag("NO_PROPORTIONATE_UNIFORM_TARIFF", "the hospital does not bill by room category, so only the room rent is "
                           "capped; no proportionate deduction on the other charges (REG-NO-PROP-UNIFORM)", "claim.json:hospital_uniform_tariff"))
    for r in counted:
        l = by_row[r["row"]]
        if r["category"] == "room_rent" and room_ratio < 1:
            l.update(admissible=_r(r["amount"] * room_ratio), clause=policy["room_cap"]["clause"],
                     reduction_group="room and ICU limits", reason=f"room rent {room_actual:,.2f}/day capped at {room_cap:,.2f}/day ({claim['room_days']:g} days)")
        elif r["category"] == "icu_rent" and (icu_ratio < 1 or (policy.get("proportionate_includes_icu") and prop_ratio < 1)):
            why, clause, amt = [], [], r["amount"]
            if icu_ratio < 1:
                amt *= icu_ratio
                why.append(f"ICU {icu_actual:,.2f}/day capped at {icu_cap:,.2f}/day ({claim['icu_days']:g} days)")
                clause.append(policy["icu_cap"]["clause"])
            if policy.get("proportionate_includes_icu") and prop_ratio < 1:  # unfair clause (trap policy), REG-NO-PROP-ICU
                amt *= room_ratio
                why.append(f"proportionate deduction on ICU: paid at {room_cap:,.2f}/{room_actual:,.2f} = {room_ratio:.4f}")
                clause.append(policy["proportionate_clause"])
            l.update(admissible=_r(amt), reduction_group="room and ICU limits", reason="; ".join(why), clause="; ".join(clause))
        elif r["category"] in PROPORTIONATE and prop_ratio < 1:
            l.update(admissible=_r(r["amount"] * room_ratio), clause=policy["proportionate_clause"],
                     reduction_group="proportionate deductions", reason=f"proportionate deduction: paid at {room_cap:,.2f}/{room_actual:,.2f} = {room_ratio:.4f} of billed")
    for l in lines:
        l["deduction"] = _r(l["billed"] - l["admissible"])

    admissible = _r(sum(l["admissible"] for l in lines))
    summary = {
        "billed": {"value": billed, "source": src_billed},
        "admissible_before_copay": {"value": admissible, "source": "sum of 'admissible' column of line table"},
    }
    after_sub = admissible
    sub = policy["sub_limits"].get(claim.get("procedure"))
    if sub and not waiting:
        after_sub = min(admissible, float(sub["amount"]))
    summary["sublimit_applied"] = {"value": _r(after_sub),
                                   "source": sub["clause"] + f" (min of admissible and {sub['amount']:,})" if sub else "no sub-limit for this procedure"}
    copay = max((c for c in policy["copay"] if claim["patient_age"] >= c["min_age"]), key=lambda c: c["pct"], default=None)
    pct = copay["pct"] if copay else 0
    copay_amt = _r(after_sub * pct / 100)
    summary["copay_pct"] = {"value": pct, "source": copay["clause"] if copay else "no co-pay applies"}
    summary["copay_amount"] = {"value": copay_amt, "source": f"{pct}% x {after_sub:,.2f}"}
    payable = _r(after_sub - copay_amt)
    payable_src = "after sub-limit minus co-pay"
    if payable > claim["sum_insured_remaining"]:
        summary["cover_reduction"] = {"value": _r(payable - claim["sum_insured_remaining"]),
                                      "source": "after co-pay minus claim.json:sum_insured_remaining"}
        payable = _r(claim["sum_insured_remaining"])
        payable_src += ", capped at claim.json:sum_insured_remaining"
    summary["payable"] = {"value": payable, "source": payable_src}
    paid = _r(claim["insurer_settled_amount"])
    summary["insurer_paid"] = {"value": paid, "source": case.get("paid_source", "claim.json:insurer_settled_amount")}
    shortfall = _r(payable - paid)
    summary["shortfall"] = {"value": shortfall, "source": "payable minus insurer paid"}
    if shortfall < -TOL:
        flags.append(_flag("OVERPAID", f"insurer paid {paid:,.2f}, audit allows {payable:,.2f}", summary["insurer_paid"]["source"]))

    req = policy["required_documents"]
    missing = [d for d in req["list"] if d not in (claim.get("documents_submitted") or [])]
    if missing:
        flags.append(_flag("MISSING_DOCUMENTS", ", ".join(missing), req["clause"]))

    if waiting:
        action = "none"
    elif missing:
        action = "document_request"
    elif shortfall > TOL:
        action = "grievance"
    else:
        action = "none"
    out = {"status": "ok", "case": claim.get("claim_id"), "policy": policy["name"], "flags": flags, "lines": lines,
           "summary": summary, "missing_documents": missing, "recommended_action": action}
    reductions = {}
    for line in lines:
        if line["deduction"] > 0:
            group = line["reduction_group"]
            reductions[group] = _r(reductions.get(group, 0) + line["deduction"])
    cuts = recon.claim_cuts(summary)
    for code, label in (("SUBLIMIT", "procedure sub-limit"), ("COPAY", "co-pay"), ("SI_CAP", "remaining cover")):
        if cuts[code] > 0:
            reductions[label] = cuts[code]
    out["audit_reductions"] = dict(sorted(reductions.items(), key=lambda item: -item[1]))
    out["daily_rates"] = {k: _r(v) for k, v in {
        "room_cap": room_cap, "room_actual": room_actual, "icu_cap": icu_cap, "icu_actual": icu_actual
    }.items() if v is not None}
    return out
