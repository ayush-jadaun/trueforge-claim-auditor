# Six-minute demo and five-minute Q&A

Team Simpletons · BimaAudit on TrueForge

Finish the [preflight](dry-run.md) before freeze. On the Azure deployment, auto-deploy is paused before the slot so the approval code does not change. Keep the app, its matching TrueForge console and a labelled sample approval in separate tabs. Use only synthetic claims. The two unseen cases are the priority: do not wait for the first one to finish before starting the other.

| Time | Show | Explain |
|---|---|---|
| 0:00–0:40 | Load both inputs: copy each folder under `cases/`, or use **Upload claim** in a separate tab for each. Start each with `Audit claim <id>` (**Upload and audit** sends it). | These are the judges’ inputs, with the same instruction as our samples. |
| 0:40–1:20 | Click **TrueForge session** in the chat header to open the session and its tool calls. | The model selects tools and drafts the explanation. Python applies the contract in a fixed order. |
| 1:20–2:30 | On the normal claim, trace one deduction from the bill row to its policy clause. | Show billed, admissible, payable, insurer payment and the signed difference. Use the actual result, not a memorized number. |
| 2:30–3:30 | Open the hard claim. | Show the disputed row or the exact flag and correction. If information is missing, leave the question open. A blocked claim is not a zero-rupee settlement. |
| 3:30–4:30 | Show an approval in TrueForge and accept or decline it. If neither claim triggers one, use the labelled sample. | Read the request and amount. Show a local receipt only if approved. A denial is not a filing. |
| 4:30–5:15 | If time allows, show `sample-settlement-pdf` separately. | The pharmacy difference is ₹7,500 gross. The extra ₹750 co-pay makes the net shortfall ₹6,750. This is not the judges’ result. |
| 5:15–6:00 | Return to the unseen sessions and show the [score and evidence](results.md). | Distinguish the offline checks from live results. If either is still running, return to it during Q&A. |

## Questions to expect

- **Can the model invent a number?** Yes, in prose. The engine, card and report are deterministic. The app can fall back to matching tool evidence on direct audit responses. The filing tool separately reruns the audit and checks the draft. Show the actual evidence.
- **What if the provider stalls?** Before approval, the launcher may retry or switch models in a new session. After an approval request, it will not auto-replay. Check the original session and mock outbox. Direct TrueForge runs use the registered model only.
- **Was this cached?** Judge mode bypasses application caches. A saved answer in normal operation is labelled, creates no new session and consumes no model tokens. Provider prompt caching is separate.
- **Which model?** The Azure deployment runs DeepSeek V4.1 Flash on Azure AI Foundry first, Grok 4.7 as fallback and Haiku 4.5 for simple reads such as "Show my bill rows", all through TrueForge. Grok 4.7 led an earlier rehearsal. Show the actual session, not just the configured slots.
- **What does it cost?** Each run shows its own rupee cost in the chat. One DeepSeek audit on the Azure deployment on 16 December cost ₹0.68 (USD rates in `.env`, ₹85 per USD). That is not a Grok price.
- **Does it speak Hindi?** Ask in Hindi or another Indian language and the agent replies in it. The figures, card, report and letters stay the same and in English, so they remain checkable.
- **Where does an approved letter go?** To the mock outbox. On the deployment a copy is also emailed to one team-owned demo inbox with the evidence attached (the filed record, audit.json and the bill and settlement files). Nothing reaches a real insurer or hospital.
- **What are the limits?** Text-table PDFs only, synthetic policies, no real delivery or legal decision. The local app is not multi-tenant. Disabling agent memory does not isolate one person’s records from another user on the same installation.

Only results visible by the end of Q&A count. If the team’s setup fails, disclose it. A backup recording is not a live result and caps the live-run criterion at 7/20. Do not edit code, prompts or settings during the slot.
