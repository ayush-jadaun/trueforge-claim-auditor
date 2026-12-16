# BimaAudit web app (`web/`)

React 19 + Vite front end for the claim auditor. The browser uses `/api` for the launcher and `/tf` for TrueForge. In the [Docker stack](../docs/setup.md#docker), Nginx serves the app at http://localhost:4173 and the separate TrueForge console is on http://localhost:18790. Do not start Vite preview on the same port.

## Native development

```bash
cd web
npm ci
npm run dev        # http://localhost:3000
npm run build      # production build in dist/
npm run preview    # serves dist/ on :4173 with the same proxy
npm test           # vitest: formatting, prompts, runs, select and TrueForge adapter
```

Start the launcher first (`python -m claimaudit.server`) and TrueForge on `:8790`.

## Environment

The Vite dev/preview server proxies:

| Path   | Target (default)          | Override         |
| ------ | ------------------------- | ---------------- |
| `/api` | `http://127.0.0.1:8765`   | `LAUNCHER_URL`   |
| `/tf`  | `http://localhost:8790` (prefix stripped) | `TRUEFORGE_URL` |

The launcher's POST origin check must allow `http://localhost:3000` (and `:4173` for preview).

## Query flags (kept for the browser tab)

- `?mock=1`: uses the built-in sample data (`src/dev/fixtures.js`). It does not touch the launcher or TrueForge. `?mock=0` turns it off.
- `?tf=launcher`: forces the launcher fallback for all TrueForge calls (`/api/sessions/...`, `/api/schedules/...`). `?tf=sdk` forces the JS SDK with no fallback. If you don't set either, the app tries the SDK through `/tf`. On a network error, 403, 404 or 5xx it switches to the launcher for the rest of the tab. A 400/409/413/422 counts as a real answer and does not trigger the switch.

## Approval code

Approvals normally go straight to TrueForge through `/tf`. When one goes through the launcher (after the switch above, with `?tf=launcher`, or when trusting a tool for a few minutes), the app asks for the code printed in the launcher terminal (`docker compose logs launcher` in Docker). The page keeps it in memory only and asks again after a reload or a wrong code.

## New chat

The start page lists claims and policies in two tabs. **Audit** (or **Estimate**) on a row starts a run in one click. **Upload claim** on the Claims tab adds a new claim without touching the `cases/` folder: choose or drop its files, check what each is saved as (`claim.json`, `bill.csv`, `bill.pdf`, `settlement.csv`, `settlement.pdf`, `estimate.json` or `quote.csv`; a file that is not an input is left out), and check the name, which is suggested from `claim_id`. **Upload and audit** saves the claim and starts `Audit claim <name>`; **Upload only** saves it and opens its brief. The rules are in `src/lib/upload.js`. Opening a claim or policy shows a brief with the next step and suggested questions, worked out in `src/lib/prompts.js` with no model call. A chat stays on one claim or one policy. Once a run has a session, the chat header shows **TrueForge session**, which opens that session (turns, tool calls and approvals) in the TrueForge console in a new tab. A repeated policy question can come back as a **Saved answer**. With Redis enabled, read-only claim questions and unchanged no-action audits may also be replayed. **Ask again** and **Re-audit live** send `fresh: true` to the original claim or policy. A replay creates no TrueForge session, so its chat has no **TrueForge session** button. The next message starts a new run. Context-dependent follow-ups in a live session keep their history. See [cache rules](../docs/architecture.md#answer-cache).

Under a finished live answer the chat shows the model, tokens in, the share read from the provider’s cache, tokens out and the run’s cost in rupees (`cost_inr` from `/api/runs`). The cost appears only when every attempt’s model has prices in `CACHE_PRICES_USD`; otherwise it is left out, never shown as ₹0. A saved answer shows no cost because no model was called.

## Emails and government rules

On an audited claim, **Email the hospital** and **Email the insurer** on the brief (or a typed message such as "Email the hospital about row 3") start an email chat. The agent drafts from the audit; the approval card shows the recipient, the subject and the text with every checked figure marked. **Don't send** with a reason, or **Edit**, asks for a new draft; **Approve & send** saves it once to the mock outbox. Messages typed in an email chat stay in that chat, so "make it shorter" changes the draft. The claim's Activity tab lists sent emails.

When a tool returns a regulator rule, the chat shows a **Government rules behind this answer** card under the reply: who made the rule, its reference, whether it is in force or superseded, and links to the official text and to the copy that was checked. The policy page lists every rule with that policy's result, and a claim's **Your rights** tab lists the rules raised on the claim and then the rest. A rule is listed whether or not anything breaks it. The logic is in `src/lib/rules.js` and `src/components/GovRules.jsx`.

## Routes

| Route | Screen |
| ----- | ------ |
| `/welcome` | Landing page (click the BimaAudit logo) |
| `/`, `/chat/:runId`, `/session/:sessionId` | Assistant (new chat, live run, any TrueForge session). `/?case=` and `/?policy=` open a brief directly |
| `/approvals`, `/approvals/:id` | Letters and emails waiting for your OK |
| `/claims/:caseId` | One claim: why it was cut, line by line, letter, rights, activity |
| `/escalations` | Open grievances, deadlines, escalation watcher |
| `/claims`, `/board` | All claims as a list or by stage |
| `/batch` | Inbox watcher / batch audit |
| `/policy/:policyId` | Policy reader (`?case=` highlights the clauses used in a claim) |
| `/overview` | Dashboard; the **Agent, live** footer shows the latest run’s model, time and rupee cost |
| `/settings` | Connection status, `MODEL_1` to `MODEL_3` (read-only; `EASY_MODEL` is not shown), cache status and reuse estimates, theme |

**On a phone (about 390px wide).** The sidebar folds to icons, the page never scrolls sideways, wide tables and the board scroll inside their own box, the chat header buttons scroll in one row, the cut list puts each verdict and amount under its label, and approval buttons wrap so **Approve & send** stays on screen. These rules sit in one `max-width: 640px` block at the end of `src/styles/app.css`; wider windows are unchanged.

## Rules the code follows

- The rules engine computes amounts. For direct `Audit claim <id>` replies with matching tool evidence, the chat can fall back to the tool card and report if the model changes a block or adds currency figures. This is not a general verifier for free-form replies.
- Model and file text is shown as plain text, never as HTML. Raw JSON is never shown to users.
- Filing tools require individual approvals and produce mock receipts. Temporary trust is limited to eligible record-keeping tools.
