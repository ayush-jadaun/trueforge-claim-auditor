# Health Claim Auditor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A TrueForge agent that audits an Indian health-insurance reimbursement claim (CSV or PDF bill + claim.json) against a synthetic policy, recomputes payable with sourced figures, and sends grievance / document requests to a mock outbox only after human approval.

**Architecture:** Pure-Python deterministic engine (`claimaudit/`) wrapped by a FastMCP streamable-HTTP server. TrueForge (local `npx`) hosts the agent; agent created via `trueforge-sdk`. Model only orchestrates and writes prose.

**Tech Stack:** Python 3.12, `mcp` (FastMCP), `pyyaml`, `pdfplumber`, `fpdf2` (sample PDF generation), `pytest`, `trueforge-sdk`; TrueForge via `npx @truefoundry/trueforge@<pinned>` (Node ≥ 22.14).

**Spec:** `docs/superpowers/specs/2026-12-05-health-claim-auditor-design.md`

## Global Constraints

- Money: 2-decimal rounding per line; totals correct within ₹1.
- Category enum: `room_rent, icu_rent, nursing, doctor_fee, surgeon_fee, ot_charges, pharmacy, consumables, implants, diagnostics, non_payable, other_medical`.
- Proportionate deduction applies to `nursing, doctor_fee, surgeon_fee, ot_charges, other_medical` only.
- Flags: `DUPLICATE, OUT_OF_WINDOW, WAITING_PERIOD, OVERPAID, UNCATEGORISED, MISSING_FIELD, TOTAL_MISMATCH, LINE_MISMATCH, UNKNOWN_POLICY, MISSING_DOCUMENTS`. Stop flags (no payable computed): `MISSING_FIELD, TOTAL_MISMATCH, LINE_MISMATCH, UNKNOWN_POLICY, UNCATEGORISED`.
- Every figure in engine output carries `source` (bill row / `bill.pdf p.X line Y` / claim.json field) and policy `clause`.
- Gated tools (by name): `save_extracted_bill, submit_grievance, send_document_request`.
- Synthetic data and synthetic insurer names only. No keys in repo. Bill ≤ 300 rows.
- Git from task 1; never add Claude attribution to commits.

## Review Focus

1. Bill amounts written with Indian formatting (`1,20,000.00`, `₹`) in CSV/PDF → parsed as numbers. Test in Task 2/5.
2. `room_days = 0` with room_rent rows → `MISSING_FIELD` stop, not division by zero. Test in Task 3.
3. Descriptions in mixed case / extra spaces → still keyword-matched. Test in Task 2.
4. Empty bill (header only) → `TOTAL_MISMATCH` or `MISSING_FIELD` stop, not crash. Test in Task 3.
5. Case id with path traversal (`../x`) → rejected by server. Test in Task 6.

---

### Task 1: Repo skeleton, policies, category table

**Files:** Create `pyproject.toml`, `.gitignore`, `.env.example`, `policies/basic.yaml`, `policies/plus.yaml`, `policies/senior.yaml`, `policies/categories.yaml`, `claimaudit/__init__.py`, `claimaudit/policy.py`, `tests/test_policy.py`

**Interfaces — Produces:** `load_policy(policy_id: str) -> dict | None`; `load_categories() -> dict[str, list[str]]` (category → keywords). Policy dict keys: `policy_id, name, room_cap {pct_of_si|fixed, clause}, icu_cap {...}, copay [{min_age, pct, clause}], sub_limits {procedure: {amount, clause}}, waiting {initial_days, ped_months, specific {procedure: months}, clause}, window {pre_days, post_days, clause}, required_documents {list, clause}, non_payable_clause, proportionate_clause`.

