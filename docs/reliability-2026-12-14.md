# Claim Auditor reliability review · 14 December 2026

**30 of 30 revised TrueForge sessions passed.** All 26 previously successful cases passed again. Two improvements affected execution and two affected the explanation scorer. The figures below come from one run per version on synthetic inputs.

| Measure | 386fdb1 | Revised |
|---|---:|---:|
| Normal cases | 10/10 | 10/10 |
| Hard cases | 10/10 | 10/10 |
| Extra stress cases | 6/10 | 10/10 |
| Median scored duration | 20.15 s | 17.85 s |
| Slowest session | 111.3 s | 44.4 s |
| Scripted approvals | 20 | 20 |
| Mock grievances and document requests | 17 and 1 | 17 and 1 |

The same 30 fixtures and expected files were compared byte for byte. The isolated run used TrueForge 0.188.0, Azure DeepSeek V4.1 Flash 2, three simultaneous workers, fresh session IDs, a separate database and an empty mock outbox. There were no replacements or reruns of unsuccessful sessions. The scorer checks expected audit status, action, specified amounts, flags, documents, approval counts, mock filing counts and unsupported amounts in the final response. It does not establish the truth of every sentence. The [per-case comparison](../evaluation/reliability-live-2026-12-14.csv) includes latency and token counts. Timing varies. The hard PDF case J09H increased from 21.7 to 44.4 seconds.

## What changed

The [before-and-after system design](audit-system-design.md) traces the 300-row claim from intake to the saved evidence, explains the response limits and compares validation, PDF review and concurrent filing behavior.

- **J07X, 300 rows.** The original tool outputs exceeded the 24,000-character runtime limit. Intake now omits oversized previews and the audit returns a bounded summary. It reported INR 10,192.50 payable, 150 duplicates on rows 151–300 and no action. The full audit stayed in audit.json. A test joined seven detail pages and compared the result to the complete rendered report. A changed report rejects old page identifiers. The live case took 7.8 seconds and 19,475 tokens, down from 111.3 seconds and 280,945 tokens.
- **J10X, four unknown items.** Intake saves the stop even if the agent ends there. The live response identified rows 2–5, requested corrected categories, withheld amounts and made no filing.
- **J04X, senior cataract.** The policy clause states INR 40,000. The cap did not bind, so it was absent from the calculated figures. The chat checker now reads the applicable procedure limit from the policy pack.
- **J08X, settlement mismatch.** The validator preserves the computed INR 9,000 net separately from the INR 8,999.99 stated total. The chat checker can verify the explanation while the audit still stops. The filing gate does not accept these extra explanation values.

As a cross-check, the original amount checker examined the 30 revised replies. It flagged only J04X and J08X. Thus 28 replies passed that old check. The original 26/30 result is retained. The updated check still rejects INR 40,001 and INR 9,001 in the corresponding unit tests.

## Regression checks

Run the following from the repository root with the package installed.

~~~sh
python -m scripts.verify --count 750 --seed 142613
python -m scripts.redteam --n 1000 --seed 141226
~~~

The published suite passed 20/20, the older holdouts 6/6, the [replay cohort](../evaluation/reliability-2026-12-14) 30/30, pytest 214/214 and both generated comparisons 750/750 and 1,000/1,000. This cohort is now a regression set. The amounts and actions came from the original test authors. Complete expected flags and missing document lists were recorded from the original offline pipeline.

Eleven exploratory probes were repeated directly against the revised tools. Nine stopped with guidance, including inconsistent coverage, implausible age, fractional days, misplaced currency text and incomplete rows. Both lakh formats gave INR 112,500. The age ceiling of 125, whole years and days, and remaining cover at most the stated insured sum are explicit assumptions for these synthetic plans. Revisit them before supporting reinstatements, top-ups or partial-day contracts.

## Deployment boundary

The tests cover a local, single-server mock workflow. Restart the MCP server and rerun the agent setup to pick up both tools and instructions. Preserve any existing model and connector settings. The tests used a separate instance and did not update the normal installation.

- Atomic file replacement prevents partially written JSON. A process lock serializes filing checks and writes across worker threads. It does not provide a transaction across the filing and index, or across multiple server processes. Use durable transactional idempotency and recovery testing before connecting real destinations.
- A local test exercised a 100-row PDF preview, rejection of a stale identifier and an approved save. Human review of every page, refusal in the browser, large settlement letters, scheduled jobs and recovery after outages remain unverified in the live cohort.
- Live approval was scripted. Real patient data, access controls, retention, provider handling, applicable policy wording and human review require separate validation before operational use. No live financial or insurer system was connected.
