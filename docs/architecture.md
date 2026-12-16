# System architecture and tool reference

[Setup](setup.md) · [Audit workflow](#from-input-to-action) · [MCP tools](#mcp-tools) · [Approval](#approval-and-delivery) · [Answer cache](#answer-cache) · [Launcher API](#launcher-api) · [Rubric](../RUBRIC.md)

## Service boundaries

```text
Browser → 127.0.0.1:4173 → web (Nginx + built React app)
                            ├─ /api/ → launcher:8765 → trueforge:8790 → mcp:8000
                            └─ /tf/  → trueforge:8790
Browser → 127.0.0.1:18790 → TrueForge console
launcher + mcp → redis:6379 (answer and tool cache)
setup → TrueForge providers, connector, agents and paused schedules
```

Only the two browser ports are published. The launcher, MCP and Redis services are internal. The browser uses one origin for both APIs. The MCP service still requires the connector header. The server and launcher use the same Python image and share the claim data, policy imports and mock outbox. TrueForge runs in standalone mode with SQLite. Redis is for BimaAudit caching, not TrueForge's internal job queue.

In a native deployment, the launcher and MCP server share one Python process. Vite proxies the same browser paths. See [web routes and controls](../web/README.md).

## From input to action

The launcher scopes each new chat to one claim or policy. TrueForge records the tool calls. The engine classifies rows and computes the result; the model decides which tools to call and drafts text. A completed audit writes `audit.json`. The compact view of a large report includes a report ID for fetching detail pages. Only the current report can be paged.

The ordinary audit agent exposes 32 tools. Eight require approval by name, with `@write` and `@destructive` selectors as additional coverage. “Read-only” here means no consequential action: a read tool may still save local audit evidence. The batch agent disables the eight gated tools. By default `parallel_tool_calls` is false; `PARALLEL_TOOL_CALLS=1` omits the parameter rather than forcing a provider to run calls in parallel.

## MCP tools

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

## Emails to the hospital or the insurer

A grievance and a document request are fixed letters, each allowed in one situation. An email is the open one: the person asks for it in their own words ("Email the hospital about the room rent on row 1", "Write to the insurer and ask which clause allows the pharmacy cut") and can ask for any tone, length or emphasis.

- **A separate agent on a separate connector.** The launcher sends a message that opens with a request to write to the hospital or the insurer (`routing.email_party`) to an email agent (`routing.email_spec`). Its three tools are served by a second MCP server in the same process (`claimaudit/mailtools.py`, port `MAIL_MCP_PORT`, default 8001, connector `claim-auditor-mail`). The launcher registers that connector with TrueForge each time an email chat starts (registering it again changes nothing), so there is no extra setup command. The audit, batch and watcher agents are attached to `claim-auditor-tools` only: their tools, prompts and gates are unchanged, and none of them can send an email.
- **The tools.** `email_brief(case_id, party, recipient_name?)` runs the audit and returns what the email may use: the recipient, the audit's figures, each deduction with its rows and clause, the bill rows, the regulator rules the audit cites (insurer only) and the drafting rules. Like `audit_claim`, it saves `audit.json`. `check_email` checks a draft. `send_email` needs approval in TrueForge (named, plus the `@write` and `@destructive` selectors), repeats the check, and writes one record to `outbox/mail`.
- **What the server enforces** (`claimaudit/correspondence.py`): the recipient is the hospital's billing desk or the insurer's claims team, never an address; every rupee figure, percentage and deadline must be the audit's; the claim id must be stated; a request for money to the insurer must equal the audit's net shortfall; no links or addresses other than the sources of the cited rules; no threats, promises, concessions or instruction-like text; at most 6,000 characters. An audit that stopped gets no email. The same email to the same party is sent once, and after three refused drafts of one email the server stops accepting drafts.
- **Names.** The brief gives a `sign_off`: "Yours sincerely," followed by `policyholder_name` from `claim.json` when it is a plain name (at most 80 characters of letters, spaces and `. ' -`; anything else is ignored), and never a placeholder such as [Your Name]. If the person names who the email is for ("address it to Ms Rao, Grievance Officer"), the agent passes it as `recipient_name` to all three tools: the same rule plus commas, else the tool refuses it. The brief then gives the salutation ("Dear Ms Rao,") and the recipient becomes "Ms Rao, Grievance Officer, <insurer>". The party is still only the hospital or the insurer. `check_email` and `send_email` require the salutation, the policyholder's name in the sign-off and no placeholder. A name has no digits, so it adds no figure to the figure check (`tests/test_email_signoff.py`).
- **Changing the draft.** Declining with a reason, or editing the text on the approval card, sends the change back to the agent, which drafts again and asks again. Follow-up messages in an email chat stay in its session.
- **Delivery.** Every approved send (email, grievance, document request, Bima Bharosa or Ombudsman complaint) is written to the mock outbox, and the receipt says `delivery: local_only`. The claim's Activity tab lists it with its reference. Nothing is sent to the hospital, insurer or regulator.
- **Demo copy (optional).** When `ACS_CONNECTION_STRING`, `ACS_SENDER` and `DEMO_INBOX` are all set, `claimaudit/delivery.py` emails a copy of each send to `DEMO_INBOX` only, through Azure Communication Services Email. It runs after the approval and after the outbox record is written (one hook in `server._outbox`, which every send goes through), so the gating, figure checks and send-once rules are unchanged. The recipient is always `DEMO_INBOX`, whoever the letter names; the subject reads `[BimaAudit demo -> <party>] ...` and the body starts by saying it was not sent to that party. It runs in a background thread with a 10-second timeout and only logs the ACS operation id or the error, so a failure never affects the filing or the tool's result (`tests/test_delivery.py`). Unset, nothing leaves the computer. The copy carries the evidence as attachments: the filed record, `audit.json` (each deduction with its bill row and clause) and the bill or settlement file (each at most 2 MB).

Measured once, on 16 Dec 2026 with Grok 4.7 on `sample-settlement-pdf`: an email to the hospital with one requested redraft took 19.8 seconds of agent time (excluding the time waiting for a person) and 34,799 input tokens, of which 22,784 were read from the provider's cache, and 848 output tokens. This has not been run in the Docker stack.

## Government rules on screen

A rule made by the regulator or the government is shown as one, not as a policy term: its issuer, its reference, whether it is in force or superseded, and links to read it. It is shown whether or not anything breaks it.

- `GET /api/rules[?policy_id=…]` returns every rule in `policies/regulator_rules.yaml` with those fields, and the documents the escalation steps cite (the Master Circular on Protection of Policyholders' Interests, the Insurance Ombudsman Rules 2017, Bima Bharosa). With a policy, each rule carries a result: `conflict`, `no_conflict`, `per_claim` (tested on each claim, not on the wording) or `information` (a process rule). `GET /api/policy/{id}` carries the same list as `regulator_rules`.
- `official_url` is the issuing body's own publication: the Gazette of India for the Insurance Products Regulations 2024 and irdai.gov.in for the Health Insurance Master Circular of 29 May 2024. `source_url` remains the copy the cited paragraph was checked against. The five superseded circulars have no official link and are labelled as history.
- The list is for display only. `rights.rule_ref`, which feeds the audit and the tools the model sees, is unchanged.
- In the app: the chat lists the rules a turn's tools returned under the answer; the policy page lists all rules with that policy's result; a claim's **Your rights** tab lists the rules raised on the claim, then the rest.

## Other requests

- **Language.** The agent replies in the language the person writes in or asks for (Hindi, Marathi, Tamil and other Indian languages), and in English otherwise (rule 7 in `agent/instructions.md`; one sentence in the policy agent's instructions). Routing, tools and the engine do not change. The card, report, `action_summary` and `Result` line stay as the tools return them; amounts keep ₹ and Western digits, so `score.check_chat` checks a reply in any language the same way. Letters and emails stay in English. A message in another language is never the cached `Audit claim <id>` group (`tests/test_language.py`).
- Ask “If the room was ₹3,000/day, what would I get?” on `sample-settlement-pdf`. `what_if` uses a copy, never the real filing amount. Allowed changes include room or ICU rates and days, policy, sum insured and rows to remove. The launcher also serves `POST /api/what-if` and `GET /api/room-limits/{policy_id}`.
- Run `Import policy metro-care.pdf` before auditing `sample-policy-pdf` on a new installation. A quoted passage must match the wording, but a matching quote is not proof of a correct legal interpretation.
- Run `Audit all new claims` on `claim-auditor-batch`. A worker returns a structured row via `audit_row`. The parent can call `batch_summary`. [Historical measurements](fanout.json) on four cases found fan-out slower and more expensive than a single call. See [results](results.md).
- The hourly inbox watcher and daily 09:00 IST escalation watcher are **created paused in Docker**. Native `python scripts/setup_agent.py --schedule` sets the inbox to paused and escalation to active. The escalation agent checks open grievances and drafts at most three due complaints per run. Every filing still waits for approval. Read the [regulatory assumptions](regulatory-review.md).

## Answer cache

The launcher is a **single-user, local process**. Redis is an optional optimization; it is never the source of truth for a payment, approval or filing. The app distinguishes an answer replay from a model provider's prompt-cache token count.

Open **Settings → Answer cache** or `GET /api/cache`. A hit is labelled in chat. **Ask again** or **Re-audit live** passes `fresh: true` to `POST /api/runs`, bypassing the answer lookup. A successful fresh answer can replace the previous one.

For an uncached rehearsal or judging, set `JUDGE_MODE=1` and restart both processes. This disables application reads and writes, including the local policy cache and tool memoization. It does not change provider-side token accounting.

If Redis is missing or unavailable, claim requests run live. Only policy answers have a local fallback. [Configure Redis](setup.md#optional-redis-for-native-runs).

### Request flow

```text
POST /api/runs → reserve claim or policy in the launcher
     ├─ identical in-flight request → return existing run ID
     ├─ different active request for that selection → 409 with active run
     └─ standalone read → fingerprint inputs → Redis → local fallback (policy only)
            ├─ valid hit → done, cached=true, no session, zero model tokens
            └─ miss / bypass → TrueForge → tools → check evidence and fingerprint → save if safe
```

The lock protects only the reservation, not Redis, files or inference. Deduplication is per launcher, not distributed. Context-dependent follow-ups stay inside the original conversation and do not become reusable answers. Independent lookups can start a new run for the same selection. A saved answer has no conversation history; the next message starts a new session or another lookup.

| Entry | Lifetime | Replay rule |
|---|---:|---|
| Policy question | 24 hours | Successful reads of the selected policy only |
| Policy summary / definition on the lightweight route | 7 days | Same policy and instructions |
| Claim question / bill lookup | 30 minutes | Same case, successful read tools, numeric evidence checks |
| `Audit claim <id>` | 1 hour | Completed no-action audit, matching saved audit artifact; return only the tool card and report |
| What-if tool | 30 minutes | Same inputs and parameters; a hypothetical result cannot authorize a filing |
| PDF preview parse | 24 hours | Valid rows only; saving always reparses and checks the approval's review ID |

Only one-turn completed sessions with matching read calls and results can populate the answer cache. A question, approval, denial, stopped audit, unsupported tool, missing evidence or error disqualifies the answer. Actionable audits run live. An ordinary read-only question may describe a shortfall but cannot initiate an action. Writes and the filing verifier always use the live files. A tool cache hit inside a live session does not imply zero model tokens.

### Invalidation and privacy

Keys use SHA-256 over the normalized question, selection, task, supplied context, instructions, policy files and Python audit code. Claim entries also include case directory, file names and contents (including bills, settlements, facts, category overrides and replies), plus the outbox index. `audit.json` is an output, so audit-backed answers check its digest separately. The launcher compares the source fingerprint before and after live work and again on replay. Changing any policy can invalidate unrelated answers; this favors correctness over maximizing hits.

Redis values are encrypted and authenticated with Fernet and bound to their key. By default each process creates a temporary key, so restarting produces a cold Redis cache. For reuse across trusted processes configure the same dedicated `ANSWER_CACHE_KEY` (a Fernet key) and `ANSWER_CACHE_SCOPE`. Use separate keys and scopes for different owners. Do not reuse provider keys, commit credentials or expose Redis publicly. The existing local fallback stores up to 200 policy answers in `.cache/policy_answers.json` in plaintext; claim answers are never written there. Expiration prevents replay, not immediate deletion of local files.

This is not a multi-tenant authorization mechanism. A hosted deployment would need authenticated user identity, access checks before cache reads, tenant-specific storage and distributed coordination for concurrent work.

### Measurement and verification

`GET /api/cache` reports process-local hits, misses, saved token estimates, tool hits and cache errors. The hit ratio excludes bypasses. Optional `CACHE_PRICES_USD` is a JSON object keyed by the exact model ID. Each value supplies `input`, `output` and, when applicable, `cached` prices in USD per million tokens. The estimate uses the original successful attempt, not failed retries. The UI reports only priced hits; it does not assume a provider rate. The same prices give each run its `cost_inr` in `/api/runs` (all attempts, each at its own model’s rates, times `USD_INR_RATE`, default 85); an unpriced model gives `null`.

Run `python -m pytest -q tests/test_answer_cache.py tests/test_chat_scope.py` with the cache extra installed. For a live check, ask a policy question twice and repeat a no-action audit. Verify that the second run shows the cache source and has no session ID. Change a synthetic bill and confirm a miss. Deny a proposed grievance, repeat the audit and verify that the old decision is never replayed. Stop Redis and confirm a claim lookup still creates a live session.

## Launcher API

- `plain` on `/api/result/{case_id}`: a plain-English verdict, the money strip, the cuts grouped by reason and the next steps. It's built in `claimaudit/plain.py` from the engine result, with no model involved.
- `/api/overview`, `/api/claims`, `/api/grievances`, `/api/portfolio`, `/api/fanout` and `/api/bill-preview/{case_id}`.
- `POST /api/runs` starts a claim or policy run (`fresh: true` bypasses answer replay) and `POST /api/runs/route` says which kind of task a message is.
- `GET /api/runs` lists the newest 20 runs. Runs are saved to `runs.json` (newest 50, beside the answer cache or at `RUNS_FILE`) and reloaded at start; a run that was in progress when the launcher stopped comes back as `failed`, step "interrupted by a restart". Its TrueForge session is not resumed.
- `POST /api/cases` saves a new claim from the app as `cases/{case_id}/`. The body is `{case_id, files: [{name, data}]}` with each file in base64. It accepts only `claim.json`, `bill.csv`, `bill.pdf`, `settlement.csv`, `settlement.pdf`, `estimate.json` and `quote.csv`, up to 16,000,000 bytes together. It returns 409 for a name that already exists, compared without case, and never changes an existing claim. File contents are not checked on upload; the audit flags a bad or oversized file.
- `POST /api/cases/{id}/insurer-reply` and `POST /api/verify`.
- `/api/policies`, `/api/policy/{id}` and `/api/policy/{id}/pdf`.
- `/api/rules[?policy_id=…]`: the government rules the audit checks, each with its issuer, reference, status and links.
- `POST /api/verify` also takes `kind: "email"` with `party` and `subject`, the check the email tools apply.
- TrueForge fallbacks for the browser SDK: `/api/sessions`, `/api/sessions/{sid}/pending`, `POST /api/sessions/{sid}/approval`, `POST /api/sessions/{sid}/messages`, `POST /api/sessions/{sid}/answer`, `/api/schedules` (+ `/{name}/run`, `/{name}/runs`) and `/api/approvals`.

The routes are in `claimaudit/webapi.py` and `claimaudit/launcher.py`. Path parameters are checked against a regex. The body limit is 32,000 bytes, except 24,000,000 for `POST /api/cases`; the Docker Nginx proxy allows 24 MB. Browser POST origins are restricted to localhost or 127.0.0.1 on port 3000 or 4173.

`GET /api/cache` reports application cache mode and process-local counters. `GET /api/config` lists configured models, not proof of provider availability.

## Native rehearsal utilities

Use an isolated, synthetic workspace only. These commands target native services unless configured otherwise. Do not run them against the judges’ folders.

```bash
python scripts/measure_fanout.py --cases sample-normal,sample-settlement-pdf,sample-missing-docs,sample-trap-policy --dry-run
python scripts/measure_fanout.py --cases sample-normal,sample-settlement-pdf,sample-missing-docs,sample-trap-policy
```

`python scripts/live_run.py "Audit claim sample-normal"` uses model credits, automatically approves gated actions and answers questions. `--deny` denies approvals but **still answers questions**. For the judged run use the interactive app, not this script. `python scripts/mock_insurer.py sample-normal --decision rejected` simulates a reply after a mock filing.
