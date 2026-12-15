# Claim Auditor: a health-insurance claim audit agent on TrueForge

The hospital bill was ₹2.4 lakh and the insurer paid ₹1.6 lakh. **Was that right?** Claim Auditor checks a reimbursement claim against the policy wording line by line. It handles the room-rent cap and proportionate deduction, non-payable items, sub-limits, co-pay, waiting periods and the sum-insured cap. It recomputes what the insurer should have paid and cites the bill row and policy clause for every figure. It then drafts a grievance or a missing-documents request, which goes out only after you approve it in TrueForge.

All maths is done by a deterministic rules engine exposed as MCP tools. The model orchestrates the steps, explains the result and drafts letters, and it never computes a number.

**What it does**
- **Audits the claim:** shows a visual card in the TrueForge chat (KPI tiles, a billed-vs-allowed chart, a deductions table) plus the full sourced report.
- **Rebuts the insurer's settlement letter** line by line: agreed, **over-deducted by ₹X**, under-deducted, or the letter's own arithmetic doesn't add up.
- **Acts with approval:** files a grievance or a missing-documents request, but only after you approve it in TrueForge.
- **Escalates when the insurer refuses or stays silent:** Bima Bharosa or the Insurance Ombudsman, with deadlines from IRDAI's 14-day rule and Ombudsman Rules 14(3)/(4)/(5), and the ₹50 lakh limit.
- **Asks you about bill items it doesn't recognise:** you pick the category from options, and it is cited as "set by human".
- **Imports a real policy wording PDF:** the model drafts the rules, code verifies that every rule's quote is word for word in the PDF and contains the rule's number, and you approve before it is used.
- **Pre-admission estimate:** gives what the insurer would pay and what you would pay for a hospital quote, plus *"choose a room within your limit and save ₹X"*.
- **Batch mode:** a second agent audits all new claims in parallel, using one sub-agent per claim. It can't take actions, and TrueForge enforces that. It can also run on an hourly schedule as an inbox watcher.

## See it

| Audit card in the TrueForge chat | Insurer letter rebutted line by line |
|---|---|
| ![audit card](docs/img/audit-card.png) | ![letter rebuttal](docs/img/letter-rebuttal.png) |
| **Every action waits for approval** | **Escalation timeline** |
| ![approval](docs/img/approval.png) | ![escalation](docs/img/escalation.png) |
| **Pre-admission estimate with room what-if** | **Batch agent (one sub-agent per claim)** |
| ![estimate](docs/img/estimate.png) | ![batch](docs/img/batch.png) |

## Reliability checks

The [architecture assessment](docs/architecture-assessment-2026-12-16.md) covers the claim pipeline, failure cases and live retest. Approved PDF extractions now include `bill.extracted.json` with checksums for the PDF and the extracted CSV. A changed file or a pre-upgrade extraction without this record requires a fresh preview and approval.

See the [finale readiness plan and paired replay](docs/plans/2026-12-15-finale-readiness.md) for itemised rejections, draft checks, recovery and the remaining live checks.

The [system design walkthrough](docs/audit-system-design.md) shows how the 300-row audit went from an incomplete report in 111.3 seconds to a complete summary in 7.8 seconds, with every row available for review.

Run `python -m scripts.verify --count 750 --seed 142613` for the published fixtures, holdouts, [30 replay cases](evaluation/reliability-2026-12-14), unit tests and randomized comparison. This command runs offline. See the [reliability report](docs/reliability-2026-12-14.md) for live results and limitations.

Large bills return a compact audit with numbered detail pages. Ask for a page from the same report to inspect the evidence. The full result remains in the case folder as `audit.json`. For a paged PDF preview, review all rows before approving the save.

## Input card

The agent takes one claim folder `cases/<case_id>/` containing:

