# BimaAudit web app (`web/`)

React 19 + Vite front end for the claim auditor. It talks to the launcher (`claimaudit/server.py`, port 8765) for claims, audits and runs, and to TrueForge (port 8790) for chat sessions, approvals and schedules.

## Run

```bash
cd web
npm install
npm run dev        # http://localhost:3000
npm run build      # production build in dist/
npm run preview    # serves dist/ on :4173 with the same proxy
npm test           # vitest: format helpers + TrueForge adapter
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

## Routes

| Route | Screen |
| ----- | ------ |
| `/`, `/chat/:runId`, `/session/:sessionId` | Assistant (new chat, live run, any TrueForge session) |
| `/approvals`, `/approvals/:id` | Letters and emails waiting for your OK |
| `/claims/:caseId` | One claim: why it was cut, line by line, letter, rights, activity |
| `/escalations` | Open grievances, deadlines, escalation watcher |
| `/claims`, `/board` | All claims as a list or by stage |
| `/batch` | Inbox watcher / batch audit |
| `/policy/:policyId` | Policy reader (`?case=` highlights the clauses used in a claim) |
| `/overview` | Dashboard |
| `/settings` | Connection status, model chain (read-only), theme |

## Rules the code follows

- Every ₹ figure comes from the API. The UI only formats it (Indian grouping).
- Model and file text is shown as plain text, never as HTML. Raw JSON is never shown to users.
- Nothing is sent without an explicit Approve click.
