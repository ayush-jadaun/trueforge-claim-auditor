# Dry run: the day before, and 10 minutes before the slot

The live run is 20 points, and a setup failure of our own caps it at 7. Do this on the demo laptop, on the venue network.

## 1. Start (three terminals)

```bash
python -m claimaudit.server                 # MCP tools :8000 (needs the connector's secret header) + launcher API :8765
python -m scripts.start_trueforge           # TrueForge :8790, with localhost and the Azure host allow-listed
npm --prefix web run dev                    # the app on http://localhost:3000
```

**Model host in the allow-list.** On NAT64 / IPv6-only networks (seen on our own Wi-Fi), TrueForge's SSRF guard blocks the model provider (`Outbound URL blocked for host ...`; feedback #16). `start_trueforge` adds only the Azure host. If Grok or Haiku is blocked, stop terminal 2 and start TrueForge with all three hosts:

```powershell
$env:OUTBOUND_URL_ALLOWED_HOSTS='["localhost","127.0.0.1","api.x.ai","gateway.truefoundry.ai","<resource>.services.ai.azure.com"]'
npx -y @truefoundry/trueforge@0.188.0
```

In bash, put the same `OUTBOUND_URL_ALLOWED_HOSTS='[...]'` in front of the `npx` command.

**Approval code.** Terminal 1 prints `Local web approval code for this launch`. Keep it at hand: the app asks for it when an approval goes through the launcher instead of straight to TrueForge. It changes at every restart.

## 2. Go / no-go

```bash
python scripts/setup_models.py              # once: Grok, DeepSeek and Haiku, from the keys in .env
python scripts/setup_agent.py --schedule    # once per TrueForge start: connector (with secret header) and agents
python scripts/demo_setup.py --ping         # must end with GO
```

`demo_setup.py` checks:
- TrueForge is reachable.
- The MCP server is up and refuses calls without its secret (401).
- The launcher and the page are up.
- Every model (`MODEL_1`, `MODEL_2` and `EASY_MODEL`) is configured in TrueForge, and with `--ping` each one actually answers through TrueForge.
- The main and batch agents exist, all 8 action tools need approval, and the batch agent cannot act. A missing escalation watcher or schedule is only a warning.
- TrueForge sees the MCP tools (32 expected).
- It **resets the demo state** (audits, extracted bills, insurer replies, mock outbox) and runs the offline test set (21/21).

If **model 1 answers NO**: is the model host in the allow-list? Is the key still valid (Settings → Models)? The app switches to Model 2 by itself, but only if it is configured and answers here. If **EASY_MODEL** answers NO, clear it in `.env` and restart the launcher; simple requests then use Model 1.

## 3. One full run per path (about 3 minutes)

1. **New chat** → **Audit** on `sample-normal` → read the letter → **Approve & send**. The chat shows *Grievance sent* with its reference.
2. **New chat** → **Audit** on `sample-trap-policy`. Check the two payables on the claim page. Choose **Don't send** with a reason (e.g. "make it shorter") and see a shorter letter come back for approval.
3. **New chat** → **Audit** on `sample-missing-docs` → approve the document request.
4. In TrueForge chat: `Audit claim sample-settlement-pdf` (the PDF letter).
5. **New chat** → **Policies** → pick a policy and ask a suggested question. Ask it again in a new chat: the second reply is marked **Saved answer**.

Then `python scripts/reset_demo.py` (clears the outbox, audits and refusal counters) and run `demo_setup.py` again.

## 4. Judges' inputs

Copy each folder into `cases/` (for example `cases/judge-normal`). Reload the app to see them under **New chat → Claims**. If a bill is a PDF, keep it as `bill.pdf`; the agent shows the parsed rows and waits for approval before saving them.

## 5. After the freeze

No code changes. Only `.env` values (keys, model names) and the allow-list may change, and only if `demo_setup.py --ping` says NO.
