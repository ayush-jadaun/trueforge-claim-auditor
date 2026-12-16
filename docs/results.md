# Verification and measured performance

## 16 December 2026 · local release checks

| Check | Result | What it measures |
|---|---:|---|
| `docker compose run --rm score` | 21/21 | Published [expected answers](../tests/cases); no model calls |
| Holdout and reliability fixtures | 6/6 and 30/30 | Separate offline folders, not new live sessions |
| Generated inputs, seed 161226 | 1,000/1,000 | Agreement with the separate reference in `scripts/redteam.py` |
| Python / web | 459 / 106 passed | Regression checks; the production Vite build passed too |

Repeat with `python -m scripts.verify --count 1000 --seed 161226` (native environment with the cache extra), `npm --prefix web test` and `npm --prefix web run build`. Do not sum these suites into one accuracy percentage. They overlap and exercise different layers.

### Azure deployment checks (16 December 2026, DeepSeek V4.1 Flash)

Run by hand on the deployed Azure VM through the app's upload and approval path. 10/10 fresh cases written from `RUBRIC.md` passed on three successive deployed versions; each run took 7–17 s. A separate judge-style set of 10 harder cases (senior caps, Indian bill formats, a multi-problem claim, boundary dates, prompt injection with a missing field, an unknown item) was correct or safely stopped in every case. One audit's cost shown in the app was ₹0.68, estimated from the documented rates of $0.30 / $1.20 per million input / output tokens at ₹85 per dollar. These cases and transcripts are not stored in the repository.

A second judge-style set, written by hand from `RUBRIC.md` without reading the code, ran 12 more cases the same way: two `bill.pdf` claims (one with a printed total that disagrees, stopped `TOTAL_MISMATCH`), three settlement letters (over-deduction found; `SETTLEMENT_TOTAL_MISMATCH` and `UNKNOWN_REASON_CODE` stops), the trap policy comparison, a pre-admission estimate, a Hindi instruction with lakh amounts and day-first dates, 300 rows (audited) and 301 rows (`TOO_MANY_ROWS`), a negative line (`LINE_MISMATCH`) and an unknown diagnosis (`UNKNOWN_DIAGNOSIS`). All 12 were correct or safely stopped, 7–21 s each, ₹0.56–1.93 per run. An `insurer_reply.json` cannot be added through the upload; escalation is reached from the Escalations page instead. These cases and transcripts are not stored in the repository.

### Live launcher rehearsal: 50 normal and 50 hard claims

[Case-level results](../evaluation/launcher-2026-12-16.csv) summarize synthetic CSV/JSON claims run through TrueForge with Grok 4.7 first and DeepSeek V4.1 Flash as backup. The panel used `Audit claim <id>`. Sessions and raw transcripts stayed local. The CSV records the final run per case, not a first-attempt success rate. One initial runtime configuration blocked the Azure fallback; that case was rerun after fixing the host configuration. Five scored runs switched models after stalls.

- **100/100** saved tool audits matched the offline reference, including 21 human-review outcomes. **98** sessions finished with a response; two stopped for the appropriate question (accident or category). Neither question was answered by the harness.
- **82/100** passed the original strict check, which included the expected pauses. Of 18 numeric alerts, 16 quoted the ₹1 tolerance, one quoted an invalid room-day input, and one was a real error. After review: **50/50 normal, 49/50 hard**. This is a manual review of a rehearsal, not an official score.
- **J16H02:** the model said ₹5,900 before correcting the deduction to ₹5,000. The tool report was correct. **J16N10:** the backup asked again after a denial. The panel denied all 29 requests across 28 cases and wrote no mock filings. This tests refusal, not successful filing.
- The subsequent guard changes were exercised on **six** targeted live replays. All six passed. They are labelled separately in the CSV. The entire 100-case panel was not rerun after the fixes. No claim of a perfect post-fix live score is warranted.

### Cache verification, not audit accuracy

[Native HTTP probes](../evaluation/cache-2026-12-16.csv) used TrueForge with Grok for standard requests and the configured Haiku 4.5 lightweight route, plus a temporary Redis instance. A no-action audit took 26.155 s initially and 0.103 s on replay. A changed bill, fresh request and judge mode created new sessions. During a simulated Redis outage a policy answer used local storage and the claim lookup ran live. These are individual measurements, not latency guarantees.

The separate Docker check (`python scripts/check_docker.py --live`) measured **4.6 s** for one Haiku 4.5 policy summary and **0.005 s** of launcher time for the Redis replay. The original session used 4,474 tokens; the replay used zero and created no new session. These are not provider prompt-cache tokens. Actual costs depend on model rates and retries. No mixed-chain price is claimed.

## 13 December 2026 · historical DeepSeek evaluation

The following measurements used DeepSeek V4.1 Flash on Azure as primary. The USD and INR estimates below apply to those runs only.