- [ ] `git init`; pyproject with deps; `.gitignore` (.env, .venv, outbox/, __pycache__).
- [ ] Policies: `basic` (room 1% SI/day, ICU 2%, copay 10% all ages, cataract sub-limit 40000), `plus` (no room cap, knee_replacement 150000, cataract 60000, copay 0), `senior` (room 1%, ICU 2%, copay 20% if age ≥ 60). All: initial 30 days, PED 36 months, cataract specific 24 months, pre 30 / post 60 days, required docs `[claim_form, discharge_summary, final_bill, payment_receipt, investigation_reports, pharmacy_bills, id_proof]`.
- [ ] Tests: `test_load_basic` (room_cap pct 1, copay 10), `test_unknown_policy_returns_none`, `test_categories_cover_enum` (keys == enum minus nothing).
- [ ] Run `pytest -q` → pass. Commit `chore: skeleton, policies, category table`.

### Task 2: Case loader + categoriser

**Files:** Create `claimaudit/loader.py`, `claimaudit/categories.py`, `tests/test_loader.py`

**Interfaces — Produces:** `parse_money(s: str) -> float | None` (strips ₹, commas, spaces); `categorise(description: str, explicit: str | None) -> str | None`; `load_case(case_dir: Path) -> dict` with keys `claim` (dict), `rows` (list of `{row, date, category, description, qty, rate, amount, source}`), `errors` (list of `{flag, detail, source}`).

- [ ] Tests: `parse_money("₹1,20,000.50") == 120000.5`; `categorise("  ICU Nursing Charges ", None)` → `nursing` (longest-keyword match wins); explicit valid category wins; unknown → None; loader on a fixture case with missing `amount` yields `MISSING_FIELD` error with `bill.csv row N`.
- [ ] Implement; keyword match case-insensitive, whitespace-collapsed, longest matching keyword wins.
- [ ] pytest pass, commit.

### Task 3: Rules engine

**Files:** Create `claimaudit/engine.py`, `tests/test_engine.py`

**Interfaces — Consumes:** `load_case`, `load_policy`. **Produces:** `audit(case: dict, policy: dict | None) -> dict` with `status` (`ok|stopped`), `lines` (per row: `row, description, category, billed, admissible, deduction, reason, clause, source`), `summary` (`billed, admissible_before_copay, sublimit_applied, copay_pct, copay_amount, payable, insurer_paid, shortfall` each `{value, source}`), `flags` (list `{flag, detail, source}`), `missing_documents`, `recommended_action` (`grievance|document_request|none|human_review`).

- [ ] Tests (one per spec step, exact numbers): room-rent proportionate (SI 500000, cap 5000/day, actual 8000 × 3 days, nursing 6000 → 3750, pharmacy 10000 untouched); ICU cap no ratio; duplicate counted once; out-of-window excluded; waiting period → payable 0 and with insurer_paid > 0 adds `OVERPAID`, action `none`; non_payable → 0; sub-limit cap; senior copay 20% at age 60; SI-remaining cap; shortfall > 1 → `grievance`; missing docs → `document_request`; stop cases (`TOTAL_MISMATCH`, `LINE_MISMATCH`, `UNCATEGORISED`, `UNKNOWN_POLICY`, `room_days=0` with room rows, empty bill) → `status=stopped`, action `human_review`, payable absent.
- [ ] Implement in spec order (validate → duplicates → window → waiting → non-payable → room/ICU caps → proportionate → sub-limit → copay → SI cap → compare → documents).
- [ ] pytest pass, commit.

### Task 4: Report rendering + audit.json

**Files:** Create `claimaudit/report.py`, `tests/test_report.py`

**Interfaces — Produces:** `render_markdown(result: dict) -> str` (verdict line, summary table with sources, line table, flags, missing docs, proposed action); `write_audit_json(case_dir, result)`.

- [ ] Test: rendered report contains verdict `underpaid by ₹X`, every summary value followed by its source, stop result renders "Needs human review" and no payable.
- [ ] Implement, pass, commit.

### Task 5: PDF bill intake

**Files:** Create `claimaudit/pdfbill.py`, `scripts/make_bill_pdf.py`, `tests/test_pdfbill.py`

