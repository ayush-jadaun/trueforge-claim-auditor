# Claim Auditor v3 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Harden bill parsing against judge-made layouts (proved by a red-team harness), cut and measure cost per run, add presentation assets, and add a pre-admission out-of-pocket estimator.

**Architecture:** A shared header-synonym normaliser used by the CSV loader and the PDF table reader; an independent rubric reference implementation inside `scripts/redteam.py`; instruction slimming by moving rarely used guidance into tool descriptions; `claimaudit/estimate.py` that re-runs the existing engine on a hospital quote.

**Tech Stack:** existing (Python 3.10, mcp 2.3.0, trueforge-sdk 0.188.0, pdfplumber, fpdf2, pytest); TrueForge 0.188.0; DeepSeek V4.1 Flash.

**Spec:** `docs/superpowers/specs/2026-12-06-claim-auditor-v3-design.md`

## Global Constraints

- No change to the answer of any existing test case: `python -m claimaudit.score` stays 23/23; pytest stays green.
- Model never produces figures; estimator numbers come from engine re-runs only.
- Every instruction/tool-description trim is followed by a live e2e run; trims that break any case are reverted.
- Commit messages without AI attribution; LF line endings.

## Review Focus

1. Header with both "Amount" and "Net Amount" columns → the more specific "net amount"/"total" chosen consistently, documented. Test in Task 1.
2. Bill with "Rate" but no "Qty" → qty=1 only if amount == rate; else LINE_MISMATCH with fix message. Test in Task 1.
3. PDF total line "Net Payable: Rs. 1,20,000/-" → parsed 120000. Test in Task 1.
4. Estimator with no room cap (plus policy) → no what-if, says room choice doesn't matter. Test in Task 4.
5. Estimator quote inside waiting period → covers ₹0 with warning, not an error. Test in Task 4.

---

### Task 1: Header synonyms, amount-only bills, total variants, fix-it messages

**Files:** Create `claimaudit/headers.py`, `tests/test_headers.py`; modify `claimaudit/loader.py` (load_bill_rows uses normaliser; qty/rate optional), `claimaudit/pdfbill.py` (table header detection + TOTAL_RE variants), `claimaudit/engine.py` (flags carry `fix`), `claimaudit/report.py` + `card.py` (show fix), `RUBRIC.md`.

**Interfaces — Produces:** `canonical(header: str) -> str | None` (returns one of date/description/qty/rate/amount/category/source/row or None); `map_headers(headers: list[str]) -> dict[str, int]` (canonical → column index; first match wins except amount prefers net/total/final variants).

- [ ] Tests: canonical("Particulars")=="description", ("Amount (Rs.)")=="amount", ("Units")=="qty", ("Sl. No.") is None; CSV with headers `Sl. No.,Date,Particulars,Units,Unit Price,Amount (Rs.)` parses to c02 numbers; amount-only CSV → qty 1, rate=amount; qty missing but rate≠amount → LINE_MISMATCH with fix; PDF with header `S.No | Particulars | Amount (Rs.)` and `Net Payable: Rs. 78,000/-` parses; every stop flag in engine/pdf validation has non-empty `fix`.
- [ ] Implement; pytest + score 23/23; commit.

### Task 2: Red-team harness with independent reference

**Files:** Create `scripts/redteam.py`, `tests/test_redteam.py`.

**Interfaces — Produces:** `reference(claim: dict, rows: list[dict], policy: dict) -> dict` (status, payable, shortfall, action, flags — written from RUBRIC.md, no imports from claimaudit.engine); `generate(seed: int, n: int, out_dir) -> list[case]`; CLI `python scripts/redteam.py --n 200 --seed 7` prints pass rate and diffs.

- [ ] Mutations: header synonyms + shuffled column order + extra columns; Indian formats (₹, commas, /-); Excel CSV (BOM, CRLF, blank trailing rows); CSV→PDF (with/without category, alt headers); random policy/age/SI/room/ICU/procedure/dates; injected hard cases (duplicate, total mismatch, missing field, unknown item, out-of-window, waiting period).
- [ ] `tests/test_redteam.py`: seeded 60-case run → 100% agreement.
- [ ] Run 300+ cases; fix every disagreement at its root (engine or reference, per RUBRIC); commit.

### Task 3: Cost measurement and reduction

**Files:** Modify `agent/instructions.md`, tool docstrings in `claimaudit/server.py`, `scripts/setup_agent.py` (preload flag via env `PRELOAD_TOOLS`), `claimaudit/score.py` (report avg tokens and ₹ at `--price-in/--price-out`), docs.

- [ ] Baseline: live e2e on 6 representative cases (c02, c10, c13, c17, c19, c21) → avg tokens.
- [ ] Variant A: preload=False. Variant B: slim instructions (escalation, policy import, unknown-item sections move into the relevant tool descriptions / returned `next_steps`). Measure each on the same 6; keep variants that reduce tokens and keep all 6 passing; then full 23-case live run.
- [ ] Look up DeepSeek V4.1 Flash price (cite source) → ₹/run before/after; commit.

### Task 4: Pre-admission estimator

**Files:** Create `claimaudit/estimate.py`, `tests/test_estimate.py`, `cases/sample-estimate/{estimate.json,quote.csv}`; modify `server.py` (`estimate_out_of_pocket`), `card.py` (`render_estimate_card`), `agent/instructions.md`, `RUBRIC.md` §11, `scripts/build_cases.py` (case c24 + expected), `score.py` (compare `estimate`).

**Interfaces — Produces:** `estimate(case_dir) -> dict` (`status`, `quote_total`, `insurer_covers`, `you_pay`, `lines`, `what_if`: `{room_cap_per_day, quoted_room_per_day, you_pay_if_eligible_room, saving}` or None, `warnings`).

- [ ] Tests (hand-computed): c02 quote under basic SI 3L (room 6000/day×4, cap 3000) → covers 44,100, you pay 33,900; what-if room 3000/day → quote total 66,000, covers 54,000 (no proportionate), you pay 12,000, saving 21,900... (compute exactly in test); plus policy → what_if None; waiting period → covers 0 + warning; card valid.
- [ ] Implement; tool + card + instructions; live run; commit.

### Task 5: Presentation assets

**Files:** Create `docs/img/*.png`, `docs/demo-script.md`, `scripts/demo_setup.py`; modify `README.md`, `docs/brief.html`, `docs/slides.html` (+PDF re-export).

- [ ] Screenshots from real sessions (audit card, letter tab, escalation timeline, approval prompt, estimator card) via headless Edge; demo script with timings; demo_setup checks TrueForge/MCP reachability, resets, re-applies agents, imports metro-care, prints go/no-go.
- [ ] README images + features; brief/slides updated (1 page / ≤6 slides); commit; final review; merge to main; push.
