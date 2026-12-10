# Demo script: 6 minutes, then 5 minutes of questions

Team Simpletons · Claim Auditor on TrueForge.

The live run on the judges' inputs is worth 20 points, so **start the agent on the judges' normal case in the first minute** and talk while it runs.

## Before the slot (≈10 min before)
1. Open terminal 1 and run `python -m claimaudit.server`. Open terminal 2 and start TrueForge with the allow-list setting (see the README).
2. Run `python scripts/demo_setup.py --ping`. It must print **GO** (see `docs/dry-run.md`).
3. Browser tabs:
   - **Tab A:** the page, http://localhost:3000 (start runs here; it shows the model chain and switches model by itself), or TrueForge → Agents → claim-auditor → Try.
   - **Tab B:** a finished `c19` session (insurer-letter rebuttal).
   - **Tab C:** a finished escalation session.
   - **Tab D:** a finished estimate session.
   - **Tab E:** slides.
4. When the judges hand over their two inputs, copy the folders into `cases/`, for example `cases/judge-normal`, `cases/judge-hard`. If a bill is a PDF, keep it as `bill.pdf`.

## The 6 minutes
| Time | Who | What to show | What to say |
|---|---|---|---|
| 0:00–0:20 | Speaker 1 | Tab A | Type `Audit claim judge-normal` and press Enter, then switch to slides. *"Let's start on your case right away."* |
| 0:20–1:00 | Speaker 1 | Slide 2 (problem) | "Bill ₹2.4 lakh, insurer paid ₹1.6 lakh, letter says 'as per policy terms'. Room-rent caps cut doctor and nursing fees in proportion. Nobody checks." |
| 1:00–1:50 | Speaker 2 | Slide 3, then Tab A | "Deterministic engine behind MCP tools; the model never computes a number. Every rupee cites a bill row and a policy clause." Expand **Agent steps** to show the tool calls. |
| 1:50–2:40 | Speaker 2 | Tab A, approval prompt | "Anything that leaves the system waits for you." Read the first lines of the grievance, then click **Approve once**. Point at the **card**: KPIs, chart, deductions with clauses. |
| 2:40–3:30 | Speaker 1 | Tab A | Type `Audit claim judge-hard`. Expected: it stops with flags and a **Fix:** line, or it asks a question (unknown item, where you click **Stop**). "It refuses to guess." |
| 3:30–4:30 | Speaker 2 | Tabs B, C | B: "Give it the insurer's letter: it rebuts every line. Pharmacy can never be cut by proportionate deduction, so that's ₹7,500 over-deducted." C: "Insurer rejected the grievance: the Ombudsman, Rule 14(3), deadline computed, and the complaint filed after approval." |
| 4:30–5:15 | Speaker 1 | Tab D | "Before admission: you'd pay ₹33,900. Pick a room within your limit and you save ₹27,300." |
| 5:15–6:00 | Speaker 2 | Slide 5 (results) | "36/36 hand-checked cases, 12/12 of the new letter and trap cases live through TrueForge (23/23 earlier), 1,000/1,000 generated judge-style bills against an independent rubric checker, ₹0.72–₹1 per claim. Plus 17 TrueForge findings in our feedback log." Back to Tab A for the result. |

## Questions: likely ones and short answers
- **What if the model makes up a number?** It can't affect the result. Numbers come from tools; the card is built by the tools; the grievance tool re-runs the audit and refuses if it doesn't support the action.
- **Why DeepSeek?** It's cheap and good at tool calling, and the maths is in code, so a small model is enough. That's ₹0.72 per claim, down from ₹0.94 after we cut tokens 29%.
- **TrueForge features used:** MCP tools with approval by name, generative-UI cards, `ask_user_question`, sub-agents (batch agent), schedules (inbox watcher), deferred tool loading, and a second agent with actions disabled by config.
- **Real policies differ:** a policy wording PDF can be imported. Code checks that every rule's quote is word for word in the PDF and contains the rule's number, and a human approves the pack.

## If something fails
- **Network or model down:** show sessions B, C and D (already finished) and the `python -m claimaudit.score` output, and say so honestly. The live-run score is capped at 7/20 if we rely on a backup.
- **Agent ends with an error:** run `python scripts/demo_setup.py`, then re-type the same instruction. Never edit code during the slot.
- **Backup recording** (make it before the day): press Win+G in Windows, then Capture → Record. Record a full run of the above on `sample-normal` and `c19`, and keep it under 3 minutes.