**Interfaces — Produces:** `read_bill_pdf(path) -> {"rows": [...], "stated_total": float|None, "lines": [{"page","line","text"}], "parsed": bool}`; `validate_rows(rows, stated_total) -> list[errors]`; `save_bill_csv(case_dir, rows)`. `make_bill_pdf(csv_path, pdf_path, with_category: bool)` builds the rubric layout (table Date|Description|Qty|Rate|Amount[|Category] + "Total" line) with fpdf2.

- [ ] Tests: round trip CSV → PDF → rows equals original amounts and `source` `bill.pdf p.1 line N`; PDF without category column → categories from keyword table; tampered total → `TOTAL_MISMATCH`.
- [ ] Implement with pdfplumber `extract_tables`, fall back to line regex; pass; commit.

### Task 6: MCP server

**Files:** Create `claimaudit/server.py`, `claimaudit/outbox.py`, `tests/test_server.py`

**Interfaces — Consumes:** all above. **Produces tools:** `list_cases()`, `get_claim(case_id)`, `get_policy(policy_id)`, `audit_claim(case_id)` (returns markdown + JSON), `check_documents(case_id)`, `read_bill_pdf(case_id)`, `save_extracted_bill(case_id, rows)`, `submit_grievance(case_id, text)`, `send_document_request(case_id, to, text)`. Gated tools annotated `destructiveHint=True`; read tools `readOnlyHint=True`. Outbox writes `outbox/<kind>/<case_id>-<ts>.json`, returns reference `GRV-…`/`DOC-…`. `CASES_DIR` env (default `cases/`), port env `MCP_PORT` (8000).

- [ ] Tests (call tool functions directly): `case_id="../etc"` rejected; `submit_grievance` refuses when audit status is `stopped` or action ≠ grievance; `send_document_request` writes outbox file.
- [ ] Implement; manual check `python -m claimaudit.server` serves `http://localhost:8000/mcp`. Commit.

### Task 7: Agent setup + instructions

**Files:** Create `agent/instructions.md`, `scripts/setup_agent.py`

- [ ] Instructions: fixed flow from spec; never state a number not returned by a tool; on `stopped` explain flags and ask, take no action; PDF → `read_bill_pdf` → `save_extracted_bill` (gated) → audit; docs missing → document request then hold grievance.
- [ ] `setup_agent.py`: creates/updates agent `claim-auditor` via `trueforge-sdk` with manifest `{model: {type: fixed, name: $MODEL_NAME}, instructions, mcp_servers: [{name: $MCP_CONNECTOR_NAME, require_approval_for_tools: [the 3 gated names]}]}`; 409 → update.
- [ ] Manual: start TrueForge with localhost allow-list, register connector, run script, run sample in UI, see approval pause. Commit.

### Task 8: Test set, scorer, samples

**Files:** Create `tests/cases/<12+ cases>/{claim.json, bill.csv|bill.pdf, expected.json}`, `samples/<3 cases>`, `claimaudit/score.py`

- [ ] Cases: normal, room-rent proportionate, ICU, sub-limit, senior copay, SI cap, duplicate, out-of-window, waiting+overpaid, missing docs, total mismatch stop, PDF clean, PDF no category, PDF unmappable stop.
- [ ] `python -m claimaudit.score` → per-case PASS/FAIL (payable ±1, shortfall ±1, flag set, missing docs, action) and `Score: n/N`. `--e2e <case>` runs through TrueForge SDK with auto-approve, checks outbox.
- [ ] Run → all pass. Commit.

### Task 9: Docs and deliverables

**Files:** Create `README.md`, `RUBRIC.md`, `docs/brief.html` → `brief.pdf`, `docs/slides.html` → `slides.pdf`

- [ ] README: input card paragraph, ≤10 setup commands, demo instruction, models list, reused tools declared.
- [ ] RUBRIC: input format + limits (CSV/PDF layout, claim.json fields, policy table values, keyword table), how to make a case, 12-step hand calculation with worked example, correctness (±₹1, all flags/rows listed, stop cases must stop), hard cases (duplicate, total mismatch, waiting period + overpaid, missing docs, unmappable PDF line).
- [ ] Brief and slides filled with real test results; export to PDF. Commit; tag `finale` at freeze.
