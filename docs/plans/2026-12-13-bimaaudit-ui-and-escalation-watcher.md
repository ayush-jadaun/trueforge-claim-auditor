# BimaAudit UI (design build, path A) + Escalation watcher

Date: 13 Dec 2026 · Code freeze: **16 Dec 2026, 11:00 IST** · Owner decision: path A ("your design + TrueForge's API kit").

Two workstreams run in parallel. They only meet at the **API contract** in section 3, so neither waits for the other.

| Stream | Owns (may edit) | Must not edit |
|---|---|---|
| **B: backend** (watcher + launcher API) | `claimaudit/`, `scripts/`, `agent/`, `tests/`, `README.md` (new sections only) | `ui/`, `web/` |
| **F: frontend** (new app `ui/`) | `ui/` only | everything else |

The old Next.js page in `web/` stays as it is: it is the **fallback** for the live run until `ui/` is proven.

---

## 1. Goals

1. **Escalation watcher** (horizontal). Add a third TrueForge agent, `claim-escalation-watcher`, on an **active daily schedule**. It finds grievances that are overdue (14 days for Bima Bharosa, one month for the Ombudsman, by the engine's rules), drafts the complaint and calls the gated filing tool. TrueForge then **pauses the unattended run for human approval**.
   Demo: Escalations page → "Run watcher now" → the run shows up in Approvals as "waiting for you".
2. **BimaAudit web app** (vertical). Build the user's design (`docs/design/bimaaudit/*.dc.html`) in **React 19 + Vite**, talking to TrueForge through **`@truefoundry/trueforge-sdk`** (the JS API kit, no ready-made UI). Approvals, deny-with-reason, follow-up chat, schedules and the session list all go through TrueForge's API, and are shown in our own design's cards (no JSON).

## 2. Non-negotiable rules (both streams)

- **No rupee figure is invented in the UI or by the model.** Every ₹ shown comes from the engine (`audit.json`, `/api/...`). The UI only formats numbers. Totals across claims come from the backend (`/api/overview`).
- Text from case files is untrusted data: render it as text, never as HTML (no `dangerouslySetInnerHTML`).
- Nothing is sent without approval: the gated tools stay gated (`GATED` + `@write`/`@destructive`).
- Keep the existing test suite green: `.venv/Scripts/python -m pytest -q` (253 passed before this work). Add tests for all new backend code.
- Do **not** commit, push or run `scripts/reset_demo.py`. Do not delete anything in `cases/` or `outbox/`. The user reviews and commits.
- No AI or Claude attribution anywhere in the repo (see `AGENTS.md`).
- Windows + Git Bash/PowerShell. The Python venv is at `.venv/` (`.venv/Scripts/python`).

---

## 3. API contract (the only coupling between B and F)

Base: the launcher on `http://127.0.0.1:8765`. The Vite dev server proxies `/api` there. All responses are JSON. Every POST needs `Content-Type: application/json`. The Origin check must allow `http://localhost:5173`, `http://127.0.0.1:5173`, `http://localhost:4173` and `http://127.0.0.1:4173` (B adds these).

### Existing (unchanged)
- `GET /api/health` → `{ok}`
- `GET /api/config` → `{models:[{slot,name,label}], trueforge_url, watchdog_seconds}`
- `GET /api/cases` → `[{case_id, bill, audited}]`
- `POST /api/runs {case_id, instruction}` → run object (starts a TrueForge session with model fallback)
- `GET /api/runs`, `GET /api/runs/{run_id}`, `POST /api/runs/{run_id}/retry`
  run = `{run_id, case_id, state: queued|running|waiting_approval|waiting_answer|done|failed, step, events:[{t,text}], notices, attempts:[{slot,model,session_id,outcome,detail,seconds,session_url}], model, model_label, slot, attempt, session_id, session_url, tokens_in, tokens_out, result_line, error, elapsed}`
- `GET /api/result/{case_id}` → `{case_id, audit (audit.json or null), mtime, audited, actions:[{kind, reference, at, text}]}`

### New, built by B
1. **`GET /api/result/{case_id}`** gains **`plain`** (null when there is no audit). It is built deterministically in `claimaudit/plain.py` from the audit result. No model is involved.
   ```json
   {
     "verdict": "underpaid|paid_correctly|overpaid|stopped|missing_documents|human_review|estimate",
     "headline": "The insurer underpaid you by ₹6,750.",
     "summary": "Three of their four cuts follow your policy. The fourth doesn't: they halved your medicines because your room cost more than your limit, and that's not allowed.",
     "money": {"billed": 78000, "allows": 44100, "paid": 37350, "owed": 6750},
     "cuts": [{"key": "pharmacy_proportionate", "label": "Medicines halved — not allowed", "verdict": "too_much|correct|under|info",
               "amount": 7500, "rows": [5], "clause": "BASIC §4.3 …", "why": "plain sentence", "rule": "REG-NO-PROP-NON-AME"}],
     "problems": [{"label": "plain words", "source": "bill.csv row 3", "fix": "what to do"}],
     "next": [{"id": "grievance", "label": "Ask the insurer for the ₹6,750", "sub": "I'll draft a grievance. You read it before anything is sent.",
               "recommended": true, "instruction": "Draft and submit the grievance for claim sample-settlement-pdf"}],
     "policy": {"id": "basic", "name": "Synthetic Shield Basic", "insurer": "DemoCare Insurance Co."},
     "facts": {"days": 4, "rows": 7, "files": ["bill.csv", "settlement.pdf"]}
   }
   ```
   Cuts group the line table by reason: room-rent cap, proportionate deduction on associated charges, each over-deducted settlement line, non-payables, co-pay, sub-limit, waiting periods. `verdict` is `too_much` when the insurer cut more than the policy allows, and `correct` when the insurer's cut matches. Labels are short plain English, with no flag codes; the flag code goes in `rule`. Unit-test it on `sample-settlement-pdf`, `sample-normal`, `sample-missing-docs`, `sample-trap-policy`, `sample-estimate`, a stopped edge case, `c18`, `c19` and `c28`.
2. **`GET /api/overview`** → `{claims_total, audited, underpaid_count, owed_total, open_grievances, next_deadline: {case_id, date, days_left, what} | null}`. Engine figures only.
3. **`GET /api/claims`** → one row per case for the Claims list and Board: `{case_id, claim_id, policy_name, bill, audited, verdict, billed, allows, paid, owed, status_label, stage: new|audited|waiting_for_you|with_insurer|resolved, updated_at, grievance: {reference, filed_at, days_left} | null}`. `waiting_for_you` is set when a launcher run for the case is in `waiting_approval` or `waiting_answer`.
4. **`GET /api/grievances`** → the same data as the new MCP tool `list_open_grievances` (section 4): `{as_of, items:[{case_id, reference, filed_at, age_days, reply: {decision, reply_date, paid} | null, status: wait|bima_bharosa|ombudsman|late|resolved|not_maintainable|nothing_to_escalate, days_left_in_window, follow_up_date, amount_in_dispute, routes:[{name, eligible, reason, rule, from?, deadline?}], filed: {bima_bharosa: ref|null, ombudsman: ref|null}, due: bool}]}`. `due` = an eligible route that has not been filed yet.
5. **`POST /api/cases/{case_id}/insurer-reply {decision: rejected|partial|accepted|none, reply_date?: YYYY-MM-DD, paid?: number, days_ago?: int}`** → writes `cases/<id>/insurer_reply.json` with the same shape as `scripts/mock_insurer.py` (move the shared logic into `claimaudit/escalation.py`, which both call). Validate strictly and return `{ok, reply, escalation}`. This is the design's "Add insurer's reply" button.
6. **`POST /api/verify {case_id, text, kind}`** → `textcheck` result (the same as the `verify_text` tool), plus `{figures_total, figures_ok}` for the "6 of 6 figures match" badge.
7. **`GET /api/policy/{policy_id}`** → `{id, name, insurer, clauses:[{section, number, title, text}], wording_pdf: "/api/policy/{id}/pdf" | null, regulator_check: [...]}` (from `get_policy`/`scan_policy` + YAML). **`GET /api/policy/{id}/pdf`** streams `policies/wordings/<id>.pdf` (`application/pdf`). Path-traversal safe.
8. **TrueForge fallbacks** (the browser uses the JS SDK first; these exist so the demo never depends on browser SDK quirks). All use the Python `trueforge_sdk` that is already installed:
   - `GET /api/sessions/{sid}/pending` → `[{turn_id, thread_id, tool_call_id, tool_name, arguments (parsed JSON), created_at}]` (approvals that are still open)
   - `POST /api/sessions/{sid}/approval {turn_id, thread_id, tool_call_id, allow: bool, reason?: string}` → sends `user.tool_approval` via `sessions.create_turn_events`
   - `POST /api/sessions/{sid}/messages {text}` → a new user turn on the same session (max 300 characters)
   - `GET /api/sessions?limit=20` → recent sessions `{id, title, created_at, status, metadata}` (sidebar "Recent", Approvals inbox)
   - `GET /api/schedules` → `[{id, name, agent, cron, status, last_run: {...} | null}]`. `POST /api/schedules/{name}/run` → "Run now" (`schedules.create_run`). `GET /api/schedules/{name}/runs`
   - `sid` must match `[A-Za-z0-9_-]{1,80}` and schedule names `[a-z0-9-]{1,64}`.
9. **`GET /api/approvals`** → every open approval across recent sessions (launcher runs + schedule runs), each with `case_id` (from session metadata or the tool args), `tool_name`, `kind_label` ("Grievance to insurer", "Email to hospital", "Bima Bharosa complaint", "Ombudsman complaint", "Save extracted bill", …), `arguments`, `session_id`, `turn_id`, `thread_id`, `tool_call_id` and `created_at`. This feeds the Approvals inbox and the sidebar badge.

## 4. Stream B: escalation watcher and launcher API

1. **`list_open_grievances`** (READ MCP tool + `escalation.open_grievances(cases_dir, outbox_dir, today)`): scan `outbox/insurer/GRV-<case>-<ts>.json`, take the latest grievance per case, read the reply (or the no-reply fallback, item 2), run `check_escalation` and mark `due`. Also report which escalations were already filed (from `outbox/bima_bharosa`, `outbox/ombudsman` and `index.json`).
2. **No reply recorded = no reply.** When `insurer_reply.json` is missing but a grievance for the case is in the outbox, `check_escalation` treats it as `decision: none` with `grievance_date` = the date in the grievance reference timestamp and `as_of` = today. So a 14-day silence becomes eligible for Bima Bharosa without anyone writing a file. When there is no grievance either, keep `no_reply_file`. Update the affected tests on purpose and say so in the summary.
3. **Agent `claim-escalation-watcher`** (`agent/escalation_instructions.md`):
   - Steps: call `list_open_grievances` → if nothing is `due`, reply "No escalations due." and stop → for each due case (at most 3 per run): call `check_escalation(case_id)`, draft the complaint as its `next_steps` say, check it with `verify_text(case_id, text, "complaint")` (at most 2 redrafts), then call `file_bima_bharosa_complaint` or `file_ombudsman_complaint` (gated, so the run pauses for approval). Deny with a reason → redraft once. Deny without a reason → skip that case.
   - Final message: one line per case, plus `Watcher result: <n> due | <m> filed | <k> waiting`.
   - Spec: `mcp_servers=[McpServer(enable_tools=[list_open_grievances, check_escalation, get_claim, audit_claim, verify_text, file_bima_bharosa_complaint, file_ombudsman_complaint], require_approval_for_tools=GATED+GATE_SELECTORS, preload=True)]`. Explicitly disable `submit_grievance`, `send_document_request`, `save_extracted_bill`, `set_row_category` and `save_policy_pack`. `iteration_limit` 40.
4. **`scripts/setup_agent.py`**: upsert the watcher agent. With `--schedule`, also create or update the schedule `claim-escalation-watcher` (cron `0 9 * * *`, `Asia/Kolkata`, task "Check open grievances and escalate overdue ones", **status `active`**). The existing `claim-inbox-watcher` stays paused. Add tests in `tests/test_setup_agent.py`.
5. Launcher endpoints from section 3. Keep `claimaudit/launcher.py` readable: put the new handlers in `claimaudit/webapi.py` if that's cleaner, and route to them from `Handler`.
6. `scripts/demo_setup.py --ping`: also report whether the watcher agent and schedule exist (WARN, not NO-GO).
7. Tests: `open_grievances` (wait, 14-day, one-month, filed-already, resolved, no-grievance), the fallback in item 2, `plain.py`, every new endpoint (use the `Handler` with a fake TrueForge client, as `tests/test_launcher.py` does), input validation and the origin check.
8. README: a short "Escalation watcher" and "BimaAudit web app (ui/)" section with the run commands.

Verification: `.venv/Scripts/python -m pytest -q` green, `python scripts/redteam.py` still 1000/1000. If TrueForge is running on 8790, run `scripts/setup_agent.py --schedule` once to register the watcher, and confirm it with `schedules.list()`. **Never trigger a watcher run and never approve anything.**

## 5. Stream F: the `ui/` app

**Stack:** Vite + React 19 + react-router-dom 7 + `@truefoundry/trueforge-sdk` (0.189.x; the server is 0.188.0, so check compatibility in the spike). Plain CSS with design tokens: no Tailwind, no UI kit. Fonts: Geist and Geist Mono. Port 5173. `vite.config` proxies `/api` → `http://127.0.0.1:8765` and `/tf` → `http://localhost:8790` (rewriting the `/tf` prefix), so the browser stays same-origin and CORS never matters.

**Spike first (stop and report if it fails):** in the browser, can `TrueForgeClient({baseUrl: location.origin + '/tf'})` list sessions, stream (or poll) a session's turn events, and send `user.tool_approval` to a session that the launcher created? Write a `src/tf/` adapter with one interface (`listSessions`, `followSession`, `pendingApprovals`, `approve`, `deny`, `sendMessage`, `listSchedules`, `runSchedule`) and two implementations: `sdk` (the JS SDK, the default) and `launcher` (the `/api/sessions...` fallbacks from section 3.8). The adapter switches automatically if the SDK path fails, and `?tf=launcher` forces the fallback.

**Faithful to the design.** For every screen, read the matching `docs/design/bimaaudit/*.dc.html` and reproduce its layout, spacing, colours, type, radii, borders, copy tone, and icons and logo SVG exactly. Replace the mock data and `DCLogic` state with live data. `Sidebar.dc.html` is the shared shell. `Main.dc.html` holds the brand tokens. Translate the inline styles into components and CSS classes. Don't invent a new look.

Screens, in priority order (P0 must be demo-ready; P1 should be; P2 if time allows):

| P | Route | Design file | Live data |
|---|---|---|---|
| P0 | `/` and `/chat/:runId` | Web-Assistant | Claim picker chip + composer → `POST /api/runs` (first message) → poll the run. Stream the session's turn events through the adapter: the "Checked N rows …" steps disclosure comes from tool calls. The plain answer, money strip and cuts list come from `plain` (`/api/result`). The choice buttons come from `plain.next`; clicking one sends its `instruction` as a follow-up message. When a gated tool is pending, render the **letter approval card** (text from the tool arguments, figure badges from `POST /api/verify`) with **Approve & send / Edit / Don't send**. Don't send opens a reason box → deny with reason (the agent redrafts). Edit → deny with reason "Use exactly this text: …" (keep it under 300 characters, otherwise use a plain "please redraft" reason). Right rail: claim tracker (progress, to-do, money, files). Follow-up chips send messages. |
| P0 | `/approvals` and `/approvals/:id` | Web-Approval | `GET /api/approvals` (or the adapter) inbox list + the selected letter in full, with the same three actions. Shows scheduled watcher runs too. |
| P0 | `/claims/:caseId` | Web-Claim | Why it was cut, line by line: `audit.lines`, `settlement.lines` and `plain.cuts`, with clause links to the Policy viewer. |
| P0 | `/escalations` | Web-Escalations | `GET /api/grievances` ladder per case (day X of 14, next door, deadlines), the "Add insurer's reply" form → `POST /api/cases/{id}/insurer-reply`, and a **Watcher card**: schedule status and last runs + "Run watcher now" → adapter `runSchedule('claim-escalation-watcher')` → link to the run/approval. |
| P1 | `/claims` | Web-Claims | `GET /api/claims` table, filters (All / Underpaid / Needs me / Not audited), a Run button per row → start a run and jump to the chat. |
| P1 | `/board` | Web-Board | Same data in columns by `stage`. |
| P1 | `/batch` | Web-Batch | "Audit all new claims" → `runSchedule('claim-inbox-watcher')` or start a `claim-auditor-batch` session through the adapter. Shows the last run's results from `/api/claims`. |
| P1 | `/policy/:policyId` | Web-Policy | `GET /api/policy/{id}`: reader with table of contents, "used in claim X" highlights from `plain.cuts`, Original PDF tab (iframe on the pdf endpoint). |
| P1 | `/overview` | Web-Dashboard | `/api/overview` + `/api/approvals` + the latest run's live steps. |
| P1 | `/settings` | Web-Settings | `/api/config` connection status (ping `/api/health` and `/tf`) and the model chain (read-only; changing models stays in `.env`). Light/dark/system theme in localStorage. |
| P2 | `/welcome` | Web-Landing | Static marketing page. |

Sidebar: New chat, a Search box (client-side filter over claims), the main nav and manage nav exactly as in `Sidebar.dc.html` (badge counts from `/api/approvals` and `/api/claims`), and "Recent" (the adapter's `listSessions`, titled by case).

**States:** a loading skeleton; an empty state for every list; "Can't reach the launcher on 127.0.0.1:8765. Start it with `python -m claimaudit.server`" when `/api/health` fails; "TrueForge isn't reachable on :8790" when `/tf` fails (chat is read-only then); model-switch notices from `run.notices` shown as a slim banner ("Model 1 failed, switched to Model 2").

**Footer copy kept from the design:** "Every ₹ figure comes from the rules engine, not the AI. Nothing is sent without your OK."

Verification: `npm run build` passes with no errors; `npm run lint` (if configured) passes; small `vitest` tests for the formatting helpers and the adapter's fallback switch. Start `npm run dev` with the backend running: every P0 route renders real data for `sample-settlement-pdf` and `sample-normal`, with no console errors. Do not approve real tool calls while testing.

## 6. Order and hand-off

1. B and F start together. F builds against the contract and can stub `/api` responses (a small fixture in `ui/src/dev/fixtures.js`, used only when `?mock=1`) until B's endpoints exist.
2. Each stream ends with a short report: what was built, what was verified (commands + results), what is not done, and any contract changes (there should be none without saying so).
3. After both finish, a joint check: real run `sample-settlement-pdf` from `/` → approval card → approve → grievance reference shown. Then `python scripts/mock_insurer.py sample-settlement-pdf --decision none --days-ago 20` → Escalations shows it as due → "Run watcher now" → the watcher pauses → approve from `/approvals`.
4. The user decides when to make `ui/` the primary demo page (port 5173) and keep `web/` (port 3000) as the fallback.

## 7. Risks

| Risk | Mitigation |
|---|---|
| The JS SDK doesn't run in the browser, or is incompatible with the 0.188 server | Launcher fallback endpoints (3.8) and the adapter's auto-switch |
| "Only the session creator may create turn events" blocks approvals for schedule-created sessions | Try it in the spike; if blocked, the approval card links to the TrueForge session ("Approve in TrueForge"), which always works |
| Azure connect timeouts during the live run | The existing launcher model fallback stays the only way the first turn starts |
| Too many screens before the freeze | Strict P0 → P1 → P2 order; `web/` remains the fallback |
| `plain.py` wording is wrong for an edge case | Fall back to the engine's `report` text; tests over 9 cases |

---

## 8. Round 2 (approved 13 Dec): approval controls (item 3) and batch portfolio (item 4)

Same rules as section 2. **B2** = backend (owns `claimaudit/`, `scripts/`, `agent/`, `tests/`, `README.md`, `docs/results.md`). **F2** = frontend (owns `ui/`), which starts after stream F finishes.

### 3a. Deny with reason → redraft (D6)
- Platform: `ApprovalDeny.reason`. The prompt already says to redraft at most 2 times, and the server counts refusals (S9).
- B2: a test that `POST /api/sessions/{sid}/approval {allow:false, reason}` sends the reason unchanged (exists; check it).
- F2: the "Don't send" and "Edit" reason box on the Assistant and Approvals cards. After a deny, show "Asked the agent to redraft: <reason>" and the next approval card when it arrives.

### 3b. Trust a record-keeping tool for N minutes (approve-until-expiry)
- Only **record-keeping** tools can be trusted for a while: `save_extracted_bill`, `set_row_category`. **Sending** tools (`submit_grievance`, `send_document_request`, `file_*`) are always asked one by one. The launcher refuses to make a time-limited rule for them (400).
- B2: `POST /api/sessions/{sid}/approval` gains `trust_minutes?: int` (1–30, only for those tools). It sends TrueForge's approval-policy event (look at `UserToolApprovalPolicyEvent`, `ToolApprovalPolicyItem`, `tool_approval_policy_allow_session` in the SDK types for the real shape and expiry field), then the normal allow. `GET /api/approvals` items gain `trustable: bool`.
- B2: a test that proves the trust line "even a blanket approval can't double-send". Call `submit_grievance` twice for the same audit → the second returns `already_sent` with the first reference, and only one file is in the outbox. Do the same for `send_document_request` and the escalation filings, if they aren't covered yet.
- F2: on approval cards for trustable tools, a checkbox "Don't ask again for this tool for 10 minutes", plus the note "Letters and complaints are always asked one by one, and the server never sends the same one twice."

### 4a. Batch sub-agents answer in a fixed format (D12)
- B2: find how TrueForge 0.188 lets a sub-agent (dynamic `create_sub_agent`, `dynamic_sub_agents_config.py`) or a static sub-agent use a `response_format` JSON schema (`response_format_json_schema.py`). Give the batch sub-agents the schema `{case_id, status, recommended_action, payable, insurer_paid, shortfall, disputed_total, flags[]}` (numbers or null). **Never on the main agent.** If dynamic sub-agents can't take a schema, use whatever the SDK supports (for example a sub-agent defined in the spec) and record what you found in the report. Update `agent/batch_instructions.md` to match.

### 4b. Portfolio card
- B2: `batch_summary` and its openui card gain one headline line, for example "36 claims · ₹X underpaid in total · 7 need documents · 3 stopped". Every number comes from the engine; the AI does none of the arithmetic. Keep `check_openui` passing.
- B2: `GET /api/portfolio` → `{claims, audited, underpaid_count, owed_total, need_documents, stopped, rows:[{case_id, verdict, owed, next_step}]}` over all cases (uses the engine; no model).
- F2: the Batch page shows this portfolio headline and table, laid out like Web-Batch.dc.html.

### 4c. Measured fan-out (the horizontal-scaling number)
- B2: `scripts/measure_fanout.py --cases a,b,c,... [--runs 1]`. It runs the batch agent on the same named cases twice through TrueForge:
  1. **sequential**: the same agent with sub-agents turned off (a spec variant), told to audit the cases one by one;
  2. **fan-out**: the normal batch agent, with one sub-agent per case.
- It records wall-clock seconds, turns and tokens for each, and writes `docs/fanout.json` plus a markdown table in `docs/results.md`. `GET /api/fanout` returns `docs/fanout.json` (or 404).
- **B2 must not run it** (it costs model calls). Unit-test it with a fake client. The user runs it.
- F2: if `/api/fanout` exists, the Batch page shows "Sequential Xs · Parallel Ys · Z× faster".

### 4d. Generative UI form: "pick claims to escalate"
- B2: find in the SDK or docs how a TrueForge Generative UI **form** sends its answer back. Then add a READ tool `escalation_picker()` that returns a ready-made openui form (rendered by `card.py`, the same as the other cards; the agent never writes openui itself). The form lists every `due` grievance from `open_grievances` with checkboxes, amounts and deadlines.
- The watcher instructions: when 2 or more cases are due **and** a human is in the session (not a scheduled run; the session metadata or the task text tells which), show the picker first and file only the ticked ones. Each filing is still gated. In a scheduled run, skip the picker; the run pauses at the first gated filing anyway.
- If openui forms can't send a value back on 0.188, use `ask_user_question` with a multi-select instead, and report it.
- F2: on the Escalations page, checkboxes on due cases → "Escalate selected" → start the watcher (adapter) with the task "Escalate only: <case ids>".

### Verification (B2)
- `pytest` green, red-team 1000/1000.
- `check_openui` passes on the new card and form.
- No model calls, no runs, no approvals.
- The report lists the commands for the user to run: `setup_agent.py --schedule`, then `measure_fanout.py --cases ...`.
