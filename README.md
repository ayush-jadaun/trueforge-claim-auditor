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

## Input card

The agent takes one claim folder `cases/<case_id>/` containing:

- `claim.json`: policy id, age, sum insured, policy start, admission and discharge dates, room and ICU days, procedure, pre-existing flag, the bill's printed total, the amount the insurer settled, and the documents submitted.
- The itemised hospital bill, either as `bill.csv` (`row,date,category,description,qty,rate,amount`, up to 300 rows, category optional) or as a text `bill.pdf` with a `Date | Description | Qty | Rate | Amount [| Category]` table and a `Total:` line.

Line categories come from the `category` column or a published keyword table, never from the model. Policies are three synthetic plans: `basic`, `plus` and `senior`.

Full format, hand-calculation rules and hard cases are in **[RUBRIC.md](RUBRIC.md)**. There are three sample inputs in `cases/`:

- `sample-normal`: CSV bill, underpaid
- `sample-pdf-bill`: PDF bill, room-rent proportionate deduction
- `sample-missing-docs`: hard case, documents missing
- `sample-policy-pdf`: audited against a policy imported from `policies/wordings/metro-care.pdf` (run `Import policy metro-care.pdf` first)

Optional extra inputs in a case folder: `settlement.csv`/`settlement.pdf` (the insurer's deduction sheet) and `insurer_reply.json` (the insurer's answer to the grievance). See RUBRIC §7–§8.

## Setup (10 commands)

Requirements: Python ≥ 3.10, Node.js ≥ 22.14, and an API key for a tool-calling model (TrueFoundry gateway, Azure AI Foundry, Anthropic, ...).

```bash
git clone https://github.com/ayush-jadaun/trueforge-claim-auditor.git && cd trueforge-claim-auditor
python -m venv .venv && .venv/Scripts/activate        # macOS/Linux: source .venv/bin/activate
pip install -e .
cp .env.example .env                                  # then set MODEL_1 (and optional MODEL_2, MODEL_3)
python -m claimaudit.server                           # terminal 1: MCP tools on :8000 (token-protected) + launcher API on :8765
OUTBOUND_URL_ALLOWED_HOSTS='["localhost","127.0.0.1"]' npx -y @truefoundry/trueforge@0.188.0   # terminal 2
python scripts/setup_agent.py --schedule              # connector (with its secret header) + agents + paused hourly schedule
npm --prefix web install
npm --prefix web run dev                              # terminal 3: the page on http://localhost:3000
python -m claimaudit.score                            # runs the hand-worked test set and prints the score
```

**Before step 7**, register a model in TrueForge. Either fill the provider keys in `.env` and run `python scripts/setup_models.py`, or add the provider in **Settings → Models** at http://localhost:8790. Then put the model name (for example `azure-foundry/deepseek-v4-1-flash-2`) in `MODEL_1`. Every model call goes through TrueForge.

Notes:
- **PowerShell:** run terminal 2 as `$env:OUTBOUND_URL_ALLOWED_HOSTS='["localhost","127.0.0.1"]'; npx -y @truefoundry/trueforge@0.188.0`.
- **Why the allow-list:** TrueForge blocks MCP servers on localhost by default, and the allow-list lets it reach our local tools. On some networks (NAT64/IPv6) TrueForge's SSRF guard also blocks the model host: then add that host too, e.g. `'["localhost","127.0.0.1","<resource>.services.ai.azure.com"]'`.
- **Older Node:** if your Node is older than 22.14, run `npx -y -p node@22.21.0 -p @truefoundry/trueforge@0.188.0 trueforge` instead.

## Running it

