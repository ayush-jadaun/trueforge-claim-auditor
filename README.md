# BimaAudit · Claim Auditor on TrueForge

Built by **Team Simpletons** for the Forge-a-thon Finale (IIT Bombay, 16 December 2026): **Ayush Jadaun** (lead), **Abhay Agarwal** and **Arnav Raj**.

A hospital bills ₹78,000. The insurer pays ₹37,350. What can the patient question? In [this synthetic claim](cases/sample-settlement-pdf), the policy permits a room-related reduction on surgery but not on pharmacy. After co-pay, the engine calculates ₹44,100 payable and a **₹6,750 shortfall**. BimaAudit shows the rows and policy clauses, drafts a grievance and waits for the policyholder’s decision.

**Use synthetic data only.** No payments or real filings are made. Approved letters and emails go to a mock outbox; when `DEMO_INBOX` is set, a copy is also emailed to that one team-owned demo inbox, never to the insurer, hospital or regulator. Prompts and tool results can reach the configured model provider. The policy packs are fictional; this is not legal advice.

[Judge rubric](RUBRIC.md) · [Expected answers](tests/cases) · [Results](docs/results.md) · [Demo checklist](docs/dry-run.md) · [Documentation index](docs/README.md)

## Start with Docker

Requirements: Git, Docker with Compose v2 or newer, and access to a tool-calling model through TrueForge. The host does not need Python, Node or Redis. On a fresh checkout:

```bash
git clone https://github.com/ayush-jadaun/trueforge-claim-auditor.git
cd trueforge-claim-auditor
cp .env.example .env
```

Edit `.env` before starting. **Choose one primary model.** For the template default, supply the Azure key and HTTPS endpoint and check that the deployment name matches. For Grok alone, set `MODEL_1=claim-grok/grok-4-7` and supply `XAI_API_KEY`. Leave unused keys and optional slots empty. Do not overwrite an existing `.env`.

```bash
docker compose up -d --build --wait
docker compose ps -a
docker compose run --rm score
```

