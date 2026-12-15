# Workflows and MCP reference

[Run the app](../README.md) · [Judge rubric](../RUBRIC.md) · [Cache behavior](answer-cache.md)

## From input to action

The launcher scopes each new chat to one claim or policy. TrueForge records the tool calls. The engine classifies rows and computes the result; the model decides which tools to call and drafts text. A completed audit writes `audit.json`. The compact view of a large report includes a report ID for fetching detail pages. Only the current report can be paged.

The ordinary audit agent exposes 32 tools. Eight require approval by name, with `@write` and `@destructive` selectors as additional coverage. “Read-only” here means no consequential action: a read tool may still save local audit evidence. The batch agent disables the eight gated tools. By default `parallel_tool_calls` is false; `PARALLEL_TOOL_CALLS=1` omits the parameter rather than forcing a provider to run calls in parallel.

| Tool | What it does | Approval |
|---|---|---|
| `list_cases`, `get_claim`, `get_policy`, `check_documents` | Read inputs and policy rules | no |
| `audit_page` | One detail page of a large audit, after checking the report is still current | no |
| `audit_row` | One claim's audit as a fixed-format row (batch sub-agents) | no |
| `estimate_out_of_pocket` | Pre-admission estimate: what the insurer would pay, what you would pay and the saving from a room within the limit | no |
| `read_bill_pdf` | Parses and validates the PDF bill table | no |
| `audit_claim` | Deterministic audit; returns the report and writes `audit.json` (with a settlement letter: line-by-line comparison; with an unfair policy: payable as written and synthetic comparison) | no |
| `verify_text` | Checks a draft letter: every figure must come from the audit, whether written with ₹, as a bare or comma-grouped number (`99999`, `1,00,000`) or in words (`twelve thousand`); every % too; required facts present; no promises ("surely", "legally bound") and no deadline a tool did not return | no |
| `read_settlement_pdf` | Parses and validates the insurer's settlement letter PDF | no |
| `scan_policy` | "Before you buy": flags provisions to review against the synthetic rule pack | no |
| `save_extracted_bill` | Saves the parsed PDF rows as `bill.extracted.csv` (the PDF stays the source). Takes `row_count` and `rows_total`, so the approval card shows what will be saved; refused if they differ from the parse | **yes** |
| `submit_grievance` | Mock insurer grievance portal; requires a grievance recommendation, including a reason-only dispute with no payment request | **yes** |
| `send_document_request` | Mock email to the hospital for missing documents | **yes** |
| `suggest_categories` / `set_row_category` | Options for an unknown bill item / save the human's choice (`overrides.json`, written under a lock and atomically, so two rows set in one step both survive) | no / **yes** |
| `mark_accident` | Records an explicit Yes or No about an accident (`facts.json`); the agent asks first when the accident status is missing during the initial waiting period | **yes** |
| `check_escalation` | Wait, Bima Bharosa or Ombudsman, with rule and deadline, plus a timeline card | no |
| `list_open_grievances`, `escalation_picker` | Every filed grievance with its route and deadline / a card to choose which to escalate | no |
| `file_bima_bharosa_complaint`, `file_ombudsman_complaint` | Mock escalation filings; refused unless eligible | **yes** |
| `list_policy_wordings`, `read_policy_pdf` | Read a policy wording PDF as numbered lines | no |
| `save_policy_pack` | Verify every rule's quote against the PDF, then save as a new policy | **yes** |
| `batch_summary` | Audit several cases; summary card (batch agent) | no |
| `what_if`, `compare_policies`, `room_limits` | Hypotheticals: the engine re-run in memory on a changed copy of the claim (room rate/days, ICU, policy, sum insured, rows left out), the claim under every policy, a policy's room/ICU limits in rupees | no |
| `explain`, `search_policy` | General questions: a cited glossary (`policies/glossary.yaml`) and keyword/synonym search over a policy's clauses | no |

## Approval and delivery

