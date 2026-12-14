"""Red-team harness: generate judge-style claims in many formats and check the auditor against an INDEPENDENT
implementation of the RUBRIC.md hand rules (this file never imports claimaudit.engine).

Usage: python scripts/redteam.py --n 300 --seed 7 [--keep DIR]
"""
import argparse
import csv
import io
import json
import random
import shutil
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import yaml  # noqa: E402
from fpdf import FPDF  # noqa: E402

# ---------------------------------------------------------------- reference implementation of RUBRIC.md §4
PROPORTIONATE = {"nursing", "doctor_fee", "surgeon_fee", "ot_charges", "other_medical"}
DOCS = ["claim_form", "discharge_summary", "final_bill", "payment_receipt", "investigation_reports", "pharmacy_bills", "id_proof"]


def _months(d: date, m: int) -> date:
    y, mo = divmod(d.month - 1 + m, 12)
    for day in (d.day, 30, 29, 28):
        try:
            return date(d.year + y, mo + 1, day)
        except ValueError:
            pass


def reference(claim: dict, rows: list[dict], policy: dict | None) -> dict:
    """claim: typed values; rows: {date (date), desc, category (true label), qty, rate, amount}. Returns the hand answer."""
    stops = set()
    if policy is None:
        stops.add("UNKNOWN_POLICY")
    for r in rows:
        if r["date"] is None or r["amount"] is None or not r["desc"]:
            stops.add("MISSING_FIELD")
        elif abs(r["qty"] * r["rate"] - r["amount"]) > 1:
            stops.add("LINE_MISMATCH")
        if r["category"] is None:
            stops.add("UNCATEGORISED")
    if not rows:
        stops.add("MISSING_FIELD")
    if rows and all(r["amount"] is not None for r in rows) and abs(sum(r["amount"] for r in rows) - claim["bill_total_stated"]) > 1:
        stops.add("TOTAL_MISMATCH")
    if any(r["category"] == "room_rent" for r in rows) and not claim["room_days"]:
        stops.add("MISSING_FIELD")
    if any(r["category"] == "icu_rent" for r in rows) and not claim["icu_days"]:
        stops.add("MISSING_FIELD")
    if stops:
        return {"status": "stopped", "action": "human_review", "flags": stops}

    flags = set()
    adm, dis, start = claim["admission_date"], claim["discharge_date"], claim["policy_start_date"]
    lo, hi = adm - timedelta(days=policy["window"]["pre_days"]), dis + timedelta(days=policy["window"]["post_days"])
    w = policy["waiting"]
    # RUBRIC §12: a pre-existing / specific wait longer than the regulator's 36 months is flagged and capped at 36
    if w["ped_months"] > 36 or any(m > 36 for m in w["specific"].values()):
        flags_conflict = {"POLICY_RULE_CONFLICT"}
    else:
        flags_conflict = set()
    ped, spec = min(w["ped_months"], 36), {k: min(v, 36) for k, v in w["specific"].items()}
    initial = adm < start + timedelta(days=w["initial_days"])
    accident = claim.get("is_accident") in (True, "true", "yes", 1, "1")  # RUBRIC §4: accidents are exempt from the initial wait
    if initial and accident:
        flags.add("ACCIDENT_EXCEPTION")
    waiting = ((initial and not accident)
               or (claim["is_pre_existing"] and adm < _months(start, ped))
               or (not accident and claim["procedure"] in spec and adm < _months(start, spec[claim["procedure"]])))
    flags |= flags_conflict
    if waiting:
        flags.add("WAITING_PERIOD")
    seen, keep = set(), []
    for r in rows:
        key = (r["date"], " ".join(r["desc"].lower().split()), r["amount"])
        if key in seen:
            flags.add("DUPLICATE")
            continue
        seen.add(key)
        if not lo <= r["date"] <= hi:
            flags.add("OUT_OF_WINDOW")
            continue
        if waiting or r["category"] == "non_payable":
            continue
        keep.append(r)

    def ratio(cat, cap_cfg, days):
        total = sum(r["amount"] for r in keep if r["category"] == cat)
        if not cap_cfg or not total or not days:
            return 1.0
        cap = cap_cfg["fixed"] if "fixed" in cap_cfg else claim["sum_insured"] * cap_cfg["pct_of_si"] / 100
        return min(1.0, cap / (total / days))

    room, icu = ratio("room_rent", policy.get("room_cap"), claim["room_days"]), ratio("icu_rent", policy.get("icu_cap"), claim["icu_days"])
    admissible = 0.0
    for r in keep:
        f = room if r["category"] in PROPORTIONATE | {"room_rent"} else icu if r["category"] == "icu_rent" else 1.0
        admissible += round(r["amount"] * f, 2)
    admissible = round(admissible, 2)
    sub = policy["sub_limits"].get(claim["procedure"])
    after = min(admissible, float(sub["amount"])) if sub and not waiting else admissible
    pct = max([c["pct"] for c in policy["copay"] if claim["patient_age"] >= c["min_age"]], default=0)
    payable = round(after - round(after * pct / 100, 2), 2)
    payable = min(payable, claim["sum_insured_remaining"])
    shortfall = round(payable - claim["insurer_settled_amount"], 2)
    if shortfall < -1:
        flags.add("OVERPAID")
    missing = [d for d in policy["required_documents"]["list"] if d not in claim["documents_submitted"]]
    if missing:
        flags.add("MISSING_DOCUMENTS")
    action = "none" if waiting else "document_request" if missing else "grievance" if shortfall > 1 else "none"
    return {"status": "ok", "action": action, "payable": payable, "shortfall": shortfall, "flags": flags}


