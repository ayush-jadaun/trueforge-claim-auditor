# Demo laptop checklist

**Finish all setup, configuration and testing before 11:00 AM IST on 16 December 2026.** Choose one stack. Native and Docker share the host claim folders but not the same TrueForge database or mock outbox. Do not process the same claim in both.

## Docker (recommended)

1. Follow [Docker setup](setup.md#docker). Confirm `docker compose ps -a` shows five healthy services and a successful setup job. Use http://localhost:4173 and http://localhost:18790.
2. Run `docker compose run --rm score`. Expect `Score: 21/21`. This does not consume credits or demonstrate a live model.
3. With host Python, `python scripts/check_docker.py` checks the proxy and configured model names. Before enabling judge mode, `python scripts/check_docker.py --live` exercises a fresh policy lookup and a Redis replay. This spends model credits and does **not** prove the backup provider is available.
4. Set `JUDGE_MODE=1` in `.env` and run `docker compose up -d --wait`. Confirm `http://localhost:4173/api/cache` reports `judge`. If prompted for an approval code, retrieve it privately with `docker compose logs launcher`. It changes when the launcher restarts.

## Native alternative

Follow [native setup](setup.md#native). Set `JUDGE_MODE=1` before starting services. Confirm http://localhost:3000 and http://localhost:8790 respond. The launcher terminal prints the approval code. Check `http://127.0.0.1:8765/api/cache` for `judge`.

`python scripts/demo_setup.py --ping` is a **destructive rehearsal utility** for a disposable native checkout. It re-registers agents, probes configured models, runs offline scoring and calls `reset_demo.py`. That removes audits, extracted bills, overrides, simulated replies and the native mock outbox. It does not clear the Docker outbox, confirmed facts or all caches. Do not run it on prepared evidence or the shared Docker case tree. A warning for an optional service is not proof it works.

If an Azure host is blocked, check the configured resource’s HTTPS endpoint and restart with `python -m scripts.start_trueforge` before freeze. Use only approved provider hosts. Do not change settings during judging.

## Azure deployment

The app is at https://bimaaudit.ayushjadaun.com behind a password, with the TrueForge console on port 8443. Main redeploys itself within two minutes after CI passes. Before the slot, pause that with `touch /opt/bimaaudit/PAUSE` on the VM, then read the current approval code with `docker logs bimaaudit-launcher-1 2>&1 | grep "approval code" | tail -1`. A redeploy restarts the launcher and changes the code. Approved letters also go as a copy, with evidence attached, to the demo inbox set in the VM's `.env`; check it arrives during the rehearsal. The Azure-managed sending domain has a low hourly limit: after repeated tests on 16 December it answered HTTP 429, so send no test emails in the hour before the slot. A failed copy is logged and does not block the filing.

## Rehearse the live path before freeze

- Start `Audit claim sample-normal`. Expect ₹39,200 payable and ₹4,200 shortfall. Deny a grievance and check no new receipt exists. If testing approval, use a separate synthetic copy and check the mock reference.
- Start `Audit claim sample-missing-docs`. Check the document list and the proposed request. Review `sample-settlement-pdf` for the pharmacy deduction and net shortfall. A PDF **bill** requires review before saving extracted rows; an insurer’s settlement PDF is a different input.
- Click **TrueForge session** in the chat header and confirm the session shows tool calls. A chat without that button was a saved answer and has no session, which means judge mode is off. Keep a clearly labelled sample approval available in case neither unseen input needs one. Use the [timed script](demo-script.md). Do not use scripted auto-approval for the live demonstration.

## At handover

Copy only the two unseen inputs into fresh `cases/<id>/` folders, reload the claims list and start both with `Audit claim <id>` immediately. Or use **New chat → Claims → Upload claim** once per input and select **Upload and audit**, which sends the same instruction. Rehearse the upload with a copy of `sample-normal` under a new name before the freeze. Show each result before Q&A ends. A hard case can stop or ask; do not invent answers. After freeze, only normal user operations are allowed: load the inputs, enter the same instruction, and approve or decline steps. **No changes to code, prompts, models, keys, network allowlists or settings.**