- Approve a verified draft to write to the **local mock outbox**. The server recomputes eligibility and checks the letter. A repeated filing for the same audit returns the original reference instead of creating a second local record. The web launcher will not automatically retry after any approval request.
- A denial ends the action. An explicit revision request can lead to a new draft, verification and a new approval. This differs from a failed server-side letter check: the server limits rejected draft attempts to three per audit and destination.
- The launcher can grant time-limited trust for `save_extracted_bill` or `set_row_category` (1–30 minutes). Filing tools still need individual approvals. See [web approval controls](../web/README.md).
- When an insurer reply indicates escalation, eligibility still depends on a matching grievance record. Do not infer that a complaint was filed from the recommendation alone.

## Other requests

- Ask “If the room was ₹3,000/day, what would I get?” on `sample-settlement-pdf`. `what_if` uses a copy, never the real filing amount. Allowed changes include room or ICU rates and days, policy, sum insured and rows to remove. The launcher also serves `POST /api/what-if` and `GET /api/room-limits/{policy_id}`.
- Run `Import policy metro-care.pdf` before auditing `sample-policy-pdf` on a new installation. A quoted passage must match the wording, but a matching quote is not proof of a correct legal interpretation.
- Run `Audit all new claims` on `claim-auditor-batch`. A worker returns a structured row via `audit_row`. The parent can call `batch_summary`. [Historical measurements](fanout.json) on four cases found fan-out slower and more expensive than a single call. See [results](results.md).
- The hourly inbox watcher and daily 09:00 IST escalation watcher are **created paused in Docker**. Native `python scripts/setup_agent.py --schedule` sets the inbox to paused and escalation to active. The escalation agent checks open grievances and drafts at most three due complaints per run. Every filing still waits for approval. Read the [regulatory assumptions](regulatory-review.md).

## Native rehearsal utilities

Use an isolated, synthetic workspace only. These commands target native services unless configured otherwise. Do not run them against the judges’ folders.

```bash
python scripts/measure_fanout.py --cases sample-normal,sample-settlement-pdf,sample-missing-docs,sample-trap-policy --dry-run
python scripts/measure_fanout.py --cases sample-normal,sample-settlement-pdf,sample-missing-docs,sample-trap-policy
```

`python scripts/live_run.py "Audit claim sample-normal"` uses model credits, automatically approves gated actions and answers questions. `--deny` denies approvals but **still answers questions**. For the judged run use the interactive app, not this script. `python scripts/mock_insurer.py sample-normal --decision rejected` simulates a reply after a mock filing.

## Launcher API

- `plain` on `/api/result/{case_id}`: a plain-English verdict, the money strip, the cuts grouped by reason and the next steps. It's built in `claimaudit/plain.py` from the engine result, with no model involved.
- `/api/overview`, `/api/claims`, `/api/grievances`, `/api/portfolio`, `/api/fanout` and `/api/bill-preview/{case_id}`.
- `POST /api/runs` starts a claim or policy run (`fresh: true` bypasses answer replay) and `POST /api/runs/route` says which kind of task a message is.
- `POST /api/cases/{id}/insurer-reply` and `POST /api/verify`.
- `/api/policies`, `/api/policy/{id}` and `/api/policy/{id}/pdf`.
- TrueForge fallbacks for the browser SDK: `/api/sessions`, `/api/sessions/{sid}/pending`, `POST /api/sessions/{sid}/approval`, `POST /api/sessions/{sid}/messages`, `POST /api/sessions/{sid}/answer`, `/api/schedules` (+ `/{name}/run`, `/{name}/runs`) and `/api/approvals`.

The routes are in `claimaudit/webapi.py` and `claimaudit/launcher.py`. Path parameters are checked against a regex. The body limit is 32,000 bytes. Browser POST origins are restricted to localhost or 127.0.0.1 on port 3000 or 4173.

`GET /api/cache` reports application cache mode and process-local counters. `GET /api/config` lists configured models, not proof of provider availability.