Open [BimaAudit](http://localhost:4173) and [TrueForge](http://localhost:18790). Five services should be healthy; `setup` exits with code 0 after registering providers, the MCP connector, three agents and two paused schedules. The last command is an **offline** check: 21 fixtures, one score, no model credits. If the app asks for an approval code, read it privately from `docker compose logs launcher`.

[Docker operations](docs/setup.md#docker) · [Native setup without Docker](docs/setup.md#native)

## Input card

Put one synthetic reimbursement claim in `cases/<id>/`, or add it in the app with **New chat → Claims → Upload claim**, which writes the same folder. Supply `claim.json` (policy, age, insured and remaining cover, dates, stay lengths, procedure, pre-existing status, stated total, amount paid and submitted documents) and an itemised `bill.csv` with `row,date,category,description,qty,rate,amount`, or a text-table `bill.pdf`. Category may be blank. Limits: 300 rows, 2 MB per CSV, 10 MB per PDF and 200 KB for the claim JSON. A settlement breakdown is optional. See the [rubric](RUBRIC.md) for accepted variants, hand calculations, tolerances and unusual cases.

| Try this instruction | Expected payable | Paid | Next step |
|---|---:|---:|---|
| [Audit claim sample-normal](cases/sample-normal) | ₹39,200 | ₹35,000 | Propose a ₹4,200 grievance |
| [Audit claim sample-missing-docs](cases/sample-missing-docs) | ₹18,000 | ₹12,000 | Request documents before a grievance |
| [Audit claim sample-settlement-pdf](cases/sample-settlement-pdf) | ₹44,100 | ₹37,350 | Challenge the pharmacy cut; request ₹6,750 net |

The [other samples](cases) cover a PDF bill, policy conflicts, a pre-admission estimate and an imported policy. Run `Import policy metro-care.pdf` before using `sample-policy-pdf`. The estimate uses `estimate.json` and `quote.csv` instead of a reimbursement claim.

## Run an unseen claim

1. **Before the freeze**, set `JUDGE_MODE=1` in `.env` and run `docker compose up -d --wait`. Confirm [cache status](http://localhost:4173/api/cache) says `judge`. Keep settings, prompts and code unchanged after the freeze.
2. Add each new input under a unique name, without previous outputs or expected answers. Either put its folder under `cases/` (the Docker bind mount picks it up without a rebuild), or use **New chat → Claims → Upload claim**: choose the claim's files, check the name and select **Upload and audit**. The upload takes only the input files, never replaces an existing claim and sends the same `Audit claim <id>` instruction.
3. For a folder added by hand, select **Audit** in **New chat → Claims** or type **`Audit claim <id>`**. Use the same instruction for samples and both unseen cases. Start both at handover in separate tabs.
4. Open the TrueForge session. Check the payable, shortfall, flags, row citations and proposed action. Show a human approval or refusal. A safe stop shows the problem without inventing a payable. If neither case needs an approval, demonstrate one separately on a labelled sample.

## What runs where

- **TrueForge 0.188.0** runs every model call. A fresh audit creates a session. The model orchestrates tools and drafts text; Python computes the numbers. The report and `audit.json` are the evidence, not a model’s paraphrase.
- **[32 MCP tools](docs/architecture.md)** include eight approval-gated operations. The filing tools recheck the live claim and write only to a mock outbox. The batch agent cannot file. The escalation watcher can draft due complaints; each filing still needs approval.
- **[Emails to the hospital or the insurer](docs/architecture.md#emails-to-the-hospital-or-the-insurer)** are written by a separate email agent. Ask "Email the hospital about row 3" on an audited claim. It has three tools on their own MCP connector (`email_brief`, `check_email` and the approval-gated `send_email`), so the audit, batch and watcher agents above are unchanged and cannot send one. Every figure in an email is checked against the audit, and an approved email is written to the mock outbox (plus the optional copy to the one demo inbox above). An email is signed with `policyholder_name` from `claim.json` when it is given, and "address it to Ms Rao, Grievance Officer" sets the salutation ("Dear Ms Rao,").
- **Replies in Indian languages:** write in Hindi, Marathi, Tamil or another language (or ask for one, e.g. `क्लेम <id> का ऑडिट करें और जवाब हिंदी में दें`) and the agent explains in that language. The audit itself, every figure, the card, the report and the `Result` line are the same as for English; letters and emails to the insurer or hospital stay in English and pass the same figure checks. Only the exact English `Audit claim <id>` can be replayed from the answer cache, so a request in another language always runs live.
- **[Government rules](docs/architecture.md#government-rules-on-screen)** are shown as such in the app: who made the rule, its reference, whether it is in force and a link to the official text, whether or not anything breaks it.
- **[Redis](docs/architecture.md#answer-cache)** can reuse grounded policy and claim reads, validated previews, what-if calculations and unchanged no-action audits. Answer replays are labelled and use no new model tokens. **Ask again** or **Re-audit live** bypasses the saved answer. A missed or unavailable cache does not prevent a live run. Local JSON fallback is policy-only.
- **[Web app](web/README.md)** uses React and the TrueForge JS SDK. Nginx proxies `/api` to the launcher and `/tf` to TrueForge. The app is single-user and local, not a hosted insurance service.

### Model routing

| Setting | Value | Key in `.env` | Used for |
|---|---|---|---|
| `MODEL_1` | `azure-foundry/deepseek-v4-1-flash-2` (template default and the deployed app) | `AZURE_FOUNDRY_API_KEY`, `AZURE_FOUNDRY_ENDPOINT`, `AZURE_FOUNDRY_MODEL` | Audits, coverage questions, letters and actions |
| `MODEL_2` | `claim-grok/grok-4-7` (the deployed app; led the 16 Dec panel) | `XAI_API_KEY` | Backup when Model 1 fails |
| `EASY_MODEL` | `claim-tfy/haiku-4-5` (the deployed app) | `TRUEFOUNDRY_API_KEY` | Simple read-only requests |

This table shows the rehearsal configuration, not the defaults in [.env.example](.env.example). Only `MODEL_1` is required. The web launcher can switch to `MODEL_2` and optional `MODEL_3` before an approval request; after one it stops on failure rather than replaying a decision. Direct TrueForge sessions use their registered model. `EASY_MODEL` handles greetings, arithmetic (computed in Python), definitions and explicit reads, not claim audits.

**Cost per run.** `GET /api/runs` includes `cost_inr` for each run: for every attempt, (tokens in − cached) × input rate + cached × cached rate + tokens out × output rate, using that attempt’s model in `CACHE_PRICES_USD` (USD per million tokens, the same prices the cache page uses), converted at `USD_INR_RATE` (default 85, the rate used in [results](docs/results.md)). If any attempt’s model has no price, or the run was a saved answer, `cost_inr` is `null` and the app shows no cost. No provider price is built in.

**Runs survive a restart.** The launcher saves its newest 50 runs to `runs.json` next to the answer cache (`ANSWER_CACHE_DIR`: `/state/cache` on the Docker `state` volume, `.cache/` locally; `RUNS_FILE` overrides the path), at most once every 2 seconds and only when a run changed. After a restart or redeploy `GET /api/runs` still lists them. A run that was still going (queued, running or waiting for an approval or answer) is not resumed: it comes back as `failed` with the step "interrupted by a restart", and the app offers to start it again. A missing or unreadable file is logged and the launcher starts with no runs.

## Verification and limitations

Run **`docker compose run --rm score`** or, in a native Python environment, **`python -m claimaudit.score`**. Each [fixture](tests/cases) has an `expected.json`; [this example](tests/cases/j03-normal/expected.json) checks the settlement dispute. The offline scorer reports differences and exits nonzero on failure. It does not test model quality or approvals.

On 16 December, the engine passed **21/21** published scenarios, **6/6** holdouts and **30/30** reliability cases. A separate reference agreed on **1,000/1,000** generated inputs (seed 161226). [Results and live limitations](docs/results.md) distinguish those checks from live sessions, retries and measured costs. The [verification guide](docs/testing-guide.pdf) explains how to repeat the checks.

Scanned bills are unsupported. Unknown categories need human input. A model can still make mistakes in prose. The [regulatory review](docs/regulatory-review.md) distinguishes historical comparisons from current obligations. Real reimbursement depends on the actual contract.

## Deploy and CI

**CI.** [.github/workflows/ci.yml](.github/workflows/ci.yml) runs on every push and pull request to `main`: `python -m pytest -q` and `python -m claimaudit.score` on Python 3.12, then `npm test` and `npm run build` in `web/` on Node 24.

**Azure VM.** `./deploy/deploy.sh infra` creates the VM with Terraform, and `./deploy/deploy.sh push` ships the committed code and your `.env`, starts the Compose stack and puts Caddy (HTTPS and a password) in front. `./deploy/deploy.sh info` prints the URL and login. Secrets stay in the git-ignored `deploy/.secrets/`.

**CD (pull mode).** `push` also installs a systemd timer on the VM. Every 2 minutes, [deploy/autodeploy.sh](deploy/autodeploy.sh) fetches `main` from GitHub. If `main` has moved and every CI check on that commit passed, it updates the code in `/opt/bimaaudit/app` (`.env` and case files are kept) and runs `docker compose up -d --build`. GitHub needs no secrets and no SSH access. A failed commit is skipped until a newer one lands. Logs: `journalctl -u bimaaudit-autodeploy`.

**Demo email delivery (optional, not in Terraform).** An Azure Communication Services email resource sends the demo copies (see [docs/architecture.md](docs/architecture.md#emails-to-the-hospital-or-the-insurer)). It was created with the Azure CLI (`az extension add --name communication`):

```bash
az communication email create -n <prefix>-email -g <rg> --location global --data-location India
az communication email domain create --domain-name AzureManagedDomain --email-service-name <prefix>-email -g <rg> --location global --domain-management AzureManaged
az communication create -n <prefix>-acs -g <rg> --location global --data-location India
az communication update -n <prefix>-acs -g <rg> --linked-domains <domain resource id>
az communication list-key -n <prefix>-acs -g <rg> --query primaryConnectionString -o tsv
```

Put `ACS_CONNECTION_STRING`, `ACS_SENDER` (`DoNotReply@<fromSenderDomain>`) and `DEMO_INBOX` in the VM's `.env` only; Compose passes them to the `mcp` service.

**Pause CD before a demo:** on the VM, run `touch /opt/bimaaudit/PAUSE`; remove the file to resume. To stop it completely, run `sudo systemctl disable --now bimaaudit-autodeploy.timer`.

## See it

The app on a live run with Grok 4.7 and synthetic claims, 16 December 2026.

| Start a chat: pick a claim or policy | Audit result in the chat |
|---|---|
| ![start page](docs/img/start.png) | ![audit result](docs/img/audit-card.png) |
| **Every letter waits for your approval** | **Insurer's letter, line by line** |
| ![approval](docs/img/approval.png) | ![insurer's letter](docs/img/letter-rebuttal.png) |
| **Pre-admission estimate with a cheaper room** | **Escalations and the daily watcher** |
| ![estimate](docs/img/estimate.png) | ![escalations](docs/img/escalation.png) |
| **Batch inbox and portfolio** | **Policies you can ask about** |
| ![batch](docs/img/batch.png) | ![policies](docs/img/policies.png) |

## Components and reuse

- TrueForge and its Python and JS SDKs, MCP Python SDK, pdfplumber, fpdf2, PyYAML, React, Vite, Nginx and Redis. [Tool contracts](docs/architecture.md) · [Timed demo](docs/demo-script.md) · [Historical design evaluations](docs/README.md).
- **AI coding tools:** built with AI coding assistance (Claude Code).
