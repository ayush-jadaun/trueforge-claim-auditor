"""Pre-admission estimator: before going in, how much of a hospital quote will the insurer pay, how much will I pay,
and how much would I save by choosing a room within the policy's room-rent limit?

Input folder: estimate.json (policy_id, patient_age, sum_insured, sum_insured_remaining, policy_start_date,
admission_date, discharge_date, room_days, icu_days, procedure, is_pre_existing) + quote.csv (same columns as bill.csv).
All numbers come from re-running the audit engine on the quote (insurer paid = 0); the what-if re-runs it with the
room rent set to the cap. No new arithmetic.
"""
import csv
import io
import json
import tempfile
from pathlib import Path

from claimaudit.loader import _read_text, _unique_fields, load_bill_rows, parse_money
from claimaudit.headers import add_fixes
from claimaudit.pipeline import run_case
from claimaudit.policy import load_policy

DOCS_ALL = ("claim_form", "discharge_summary", "final_bill", "payment_receipt", "investigation_reports", "pharmacy_bills", "id_proof")


def _run(est: dict, rows: list[dict], tmp: Path, name: str) -> dict:
    d = tmp / name
    d.mkdir()
    claim = {**est, "claim_id": "ESTIMATE", "insurer_settled_amount": 0, "documents_submitted": list(DOCS_ALL),
             "bill_total_stated": round(sum(r["amount"] or 0 for r in rows), 2)}
    (d / "claim.json").write_text(json.dumps(claim, default=str), encoding="utf-8")
    with open(d / "bill.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date", "category", "description", "qty", "rate", "amount", "source"])
        for r in rows:
            w.writerow(["" if r[k] is None else r[k] for k in ("date",)] + [r.get("category") or "", r["description"]]
                       + ["" if r[k] is None else r[k] for k in ("qty", "rate", "amount")] + [r["source"]])
    return run_case(d)


def estimate(case_dir) -> dict:
    case_dir = Path(case_dir)
    try:
        est = json.loads(_read_text(case_dir / "estimate.json"), object_pairs_hook=_unique_fields)
    except (OSError, ValueError, RecursionError) as e:
        return {"status": "stopped", "flags": [{"flag": "MISSING_FIELD", "detail": f"estimate.json unreadable: {e}", "source": "estimate.json",
                                                "fix": "Add a valid estimate.json (see RUBRIC.md §11)."}]}
    if not isinstance(est, dict):
        return {"status": "stopped", "flags": [{"flag": "MISSING_FIELD", "detail": "estimate.json must be a JSON object", "source": "estimate.json",
                                                "fix": "Write estimate.json as an object with the fields in RUBRIC.md §11."}]}
    errors: list = []
    if not (case_dir / "quote.csv").exists():
        return {"status": "stopped", "flags": [{"flag": "MISSING_FIELD", "detail": "no quote.csv", "source": "case folder",
                                                "fix": "Add the hospital's estimate as quote.csv (same columns as bill.csv)."}]}
    rows = load_bill_rows(case_dir / "quote.csv", errors)
    if errors:
        return {"status": "stopped", "flags": add_fixes(errors)}
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        res = _run(est, rows, tmp, "quote")
        if res["status"] != "ok":
            return {"status": "stopped", "flags": res["flags"]}
        s = res["summary"]
        total, covers = s["billed"]["value"], s["payable"]["value"]
        out = {"status": "ok", "policy": res.get("policy"), "quote_total": total, "insurer_covers": covers,
               "you_pay": round(total - covers, 2), "lines": res["lines"], "warnings": [], "tips": [], "what_if": None,
               "copay_pct": s["copay_pct"]["value"]}
        flags = {f["flag"]: f for f in res["flags"]}
        if "WAITING_PERIOD" in flags:
            out["warnings"].append(f"Waiting period: {flags['WAITING_PERIOD']['detail']} — the insurer would pay nothing for this admission "
                                   f"({flags['WAITING_PERIOD']['source']}).")
        if s["sublimit_applied"]["value"] < s["admissible_before_copay"]["value"]:
            out["warnings"].append(f"Sub-limit: cover for this procedure is capped ({s['sublimit_applied']['source']}).")
        if out["copay_pct"]:
            out["tips"].append(f"Co-pay of {out['copay_pct']}% applies ({s['copay_pct']['source']}).")
        if any(l["category"] == "non_payable" for l in res["lines"]):
            out["tips"].append("Non-payable items (admission kit, toiletries, attendant food...) are never covered.")

        policy = load_policy(est["policy_id"].strip().lower())
        room_rows = [r for r in rows if r["category"] == "room_rent"]
        cap_cfg = policy.get("room_cap") if policy else None
        days = parse_money(est.get("room_days")) or 0
        if not cap_cfg:
            out["tips"].append("Your policy has no room-rent limit, so the room you choose does not reduce the cover.")
        elif "WAITING_PERIOD" in flags:
            pass  # nothing is covered either way, so room choice changes nothing the insurer pays
        elif room_rows and days:
            si = parse_money(est.get("sum_insured")) or 0
            cap = float(cap_cfg["fixed"]) if "fixed" in cap_cfg else si * cap_cfg["pct_of_si"] / 100
            # same room rows the engine counts (RUBRIC §4 step 6): not duplicates, inside the covered window
            counted = {l["row"] for l in res["lines"] if l["category"] == "room_rent"
                       and not l["reason"].startswith(("duplicate", "dated"))}
            per_day = sum(r["amount"] for r in room_rows if r["row"] in counted) / days
            if per_day > cap:
                eligible = [dict(r) for r in rows]
                for r in eligible:  # each payable room row's per-day rate lowered to the limit (a ward row below it stays as is)
                    if r["category"] == "room_rent" and r["row"] in counted:
                        row_days = r["qty"] if r["qty"] and r["qty"] > 1 else days
                        if r["amount"] / row_days > cap:
                            r["amount"] = round(cap * row_days, 2)
                            r["rate"] = round(r["amount"] / r["qty"], 2) if r["qty"] else r["amount"]
                alt = _run(est, eligible, tmp, "what-if")
                if alt["status"] == "ok":
                    a = alt["summary"]
                    you2 = round(a["billed"]["value"] - a["payable"]["value"], 2)
                    out["what_if"] = {"room_cap_per_day": round(cap, 2), "quoted_room_per_day": round(per_day, 2),
                                      "quote_total": a["billed"]["value"], "insurer_covers": a["payable"]["value"],
                                      "you_pay": you2, "saving": round(out["you_pay"] - you2, 2), "clause": cap_cfg["clause"]}
            else:
                out["tips"].append("The quoted room is within your room-rent limit — no proportionate deduction.")
        return out
