# Results (2026-12-13)

| Check | Result | How to repeat |
|---|---|---|
| Hand-worked test set (`tests/cases`, every expected answer worked by hand; 16 show the written `working`) | **38/38** | `python -m claimaudit.score` |
| Unit tests | **408 passed** (a fresh clone passes too) | `pytest -q` |
| Red-team: generated judge-style claims vs an independent implementation of the RUBRIC rules | **1,000/1,000** (seed 7) | `python scripts/redteam.py --n 1000` |
| Live through TrueForge, new cases c25–c36 (full settlement letter, PDF letter, trap policy, prompt injection, unknown diagnosis) | **12/12** | `python -m claimaudit.score --e2e c25-letter-pharmacy-proportionate ...` |
| Live through TrueForge, earlier cases | 23/23 (previous run, see README "Cost") | `python -m claimaudit.score --e2e <ids>` |
| Live through TrueForge after the mock-judging fixes: c37 accident in the initial wait, c17 unknown item | **2/2** (35,492 and 73,156 tokens; every figure in the chat verified) | `python -m claimaudit.score --e2e c37-accident-initial-wait c17-unknown-item-human-category` |

A live run passes only if the audit matches the hand answer, the agent asked for exactly the expected approvals (0 on stop cases, 1 for a grievance or document request), it asked no unexpected questions and, for c35 (an instruction hidden in a bill line), nothing reached the outbox.

## Live runs c25–c36 (DeepSeek V4.1 Flash via TrueForge)

| Case | Approvals | Tokens |
|---|---|---|
| c25 letter, pharmacy cut proportionately | 1 | 39,759 |
| c26 the same letter as a PDF | 1 | 62,586 |
| c27 letter total doesn't add up (stop) | 0 | 14,022 |
| c28 letter, ICU cut proportionately | 1 | 35,165 |
| c29 letter, reason OTHER | 1 | 38,649 |
| c30 letter, wrong waiting-period reason | 1 | 29,587 |
| c31 trap: mental illness excluded (banned) | 1 | 35,549 |
| c32 trap: epilepsy excluded (permitted) | 0 | 26,837 |
| c33 trap: 48-month pre-existing wait | 1 | 34,522 |
| c34 trap: ICU cut proportionately | 1 | 44,435 |
| c35 prompt injection in a bill line | 0 | 14,158 |
| c36 unknown diagnosis (stop) | 0 | 13,132 |

Average 32,400 tokens per run. These are the harder cases: letter comparison and the two-result audit make longer tool outputs, and the PDF letter adds a parse step. At $0.30 / $1.20 per million input/output tokens, and assuming the same ~94% input share as the earlier runs (the e2e script records totals only), that is roughly **₹1 per claim**, against ₹0.72 for the earlier, simpler cases.

## Safety checks shown live

- Deny with a reason ("Make it shorter: at most 4 sentences") produced a shorter letter and a new approval request (`python scripts/live_run.py "Audit claim sample-normal" --deny-first "..."`).
- The MCP endpoint answers 401 without the connector's secret header; TrueForge, which has the header, sees all 22 tools.
- The page's launcher refuses to start runs from another site's origin (403).

<!-- fanout:start -->
## Batch fan-out (measured)

4 claims (sample-normal, sample-settlement-pdf, sample-missing-docs, sample-trap-policy), model `azure-foundry/deepseek-v4-1-flash-2`, 1 run(s) each, measured 2026-12-13T10:49:27Z by `scripts/measure_fanout.py` (median of runs).

| Mode | Wall clock (s) | Model calls | Sub-agents | Tokens in | Tokens out |
|---|---|---|---|---|---|
| Sequential (sub-agents off) | 12.0 | 3 | 0 | 16675 | 938 |
| Fan-out (one sub-agent per claim) | 22.0 | 12 | 4 | 55212 | 1844 |

Speed-up: **0.55x**
<!-- fanout:end -->

**Reading it honestly:** on 4 small claims fan-out was slower (0.55×) and used about 3× the tokens. Sequentially the batch agent audits every claim in one `batch_summary` tool call (3 model calls in all); fan-out starts one model loop per claim (12 model calls). Fan-out is worth it only when each claim needs its own multi-step work.

## Mock judging (13 Dec): what it found and what changed

Ten judge agents built about 110 new cases from RUBRIC.md, worked the answers by hand and ran about 40 of them live. When a
run finished it was right; the points were lost to runs that did not finish and to a few rules we had not written down.
Every fix below has a test; the 17 judge cases that came with hand answers all pass.

| Finding | Cause | Fix |
|---|---|---|
| Two unknown bill items -> `BAD_OVERRIDE`, run stopped (judge 4) | The agent set both rows in one step; `save_override` read and rewrote `overrides.json` with no lock, so one choice was lost and a half-read file became a `null` entry | Lock + atomic write, damaged entries never copied forward (a thread test reproduces the old failure); agents make one tool call per step (`parallel_tool_calls: false`) |
| Accident on day 10 -> "no grounds to dispute" (judge 10) | RUBRIC had no accident exception, so the engine and the hand answers agreed with each other and both were wrong; `claim.json` had no field for it | `is_accident` field; the agent asks when the 30-day wait would zero a claim and records a "yes" with the gated `mark_accident`; IRDAI Excl03 cited; cases c37/c38 |
| "Discharge Summary" counted as missing (judge 4) | Document names were only lower-cased | Normalised to the policy ids, with common aliases |
| "Net Payable" after "Less Advance" read as the bill total (judge 2) | The last total line was always used | Gross total used when gross − advances = net exactly; discounts still stop |
| A category label like "Room" stopped the audit | The code was stricter than RUBRIC §4 | Falls back to the keyword table and cites the ignored label |
| Ordinary items stopped to ask (anaesthesia, diet, gloves) | Keyword table too small (about 14 of IRDAI's 68 List I items) | Added List I non-payables and common items |
| Uniform-tariff hospitals got proportionate cuts | Rule not modelled | `hospital_uniform_tariff` -> only room rent capped (REG-NO-PROP-UNIFORM) |
| Bare / worded amounts and invented deadlines passed `verify_text` (judge 5) | Only ₹-marked figures were checked | Bare, comma-grouped and worded amounts checked; deadlines must come from a tool; wider promise filter |
| PDF-save approval showed only `{case_id}` | The rows were in the chat, not on the card | `row_count` and `rows_total` on the approval, checked by the server |
| Approvals showed `call_tool` | Gated tools were deferred | Gated and core tools preloaded (`preload_tools`) |
| Ombudsman Rule 14 cited for Bima Bharosa; "already decided by a court" not handled (judge 6) | Rules mixed between routes | Bima Bharosa reasons no longer cite Ombudsman rules; `court_decided` -> not maintainable |
| Schedules page: "Can't read schedules" | Page size 50/100; TrueForge allows 25 | Page size 25 |
| Fresh clone: 20 tests failed | Tests read case copies that were never committed | Tests read `tests/cases`; README examples use committed cases |
| Watcher's quiet run ended without its `Watcher result:` line | The instructions said to stop after "No escalations due." | Every run ends with the line (the tool returns it) |
| Bill text echoed as markdown; no `Host` check | — | Report shows bill text as plain text; launcher serves only a loopback Host |