- `claim.json`: policy id, age, sum insured, policy start, admission and discharge dates, room and ICU days, procedure, pre-existing flag, the bill's printed total, the amount the insurer settled, and the documents submitted (written as people write them: "Discharge Summary" counts). Optional: `is_accident` (an accident is covered inside the 30-day initial wait) and `hospital_uniform_tariff` (a hospital that charges the same for every room category: no proportionate cut).
- The itemised hospital bill, either as `bill.csv` (`row,date,category,description,qty,rate,amount`, up to 300 rows, category optional) or as a text `bill.pdf` with a `Date | Description | Qty | Rate | Amount [| Category]` table and a `Total:` line.

Line categories come from the `category` column or a published keyword table, never from the model. The four synthetic plans are `basic`, `plus`, `senior` and `trap`.

Full format, hand-calculation rules and hard cases are in **[RUBRIC.md](RUBRIC.md)**. There are seven sample inputs in `cases/`:

- `sample-normal`: CSV bill, underpaid
- `sample-pdf-bill`: PDF bill, room-rent proportionate deduction
- `sample-missing-docs`: hard case, documents missing
- `sample-policy-pdf`: audited against a policy imported from `policies/wordings/metro-care.pdf` (run `Import policy metro-care.pdf` first)

Optional extra inputs in a case folder: `settlement.csv`/`settlement.pdf` (the insurer's deduction sheet) and `insurer_reply.json` (the insurer's answer to the grievance). See RUBRIC §7–§8.

## Setup (10 lines, plus registering a model)

Requirements: Python ≥ 3.10, Node.js ≥ 22.14, and an API key for a tool-calling model (TrueFoundry gateway, Azure AI Foundry, Anthropic, ...).

```bash
git clone https://github.com/ayush-jadaun/trueforge-claim-auditor.git && cd trueforge-claim-auditor
python -m venv .venv && .venv/Scripts/activate        # macOS/Linux: source .venv/bin/activate
pip install -e .
cp .env.example .env                                  # then set MODEL_1 (and optional MODEL_2, MODEL_3)
python -m claimaudit.server                           # terminal 1: MCP tools on :8000 (token-protected) + launcher API on :8765
python -m scripts.start_trueforge                    # terminal 2: TrueForge on :8790
python scripts/setup_agent.py --schedule              # connector (secret header) + 3 agents + schedules (hourly inbox: paused; daily escalation watcher: active)
npm --prefix web install
npm --prefix web run dev                              # terminal 3: the BimaAudit app on http://localhost:3000
python -m claimaudit.score                            # runs the hand-worked test set and prints the score
```

**Before step 7**, register a model in TrueForge. Either fill the provider keys in `.env` and run `python scripts/setup_models.py`, or add the provider in **Settings → Models** at http://localhost:8790. Then put the model name (for example `azure-foundry/deepseek-v4-1-flash-2`) in `MODEL_1`. Every model call goes through TrueForge.

**Optional light tasks in the web launcher:** set `TRUEFOUNDRY_API_KEY` locally, run `python scripts/setup_models.py --haiku-only`, then set `EASY_MODEL=claim-tfy/haiku-4-5` and restart the launcher. Greetings, single arithmetic expressions (including `12.5% of 8,000`), definitions and explicit reads like “show my bill rows” or “summarize this policy” try Haiku first. Python calculates the arithmetic. Read sessions expose only the required lookup tool, even on fallback. Audits, coverage decisions, actions and ambiguous requests use the normal `MODEL_1` → `MODEL_2` chain. The assistant opens a fresh session when switching tasks, retaining the selected claim or policy but not the preceding conversation. Direct TrueForge agent runs remain on the registered primary model.

Notes:
- **PowerShell:** run terminal 2 as `$env:OUTBOUND_URL_ALLOWED_HOSTS='["localhost","127.0.0.1"]'; npx -y @truefoundry/trueforge@0.188.0`.
- **Why the allow-list:** `python -m scripts.start_trueforge` starts the pinned TrueForge version with localhost, 127.0.0.1 and the exact HTTPS `<resource>.services.ai.azure.com` host from `AZURE_FOUNDRY_ENDPOINT` when set. For other providers or custom hosts, use the manual startup command in `docs/dry-run.md`. TrueForge blocks MCP servers on localhost by default, and the allow-list lets it reach our local tools. On some networks (NAT64/IPv6) TrueForge's SSRF guard also blocks the model host: then add that host too, e.g. `'["localhost","127.0.0.1","<resource>.services.ai.azure.com"]'`.
- **Older Node:** if your Node is older than 22.14, run `npx -y -p node@22.21.0 -p @truefoundry/trueforge@0.188.0 trueforge` instead.

