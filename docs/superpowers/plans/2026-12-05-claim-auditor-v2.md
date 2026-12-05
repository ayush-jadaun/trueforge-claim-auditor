# Claim Auditor v2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add settlement-letter rebuttal, a tool-generated OpenUI card, ask-user category overrides, a batch/scheduled sub-agent mode, policy-PDF ingestion with quote verification, and an escalation ladder — all deterministic where numbers/law are involved and approval-gated where they act.

**Architecture:** New pure-Python modules beside the v1 engine (`settlement.py`, `card.py`, `overrides.py`, `policy_ingest.py`, `escalation.py`), exposed through new/extended MCP tools in `server.py`; a shared `pipeline.run_case(case_dir)` used by server and scorer; agent instructions + setup script extended; scorer extended for new expected fields and scripted question answers.

**Tech Stack:** existing (Python 3.10 venv, mcp 2.3.0, trueforge-sdk 0.188.0, pdfplumber, fpdf2, pytest); TrueForge 0.188.0; model `azure-foundry/deepseek-v4-1-flash-2`.

**Spec:** `docs/superpowers/specs/2026-12-05-claim-auditor-v2-design.md` (+ v1 spec)

## Global Constraints

- Model never produces rupee figures, categories, policy rules or legal deadlines; code does.
- Gated tools (approval by name): `save_extracted_bill, submit_grievance, send_document_request, set_row_category, save_policy_pack, file_bima_bharosa_complaint, file_ombudsman_complaint`.
- Batch agent `claim-auditor-batch` disables every gated tool via `disable_tools`.
- Money ±₹1; legal facts exactly as in spec Constraints (14 days; one month; one year; ₹50,00,000; Rule 14(3), 14(4), 14(5), 17(3)).
- v1 judge path unchanged: 16/16 test set and v1 e2e cases keep passing.
- Commit messages without any AI attribution; line endings LF.

## Review Focus

1. Settlement CSV with a `bill_row` that is text ("Row 3") or blank for claim-level lines → parsed / treated as claim-level, not crash. Test in Task 1.
2. OpenUI strings containing quotes or newlines from bill descriptions → escaped, card still parses. Test in Task 2.
3. `overrides.json` naming a row that no longer exists / invalid category → ignored with flag, not crash. Test in Task 3.
4. Policy pack quote with different whitespace/line-break than PDF text → still verified (normalised); number formats "40,000" vs "40000" vs "₹40,000" all match. Test in Task 5.
5. `insurer_reply.json` dates in DD/MM/YYYY and missing `as_of` → parsed / defaults to today. Test in Task 6.

---

### Task 1: Settlement rebuttal

**Files:** Create `claimaudit/settlement.py`, `claimaudit/pipeline.py`, `tests/test_settlement.py`; modify `claimaudit/report.py`, `claimaudit/server.py` (audit_claim uses pipeline), `claimaudit/score.py` (uses pipeline), `claimaudit/pdfbill.py` (shared table reader).

**Interfaces — Produces:** `load_settlement(case_dir) -> dict | None` (`{"lines":[{"bill_row":int|None,"description","amount","reason","source"}], "amount_paid": float|None, "errors":[flag dicts]}`); `rebut(result, settlement, claim) -> dict` (`{"lines":[{"bill_row","description","insurer","ours","diff","verdict":"agreed"|"over_deducted"|"under_deducted"|"unknown_row"|"unmatched_claim_level","insurer_reason","our_reason","clause","source"}], "not_deducted_by_insurer":[rows], "disputed_total", "flags":[...]}`); `pipeline.run_case(case_dir) -> dict` (engine result + optional `rebuttal`).

- [ ] Tests: c02-style bill + letter agreeing on room/proportionate lines → all agreed, disputed_total 0; letter deducting pharmacy 15000 by ratio (7500) → over_deducted 7500; letter co-pay line vs ours; letter arithmetic off → `LETTER_INCONSISTENT`; `Amount Paid` ≠ claim → `PAID_MISMATCH`; row 99 → `UNKNOWN_ROW`; `bill_row` "Row 3" → 3; blank → claim-level; settlement.pdf round trip equals CSV result.
- [ ] Implement; report gets "Insurer letter — line by line" section; pass; commit.

### Task 2: OpenUI card

**Files:** Create `claimaudit/card.py`, `tests/test_card.py`; modify `server.py` (`audit_claim` returns `card`), `agent/instructions.md`.