[Per-case metrics](../evaluation/live-2026-12-13.csv) record two complete TrueForge 0.188.0 runs on Azure with a local database, temporary folders and mock destinations. The harness answered scripted questions and auto-approved tool requests. These runs did not exercise Chrome, manual approval refusal, scheduled agents or the venue network.

| Final live run | Passed | Median | Slowest | Approvals | Mock filings | Estimated cost per claim |
|---|---:|---:|---:|---:|---:|---:|
| Revised judge scenarios | 20/20 | 8.8 s | 12.8 s | 17 | 15 | INR 1.29 |
| Fresh synthetic claims | 6/6 | 4.5 s | 10.6 s | 2 | 2 | INR 0.74 |

Each session was checked for expected status, action, flags, monetary amounts where specified, approval count and unsupported monetary figures. We checked mock output counts and destinations separately. The scorer checks numeric consistency, not every statement or the validity of a real claim. Estimated costs use the earlier report's assumptions of USD 0.30 per million input tokens, USD 1.20 per million output tokens and INR 85 per dollar. The judge cohort averaged 38,612 input and 3,019 output tokens. Costs exclude diagnostic retries.

## First attempts and corrections

The initial six judge runs scored 1/6 on the full checker even though their decisions and actions matched. The scorer missed category totals, the printed tolerance, a bill rate, proportional cuts and an escalation balance. A second group scored 12/14. It exposed an incomplete PDF check and an untrusted number copied into the report. The scorer now derives additional amounts from structured inputs for explanations only. Filing checks do not authorize bill text. In the instruction-injection case the first filtering pass still let an unrelated note reach the model. The model view now selects claim fields and masks instruction-like labels. The final run used all 20 scenarios together.

The fresh cases passed 6/6 offline. The first live pass scored 5/6 because the checker missed the pre-cap amount and tolerance in Amber. The full repeat scored 6/6. These six are a held-out synthetic exercise, not an independent external human review. They were frozen before execution, and are now regression examples.

## Follow-up checks

The two complete runs above preceded the final citation wording and letter checks. After refreshing the MCP server with the supersession labels, J03 normal, J03 hard and J09 hard passed live. Reviewing the drafts revealed that a hypothetical amount could still be described as unconditionally payable. The letter gate and instructions now require a distinction between the policy as written and the illustrative calculation when the latter is higher. Both affected rejection cases passed on another live run. Their mock letters explicitly distinguished the zero contractual result from the illustrative amounts of INR 71,280 and INR 50,220. These follow-ups are excluded from the metrics table. The entire offline suite was repeated after the changes.

## Held-out calculations

The six new inputs and answers were fixed before execution in [the evaluation folder](../evaluation/holdout-2026-12-13). The SHA-256 of the concatenated original files in sorted path order was `e7e08b5a7dec8996be161e70ba15c2a71f8bad0d8f3ca793d64d697dd6406a3d`. Run `python -m claimaudit.score --cases evaluation/holdout-2026-12-13` to reproduce the offline decisions.

| Case | Independent calculation or stop condition |
|---|---|
| Cedar | Room cap 6,000, nursing 2,000 and pharmacy 4,750 give 12,750. After 10% co-pay the payable is 11,475 and the gap is 1,475. |
| River | Count one 9,000 medicine charge and 3,300 diagnostics. Duplicate excluded, settled in full. |
| Amber | The 40,000 cataract sub-limit becomes 36,000 after co-pay. Remaining cover caps payment at 31,001. |
| Maple | 5,400 less 10% gives 4,860. Missing identification takes priority over the 2,460 shortfall. |
| Coral | Four room days over two nights require review. |
| Orchid | An accident before policy inception cannot be approved. |

## Offline verification

An isolated source copy with the existing Python environment passed 167 pytest checks including the 20 replays, and 500 generated inputs agreed with a separate calculation at seed 731941. Reproduce with `python -m scripts.verify --seed 731941 --count 500`. The separate reference shares policy inputs and is not an external adjudicator. See [regulatory review](regulatory-review.md) for source limitations.

| Judge input | Original expectation | Revised acceptance criterion |
|---|---|---|
| J01 normal | 51,084 payable | 50,364 payable after excluding 900 of gloves and accounting for 20% co-pay |
| J10 normal | 23,778 payable | 23,508 payable after excluding 300 of gloves and accounting for 10% co-pay |
| J06 hard | Ask about accident | Pause before showing payable. Yes gives 51,075 and No gives zero |
| J07 hard | Mechanical payable 34,544 | Stop for inconsistent stay with no filing |
| J07 normal | 93,479.99 after a category correction | Same amount on first pass |
| J10 hard | 17,620 shortfall | Display the escalation warning and block filing without the original mock grievance |

The original judge notes appear in `expected.json`. The two glove revisions use the synthetic category table. Offline results include revised expectations and are not a fresh independent live score.

## Historical measurements before the test replacement

The following sections refer to retired fixture IDs. Their commands and counts apply to older revisions only.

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
