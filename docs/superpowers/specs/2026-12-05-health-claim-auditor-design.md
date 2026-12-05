# Health Claim Auditor — Design

Forge-a-thon finale entry (TrueForge, code freeze 2026-12-16 11:00 IST). Brief: `Finale_ Forge-a-thon Finale Problem Statement and Judging (1).pdf`.

## Intent

**User:** an Indian health-insurance policyholder (or their family / a TPA desk helper) whose reimbursement claim was settled for less than the hospital bill.

**Job:** "The bill was ₹2.4L, the insurer paid ₹1.6L — was that right, and if not, what do I do?" The agent audits the claim against the policy wording line by line, recomputes what the insurer *should* have paid, lists missing documents, and drafts a grievance / document request that is only sent after a human approves it in TrueForge.

**Why this:** real, widespread pain (room-rent proportionate deduction and non-payable items confuse almost everyone), rarely picked at hackathons, and the correct answer is a fixed rule a judge can apply by hand — which is what ~50% of the score depends on.

## Goals

- Meet all five must-haves of the brief:
  1. Agent loop runs in a TrueForge session; the session (turns, tool calls, approvals) is shown in the TrueForge UI.
  2. Tools exposed through an MCP server read data and take actions.
  3. Every consequential action (sending a grievance, sending a document request, writing an extracted bill to disk) waits for TrueForge tool approval.
  4. Every figure in the output cites its source: `bill.csv row N` (or `bill.pdf p.X line Y`) and policy clause ID.
  5. Works on unseen, judge-created inputs via a clear rubric.
- Deterministic, reproducible numbers (Approach A).
- Optional PDF bill intake (Approach C).
- All submission items: public repo tagged `finale`, README ≤10 setup commands, `.env.example`, input card + 3 samples, ≥10 test cases with one scoring command, test-case rubric, 1-page brief PDF, ≤6-slide PDF.

## Non-goals

- Real insurer/TPA integration (actions go to a mock outbox).
- OCR of scanned/photographed bills (text-based PDFs only).
- Cashless pre-authorisation, multi-policy coordination, legal advice.
- A custom web UI — the TrueForge chat UI is the product surface.

## Anti-goals (failure even if it "works")

- The model computing or inventing any rupee figure.
- Any figure in the report without a source reference.
- Anything sent/written without a human approving it.
- Guessing on bad input instead of stopping and flagging.

## Constraints

- Only synthetic data; synthetic insurer/policy names (no impersonation of real insurers). IRDAI rules (public) may be referenced.
- Every model call goes through TrueForge (models configured in TrueForge Settings → Models with the TrueFoundry credits). USD 50 budget.
- TrueForge facts (from docs): local mode `npx @truefoundry/trueforge@latest` on `localhost:8790`; MCP servers must be remote HTTP, registered in UI (Settings → Connectors → Add MCP Server); `require_approval_for_tools` only gates annotated tools by default, so gated tools are listed **by name**; agents can be created via SDK (`trueforge-sdk`, `agents.create` with manifest).
- No keys committed. Windows dev machine; demo on own laptop.

## Approaches

| | Approach | Trade-off |
|---|---|---|
| **A (picked)** | Deterministic rules engine inside the MCP server does all maths; model orchestrates, explains, drafts, stops on bad data. | Reliable accuracy, free tracing, cheap model, tests run without credits. Input must be structured. |
| B | Model reads PDFs and reasons out the numbers. | Flashy, but non-deterministic numbers — risks accuracy and live-run points. Rejected. |
| **C (added on top of A)** | PDF bill → model structures rows → engine validates → human approves → becomes `bill.csv`. Engine still does all maths. | Real-world feel; extra failure point, so it is optional and gated by a total-match check. |

User picked **A + C**.

## Architecture

```
TrueForge (local, npx)  ── chat UI shows session, tool calls, approvals
   │  agent "claim-auditor" (created by scripts/setup_agent.py)
   │  model via TrueForge model config (cheap model, e.g. gpt-4o-mini class)
   ▼
MCP server (Python, FastMCP, streamable HTTP, http://localhost:8000/mcp)
   ├── engine/  deterministic rules engine (pure Python, unit-testable)
   ├── policies/*.yaml  policy rule packs with clause IDs
   ├── cases/<case_id>/  inputs (bill.csv | bill.pdf, claim.json, docs list)
   └── outbox/  mock insurer portal + mock email (JSON files)
```

### Input (one claim = one folder `cases/<case_id>/`)