# ---------------------------------------------------------------- generator
POOL = {
    "room_rent": ["Room Rent", "Private Room Charges", "General Ward Charges", "Bed Charges"],
    "icu_rent": ["ICU Charges", "ICU Bed Charges", "Intensive Care Unit"],
    "nursing": ["Nursing Charges", "Nursing Care", "RMO Charges"],
    "doctor_fee": ["Consultation", "Doctor Visit", "Specialist Visit Charges"],
    "surgeon_fee": ["Surgeon Fee", "Assistant Surgeon"],
    "ot_charges": ["OT Charges", "Operation Theatre Charges"],
    "pharmacy": ["Pharmacy", "Medicines", "IV Fluids", "Injection Ceftriaxone"],
    "consumables": ["Syringes", "Catheter", "Surgical Disposables"],
    "implants": ["Stent", "Intraocular Lens", "Knee Implant"],
    "diagnostics": ["MRI Brain", "CBC Blood Test", "X-Ray Chest", "Ultrasound Abdomen", "ECG"],
    "non_payable": ["Admission Kit", "Toiletries", "Food for Attendant", "Surgical Gloves", "Crepe Bandage"],
    "other_medical": ["Physiotherapy", "Oxygen Charges", "Ambulance"],
}
HEADERS = {"date": ["Date", "Service Date", "Date of Service"],
           "desc": ["Description", "Particulars", "Item", "Service", "Details"],
           "qty": ["Qty", "Quantity", "Units", "Nos"],
           "rate": ["Rate", "Unit Price", "Price", "Rate (Rs.)"],
           "amount": ["Amount", "Amount (Rs.)", "Net Amount", "Total", "Amount (₹)"]}
EXTRA = [("Sl. No.", lambda i, r: str(i)), ("HSN Code", lambda i, r: "9993"), ("GST %", lambda i, r: "0"),
         ("Type", lambda i, r: "IPD"), ("MRP", lambda i, r: f"{r['rate'] * 1.1:.2f}"), ("Unit", lambda i, r: "Nos")]
TOTAL_LINES = ["Total: {t}", "Grand Total: Rs. {t}", "Net Payable: Rs. {t}/-", "Total Amount {t}"]