**Interfaces — Produces:** `render_card(result: dict) -> str` (fenced ```` ```openui ```` block); `check_openui(src: str) -> list[str]` (errors: missing root, unreferenced variable, unbalanced quotes/brackets).

- [ ] Tests: ok result → contains KPI values formatted ₹, `BarChart(`, `Tabs(`, deductions table; with rebuttal → "Insurer letter" tab with `Tag(` verdicts; stopped → `Callout("error"` and no "Payable"; description containing `"` and newline escaped; `check_openui(render_card(x)) == []` for every test-set case; size < 8000 chars.
- [ ] Implement; instructions: paste `card` verbatim first, then `report`, then explanation; pass; live check in UI (screenshot/visual); commit.

### Task 3: Unknown item → ask_user_question → override

**Files:** Create `claimaudit/overrides.py`, `tests/test_overrides.py`; modify `loader.py`, `pdfbill.py`/server `read_bill_pdf`+`save_extracted_bill`, `server.py` (tools `suggest_categories`, `set_row_category`), `score.py` (scripted answers), instructions, `scripts/build_cases.py` (c17).

**Interfaces — Produces:** `load_overrides(case_dir) -> dict[int,str]`; `apply_overrides(rows, overrides, errors) -> None` (sets category, `category_source="human (overrides.json)"`, drops matching UNCATEGORISED errors; invalid row/category → flag `BAD_OVERRIDE`); `suggest_categories(description) -> list[str]` (4 best by keyword token overlap, deterministic tie-break by CATEGORIES order); tool `set_row_category(case_id, row, category)` gated.

- [ ] Tests: override fixes c14-style CSV and PDF stop → audit ok; bad row/category → BAD_OVERRIDE, still stopped; suggestions for "Misc hospital service" deterministic list of 4; report line cites human override.
- [ ] e2e scorer: on `ask_user_question` (tool.response_required / question event) answer from `expected.answers` else option starting "Stop"; c17 case expects category answer and normal payable.
- [ ] Implement; pass; live e2e c14 (Stop) and c17 (category); commit.

### Task 4: Batch sub-agents + schedule

**Files:** Modify `server.py` (`list_cases` adds `audited`, new read tool `batch_summary(case_ids)` returning table + card), `card.py` (`render_batch_card`), `scripts/setup_agent.py` (`claim-auditor-batch` agent with gated tools in `disable_tools`; `--schedule` creates hourly schedule "Audit all new claims"), `agent/batch_instructions.md`; tests `tests/test_batch.py`.

- [ ] Tests: `audited` false before / true after audit, false again when bill/claim/settlement modified later; batch_summary of 3 cases → rows with verdict/shortfall/action, stopped case shows "needs review"; batch card passes `check_openui`.
- [ ] Live: batch agent on 3 new cases spawns sub-agents (verify `thread.created` events), no approval events; schedule created and `create_run` session completes; commit.

### Task 5: Policy wording PDF → approved rule pack

**Files:** Create `claimaudit/policy_ingest.py`, `scripts/make_policy_pdf.py`, `policies/wordings/*.pdf` (from basic/plus/senior + one messy wording `metro-care.pdf`), `tests/test_policy_ingest.py`; modify `policy.py` (custom dir), `server.py` (`read_policy_pdf(file)`, gated `save_policy_pack(policy_id, pack)`, `list_policy_wordings()`), instructions, `cases/sample-policy-pdf`.

**Interfaces — Produces:** `read_policy_lines(path) -> list[{"page","line","text"}]`; `validate_pack(policy_id, pack, lines) -> list[errors]` (schema = shipped YAML keys; every numeric rule has `quote` + `source`; quote found in normalised PDF text; number present in quote in any format); `save_pack(policy_id, pack) -> Path` (`policies/custom/<id>.yaml`).

- [ ] Tests: correct pack for generated basic wording → no errors; wrong room cap % → error naming rule; quote not in PDF → error; number formats match; id `basic` refused; load_policy finds custom pack; audit with custom pack cites quote text as clause.
- [ ] Live: agent ingests `metro-care.pdf` (sub-agents optional), approval shown, then audits `sample-policy-pdf`; commit.

### Task 6: Escalation ladder

**Files:** Create `claimaudit/escalation.py`, `scripts/mock_insurer.py`, `tests/test_escalation.py`; modify `server.py` (`check_escalation`, gated `file_bima_bharosa_complaint`, `file_ombudsman_complaint`), `card.py` (escalation card: Steps timeline), instructions, `scripts/build_cases.py` (escalation cases).

**Interfaces — Produces:** `check_escalation(case_dir, result) -> dict` (`{"status":"wait"|"bima_bharosa"|"ombudsman"|"resolved"|"not_maintainable"|"late"|"nothing_to_escalate", "routes":[{"name","eligible","reason","rule","deadline"}], "remaining", "flags", "timeline":[steps]}`).

- [ ] Tests (as_of fixed): no reply 10 days → wait (follow-up date = grievance+14); no reply 20 days → Bima Bharosa yes, Ombudsman no (from date); no reply 40 days → Ombudsman yes, deadline grievance+1 month+1 year; rejected → Ombudsman yes, deadline reply+1 year; reply 400 days ago → late (Rule 14(4)); court pending → not_maintainable (14(5)); remaining > 50 lakh → ombudsman ineligible; partial paying full remaining → resolved; accepted with remaining > 1 → partial; DD/MM/YYYY dates; missing as_of → today; grievance ref not in outbox → flag.
- [ ] Gated file tools refuse when ineligible; outbox `outbox/ombudsman/`, `outbox/bima_bharosa/`.
- [ ] Live: grievance → mock_insurer rejected → "Insurer replied for claim X" → card timeline → ombudsman complaint approval; commit.

### Task 7: Rubric, README, scorer, docs, full live run

**Files:** Modify `claimaudit/score.py` (rebuttal/escalation compare), `scripts/build_cases.py` (settlement cases c18–c20, escalation cases c21–c23), `RUBRIC.md` (settlement + escalation hand rules, overrides), `README.md` (features, demo script), `docs/brief.html`, `docs/slides.html` (+PDF), `docs/trueforge-feedback.md`.

- [ ] Hand-compute expected for new cases; `python -m claimaudit.score` all pass; full live e2e over all cases; refresh brief/slides results; commit; push.
