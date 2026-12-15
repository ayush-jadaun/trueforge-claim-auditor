# Finale readiness · 15 December 2026

The rehearsal baseline was **77.5/90** on commit `eb41806`. The goal is **86/90**, excluding presentation, questions and bonus. Replaying familiar inputs measures regressions. A new panel must score unseen cases to measure progress toward the goal.

| Criterion | Baseline | Target | Evidence to show |
|---|---:|---:|---|
| Live run | 19.4 | 20 | Both inputs finish within 11 minutes, including approvals. Keep first failures in the record. |
| Accuracy | 14.6 | 15 | Show the payable, gap, flagged rows, reasons and clauses against a hand calculation. |
| Trust | 12.1 | 14.5 | Reject contradictory letters, distinguish comparison figures, demonstrate a denial and inspect the mock outbox. |
| TrueForge | 16.9 | 19 | Show the session, revision, repeat verification and approval. Exercise backup models on the demo setup. |
| Usefulness | 7.9 | 9 | Explain the net amount to request, documents needed and any uncertainty in the insurer's reasons. |
| Efficiency | 6.6 | 8.5 | Compare measured token use, time and complete evidence on small and large claims. |

## Completed changes

1. Itemised rejections now pass through the same row comparison as settlements. A rejection can still omit its rows. The existing J03 and J09 fixture answers now require six and nine over-deductions respectively, based on the amounts in their original hand calculations. Neither net amount changed.
2. The [itemised rejection fixture](../../tests/cases/rejection-itemised/expected.json) checks the distinction between ₹0 as written, ₹27,000 across allowed rows, ₹2,700 co-pay, ₹2,600 lost to remaining cover and ₹21,700 to question. Row six has a questionable exclusion reason and zero allowance. The user can see both amounts and the remaining-cover adjustment.
3. Draft verification and the final write check the comparison labels and selected unsupported assertions. With no insurer breakdown, ask for an explanation and the net shortfall. Do not attribute the auditor's own deductions to the insurer. The checks cover known wording patterns. A reviewer must still check the meaning of the whole letter.
4. Receipts specify local delivery. A denied revision requires verification and approval again. The CLI reports failure on an errored or empty answer. A provider connection timeout before any work can be retried once. Connector initialization alone does not count as model output.

## Paired replay

The same 20 synthetic inputs ran through TrueForge 0.188.0 and Azure DeepSeek V4.1 Flash 2. Approvals were scripted. Nineteen sessions finished first try. J09 normal timed out connecting to Azure before any tokens and finished on a separate manual rerun. The timeout led to the retry change. The recorded event sequence was subsequently replayed locally to check both retry success and failure. No real provider outage was induced.

All 17 completed numerical audits retained the expected payable and shortfall. Three invalid cases stopped safely. The outbox held 14 grievances and one document request for the panel. Every final action line for a write identified the mock destination. Two further sessions tested denial and revision. Denial left no letter. Revision produced two verification calls and two approval prompts with one saved letter.

| Measure | Baseline | Replay |
|---|---:|---:|
| Total tokens for 20 completed sessions | 817,707 | 771,529 |
| Input tokens | 767,774 | 728,063 |
| Output tokens | 49,933 | 43,466 |
| 300-row normal claim | 72,921 | 35,184 |

The panel used 5.6% fewer tokens overall. The 300-row case used 51.8% fewer by skipping detail pages for an unexplained gap. One run per case gives limited evidence about timing or cost variation. The totals exclude the two additional approval tests. No external claims were filed.

The final text checks rejected six archived baseline grievances, including J01n, J02h, J09n and J10n, and accepted all 14 revised panel grievances. Compact row grouping and wording checks were refined after the live runs. The final checks used the saved evidence and local tests.

## Remaining checks before the freeze

1. Run `python -m scripts.verify --count 1000 --seed 151226` from the project root. Check the published cases, holdouts, replays, unit tests and randomized comparisons separately.
2. Follow the [demo setup](../dry-run.md) in an isolated demo environment. Register the updated agent and check model access on venue Wi-Fi. Use a second configured provider for a real switch test. Confirm there is only one outbox entry after recovery.
3. In the browser, inspect an actual PDF preview, deny one draft, request a revision on another and compare the approval text with the saved letter. Review any policy comparison and any statement about who made a deduction.
4. Freeze the submission and keep the answer keys outside the cases directory. Have ten reviewers independently create a normal and hard input each. Run each pair together with the standard instruction and count elapsed time through the end of questions. Record first-attempt results, approval time, rejected drafts, tokens and the final action. Re-score all six criteria. Keep the original 77.5/90 until fresh judging is complete.