def _money(x: float, style: int) -> str:
    whole, frac = f"{x:.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    while len(head) > 2:
        tail, head = head[-2:] + "," + tail, head[:-2]
    grouped = (head + "," + tail if head else tail)
    return [f"{x:.2f}", grouped + "." + frac, "₹" + grouped, grouped + "/-", f"{x:g}"][style]


def _date(d: date, style: int) -> str:
    return [d.isoformat(), d.strftime("%d/%m/%Y"), d.strftime("%d-%m-%Y")][style]


def gen_case(rng: random.Random, i: int) -> dict:
    pid = rng.choice(["basic", "plus", "senior", "metro-care"])  # metro-care: imported wording, fixed Rs 4,000/day room cap
    si = rng.choice([200000, 300000, 500000, 750000, 1000000])
    adm = date(2026, 3, 10) + timedelta(days=rng.randint(-20, 20))
    days = rng.randint(1, 6)
    icu_days = rng.choice([0, 0, 0, 1, 2])
    proc = rng.choice(["other"] * 5 + ["cataract", "hernia", "knee_replacement"])
    start = rng.choice([date(2021, 6, 1)] * 6 + [adm - timedelta(days=rng.randint(5, 25)), adm - timedelta(days=400)])
    claim = {"claim_id": f"RT-{i}", "policy_id": pid, "patient_age": rng.randint(25, 78), "sum_insured": si,
             "sum_insured_remaining": rng.choice([si] * 4 + [rng.randint(5000, 40000)]),
             "policy_start_date": start, "admission_date": adm, "discharge_date": adm + timedelta(days=days + icu_days),
             "is_accident": rng.choice([True, False]),
             "room_days": days, "icu_days": icu_days, "procedure": proc, "is_pre_existing": rng.random() < 0.15,
             "documents_submitted": DOCS if rng.random() < 0.8 else rng.sample(DOCS, rng.randint(2, 6))}
    rows = [{"category": "room_rent", "desc": rng.choice(POOL["room_rent"]), "qty": days, "rate": rng.choice([2500, 4000, 5000, 6500, 9000, 12000])}]
    if icu_days:
        rows.append({"category": "icu_rent", "desc": rng.choice(POOL["icu_rent"]), "qty": icu_days, "rate": rng.choice([8000, 12000, 20000])})
    for cat in rng.sample([c for c in POOL if c not in ("room_rent", "icu_rent")], rng.randint(3, 8)):
        rows.append({"category": cat, "desc": rng.choice(POOL[cat]), "qty": rng.choice([1, 1, 1, 2, 3]), "rate": rng.choice([500, 1200, 2500, 4000, 7500, 15000])})
    if rng.random() < 0.15:  # long bill -> multi-page PDF tables
        for k in range(rng.randint(30, 90)):
            rows.append({"category": "pharmacy", "desc": f"Medicines batch {k + 1}", "qty": 1, "rate": rng.choice([120, 340, 75])})
    if rng.random() < 0.1:
        rows.append({"category": "implants", "desc": "Total Knee Implant", "qty": 1, "rate": 90000})
    for r in rows:
        if rng.random() < 0.2:  # messy capitalisation / spacing
            r["desc"] = rng.choice([r["desc"].upper(), r["desc"].lower(), "  " + r["desc"].replace(" ", "  ") + " "])
        r["amount"] = float(r["qty"] * r["rate"])
        off = rng.choice([0] * 8 + [-35, 70]) if r["category"] not in ("room_rent", "icu_rent") else 0
        r["date"] = adm + timedelta(days=rng.randint(0, days)) + timedelta(days=off)
    hard = rng.choice([None] * 6 + ["duplicate", "total_mismatch", "missing_date", "unknown_item", "line_mismatch", "dateless_code"])
    if hard == "duplicate":
        rows.append(dict(rows[-1]))
    elif hard == "unknown_item":
        rows.append({"category": None, "desc": rng.choice(["Misc hospital service", "Facility fee"]), "qty": 1, "rate": 750.0, "amount": 750.0,
                     "date": adm})
    elif hard == "missing_date":
        rows[rng.randrange(len(rows))]["date"] = None
    elif hard == "dateless_code":  # a bare test code with no date: must be flagged by row, not dropped
        rows.append({"category": None, "desc": "80053", "qty": 1, "rate": 500.0, "amount": 500.0, "date": None})
    elif hard == "line_mismatch":
        rows[-1]["amount"] += 300
    total = sum(r["amount"] for r in rows if r["amount"] is not None)
    claim["bill_total_stated"] = total + (rng.choice([500, -1200]) if hard == "total_mismatch" else 0)
    claim["insurer_settled_amount"] = float(round(total * rng.choice([0.4, 0.6, 0.75, 0.9, 1.0]), -2))
    return {"claim": claim, "rows": rows, "hard": hard}


