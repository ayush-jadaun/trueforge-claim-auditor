# Dry run: the day before, and 10 minutes before the slot

The live run is 20 points, and a setup failure of our own caps it at 7. Do this on the demo laptop, on the venue network.

## 1. Start (three terminals)

```bash
python -m claimaudit.server                 # MCP tools :8000 (needs the connector's secret header) + launcher API :8765
OUTBOUND_URL_ALLOWED_HOSTS='["localhost","127.0.0.1","<model host>"]' npx -y @truefoundry/trueforge@0.188.0
npm --prefix web run dev                    # the page on http://localhost:3000
```

**Model host in the allow-list.** On NAT64 / IPv6-only networks (seen on our own Wi-Fi), TrueForge's SSRF guard blocks the model provider (`Outbound URL blocked for host ...`; feedback #16). Put the model's host in the list, e.g. `<resource>.services.ai.azure.com` for Azure AI Foundry. It does no harm on other networks, so always include it.

PowerShell: `$env:OUTBOUND_URL_ALLOWED_HOSTS='["localhost","127.0.0.1","<model host>"]'; npx -y @truefoundry/trueforge@0.188.0`

## 2. Go / no-go

```bash
python scripts/setup_agent.py --schedule    # once per TrueForge start: connector (with secret header) and agents
python scripts/demo_setup.py --ping         # must end with GO
```

`demo_setup.py` checks:
- TrueForge is reachable.
- The MCP server is up and refuses calls without its secret (401).
- The launcher and the page are up.
- Every model in the chain is configured in TrueForge, and with `--ping` each one actually answers through TrueForge.
- Both agents exist, all 7 action tools need approval, and the batch agent cannot act.
- TrueForge sees all MCP tools.
- It resets the demo state and runs the offline test set (36/36).

If **model 1 answers NO**: is the model host in the allow-list? Is the key still valid (Settings → Models)? The page's fallback switches to Model 2/3 by itself, but only if they are configured and answer here.

## 3. One full run per path (about 3 minutes)

1. Page → `sample-normal` → **Run** → **Review & approve in TrueForge** → Approve once. The page shows *Finished*; *Actions taken* shows the grievance reference.
2. Page → `sample-trap-policy` → Run. Check the *Rules you can question* tab and the two payables; deny with a reason (e.g. "make it shorter") and see a shorter letter come back for approval.
3. Page → `sample-missing-docs` → Run → approve the document request.
4. In TrueForge chat: `Audit claim sample-settlement-pdf` (the PDF letter).

Then `python scripts/reset_demo.py` (clears the outbox, audits and refusal counters) and run `demo_setup.py` again.

## 4. Judges' inputs

Copy each folder into `cases/` (for example `cases/judge-normal`). The page's case list reloads when you open the page. If a bill is a PDF, keep it as `bill.pdf`; the agent shows the parsed rows and waits for approval before saving them.

## 5. After the freeze

No code changes. Only `.env` values (keys, model names) and the allow-list may change, and only if `demo_setup.py --ping` says NO.
