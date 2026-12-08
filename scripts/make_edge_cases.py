"""Make the edge-case variants used by docs/testing-guide.pdf, each a copy of cases/sample-normal with one change.

    python scripts/make_edge_cases.py            # writes cases/edge-01-... to cases/edge-22-...
    python scripts/make_edge_cases.py --check    # also audits them offline and compares with the hand answers below
    python scripts/make_edge_cases.py --clean    # removes them again

Base case (sample-normal, policy plus: no room cap, no co-pay): bill 40,000; the Admission Kit (800) is non-payable,
so payable = 39,200; insurer paid 35,000; shortfall 4,200; action grievance. Every expected answer below was worked
out by hand from RUBRIC.md, not copied from the engine.
"""
import argparse
import csv
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = ROOT / "cases" / "sample-normal"
HEAD = ["row", "date", "category", "description", "qty", "rate", "amount"]
ROWS = [[1, "2026-03-11", "", "Room Rent", 3, 6000, 18000], [2, "2026-03-11", "", "Nursing Charges", 3, 1500, 4500],
        [3, "2026-03-11", "", "Consultation", 3, 1000, 3000], [4, "2026-03-11", "", "Pharmacy", 1, 12500, 12500],
        [5, "2026-03-11", "", "Blood Test CBC", 1, 1200, 1200], [6, "2026-03-11", "", "Admission Kit", 1, 800, 800]]
ALL_DOCS = ["claim_form", "discharge_summary", "final_bill", "payment_receipt", "investigation_reports", "pharmacy_bills", "id_proof"]


def edit(row: int, col: int, value):
    rows = [list(r) for r in ROWS]
    rows[row - 1][col] = value
    return rows


# id: (what changes, claim.json changes, keys to drop, bill rows or None, header or None, expected)
# expected: status, action, payable, shortfall, flags (in order)
CASES = {
    "edge-01-duplicate": ("Row 4 (Pharmacy 12,500) repeated as row 7; bill total 52,500",
                          {"bill_total_stated": 52500}, [], ROWS + [[7, "2026-03-11", "", "Pharmacy", 1, 12500, 12500]], None,
                          ("ok", "grievance", 39200, 4200, ["DUPLICATE"])),
    "edge-02-total-mismatch": ("bill_total_stated 41,000 (rows add up to 40,000)", {"bill_total_stated": 41000}, [], None, None,
                               ("stopped", "human_review", None, None, ["TOTAL_MISMATCH"])),
    "edge-03-line-mismatch": ("Row 2 rate 1,600 (3 x 1,600 is not 4,500)", {}, [], edit(2, 5, 1600), None,
                              ("stopped", "human_review", None, None, ["LINE_MISMATCH"])),
    "edge-04-unknown-policy": ("policy_id gold", {"policy_id": "gold"}, [], None, None,
                               ("stopped", "human_review", None, None, ["UNKNOWN_POLICY"])),
    "edge-05-missing-admission-date": ("admission_date removed", {}, ["admission_date"], None, None,
                                       ("stopped", "human_review", None, None, ["MISSING_FIELD"])),
    "edge-06-room-days-zero": ("room_days 0 with room-rent rows", {"room_days": 0}, [], None, None,
                               ("stopped", "human_review", None, None, ["MISSING_FIELD"])),
    "edge-07-initial-waiting": ("policy_start_date 2026-03-01 (9 days before admission, initial wait is 30 days)",
                                {"policy_start_date": "2026-03-01"}, [], None, None,
                                ("ok", "none", 0, -35000, ["WAITING_PERIOD", "OVERPAID"])),
    "edge-08-ped-waiting": ("is_pre_existing true, policy started 2024-01-01 (26 months; wait is 36)",
                            {"policy_start_date": "2024-01-01", "is_pre_existing": True}, [], None, None,
                            ("ok", "none", 0, -35000, ["WAITING_PERIOD", "OVERPAID"])),
    "edge-09-out-of-window": ("Row 5 dated 2026-01-01 (68 days before admission; window starts 30 days before)",
                              {}, [], edit(5, 1, "2026-01-01"), None, ("ok", "grievance", 38000, 3000, ["OUT_OF_WINDOW"])),
    "edge-10-unknown-item": ("Row 6 described 'Misc Hospital Service' (no keyword, no category)", {}, [],
                             edit(6, 3, "Misc Hospital Service"), None, ("stopped", "human_review", None, None, ["UNCATEGORISED"])),
    "edge-11-missing-docs": ("discharge_summary removed from documents_submitted",
                             {"documents_submitted": [d for d in ALL_DOCS if d != "discharge_summary"]}, [], None, None,
                             ("ok", "document_request", 39200, 4200, ["MISSING_DOCUMENTS"])),
    "edge-12-si-remaining-cap": ("sum_insured_remaining 30,000; insurer paid 25,000",
                                 {"sum_insured_remaining": 30000, "insurer_settled_amount": 25000}, [], None, None,
                                 ("ok", "grievance", 30000, 5000, [])),
    "edge-13-paid-in-full": ("insurer paid 39,200 (exactly the payable)", {"insurer_settled_amount": 39200}, [], None, None,
                             ("ok", "none", 39200, 0, [])),
    "edge-14-overpaid": ("insurer paid 40,000 (more than payable)", {"insurer_settled_amount": 40000}, [], None, None,
                         ("ok", "none", 39200, -800, ["OVERPAID"])),
    "edge-15-unknown-diagnosis": ("diagnosis 'flu' (not in policies/conditions.yaml)", {"diagnosis": "flu"}, [], None, None,
                                  ("stopped", "human_review", None, None, ["UNKNOWN_DIAGNOSIS"])),
    "edge-16-indian-formats": ("Amounts written '₹18,000' and '4,500/-'", {}, [],
                               [r[:6] + [f"₹{r[6]:,}" if i % 2 else f"{r[6]:,}/-"] for i, r in enumerate(ROWS)], None,
                               ("ok", "grievance", 39200, 4200, [])),
    "edge-17-header-synonyms": ("Columns 'Sl. No., Particulars, Net Amount, Service Date' (no category, qty or rate)", {}, [],
                                [[r[0], r[3], r[6], r[1]] for r in ROWS], ["Sl. No.", "Particulars", "Net Amount", "Service Date"],
                                ("ok", "grievance", 39200, 4200, [])),
    "edge-18-bad-procedure": ("procedure 'appendectomy' (not cataract / knee_replacement / hernia / other)",
                              {"procedure": "appendectomy"}, [], None, None, ("stopped", "human_review", None, None, ["MISSING_FIELD"])),
    "edge-19-missing-insurer-paid": ("insurer_settled_amount removed (and no settlement letter)", {}, ["insurer_settled_amount"],
                                     None, None, ("stopped", "human_review", None, None, ["MISSING_FIELD"])),
    "edge-20-discharge-before-admission": ("discharge_date 2026-03-05, before admission 2026-03-10",
                                           {"discharge_date": "2026-03-05"}, [], None, None,
                                           ("stopped", "human_review", None, None, ["MISSING_FIELD"])),
    "edge-21-negative-line": ("Row 6 amount -800 (a discount line); bill total 38,400", {"bill_total_stated": 38400}, [],
                              [r if r[0] != 6 else [6, "2026-03-11", "", "Admission Kit", 1, -800, -800] for r in ROWS], None,
                              ("stopped", "human_review", None, None, ["LINE_MISMATCH"])),
    "edge-22-ped-past-36-months": ("is_pre_existing true, policy started 2023-02-01 (37 months, past the 36-month wait)",
                                   {"policy_start_date": "2023-02-01", "is_pre_existing": True}, [], None, None,
                                   ("ok", "grievance", 39200, 4200, [])),
}


