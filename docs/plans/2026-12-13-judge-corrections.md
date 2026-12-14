# BimaAudit correction plan

The simulated finale report and individual reviews J01–J10 cover commit `7c811f9`. All 20 live runs completed. Two normal cases disagreed with hand calculations, another needed a corrected category choice, and an implausible bill reached filing. Track first-attempt correctness, appropriate stops and filing safety separately from completion. The reported 78.5/100 and 55.9/100 are estimates.

## Implementation status and harness plan

The replacement request supersedes the original instruction to retain 38 cases. The old suite was archived outside the project before removal. It scored 38/38 before changes and 36/38 after the explicit accident confirmation gate. The two historical outcomes assumed an unstated illness. The original pytest suite also reported failures after the changes, including old letter assumptions. Its full coverage has not been reproduced. The new tests run without private imported policies or generated edge folders.

| Layer | How to run | Pass condition |
|---|---|---|
| Policy table | `python -m scripts.sync_rubric --check` | Published keyword table matches the YAML |
| Scenarios | `python -m claimaudit.score` | Payable, shortfall, action and expected flags match. Selected cases check individual rows |
| Engine and orchestration | `python -m pytest -q` | Independent arithmetic, permutation invariance, stop decisions, mock filings, PDF review, reason codes and simulated provider failures pass |
| Generated data | `python -m scripts.redteam --n 300 --seed 19` | Compare CSV, PDF and estimate results against separately implemented rules |
| Web client | `npm --prefix web test` and `npm --prefix web run build` | Tests pass and production assets compile |
| Live rehearsal | Isolated TrueForge server and mock outbox | Review both approvals and denials, actual provider failover, cost, file effects and displayed amounts before release |

Run the first four checks with `python -m scripts.verify`. Freeze expected results before testing a change. For a new failure record the seed and case index, reduce the input to a minimal example, calculate the expected outcome separately, and reproduce the failure before fixing it. Keep the independent reference free of engine calculations. Hold back a new set of unseen cases for final evaluation.

Implemented offline changes cover classification, stay and coverage validation, pending accident answers, PDF review identity, settlement checks, dispute grounds, approved figures, local launcher approvals and reporting. The regenerated PDFs reflect offline evidence. See [live results](../results.md) and [regulatory review](../regulatory-review.md). Venue rehearsal and release tagging remain pending. Further backup-provider testing is paused. The original review items below describe the scope.

## 1. Establish a reproducible baseline (J05, J08)

- [x] Replace the old machine-dependent fixtures with portable cases and test from an isolated source copy.
- [x] Replay all 20 judge folders offline and record the differences in `docs/results.md`. Keep original inputs and judge files untouched in the sibling report.
- [x] Archive the previous 38 cases outside the working tree before replacing them.

## 2. Block incorrect filings (release blockers)

| Area | Change | Required regression |
|---|---|---|
| Stay and coverage (J01, J05, J07) | In `loader.py` and `engine.py`, validate admission, discharge, policy start and combined room/ICU quantities after duplicate handling. Document same-day and transfer rules. Require correction for inconsistent facts. | J07-hard stops on six days over two nights. An accident cannot bypass a future policy start. Cover same-day, valid split stays and duplicate lines. |
| Workflow (J06, J10) | Make pending answers and invalid inputs explicit persisted states. Enforce them in `server.py` on recalculation and submission. Show the blocker in the card. | No send even with approval while unresolved. J06-hard resumes after the accident answer. Surface missing grievance history before escalation. |
| PDF intake (J02) | In `pdfbill.py` reconstruct wrapped rows using column positions or stop for review. Bind approval to the parsed document and rows. Reject replacement rows on successful parses in `save_extracted_bill`. Require explicit review of manual recovery. Persist PDF failures in the UI. | Recreate the borderless example alongside a ruled control. Return ₹39,802.50 or an explicit stop, never silent ₹53,235. Reject changed descriptions even at identical totals. Exercise header and total variants. |
| Settlement (J03) | In `letter.py` reject unrecognized supplied layouts, inconsistent rejection rows, negative deductions and overpayments. Aggregate claim-level deductions by reason before comparison. Clarify rejection-only flags in the rubric. | Test doubled co-pay, invalid reason-to-row mapping and malformed rejections. Reconcile markdown and card flags including under-deductions. |
| Outgoing text (J03, J04, J08, J09) | Build dispute grounds from structured audit differences. When only a payment gap is known, ask for an itemized explanation. Remove blanket concessions. In `textcheck.py` allow figures only from trusted numeric fields and reject unsupported amount formats before sending. | J03-normal and J09-hard never accept a disputed cut or cite unrelated exclusions. J03-hard explains the coverage timeline. A planted ₹99,999 in a description cannot authorize that amount. Review all replayed drafts. |
| Approval and display (J04, J06) | Require authenticated local approvals in `launcher.py`, preserve existing origin restrictions, escape claim identifiers in headings and cards, and render saved audit results directly. | Unauthenticated approvals fail. Legitimate approvals still work. J04-hard displays inert text. Displayed figures match saved results. |

## 3. Align classification and published rules (J01, J05, J07, J10)

- [x] The baseline for the synthetic policies is the current YAML treatment of surgical gloves as non-payable. The comparison records both outcomes. Generate the keyword section of `RUBRIC.md` from `policies/categories.yaml` and fail CI on drift. Show original and revised J01-normal and J10-normal calculations side by side.
- [ ] In `categories.py`, cover unambiguous variants of Lab Investigation, MICU/SICU, OT Rent, Chest X Ray, Inj. and Tab. Test punctuation and false matches. Resolve Anaesthesia Drugs versus professional fees and ICU versus generic bed charges. Preserve valid explicit categories. Ask when evidence conflicts.
- [ ] In `overrides.py`, avoid misleading first options on weak ties. J07-normal must resolve to diagnostics on the first pass without a ₹1,890 deficit. Repeat the judge's 44-line exercise and report correct, unresolved and wrong separately.
- [ ] Review proportional cuts on post-discharge consultations and other medical items against the synthetic policy definitions. Document decisions and add boundary tests before changing arithmetic.

## 4. Rehearse the live path (J06, J10)

- [ ] Trace deferred approvals through `webapi.py` and the UI. Show the actual operation and arguments for category changes and policy import. Preload or reliably discover `check_escalation`. J10-hard must show the audit card, report and escalation warning without a failed tool call.
- [ ] Set a bounded first-response timeout. Rehearse primary outage with an approved independent fallback, then total outage. Verify no duplicate submissions or skipped approvals. Record a backup demo. Test the actual presentation machine and network.
- [ ] Run all 20 cases live against a mock destination. Log retries, interventions, approval labels, latency, tokens and cost by input type. Keep offline results separate. Compare with the report's 43.1k input and 2.9k output tokens per claim and ₹1.39 estimate under its stated assumptions.

## 5. Publish evidence last (J05, J08, J09)

- [ ] Verify regulatory references against primary documents and effective dates. Remove unsupported claims. Explain synthetic policy limits, what leaves the machine and which data reaches the model provider.
- [ ] Reconcile README, results, feedback, demo script, testing guide, brief and slides against one dated run. Count tools and gated operations from source. Regenerate PDFs and inspect the exported pages. Verify setup in at most ten commands, rehearse six minutes and prepare Q&A on independent validation, ambiguous bills and outages.
- [ ] Release only after a clean checkout passes, all changed expectations are explained, unsafe cases block submission, and live evidence matches the presentation. Reserve the finale tag for the verified release commit.
