# Claim Auditor v2 — Design

Builds on `2026-12-05-health-claim-auditor-design.md` (v1, shipped: engine, PDF bill intake, MCP server, 16-case test set, 10/10 live e2e on DeepSeek V4.1 Flash). Code freeze 2026-12-16 11:00 IST; the user wants this done, tested live and polished well before then.

## Intent

Make the agent impressive to the judges without endangering the hand-checkable live run (50 of 100 points). Every new feature either strengthens a scoring criterion visibly in the TrueForge session or is pure upside. The rule from v1 stands: **the model never produces a rupee figure or a legal/policy fact; deterministic code does, and the model orchestrates, explains and drafts.**

| Feature | Criterion it targets |
|---|---|
| 1. Settlement-letter rebuttal | Real problem/usefulness (10), live-run impressiveness (20) |
| 2. Visual audit card (OpenUI) | TrueForge depth (20), presentation (10) |
| 3. Deeper TrueForge use: ask_user_question, sub-agents, schedule inbox watcher | TrueForge depth (20), trust & safety (15) |
| 4. Policy-wording PDF → approved rule pack | Usefulness, depth, "wow" |
| 5. Escalation ladder (insurer reply → Bima Bharosa / Ombudsman) | Usefulness, trust & safety |
| 6. TrueForge feedback log → issues/PR | Bonus (+5) |

## Goals

- All five features working end to end in a real TrueForge session on DeepSeek V4.1 Flash, each with deterministic tests and at least one live e2e case.
- The v1 judge path (claim folder + `Audit claim <id>`) keeps working unchanged and keeps its 16/16 + e2e results. New inputs are optional files in the same folder.
- RUBRIC.md extended so judges can also create settlement-letter and insurer-reply cases and compute the answer by hand.

## Non-goals

- Real insurer / IRDAI / ombudsman submission (mock outbox only).
- OCR of scanned letters or policies (text PDFs only).
- Letting judges rely on agent-extracted policy rules for the scored live run (the rubric keeps the 3 shipped policies; policy-PDF ingestion is a demonstrated feature).

## Anti-goals

- A visual card or rebuttal that shows a number the engine didn't compute.
- A policy rule saved without a verified quote from the policy PDF and human approval.
- Legal deadlines or limits stated from model memory.
- Features that make the default run slower or flakier (card generation must be cheap; sub-agents only in batch mode).

## Constraints