def write_case(case: dict, d: Path, rng: random.Random) -> tuple[str, list]:
    """Write in a random judge-style format. Returns (format description, rows as the bill shows them)."""
    d.mkdir(parents=True, exist_ok=True)
    claim = {k: (v.isoformat() if isinstance(v, date) else v) for k, v in case["claim"].items()}
    (d / "claim.json").write_text(json.dumps(claim, indent=2), encoding="utf-8")
    mode = rng.choice(["full"] * 6 + ["amount_only"] * 2 + ["rate_only"])
    if mode == "amount_only" and case["hard"] == "line_mismatch":
        mode = "full"  # with no qty/rate shown there is nothing to mismatch
    amount_only = mode == "amount_only"
    cols = ["date", "desc"] + {"full": ["qty", "rate"], "amount_only": [], "rate_only": ["rate"]}[mode] + ["amount"]
    shown = [dict(r, qty=1, rate=r["rate"]) if mode == "rate_only" else dict(r) for r in case["rows"]]  # rate_only: qty counts as 1
    rng.shuffle(cols)
    extras = rng.sample(EXTRA, rng.randint(0, 2))
    # With no charged rate, the printed MRP is the only rate a judge sees.
    if amount_only and any(name == "MRP" for name, _ in extras):
        shown = [dict(r, qty=1, rate=float(f"{r['rate'] * 1.1:.2f}")) for r in case["rows"]]
    names = {c: rng.choice(HEADERS[c]) for c in cols}
    mstyle, dstyle = rng.randrange(5), rng.randrange(3)

    def cell(r, c, i):
        if c == "date":
            return _date(r["date"], dstyle) if r["date"] else ""
        if c == "desc":
            return r["desc"]
        v = r[c]
        return _money(float(v), mstyle) if c != "qty" else f"{v:g}"
    if rng.random() < 0.2:  # a printed bill date next to the service date: the service date must win
        bill_date = case["claim"]["discharge_date"]
        extras = extras + [("Bill Date", lambda i, r: _date(bill_date, dstyle))]
        names["date"] = rng.choice(["Service Date", "Date of Service"])
    header = [n for n, _ in extras] + [names[c] for c in cols]
    body = [[f(i, r) for _, f in extras] + [cell(r, c, i) for c in cols] for i, r in enumerate(case["rows"], 1)]
    if rng.random() < 0.3:  # PDF bill
        pdf = FPDF()
        pdf.add_page()
        pdf.set_font("Helvetica", size=8)
        latin = lambda s: s.replace("₹", "Rs.")
        with pdf.table() as t:
            t.row([latin(h) for h in header])
            for row in body:
                t.row([latin(x) for x in row])
            if rng.random() < 0.4:  # a "Total" row inside the table, as on many real bills
                t.row(["Total" if h == names.get("desc") else _money(case["claim"]["bill_total_stated"], 1) if h == names.get("amount") else ""
                       for h in header])
        pdf.cell(0, 8, rng.choice(TOTAL_LINES).format(t=_money(case["claim"]["bill_total_stated"], 1)))
        pdf.output(str(d / "bill.pdf"))
        return f"pdf {mode}", shown
    out = io.StringIO()
    w = csv.writer(out, lineterminator=rng.choice(["\n", "\r\n"]))
    w.writerow(header)
    w.writerows(body)
    text = out.getvalue() + (",,,,\n,,,,\n" if rng.random() < 0.3 else "")
    (d / "bill.csv").write_bytes(text.encode("utf-8-sig" if rng.random() < 0.4 else "utf-8"))
    return f"csv {mode}", shown