## Running it

**From the app (http://localhost:3000):** open **Claims**, pick a case and press **Run**, or ask the **Assistant** about the selected claim. Each run is a TrueForge session (Model 1 runs as the registered `claim-auditor` agent when its registration matches the code). The app shows each tool call as it happens and fills the claim screen: line-by-line cuts, the insurer's letter compared line by line, both payables when the policy differs from the demo rules, the rules you can question, flags and actions taken. When the agent wants to send something, the request appears under **Approvals**: approve it, refuse it with a reason, or trust a record-keeping tool for a few minutes. Before any approval request, if a model fails (401/403/404/5xx, connection error, 429 twice, or it goes silent after it has started answering) the app says so and the next model (`MODEL_2`, then `MODEL_3`) takes over in a fresh session; send tools are idempotent. After an approval request the launcher allows extra response time and never automatically replays the instruction. If the stream fails, inspect the original session and mock outbox before retrying.

**Or directly in TrueForge:**

1. In TrueForge, go to **Agents → claim-auditor → Try**.
2. Type **`Audit claim sample-normal`**. Every case uses the same instruction.
3. The session shows each tool call: `get_claim`, then `audit_claim` and so on. The agent shows the audit report, with every figure sourced, and proposes an action.
4. **Approve or deny** the gated step. Mock outputs land in `outbox/insurer/` (grievances) and `outbox/email/` (document requests).

For a judge's new case, put the folder in `cases/` and type `Audit claim <folder name>`. To replay the PDF step on a case that was already extracted, delete its `bill.extracted.csv`.

**Other things to try:**
- `Import policy metro-care.pdf`, then `Audit claim sample-policy-pdf`.
- `python scripts/mock_insurer.py sample-normal --decision rejected` (after a grievance), then `The insurer replied to my grievance for claim sample-normal`.
- In the **claim-auditor-batch** agent: `Audit all new claims`. Or in **Schedules**, open *claim-inbox-watcher* and click **Run now**.
- To replay any run from the command line, with auto-approval: `python scripts/live_run.py "Audit claim sample-normal"`.
- Use the replay script only with the mock outbox. It exits unsuccessfully on a failed or empty final response. The script and the app's last configured model retry one provider connection timeout after three seconds if no model or tool work has begun and no tokens were recorded. The script prints the session ID for each attempt.

| Tool | What it does | Approval |
|---|---|---|
| `list_cases`, `get_claim`, `get_policy`, `check_documents` | Read inputs and policy rules | no |
| `read_bill_pdf` | Parses and validates the PDF bill table | no |
| `audit_claim` | Deterministic audit; returns the report and writes `audit.json` (with a settlement letter: line-by-line comparison; with an unfair policy: payable as written and synthetic comparison) | no |
| `verify_text` | Checks a draft letter: every figure must come from the audit, whether written with ₹, as a bare or comma-grouped number (`99999`, `1,00,000`) or in words (`twelve thousand`); every % too; required facts present; no promises ("surely", "legally bound") and no deadline a tool did not return | no |
| `read_settlement_pdf` | Parses and validates the insurer's settlement letter PDF | no |
| `scan_policy` | "Before you buy": lists clauses that break a regulator rule | no |
| `save_extracted_bill` | Saves the parsed PDF rows as `bill.extracted.csv` (the PDF stays the source). Takes `row_count` and `rows_total`, so the approval card shows what will be saved; refused if they differ from the parse | **yes** |
| `submit_grievance` | Mock insurer grievance portal; only allowed when the audit says underpaid | **yes** |
| `send_document_request` | Mock email to the hospital for missing documents | **yes** |
| `suggest_categories` / `set_row_category` | Options for an unknown bill item / save the human's choice (`overrides.json`, written under a lock and atomically, so two rows set in one step both survive) | no / **yes** |
| `mark_accident` | Records an explicit Yes or No about an accident (`facts.json`); the agent asks first whenever the 30-day initial wait would zero the claim | **yes** |
| `check_escalation` | Wait, Bima Bharosa or Ombudsman, with rule and deadline, plus a timeline card | no |
| `file_bima_bharosa_complaint`, `file_ombudsman_complaint` | Mock escalation filings; refused unless eligible | **yes** |
| `list_policy_wordings`, `read_policy_pdf` | Read a policy wording PDF as numbered lines | no |
| `save_policy_pack` | Verify every rule's quote against the PDF, then save as a new policy | **yes** |
| `batch_summary` | Audit several cases; summary card (batch agent) | no |
| `what_if`, `compare_policies`, `room_limits` | Hypotheticals: the engine re-run in memory on a changed copy of the claim (room rate/days, ICU, policy, sum insured, rows left out), the claim under every policy, a policy's room/ICU limits in rupees | no |
| `explain`, `search_policy` | General questions: a cited glossary (`policies/glossary.yaml`) and keyword/synonym search over a policy's clauses | no |

Gated tools are listed by name in `require_approval_for_tools`, plus the `@destructive` selector so a future action tool can't slip through ungated. They are preloaded (`preload_tools`, with `get_claim`, `audit_claim`, `verify_text` and `read_bill_pdf`; everything else stays deferred), so an approval card names the real tool, not the generic `call_tool`. The model makes one tool call per step (`parallel_tool_calls: false`; `PARALLEL_TOOL_CALLS=1` drops the setting for a provider that rejects it). In the batch agent they are in `disable_tools`, so it can only audit. The server also refuses letters with a figure not in the audit, over 6,000 characters, or after 3 refused drafts; the MCP endpoint answers 401 without the connector's secret header. The launcher API serves only a loopback `Host` (a DNS-rebinding page is refused), only pages on localhost ports 3000/4173 may POST, and bill text in the markdown report is shown as plain text (no HTML, links or images).

## What-if and general questions

"If the room was ₹3,000/day, what would I get?" calls `what_if(case_id, {"room_rent_per_day": 3000})`. It loads the claim, changes a copy **in memory** and runs the same pipeline as `audit_claim` (the letter's amount paid, the synthetic comparison policy, co-pay, sub-limits, proportionate deduction). It returns actual vs what-if figures, a `difference` worked out in Python, the rows and a `plain` summary. For `sample-settlement-pdf` that is ₹59,400 instead of ₹44,100 (no room cap, no proportionate cut, 10% co-pay). The allowed changes are `room_rent_per_day`, `room_days`, `icu_per_day`, `icu_days`, `policy_id`, `sum_insured` and `remove_rows`; any other key is refused. `compare_policies` runs the claim under every built-in and imported policy, and `room_limits` gives the rupee limits for "which room should I pick?". Results are labelled hypothetical and nothing is written. The send tools and `verify_text` still use only the real audit, so a what-if figure can't end up in a grievance. `explain(topic)` answers from `policies/glossary.yaml`, which cites only the regulator rules, escalation rules and policy clauses already in the repo. `search_policy` searches a policy's rule pack and wording PDF. The launcher also serves `POST /api/what-if {case_id, changes}` and `GET /api/room-limits/{policy_id}?sum_insured=…&case_id=…`.

## Escalation watcher

A third agent, **claim-escalation-watcher**, runs every day at 09:00 IST on the schedule of the same name (created **active**). It calls `list_open_grievances`, which lists every claim with a grievance in `outbox/insurer/` and decides by the fixed rules whether the insurer is still within its 14 days, or Bima Bharosa or the Ombudsman is now open, and which complaints were already filed. If no grievance has a reply recorded, that counts as no reply, timed from the date in the grievance reference. So 14 days of silence makes the grievance due for Bima Bharosa without anyone writing a file. For each due claim (at most 3 per run) it drafts the complaint, checks it with `verify_text` and calls the gated filing tool. TrueForge then **pauses the unattended run until a human approves**. The watcher can't submit grievances, send emails or change records: those tools are disabled for it.

```bash
python scripts/setup_agent.py --schedule          # registers the watcher agent and its daily schedule (inbox watcher stays paused)
python scripts/mock_insurer.py sample-settlement-pdf --decision none --days-ago 20   # after a grievance: 20 days of silence
```

Then go to **Schedules → claim-escalation-watcher → Run now** in TrueForge (or "Run watcher now" on the app's Escalations page). The run stops at "waiting for approval" in Approvals. If nothing is due it replies `No escalations due.` followed by `Watcher result: 0 due | 0 filed | 0 waiting`: every run ends with `Watcher result: <n> due | <m> filed | <k> waiting`. Ombudsman rules (Rule 14) decide only the Ombudsman route; a matter before, or already decided by, a court (`court_decided` in `insurer_reply.json`) is not maintainable.

When a person starts the watcher with another request ("Which escalations are due?") and 2 or more grievances are due, it shows the `escalation_picker` card first. The card lists each due claim with the amount in dispute, the route and the deadline, and offers buttons. A click comes back to the agent as `Escalate only: <case ids>` (or `Escalate none`), and the watcher then files only those claims. Each filing is still gated. The app's Escalations page sends the same `Escalate only: …` text. Scheduled runs skip the picker.

## Approval controls, portfolio and fan-out

- **Don't send, with a reason**: `POST /api/sessions/{sid}/approval {allow: false, reason}` passes the reason to TrueForge unchanged (`ApprovalDeny.reason`). The agent then redrafts, at most twice, and the server counts refused drafts.
- **Trust a record-keeping tool for N minutes**: add `trust_minutes` (1–30) to an approval of `save_extracted_bill` or `set_row_category`. The launcher first sends TrueForge's `user.tool_approval_policy` event (`allow_session` with `expire_at`, for this session only), then the normal allow. Sending tools (grievance, document request, both complaints) are refused with 400: they are always asked one by one. Even after an approval, the server never sends the same action twice for the same audit; it returns `already_sent` with the first reference. `/api/approvals` items carry `trustable`.
- **Batch rows in a fixed format**: batch sub-agents call `audit_row` and copy its `row` (`{case_id, status, recommended_action, payable, insurer_paid, shortfall, disputed_total, flags}`, numbers or null). TrueForge 0.188 can't give a dynamic sub-agent a `response_format`, so the MCP tool fixes the format (`claimaudit/portfolio.py` `ROW_SCHEMA`). The main agent never gets a `response_format`.
- **Portfolio**: `batch_summary` returns a `headline` line, which is also on its card ("5 claims · ₹8,200 underpaid in total · 1 needs documents · 1 stopped"). `GET /api/portfolio` returns the same counts and one row per claim, computed by running the engine on every case (read-only).
- **Measured fan-out**: this runs the batch agent on the same claims twice, once with sub-agents off and once with one sub-agent per claim. It writes `docs/fanout.json` (served at `GET /api/fanout`) and the table in `docs/results.md`. It costs model calls. Measured on 4 sample claims (13 Dec): sequential 12 s and ~17.6k tokens, fan-out 22 s and ~57k tokens. For a small batch, fan-out is **slower and about 3× the tokens**: with sub-agents off the batch agent audits every claim in one `batch_summary` call, while each sub-agent is a separate model loop. Fan-out pays off only when each claim needs its own multi-step work (questions, PDFs, letters), so the inbox watcher uses it for that, not for speed. The batch agent can't send anything.

```bash
python scripts/measure_fanout.py --cases sample-normal,sample-settlement-pdf,sample-missing-docs,sample-trap-policy --dry-run
python scripts/measure_fanout.py --cases sample-normal,sample-settlement-pdf,sample-missing-docs,sample-trap-policy
```

## BimaAudit web app (web/)

A React + Vite app on http://localhost:3000, talking to the launcher API on 127.0.0.1:8765. The launcher also serves:
- `plain` on `/api/result/{case_id}`: a plain-English verdict, the money strip, the cuts grouped by reason and the next steps. It's built in `claimaudit/plain.py` from the engine result, with no model involved.
- `/api/overview`, `/api/claims` and `/api/grievances`.
- `POST /api/cases/{id}/insurer-reply` (the "Add insurer's reply" button; the same code as `scripts/mock_insurer.py`) and `POST /api/verify`.
- `/api/policy/{id}` and `/api/policy/{id}/pdf`.
- TrueForge fallbacks for the browser SDK: `/api/sessions`, `/api/sessions/{sid}/pending`, `POST /api/sessions/{sid}/approval`, `POST /api/sessions/{sid}/messages`, `/api/schedules` (+ `/{name}/run`, `/{name}/runs`) and `/api/approvals`.

The routes are in `claimaudit/webapi.py`. Path parameters are checked against a regex, POST bodies are capped at 32 KB, and only pages on ports 3000 and 4173 of localhost may POST.

```bash
python -m claimaudit.server                       # MCP tools on :8000 + launcher API on :8765
npm --prefix web install && npm --prefix web run dev    # http://localhost:3000 (proxies /api -> :8765 and /tf -> TrueForge :8790)
```

The launcher prints a temporary approval code at startup. The launcher-backed web approval dialog asks for this code once per page load. The code changes at restart. Refresh the agent registration after tool schema changes with `python scripts/setup_agent.py`. Use synthetic inputs. The configured provider receives session prompts and tool results, which can include medical details and identifiers.

## Tests

See [reconciliation rules and regression results](docs/engine-hardening.md) for the monetary boundaries, PDF checks and six reproducible stress-test seeds.

- Run `python -m scripts.verify` for the offline checks. This checks the rubric, the 20 scenario folders, the Python suite and 300 generated claims against a separate reference implementation. Use `--count 1000 --seed 43` for a different sample.
- Run `npm --prefix web test` and `npm --prefix web run build` for the web client.
- See [the test guide](docs/testing-guide.pdf) and [the correction plan](docs/plans/2026-12-13-judge-corrections.md) for acceptance criteria. The original judge calculations are preserved separately from revised expectations.
- `python -m claimaudit.score --e2e j07-normal` uses a configured TrueForge server and auto-approves actions. Use only an isolated demo instance and mock outbox. A live run can incur provider charges.
- After a keyword change, run `python -m scripts.sync_rubric` and review the changed category table.

## Demo
- `python scripts/demo_setup.py` is the pre-demo go/no-go. It checks TrueForge, the MCP server, the model, both agents' approval config and the offline test set, and resets the run state.
- The timed 6-minute script is in [docs/demo-script.md](docs/demo-script.md).

## Cost

The [live evaluation](docs/results.md) measured an average 38,612 input and 3,019 output tokens across 20 Azure judge replays. At USD 0.30 and USD 1.20 per million tokens respectively and INR 85 per dollar, the estimate is INR 1.29 per claim, excluding retries.

Check [the regulatory source review](docs/regulatory-review.md) before interpreting a policy comparison. Superseded directions are used only as assumptions of the synthetic demo.

## Models, tools and reuse

- **Models:** Model 1 is DeepSeek V4.1 Flash (Azure AI Foundry, OpenAI-compatible endpoint), served through TrueForge (`MODEL_1=azure-foundry/deepseek-v4-1-flash-2`). `MODEL_2` and `MODEL_3` are optional fallbacks used by the page's launcher (`MODEL_NAME` still works as Model 1).
- **Web app:** React 19 + Vite (`web/`) with the TrueForge JS SDK, talking to the local launcher API (`claimaudit/launcher.py`, 127.0.0.1:8765).
- **Libraries:** TrueForge 0.188.0, `trueforge-sdk`, the MCP Python SDK, pdfplumber, fpdf2 and PyYAML.
- **AI coding tools:** built with AI coding assistance (Claude Code).
- **Data:** all data is synthetic. Insurer, hospital and policy names are fictional. No real money moves and nothing is really filed.