- `claim.json`: `claim_id, policy_id, patient_age, sum_insured, sum_insured_remaining, policy_start_date, admission_date, discharge_date, room_days, icu_days, procedure (enum from policy or "other"), is_pre_existing (bool), bill_total_stated, insurer_settled_amount, documents_submitted [list from enum]`.
- `bill.csv`: columns `row, date, category, description, qty, rate, amount`. `category` from fixed enum: `room_rent, icu_rent, nursing, doctor_fee, surgeon_fee, ot_charges, pharmacy, consumables, implants, diagnostics, non_payable, other_medical`. Up to 300 rows.
- or `bill.pdf` (text PDF) instead of `bill.csv` → path C.
- Policies: `policies/<policy_id>.yaml`, 3 synthetic policies shipped (e.g. basic with 1%-of-SI room cap + 10% co-pay; plus plan with no room cap but sub-limits; senior plan with 20% co-pay for age ≥ 60). Each rule has a clause ID like `P-BASIC §4.2`.

### Calculation rules (hand-computable, same order every time)

1. **Validate** (stop conditions → no payable computed, flagged for human): missing required field in any row or claim.json; unknown policy or category; sum of `amount` ≠ `bill_total_stated` by > ₹1; `qty × rate` ≠ `amount` by > ₹1.
2. **Duplicates:** rows with same date+description+amount → first counted, rest excluded with flag `DUPLICATE` (listed).
3. **Date window:** rows outside [admission − pre-hosp days, discharge + post-hosp days] from policy → excluded, flag `OUT_OF_WINDOW`.
4. **Waiting periods:** admission within initial waiting period, or `is_pre_existing` within PED waiting period, or procedure within its specific waiting period → whole claim payable ₹0, flag `WAITING_PERIOD` (no grievance — insurer is right).
5. **Non-payable:** `non_payable` rows → ₹0 (IRDAI list I reference).
6. **Room rent cap:** `cap/day` from policy. `actual/day = room_rent total / room_days`. Room admissible = `min(actual/day, cap) × room_days`. ICU same with ICU cap, no proportionate effect.
7. **Proportionate deduction:** `ratio = min(1, cap / actual/day)`. Applied to `nursing, doctor_fee, surgeon_fee, ot_charges, other_medical`. **Not** applied to `pharmacy, consumables, implants, diagnostics` (per IRDAI 2020 guideline).
8. **Sub-limit:** if procedure has a sub-limit, admissible total = min(total, sub-limit).
9. **Co-pay:** `payable = admissible × (1 − copay%)` where co-pay depends on policy/age.
10. **Sum insured cap:** `payable = min(payable, sum_insured_remaining)`.
11. **Compare:** `shortfall = payable − insurer_settled_amount`. Shortfall > ₹1 → grievance recommended. Negative → flag `OVERPAID` (warn, no grievance).
12. **Documents:** required docs (policy) − submitted → missing list. Missing docs → document request instead of / before grievance.

All money rounded to 2 decimals at the end of each line; totals within ₹1 count as correct.

### MCP tools

| Tool | Kind | Approval |
|---|---|---|
| `list_cases()` | read | no |
| `get_claim(case_id)` | read: claim.json + bill rows with row refs | no |
| `get_policy(policy_id)` | read: rules with clause IDs | no |
| `audit_claim(case_id)` | read: runs engine, returns line-by-line table, summary, flags, sources | no |
| `check_documents(case_id)` | read | no |
| `read_bill_pdf(case_id)` | read: PDF text with page/line numbers (path C) | no |
| `save_extracted_bill(case_id, rows)` | write: validates rows (enum, qty×rate, total vs PDF total) and writes `bill.csv` with `source` column | **yes** |
| `submit_grievance(case_id, text)` | action: writes to `outbox/insurer/` (mock portal), returns reference no. | **yes** |
| `send_document_request(case_id, to, text)` | action: writes to `outbox/email/` (mock) | **yes** |

Gated tools listed by name in `require_approval_for_tools` and annotated `destructiveHint`.

### Agent behaviour (instructions)

Fixed instruction for every case: *"Audit claim `<case_id>`."* Agent: get claim → (if PDF: read, structure, save with approval) → audit → check documents → present report → if stop flags: explain and ask, do nothing else → else draft grievance or document request → call gated tool (human approves/denies) → confirm reference. Never states a number not returned by a tool.

### Output (in chat)

1. Verdict line (e.g. "Insurer underpaid by ₹31,240.00").
2. Summary table: billed, admissible, co-pay, payable, insurer paid, shortfall — each with source.
3. Line table: row ref, item, billed, admissible, deduction, reason, clause.
4. Flags (duplicates, out-of-window, waiting period, overpaid, validation stops).
5. Missing documents.
6. Proposed action → approval.