def run_auditor(d: Path) -> dict:
    """What the agent pipeline does: PDF -> read/validate/save (as approved) -> audit."""
    from claimaudit import pdfbill
    from claimaudit.pipeline import run_case
    if (d / "bill.pdf").exists():
        parsed = pdfbill.read_bill_pdf(d / "bill.pdf")
        problems = pdfbill.validate_rows(parsed["rows"], parsed["stated_total"], parsed.get("error"))
        if problems:
            return {"status": "stopped", "recommended_action": "human_review", "flags": problems, "summary": {}}
        pdfbill.save_bill_csv(d, parsed["rows"])
    return run_case(d)


def compare(got: dict, want: dict) -> list[str]:
    errs = []
    if got["status"] != want["status"]:
        errs.append(f"status {got['status']} != {want['status']}")
    if got["recommended_action"] != want["action"]:
        errs.append(f"action {got['recommended_action']} != {want['action']}")
    gflags = {f["flag"] for f in got["flags"]}
    if want["status"] == "stopped":
        if not (want["flags"] & gflags):
            errs.append(f"stop flags {sorted(gflags)} share nothing with {sorted(want['flags'])}")
    else:
        if gflags != want["flags"]:
            errs.append(f"flags {sorted(gflags)} != {sorted(want['flags'])}")
        for k in ("payable", "shortfall"):
            g = got["summary"].get(k, {}).get("value")
            if g is None or abs(g - want[k]) > 1:
                errs.append(f"{k} {g} != {want[k]}")
    return errs


def write_estimate(case: dict, d: Path) -> None:
    d.mkdir(parents=True, exist_ok=True)
    est = {k: (v.isoformat() if isinstance(v, date) else v) for k, v in case["claim"].items()
           if k not in ("claim_id", "bill_total_stated", "insurer_settled_amount", "documents_submitted")}
    (d / "estimate.json").write_text(json.dumps(est, indent=2), encoding="utf-8")
    with open(d / "quote.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date", "description", "qty", "rate", "amount"])
        for r in case["rows"]:
            w.writerow([r["date"].isoformat() if r["date"] else "", r["desc"], f"{r['qty']:g}", r["rate"], r["amount"]])


def reference_estimate(claim: dict, rows: list[dict], policy: dict) -> dict:
    """RUBRIC §11 by hand: payable with insurer paid 0; what-if lowers each counted room row's per-day rate to the cap."""
    c = dict(claim, insurer_settled_amount=0.0, documents_submitted=DOCS, bill_total_stated=sum(r["amount"] for r in rows))
    base = reference(c, rows, policy)
    if base["status"] != "ok":
        return {"status": "stopped"}
    total = c["bill_total_stated"]
    out = {"status": "ok", "insurer_covers": base["payable"], "you_pay": round(total - base["payable"], 2), "saving": None}
    cap_cfg, days = policy.get("room_cap"), claim["room_days"]
    if not cap_cfg or "WAITING_PERIOD" in base["flags"] or not days:
        return out
    lo = claim["admission_date"] - timedelta(days=policy["window"]["pre_days"])
    hi = claim["discharge_date"] + timedelta(days=policy["window"]["post_days"])
    seen, counted = set(), set()
    for i, r in enumerate(rows):
        key = (r["date"], " ".join(r["desc"].lower().split()), r["amount"])
        if key in seen:
            continue
        seen.add(key)
        if r["category"] == "room_rent" and lo <= r["date"] <= hi:
            counted.add(i)
    cap = cap_cfg["fixed"] if "fixed" in cap_cfg else claim["sum_insured"] * cap_cfg["pct_of_si"] / 100
    per_day = sum(rows[i]["amount"] for i in counted) / days
    if per_day <= cap:
        return out
    alt = []
    for i, r in enumerate(rows):
        r = dict(r)
        if i in counted:
            row_days = r["qty"] if r["qty"] > 1 else days
            if r["amount"] / row_days > cap:
                r["amount"] = round(cap * row_days, 2)
                r["rate"] = round(r["amount"] / r["qty"], 2)
        alt.append(r)
    c2 = dict(c, bill_total_stated=sum(r["amount"] for r in alt))
    a = reference(c2, alt, policy)
    out["saving"] = round(out["you_pay"] - round(c2["bill_total_stated"] - a["payable"], 2), 2)
    return out


