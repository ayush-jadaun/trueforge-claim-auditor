# BimaAudit web app (`web/`)

React 19 + Vite front end for the claim auditor. It talks to the launcher (`claimaudit/server.py`, port 8765) for claims, audits and runs, and to TrueForge (port 8790) for chat sessions, approvals and schedules.

## Run

```bash
cd web
npm install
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

Approvals normally go straight to TrueForge through `/tf`. When one goes through the launcher (after the switch above, with `?tf=launcher`, or when trusting a tool for a few minutes), the app asks for the code printed in the launcher terminal. The page keeps it in memory only and asks again after a reload or a wrong code.

## New chat

The start page lists claims and policies in two tabs. **Audit** (or **Estimate**) on a row starts a run in one click. Opening a claim or policy shows a brief with the next step and suggested questions, worked out in `src/lib/prompts.js` with no model call. A chat stays on one claim or one policy. A repeated policy question can come back as a **Saved answer**, with **Ask again** to call the model.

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
| `/overview` | Dashboard |
| `/settings` | Connection status, `MODEL_1` to `MODEL_3` (read-only; `EASY_MODEL` is not shown), theme |

## Rules the code follows

- Every ₹ figure comes from the API. The UI only formats it (Indian grouping).
- Model and file text is shown as plain text, never as HTML. Raw JSON is never shown to users.
- Nothing is sent without an explicit Approve click.