- TrueForge 0.188.0 local, model `azure-foundry/deepseek-v4-1-flash-2` (cost-sensitive — user rejected Claude on cost).
- OpenUI: model must emit a fenced ```` ```openui ```` block; positional args; `root = Stack([...])`; every variable referenced; components per `.superpowers/ref/OpenUI.js` (Card, CardHeader, TextContent, Stack, Tabs/TabItem, Accordion/AccordionItem, Table/Col, BarChart/HorizontalBarChart/Series, PieChart, Tag, TagBlock, Callout, TextCallout, Buttons/Button/Action/@ToAssistant, Steps).
- `ask_user_question`: question + 0–5 options; root agent only (sub-agents can't ask). Sub-agents via built-in `create_sub_agent`, one level deep, same MCP tools, approvals still pause.
- Schedules: Hourly/Daily/Weekly, min 1h, each run a new session; approval behaviour in unattended runs undocumented → must be spiked.
- Legal facts (verified 2026-12-05): IRDAI Master Circular on Protection of Policyholders' Interests 2024 (IRDAI/PP&GR/CIR/MISC/117/9/2024) — grievance resolution within 14 days. Insurance Ombudsman Rules 2017 Rule 14(3): complaint after insurer rejects, does not reply within one month, or reply unsatisfactory; within one year; not if court/consumer forum/arbitration pending; Rule 14(4) delay may be condoned. Pecuniary limit ₹50 lakh (Rule 17(3), amended 9 Nov 2023). Bima Bharosa portal: bimabharosa.irdai.gov.in.

## Approaches (decided)

| Decision | Picked | Rejected |
|---|---|---|
| Visual card | Tool generates the OpenUI snippet from engine numbers; model pastes verbatim | Model writes the card (numbers can drift) |
| Settlement letter | Optional `settlement.csv` / `settlement.pdf` table; deterministic per-line comparison | Free-text letter parsed by model (not hand-checkable) |
| Policy PDF | Model drafts rule pack with verbatim quotes; code verifies each quote exists in the PDF and contains the rule's number; schema validation; approval-gated save | Regex parser for our own template (brittle, unimpressive); unverified model extraction (hallucination risk) |
| Unknown bill item | `ask_user_question` with category options → gated `set_row_category` override cited as "set by human" | Plain-text stop only (v1 behaviour stays as fallback) |
| Sub-agents | Batch: "Audit all new claims" → one sub-agent per claim | Splitting one audit across sub-agents (no real benefit) |
| Escalation | Deterministic eligibility engine from `insurer_reply.json` + gated complaint drafts | Model reasoning about deadlines |

## Design

### 1. Settlement-letter rebuttal

**Input (optional, in case folder):** `settlement.csv` with columns `bill_row,description,amount_deducted,reason` (up to 300 rows), or `settlement.pdf` with a table `Bill Row | Description | Deducted | Reason` and a line `Amount Paid: <amount>`. A `bill_row` of `0` (or blank) means a claim-level deduction; its `reason` must contain one of the keywords `co-pay`/`copay`, `sub-limit`/`sublimit`, `sum insured` to be matched; otherwise it's flagged.

**Rules (hand-checkable):**
1. Letter consistency: `bill total − Σ amount_deducted` must equal `insurer_settled_amount` within ₹1, else flag `LETTER_INCONSISTENT` (the letter's own arithmetic is wrong — still rebut lines, and say so).
2. Per row-level line: `ours = our deduction for that bill row` (billed − admissible). `diff = insurer − ours`. `|diff| ≤ 1` → **agreed**; `diff > 1` → **disputed: over-deducted by diff**; `diff < −1` → **insurer deducted less than policy allows** (not disputed, noted honestly).
3. Claim-level lines compared with our co-pay / sub-limit cut / SI-cap cut, same verdicts.
4. Our deductions with no insurer line: listed as "not deducted by insurer" (no action).
5. Insurer line referencing a row not in the bill → flag `UNKNOWN_ROW`.
6. `disputed_total = Σ positive diffs`. The grievance asks for the **net shortfall** (v1 figure) and lists disputed lines with our clause and the insurer's stated reason.

**Tool:** `audit_claim` includes `rebuttal` when a settlement file exists (PDF settlement → parsed deterministically like bills, no separate save step needed since it is read-only evidence). Report gets a "Rebuttal" section; card gets a verdict table.

### 2. Visual audit card

`audit_claim` returns `card` — a ready OpenUI block built by `claimaudit/card.py` from the engine result:
- Header: claim id, policy, verdict callout (success = matches, warning = underpaid, info = overpaid, error = stopped).
- KPI row: Billed · Payable · Insurer paid · Shortfall.
- Chart: billed vs admissible per category (grouped BarChart).
- Tabs: "Deductions" (table: row, item, billed, admissible, reason tag, clause) · "Insurer letter" (rebuttal verdict table with coloured tags; only if settlement present) · "Flags" · "Documents".
- Buttons: `@ToAssistant("Submit the grievance")` / `@ToAssistant("Send the document request")` / `@ToAssistant("Explain the biggest deduction")` as applicable (still approval-gated when acted on).
- Stopped audits: error callout listing flags + no numbers.
Agent instructions: paste `card` verbatim, then the markdown `report` inside nothing else (report stays for traceability), then the plain explanation. Card must stay ≤ ~6 KB to limit tokens; long line tables truncated to deductions only with "full table in report".

### 3. TrueForge depth

- **Unknown item → structured question:** when the audit stops only on `UNCATEGORISED` rows, the agent calls `ask_user_question` per row (≤ 3 rows; more → plain stop) with options = the 4 most plausible categories (ranked by keyword overlap, computed by tool `suggest_categories`) + "Stop — I'll fix the bill". On a category answer → `set_row_category(case_id, row, category)` (approval-gated) writes `overrides.json` `{row, category, set_by: "human", at}`; loader applies overrides; report cites "category set by human (overrides.json)". Rubric: the hard case remains "stops and asks" (safe flag) — choosing a category is the human's call.
- **Batch with sub-agents:** `list_cases` gains `audited` (audit.json present and newer than inputs). Instruction "Audit all new claims" → root lists new cases, spawns one sub-agent per case (max 5) with the standard single-claim instructions, then renders a batch summary card (table: case, verdict, shortfall, action) from a new read tool `batch_summary(case_ids)`.
- **Schedule inbox watcher:** `scripts/setup_agent.py --schedule` creates an hourly schedule "Audit all new claims". Spike first: what a scheduled run does on an approval. If it pauses, the summary says "N actions waiting for your approval in session X". If it can't pause, scheduled runs use a separate agent variant with gated tools disabled (`disable_tools`) so they only audit and report.
- **Approval policy:** document and demo "allow for this session" where the UI offers it; no code.

### 4. Policy wording PDF → rule pack

- Inputs: `policies/wordings/<policy_id>.pdf` (synthetic policy wordings we generate from the YAML packs + one hand-written "messy" wording with different clause numbering/phrasing).
- `read_policy_pdf(policy_file)` → text lines with page/line ids.
- Model drafts a rule pack (same schema as `policies/*.yaml`) where **every numeric rule carries `quote` (verbatim text) and `source` (page/line)**. Option: the root spawns sub-agents per section (room/ICU caps, co-pay, sub-limits, waiting periods, documents) — sub-agent use with real value.
- `save_policy_pack(policy_id, pack)` — approval-gated. Validation: schema/type/range checks; for each rule, `quote` must appear in the PDF text (whitespace-normalised) **and** contain the rule's number (e.g. "1%", "40,000", "24 months"); unknown keys rejected. Fails → returns per-rule errors, nothing saved. Saved to `policies/custom/<policy_id>.yaml` with quotes kept as clause text, so audits cite the real wording.
- `load_policy` checks `policies/` then `policies/custom/`.
- Test: extraction of each generated wording, by a deterministic test that feeds a correct pack and several corrupted packs (wrong number, quote not in PDF, missing field) to `save_policy_pack` validation; plus one live e2e run.

### 5. Escalation ladder

- Input: `insurer_reply.json` in the case folder: `grievance_reference, grievance_date, reply_date (or null), decision (rejected|partial|accepted|none), amount_paid_on_grievance, court_case_pending (bool), as_of (date the check is made; defaults to today; tests set it)`.
- `check_escalation(case_id)` deterministic rules (each output line cites its rule):
  - `accepted` and remaining dispute ≤ ₹1 → resolved, no action.
  - `none` and `as_of − grievance_date < 14 days` → wait; insurer still within IRDAI 14-day TAT; follow-up date.
  - `none` and 14 ≤ days < one month → Bima Bharosa complaint eligible; Ombudsman from `grievance_date + 1 month`.
  - (`none` and ≥ one month) or `rejected` or `partial` → Ombudsman eligible if: within 1 year of reply (or of grievance_date + 1 month if no reply), remaining dispute ≤ ₹50,00,000, no court case pending. Also Bima Bharosa.
  - Outside 1 year → `LATE` flag, condonation possible under Rule 14(4) — human review, no auto-draft.
  - Court case pending → not maintainable (Rule 14(5)), no action.
  - Remaining dispute = v1 shortfall − amount_paid_on_grievance.
- Gated tools: `file_bima_bharosa_complaint(case_id, text)`, `file_ombudsman_complaint(case_id, text)` → mock outbox, refuse when `check_escalation` says not eligible. Ombudsman draft follows Annexure VI-A headings.
- `scripts/mock_insurer.py <case_id> --decision rejected|partial|none --days N` writes `insurer_reply.json` for demos.

### 6. TrueForge feedback

`docs/trueforge-feedback.md` — running log (bug/improvement, repro, suggested fix). Best 1–3 become upstream issues or a docs PR (user decides before anything is posted publicly).

## Testing

- Unit tests per feature (engine-level, deterministic, RED→GREEN).
- New hand-computed test cases in `tests/cases/` (settlement agreed/disputed/inconsistent, insurer-reply branches, override case); scorer extended to compare `rebuttal` and `escalation` outputs.
- Live e2e on DeepSeek for: card rendering (manual screenshot check in TrueForge UI), settlement rebuttal, unknown-item question flow, batch sub-agents, policy-PDF ingestion, escalation. e2e scorer learns to answer `ask_user_question` (scripted answer) like it auto-approves.
- Card validity: a parser-level check that every OpenUI variable is referenced and `root` exists; plus a visual check in the browser.

## Left to the builder

Exact card layout/colours, settlement PDF generator details, wording of synthetic policy PDFs, suggest_categories ranking details, mock-insurer CLI flags, file/module split.

## Decisions from builder check (builder calls)

1. **Unknown item question covers CSV and PDF.** For PDFs the question happens at extraction: if `read_bill_pdf` problems are *only* `UNCATEGORISED` (≤ 3 rows), the agent asks; `set_row_category` writes `overrides.json` keyed by bill row position; `read_bill_pdf`, `save_extracted_bill` and the loader all apply overrides before validation. The e2e scorer answers questions from a per-case script in `expected.json` (`"answers": {"<substring of question>": "<option>"}`); default answer is the option starting with "Stop". c14 keeps answering "Stop" (expected stays `stopped`). A new case c17 answers with a category and expects a normal result.
2. **Paid amount:** `claim.json:insurer_settled_amount` is authoritative. If the settlement letter's `Amount Paid` differs by > ₹1 → non-stop flag `PAID_MISMATCH` (shown in rebuttal), letter lines still rebutted.
3. **Batch mode takes no gated actions.** It runs on a separate saved agent `claim-auditor-batch` whose MCP config disables the gated tools (`disable_tools`), so sub-agents and scheduled runs can only audit — enforced by TrueForge, not by prompt. The batch card lists each case's verdict and recommended action with a button text like "Open case X in claim-auditor"; actions happen in the normal agent with approval. The hourly schedule uses this batch agent.
4. **Escalation edge cases:** `remaining = audit shortfall − amount_paid_on_grievance`. If audit status is not ok or audit shortfall ≤ ₹1 → `NOTHING_TO_ESCALATE`. If `remaining ≤ ₹1` → resolved, regardless of decision. `accepted` with `remaining > ₹1` → treated as `partial`. `grievance_reference` is cited; if no matching file exists in `outbox/insurer/` → non-blocking flag `GRIEVANCE_NOT_IN_OUTBOX`.
5. **Ingested policies get a new id** (e.g. `plus-wording`); `save_policy_pack` refuses ids that collide with shipped packs (`basic`, `plus`, `senior`) and ids already in `policies/custom/` unless the pack is identical. Demo case `cases/sample-policy-pdf` uses the new id after ingestion.
6. **Settlement file does not change `recommended_action`** (still driven by net shortfall and documents). Scorer additionally compares, when present in `expected.json`: per-line verdicts (`rebuttal.lines[].verdict`), `disputed_total` (±₹1) and rebuttal flags; and for escalation: route list and eligibility flags.