def make(out: Path) -> None:
    for cid, (_, claim, drop, rows, header, _) in CASES.items():
        d = out / cid
        shutil.rmtree(d, ignore_errors=True)
        shutil.copytree(BASE, d, ignore=shutil.ignore_patterns("audit.json", "insurer_reply.json", "overrides.json"))
        c = json.loads((d / "claim.json").read_text(encoding="utf-8"))
        c["claim_id"] = cid.upper()
        c.update(claim)
        for k in drop:
            c.pop(k, None)
        (d / "claim.json").write_text(json.dumps(c, indent=2), encoding="utf-8")
        if rows is not None:
            with open(d / "bill.csv", "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(header or HEAD)
                w.writerows(rows)


def check(out: Path) -> int:
    sys.path.insert(0, str(ROOT))
    from claimaudit.pipeline import run_case
    bad = 0
    for cid, (*_, (status, action, payable, shortfall, flags)) in CASES.items():
        r = run_case(out / cid)
        s = r["summary"]
        got = (r["status"], r["recommended_action"], s.get("payable", {}).get("value"), s.get("shortfall", {}).get("value"),
               [f["flag"] for f in r["flags"]])
        want = (status, action, payable, shortfall, flags)
        ok = got[:2] == want[:2] and got[4] == want[4] and all(
            w is None or (g is not None and abs(g - w) <= 1) for g, w in zip(got[2:4], want[2:4]))
        bad += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {cid}" + ("" if ok else f"  got {got}, want {want}"))
        (out / cid / "audit.json").unlink(missing_ok=True)
    print(f"\nEdge cases: {len(CASES) - bad}/{len(CASES)}")
    return 1 if bad else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "cases"))
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--clean", action="store_true")
    a = ap.parse_args()
    out = Path(a.out)
    if a.clean:
        for cid in CASES:
            shutil.rmtree(out / cid, ignore_errors=True)
        print(f"removed {len(CASES)} edge cases from {out}")
        sys.exit(0)
    make(out)
    print(f"wrote {len(CASES)} edge cases to {out}")
    sys.exit(check(out) if a.check else 0)