def compare_estimate(case: dict, policy: dict, d: Path) -> list[str]:
    from claimaudit.estimate import estimate
    got, want = estimate(d), reference_estimate(case["claim"], case["rows"], policy)
    if got["status"] != want["status"]:
        return [f"estimate status {got['status']} != {want['status']}"]
    if want["status"] != "ok":
        return []
    errs = [f"{k} {got[k]} != {want[k]}" for k in ("insurer_covers", "you_pay") if abs(got[k] - want[k]) > 1]
    g = (got.get("what_if") or {}).get("saving")
    if (g is None) != (want["saving"] is None) or (g is not None and abs(g - want["saving"]) > 1):
        errs.append(f"what-if saving {g} != {want['saving']}")
    return errs


def run(n: int, seed: int, keep: Path | None = None) -> tuple[int, list]:
    rng = random.Random(seed)
    policies = {p: yaml.safe_load((ROOT / "policies" / f"{p}.yaml").read_text(encoding="utf-8")) for p in ("basic", "plus", "senior")}
    root = Path(keep) if keep else Path(tempfile.mkdtemp(prefix="redteam-"))
    # the imported policy, as save_policy_pack would write it after verification + approval
    import claimaudit.policy as pol
    from claimaudit import policy_ingest as pi
    custom = root / "_custom"
    custom.mkdir(parents=True, exist_ok=True)
    policies["metro-care"] = pi.to_policy("metro-care", pi.reference_pack(pi.METRO_CARE), "metro-care.pdf")
    (custom / "metro-care.yaml").write_text(yaml.safe_dump(policies["metro-care"], sort_keys=False, allow_unicode=True), encoding="utf-8")
    saved_custom, pol.CUSTOM_DIR = pol.CUSTOM_DIR, custom
    failures = []
    try:
        for i in range(n):
            case = gen_case(rng, i)
            d = root / f"rt-{i:04d}"
            policy = policies.get(case["claim"]["policy_id"])
            if rng.random() < 0.15 and case["hard"] in (None, "duplicate", "unknown_item"):  # pre-admission estimate
                write_estimate(case, d)
                errs = compare_estimate(case, policy, d)
                fmt = "estimate"
            else:
                fmt, shown = write_case(case, d, rng)
                errs = compare(run_auditor(d), reference(case["claim"], shown, policy))
            if errs:
                failures.append((d.name, fmt, case["hard"], errs))
    finally:
        pol.CUSTOM_DIR = saved_custom
    if not keep:
        shutil.rmtree(root, ignore_errors=True)
    return n - len(failures), failures


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=300)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--keep", help="keep generated cases in this folder")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    ok, failures = run(a.n, a.seed, Path(a.keep) if a.keep else None)
    for name, fmt, hard, errs in failures[:40]:
        print(f"FAIL {name} [{fmt}, hard={hard}]: {'; '.join(errs)}")
    print(f"\nRed-team: {ok}/{a.n} agree with the independent RUBRIC reference")
    sys.exit(0 if not failures else 1)


if __name__ == "__main__":
    main()