**From the page (http://localhost:3000):** pick a case, press **Run**. The page starts a TrueForge session (titled `Audit <case> · <model> · try <n>`), shows each tool call as it happens and fills the result panel: line-by-line cuts, the insurer's letter compared line by line, both payables when the policy breaks a regulator rule, the rules you can question, flags and actions taken. When the agent wants to send something the page shows **Review & approve in TrueForge**: approvals happen only in TrueForge. If a model fails (401/403/404/5xx, connection error, 429 twice, or no response for 12 s) the page says so and the next model (`MODEL_2`, then `MODEL_3`) takes over in a fresh session; send tools are idempotent, so a switch never sends twice.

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

| Tool | What it does | Approval |
|---|---|---|
| `list_cases`, `get_claim`, `get_policy`, `check_documents` | Read inputs and policy rules | no |
| `read_bill_pdf` | Parses and validates the PDF bill table | no |
| `audit_claim` | Deterministic audit; returns the report and writes `audit.json` (with a settlement letter: line-by-line comparison; with an unfair policy: payable as written and regulator-corrected) | no |
| `verify_text` | Checks a draft letter: every ₹ figure and % must come from the audit, required facts present, no promises | no |
| `read_settlement_pdf` | Parses and validates the insurer's settlement letter PDF | no |
| `scan_policy` | "Before you buy": lists clauses that break a regulator rule | no |
| `save_extracted_bill` | Saves the parsed PDF rows as `bill.extracted.csv` (the PDF stays the source) | **yes** |
| `submit_grievance` | Mock insurer grievance portal; only allowed when the audit says underpaid | **yes** |
| `send_document_request` | Mock email to the hospital for missing documents | **yes** |
| `suggest_categories` / `set_row_category` | Options for an unknown bill item / save the human's choice (`overrides.json`) | no / **yes** |
| `check_escalation` | Wait, Bima Bharosa or Ombudsman, with rule and deadline, plus a timeline card | no |
| `file_bima_bharosa_complaint`, `file_ombudsman_complaint` | Mock escalation filings; refused unless eligible | **yes** |
| `list_policy_wordings`, `read_policy_pdf` | Read a policy wording PDF as numbered lines | no |
| `save_policy_pack` | Verify every rule's quote against the PDF, then save as a new policy | **yes** |
| `batch_summary` | Audit several cases; summary card (batch agent) | no |

Gated tools are listed by name in `require_approval_for_tools`, plus the `@destructive` selector so a future action tool can't slip through ungated. In the batch agent they are in `disable_tools`, so it can only audit. The server also refuses letters with a figure not in the audit, over 6,000 characters, or after 3 refused drafts; the MCP endpoint answers 401 without the connector's secret header.

## Tests
- `python scripts/redteam.py --n 300` generates judge-style claims and checks the auditor against a **separate implementation of the RUBRIC hand rules**. The generated claims use synonym headers, shuffled and extra columns (including Type, MRP and Unit), rate-only and amount-only bills, a printed bill date next to the service date, Indian number formats, Excel CSV quirks, multi-page PDFs, Total rows, the imported fixed-cap policy, pre-admission estimates (with the room what-if) and every hard-case type. The latest result is 1,000/1,000 across 5 seeds; a seeded 60-case run is part of `pytest`.

- `python -m claimaudit.score` runs the 36 cases in `tests/cases/` and prints PASS/FAIL per case and `Score: n/N`. Expected answers were worked out by hand using RUBRIC.md.
- `python -m claimaudit.score --e2e c02-room-rent-proportionate` runs a case through a real TrueForge session, auto-approving gated tools, and checks the result.
- `python scripts/make_edge_cases.py --check` makes 22 one-change variants of `sample-normal` in `cases/edge-*` and checks them against hand-worked answers (`--clean` removes them).
- **Step-by-step manual test guide:** `docs/testing-guide.pdf`.
- `pytest` runs the unit tests (engine, loader, PDF intake, settlement rebuttal, cards, overrides, batch, policy import, escalation, MCP server, security). `python scripts/check_secrets.py` scans every tracked file for keys, tokens and files that must never be committed.

## Demo
- `python scripts/demo_setup.py` is the pre-demo go/no-go. It checks TrueForge, the MCP server, the model, both agents' approval config and the offline test set, and resets the run state.
- The timed 6-minute script is in [docs/demo-script.md](docs/demo-script.md).

## Cost
On DeepSeek V4.1 Flash on Azure ($0.30 / $1.20 per million input/output tokens), averaged over 23 live runs:
- **Before:** about 29.5k input + 1.8k output tokens per run, **₹0.94** per claim.
- **After v3:** about 20.2k input + 2.0k output tokens per run, **₹0.72** per claim (−23%).

The newer letter and trap cases (c25–c36, 12/12 live) average about 32k tokens, roughly ₹1 per claim; see `docs/results.md`.

The saving comes from deferred tool loading, and from moving rarely used guidance out of the instructions and into the tools that need it. The maths runs in code, so a small model is enough.

## Models, tools and reuse

- **Models:** Model 1 is DeepSeek V4.1 Flash (Azure AI Foundry, OpenAI-compatible endpoint), served through TrueForge (`MODEL_1=azure-foundry/deepseek-v4-1-flash-2`). `MODEL_2` and `MODEL_3` are optional fallbacks used by the page's launcher (`MODEL_NAME` still works as Model 1).
- **Web page:** Next.js 16 (`web/`), talking only to the local launcher API (`claimaudit/launcher.py`, 127.0.0.1:8765).
- **Libraries:** TrueForge 0.188.0, `trueforge-sdk`, the MCP Python SDK, pdfplumber, fpdf2 and PyYAML.
- **AI coding tools:** built with AI coding assistance (Claude Code).
- **Data:** all data is synthetic. Insurer, hospital and policy names are fictional. No real money moves and nothing is really filed.
