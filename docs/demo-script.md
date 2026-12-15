# Demo script: 6 minutes, then 5 minutes of questions

Team Simpletons · BimaAudit (Claim Auditor) on TrueForge. Slide numbers refer to `docs/presentation/BimaAudit-6-slides.pptx`.

The live run on the judges' inputs is worth 20 points, so **start the agent on the judges' normal case in the first minute** and talk while it runs.

## Before the slot (≈10 min before)
1. Start the three terminals as in `docs/dry-run.md`: `python -m claimaudit.server`, `python -m scripts.start_trueforge` and `npm --prefix web run dev`.
2. Run `python scripts/demo_setup.py --ping`. It must print **GO**, with Grok, DeepSeek and Haiku all answering. **It clears earlier audits and the mock outbox, so run it before preparing tabs B to D.**
3. Browser tabs:
   - **Tab A:** the app, http://localhost:3000, on **New chat**. Start runs here, because the app switches model by itself. Keep the approval code from terminal 1 at hand in case the app asks for it. Backup: TrueForge → Agents → claim-auditor → Try.
   - **Tab B:** a finished `sample-settlement-pdf` session (insurer-letter rebuttal).
   - **Tab C:** a finished escalation session.
   - **Tab D:** a finished estimate session.
   - **Tab E:** slides.
4. When the judges hand over their two inputs, copy the folders into `cases/`, for example `cases/judge-normal`, `cases/judge-hard`. If a bill is a PDF, keep it as `bill.pdf`. Reload the app and check that both claims appear under **New chat → Claims**.

## The 6 minutes
| Time | Who | What to show | What to say |
|---|---|---|---|
| 0:00–0:20 | Speaker 1 | Tab A | **New chat**, press **Audit** on the judges' normal claim, then switch to slides. *"Let's start on your case right away."* |
| 0:20–1:00 | Speaker 1 | Slide 2 (problem) | "Bill ₹2.4 lakh, insurer paid ₹1.6 lakh, letter says 'as per policy terms'. Room-rent caps cut doctor and nursing fees in proportion. Nobody checks." |
| 1:00–1:50 | Speaker 2 | Slide 3, then Tab A | "Deterministic engine behind MCP tools; the model never computes a number. Every rupee cites a bill row and a policy clause." Click **Show steps** to show the tool calls. |
| 1:50–2:40 | Speaker 2 | Tab A, approval prompt | "Anything that leaves the system waits for you." Read the first lines of the grievance, then click **Approve & send**. Open **Full audit** and point at the totals and the cuts with their clauses. |
| 2:40–3:30 | Speaker 1 | Tab A | **New chat**, press **Audit** on the judges' hard claim. Expected: it stops with flags and a **Fix:** line, or it asks a question (unknown item, where you click **Stop**). "It refuses to guess." |
| 3:30–4:30 | Speaker 2 | Tabs B, C | B: "Give it the insurer's letter: it rebuts every line. This policy excludes pharmacy from proportional deductions, so that's ₹7,500 over-deducted." C: "Check the grievance history first. If the mock reference is missing, show the warning and stop." |
| 4:30–5:15 | Speaker 1 | Tab D | "Before admission: you'd pay ₹33,900. Pick a room within your limit and you save ₹27,300." |
| 5:15–6:00 | Speaker 2 | Slide 6 | "All 21 published cases pass, and a separate checker agreed on 1,000 generated claims. In our 15 December rehearsal, with DeepSeek as the main model, 19 of 20 new cases finished, at about ₹1.14 each." |

## Questions: likely ones and short answers
- **What if the model makes up a number?** It can't affect the result. Numbers come from tools; the card is built by the tools; the grievance tool re-runs the audit and refuses if it doesn't support the action.
- **Which models, and why three?** Grok 4.7 runs audits and drafts letters. DeepSeek V4.1 Flash on Azure takes over if Grok fails. Claude Haiku 4.5 answers simple read-only requests such as "show my bill rows". The engine calculates every amount, so changing the model can't change a figure.
- **What does a claim cost?** About ₹1.14 in our 15 December rehearsal, which ran on DeepSeek. We haven't measured it with Grok, so say that if asked.
- **What happens when a model fails?** Before any approval request, the app starts a fresh session on the next model. After an approval request it never retries by itself, so nothing can be sent twice.
- **Can one chat see another?** No. Each chat covers one claim or one policy, and agent memory is off. Policy chats get five read-only tools.
- **Why did that answer come back instantly?** Repeated policy questions replay a saved answer while the policy files are unchanged. It is labelled **Saved answer**, and **Ask again** calls the model.
- **TrueForge features used:** MCP tools with approval by name, generative-UI cards, `ask_user_question`, sub-agents (batch agent), schedules (inbox and escalation watchers), deferred tool loading, and a second agent with actions disabled by config.
- **Real policies differ:** a policy wording PDF can be imported. Code checks that every rule's quote is word for word in the PDF and contains the rule's number, and a human approves the pack.

## If something fails
- **Network or model down:** show sessions B, C and D (already finished) and the `python -m claimaudit.score` output, and say so honestly. The live-run score is capped at 7/20 if we rely on a backup.
- **Agent ends with an error:** if no approval was requested, press **Audit** again. If one was, check the original session and the mock outbox first. Don't run `demo_setup.py` during the slot, because it clears the audits and the outbox. Never edit code.
- **Backup recording** (make it before the day): press Win+G in Windows, then Capture → Record. Record a full run of the above on `sample-normal` and `sample-settlement-pdf`, and keep it under 3 minutes.
