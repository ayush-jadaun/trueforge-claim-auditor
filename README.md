# Claim Auditor: a health-insurance claim audit agent on TrueForge

The hospital bill was ₹2.4 lakh and the insurer paid ₹1.6 lakh. **Was that right?** Claim Auditor checks a reimbursement claim against the policy wording line by line. It handles the room-rent cap and proportionate deduction, non-payable items, sub-limits, co-pay, waiting periods and the sum-insured cap. It recomputes what the insurer should have paid and cites the bill row and policy clause for every figure. It then drafts a grievance or a missing-documents request, which goes out only after you approve it in TrueForge.

All maths is done by a deterministic rules engine exposed as MCP tools. The model orchestrates the steps, explains the result and drafts letters, and it never computes a number.

## Input card

The agent takes one claim folder `cases/<case_id>/` containing:

- `claim.json`: policy id, age, sum insured, policy start, admission and discharge dates, room and ICU days, procedure, pre-existing flag, the bill's printed total, the amount the insurer settled, and the documents submitted.
- The itemised hospital bill, either as `bill.csv` (`row,date,category,description,qty,rate,amount`, up to 300 rows, category optional) or as a text `bill.pdf` with a `Date | Description | Qty | Rate | Amount [| Category]` table and a `Total:` line.

Line categories come from the `category` column or a published keyword table, never from the model. Policies are three synthetic plans: `basic`, `plus` and `senior`.

Full format, hand-calculation rules and hard cases are in **[RUBRIC.md](RUBRIC.md)**. There are three sample inputs in `cases/`:

- `sample-normal`: CSV bill, underpaid
- `sample-pdf-bill`: PDF bill, room-rent proportionate deduction
- `sample-missing-docs`: hard case, documents missing

## Setup (8 commands)

Requirements: Python ≥ 3.10, Node.js ≥ 22.14, and an API key for a tool-calling model (TrueFoundry gateway, Azure AI Foundry, Anthropic, ...).

```bash
git clone <this-repo> claim-auditor && cd claim-auditor
python -m venv .venv && .venv/Scripts/activate        # macOS/Linux: source .venv/bin/activate
pip install -e .
cp .env.example .env                                  # then set MODEL_NAME (see step below)
python -m claimaudit.server                           # terminal 1: MCP tools on http://127.0.0.1:8000/mcp
OUTBOUND_URL_ALLOWED_HOSTS='["localhost","127.0.0.1"]' npx -y @truefoundry/trueforge@0.188.0   # terminal 2
python scripts/setup_agent.py                         # registers the MCP connector + creates agent "claim-auditor"
python -m claimaudit.score                            # runs the 16-case test set and prints the score
```

**Before step 7**, register a model in TrueForge. Either fill the provider keys in `.env` and run `python scripts/setup_models.py`, or add the provider in **Settings → Models** at http://localhost:8790. Then put the model name (for example `azure-foundry/deepseek-v4-1-flash-2`) in `MODEL_NAME`. Every model call goes through TrueForge.

Notes:
- **PowerShell:** run terminal 2 as `$env:OUTBOUND_URL_ALLOWED_HOSTS='["localhost","127.0.0.1"]'; npx -y @truefoundry/trueforge@0.188.0`.
- **Why the allow-list:** TrueForge blocks MCP servers on localhost by default, and the allow-list lets it reach our local tools.
- **Older Node:** if your Node is older than 22.14, run `npx -y -p node@22.21.0 -p @truefoundry/trueforge@0.188.0 trueforge` instead.

## Running it

1. In TrueForge, go to **Agents → claim-auditor → Try**.
2. Type **`Audit claim sample-normal`**. Every case uses the same instruction.
3. The session shows each tool call: `get_claim`, then `audit_claim` and so on. The agent shows the audit report, with every figure sourced, and proposes an action.
4. **Approve or deny** the gated step. Mock outputs land in `outbox/insurer/` (grievances) and `outbox/email/` (document requests).

For a judge's new case, put the folder in `cases/` and type `Audit claim <folder name>`. To replay the PDF step on a case that was already extracted, delete its `bill.extracted.csv`.

| Tool | What it does | Approval |
|---|---|---|
| `list_cases`, `get_claim`, `get_policy`, `check_documents` | Read inputs and policy rules | no |
| `read_bill_pdf` | Parses and validates the PDF bill table | no |
| `audit_claim` | Deterministic audit; returns the report and writes `audit.json` | no |
| `save_extracted_bill` | Saves the parsed PDF rows as `bill.extracted.csv` (the PDF stays the source) | **yes** |
| `submit_grievance` | Mock insurer grievance portal; only allowed when the audit says underpaid | **yes** |
| `send_document_request` | Mock email to the hospital for missing documents | **yes** |

## Tests

- `python -m claimaudit.score` runs the 16 cases in `tests/cases/` and prints PASS/FAIL per case and `Score: n/N`. Expected answers were worked out by hand using RUBRIC.md.
- `python -m claimaudit.score --e2e c02-room-rent-proportionate` runs a case through a real TrueForge session, auto-approving gated tools, and checks the result.
- `pytest` runs the unit tests (engine, loader, PDF intake, MCP server).

## Models, tools and reuse

- **Models:** DeepSeek V4.1 Flash (Azure AI Foundry, OpenAI-compatible endpoint), served through TrueForge (`MODEL_NAME=azure-foundry/deepseek-v4-1-flash-2`). Claude Sonnet 5.5 is configured as an alternative.
- **Libraries:** TrueForge 0.188.0, `trueforge-sdk`, the MCP Python SDK, pdfplumber, fpdf2 and PyYAML.
- **AI coding tools:** built with AI coding assistance (Claude Code).
- **Data:** all data is synthetic. Insurer, hospital and policy names are fictional. No real money moves and nothing is really filed.
