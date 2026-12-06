# Claim Auditor v3 — Design (hardening, cost, presentation, pre-admission estimator)

Builds on v1/v2 (main @ 72d9724). Freeze 2026-12-16 11:00 IST. User picked: 1 hardening, 3 cost, 4 presentation, 5 estimator (2 — upstream issues — not possible yet).

## Intent
Protect the 50 live-performance points against judge-made inputs, earn the cost (10) and presentation (10) points visibly, and add one forward-looking feature people instantly understand: *"before admission, what will I pay myself, and how do I avoid the deduction?"*

## Goals / non-goals / anti-goals
- Goals: judge-style bills in other layouts parse or fail with a clear fix-it message; a red-team harness proves it on 50+ generated cases; measured ₹ cost per run with a before/after token reduction; README screenshots + timed demo script + backup recording recipe; pre-admission estimator tool with what-if room choice.
- Non-goals: OCR of scans; real hospital tariff data; posting upstream issues.
- Anti-goals: any change that alters a correct answer on the existing 23 cases; trimming instructions so far that live behaviour regresses (every trim re-verified live).

## 1. Hardening (red-team harness)
- **Header synonyms** for bill tables (CSV and PDF): description ← description/particulars/item/service/details; amount ← amount/total/net amount/amount (rs.)/amount (₹)/value; qty ← qty/quantity/units/no.; rate ← rate/unit price/price/rate (rs.); date ← date/service date/bill date; category ← category/head. Ignore extra columns (Sl. No., code, GST). Case/space/punctuation-insensitive.
- **Missing qty/rate**: if a bill has only amount, qty=1, rate=amount (rubric updated) — common on real bills.
- **Totals**: also accept "Grand Total", "Net Payable", "Total Amount", "Bill Amount" lines.
- **Fix-it messages**: every stop flag gets a one-line `fix` (e.g. "Add a 'Total:' line under the table" / "Row 4 description 'XYZ' matches no category: put a Category column or use words like 'pharmacy'").
- **Harness** `scripts/redteam.py`: generates N randomised cases (seeded) from base bills: shuffled column order, header synonyms, extra columns, Indian number formats, Excel-style CSV (BOM, CRLF, trailing blank rows), PDF via fpdf with varied layouts, plus mutation cases with known expected outcomes (duplicate, total mismatch, missing field, unknown item, out-of-window). Expected answers computed by an **independent reference implementation of the rubric** written separately in the harness (not by calling the engine), so engine bugs show up as disagreements. Prints pass rate and failures; a seeded 60-case run is part of the test suite.

## 3. Cost
- Measure: per-run tokens from TrueForge metrics × DeepSeek V4.1 Flash list price (looked up and cited; if not findable, report tokens and the price assumption explicitly).
- Reduce: `preload=False` (deferred tool loading) vs `True` — measure both; compact instructions (move rarely used sections — policy import, escalation, unknown items — into tool descriptions/returned guidance so they cost tokens only when used); keep card size; strip `pack_format` docstring from `read_policy_pdf` unless asked. Re-run the live suite after trimming; keep only changes that keep 23/23.
- Report before/after (avg tokens, ₹/run) in brief and README.

## 4. Presentation
- README: 3–4 screenshots (audit card, letter rebuttal tab, escalation timeline, approval prompt) captured headless from real sessions into `docs/img/`.
- `docs/demo-script.md`: 6-minute timed script (who speaks what, which case, which approval to click), judge-input flow first, backup plan.
- `scripts/demo_setup.py`: one command that resets state, restarts nothing but checks TrueForge + MCP reachability, re-applies agents, imports metro-care, and prints a go/no-go checklist.
- Backup recording recipe (OBS/Win+G steps) in demo script — recording itself is the user's.

## 5. Pre-admission estimator
- Input: `estimate.json` in a case folder (or tool args): policy_id, sum_insured(_remaining), patient_age, policy_start_date, planned admission date, days, room type rent/day, ICU days/rent, procedure, is_pre_existing, plus `quote.csv` (hospital estimate, same columns as bill.csv).
- Tool `estimate_out_of_pocket(case_id)` (read-only): runs the engine on the quote with insurer_paid=0 → insurer covers X, you pay Y, line by line with reasons; **what-if**: if a room cap applies and the quoted room exceeds it, re-run with room rent = cap → "choose a room ≤ ₹cap/day and your share drops by ₹Z" (pure engine re-run, no model maths). Also warns on waiting period / sub-limit before admission.
- Card: KPIs (quote, insurer covers, you pay), what-if comparison bar chart (quoted room vs eligible room), tips list.
- Instructions section "Estimate before admission <case_id>". Tests with hand-computed numbers; live e2e case.

## Approaches (decided, my calls)
- Hardening via synonym map + independent reference harness (vs. letting the model restructure arbitrary bills — rejected: model would decide numbers/categories).
- Cost via measured deferred loading + instruction slimming (vs. switching model — rejected: user chose DeepSeek; already cheap).
- Estimator as engine re-run (vs. new pricing model — rejected: no new maths to verify).

## Left to builder
Exact synonym lists beyond the above, harness mutation mix, screenshot crops, card layout.