The engine also writes `cases/<case_id>/audit.json` for the test scorer.

## Test set & rubric

- `tests/cases/` ≥ 12 cases each with `expected.json` (payable, shortfall, flags, missing docs). Covers: normal, room-rent proportionate, sub-limit, co-pay senior, SI cap, duplicate, total mismatch (stop), out-of-window, waiting period, overpaid, missing docs, PDF bill.
- One command: `python -m claimaudit.score` → runs engine on all cases, prints per-case pass/fail and score. `--e2e` flag runs selected cases through a real TrueForge session via SDK (auto-approves) to prove the agent path.
- `RUBRIC.md`: input format and limits, how to make a case (copy a sample, edit rows/amounts/dates/docs), hand calculation (the 12 steps above with a worked example), correctness (totals within ₹1, every flagged row listed, missing docs listed, stop cases must stop), ≥3 hard cases with expected behaviour (duplicate, total mismatch, waiting period, overpaid, missing docs).
- 3 sample inputs in `samples/` (normal, room-rent hit, hard case).

## Other deliverables

- README: input card paragraph, ≤10 setup commands (python env, install, run MCP server, `npx` TrueForge, register connector + model in UI, `setup_agent.py`), demo instruction.
- `.env.example` (TrueForge URL/token, model name, MCP port; no keys).
- 1-page brief PDF + ≤6 slides PDF (generated from HTML/markdown near the end).
- Bonus (+5): a small upstream contribution to TrueForge (e.g. docs/example for gating unannotated tools, or issue #507) — if time allows.
- Git repo from day one so commit history shows build-window work; tag `finale` at freeze.

## Decisions from builder check

- **Judges' inputs (user decision):** judges may give **either** `bill.csv` **or** a text `bill.pdf`, always with `claim.json`. PDF path is therefore first-class and hardened:
  - **Category is never decided by the model.** The engine assigns category deterministically from `policies/categories.yaml` (keyword → category table, published verbatim in the rubric). If a `category` column/field is present in the bill it wins; otherwise the keyword table; no match → row flagged `UNCATEGORISED` and the run **stops and asks** the human (safe flag).
  - **Extraction is deterministic first:** `read_bill_pdf` parses the table with pdfplumber (rubric defines the PDF layout: one table with Date | Description | Qty | Rate | Amount, optional Category, plus a "Total" line). The model only structures rows when table parsing fails, and its rows must pass the same checks.
  - **Checks before saving:** each row `qty × rate = amount` (±₹1); sum of rows = PDF "Total" (±₹1); row count shown. Any failure → stop and flag, no audit.
  - `save_extracted_bill` is approval-gated; the approval shows rows with assigned categories so the human sees the mapping before it counts.
  - Each saved row carries `source = bill.pdf p.X line Y`, which the report cites.
  - Test set includes ≥3 PDF cases (clean, keyword-mapped without category column, unmappable description → stop).
- **Policies:** judges pick one of the 3 shipped `policy_id`s; policy values are documented in the rubric. Policy YAML is not judge input. *(builder call)*
- **Missing documents + shortfall:** one run does both in order — `send_document_request` (gated) first, then the grievance is drafted and shown but marked "submit after documents arrive"; it is not submitted in that run. Expected action recorded in `expected.json` as `document_request`. *(builder call)*
- **Waiting period + insurer paid > ₹0:** flags are `WAITING_PERIOD` and `OVERPAID`; no action proposed. *(builder call)*
- **Pre/post-hospitalisation rows:** treated exactly like in-stay rows — category rules decide proportionate deduction, and the procedure sub-limit applies to the whole claim total. *(builder call; policy clause states it)*
- **Localhost MCP:** TrueForge blocks private/loopback MCP URLs by default (SSRF guard, PR #759). Start TrueForge with the allow-list env var (`OUTBOUND_URL_ALLOWED_HOSTS='["localhost"]'` per community guide; verify exact name against the installed version's `.env.example`), pin the TrueForge version in README. Fallback: ngrok tunnel. Everything runs on the laptop; only model calls need internet.
- **SDK approvals:** confirmed — `create_turn_events` with `user.tool_approval` allows `--e2e` auto-approve.

## Left to the builder

Exact policy numbers, sample data contents, Python libraries (FastMCP, pdfplumber, pyyaml expected), file layout inside the package, report formatting details, which cheap model is default (must be listed in brief).
