# Claim Auditor architecture assessment · 16 December 2026

**Keep the deterministic audit engine. Strengthen the checks around it.** The clearest risk appeared when a correct calculation crossed into a letter or a summary. A grievance could quote the correct ₹12,690 shortfall and then request ₹14,100. A compact report could hide the fact that the insurer supplied a breakdown. Both now have regression tests.

The last ten-judge simulation scored **79.5/90** against a target of **86/90**, excluding presentation, questions and bonus. The largest shortfalls were cost, live completion and usefulness. The tests below reuse known cases, so the score stays unchanged.

## How a decision travels through the app

| Stage | What owns the decision | Why the boundary matters |
|---|---|---|
| Intake | The browser or CLI starts a TrueForge session. The agent calls the MCP tools in [server.py](../claimaudit/server.py). | A model or connection failure can interrupt the conversation after a valid audit has been saved. Check the session result and the receipt separately. |
| Evidence | [loader.py](../claimaudit/loader.py) reads the case. [pdfbill.py](../claimaudit/pdfbill.py) parses a text PDF. The user approves the extracted rows. | A changed PDF or changed extraction must invalidate the previous review. Matching amounts alone cannot establish that the same rows were approved. |
| Policy calculation | [pipeline.py](../claimaudit/pipeline.py) calls [engine.py](../claimaudit/engine.py). It can run a second calculation using the illustrative rules in [rights.py](../claimaudit/rights.py). | Duplicates, dates and eligibility determine the rows entering the caps. Sub-limits precede co-pay and remaining cover. A comparison can differ from the written policy. Keep both results visible. |
| Insurer comparison | [letter.py](../claimaudit/letter.py) handles itemised decisions. [settlement.py](../claimaudit/settlement.py) handles older deduction sheets. Both use [reconciliation.py](../claimaudit/reconciliation.py). | The insurer can give a wrong reason on a correct amount. Offsets can also reduce a large row dispute to a small net request. |
| Explanation | The server saves the complete audit. [report.py](../claimaudit/report.py) and [views.py](../claimaudit/views.py) prepare the report and compact view. | The model needs to know which deductions are audit calculations and which the insurer actually stated. A missing table in a compact view says nothing about the original document. |
| Approval and write | [textcheck.py](../claimaudit/textcheck.py) checks the draft before approval. The filing tool reruns the case and checks again before writing to the mock outbox. | A supported figure can still be used for the wrong purpose. The final action must follow the current audit and the requested amount must match the net shortfall. |

## Changes verified

- **Ambiguous inputs stop for review.** Blank identifiers, duplicate JSON keys, dates outside the supported calculation window, contradictory settlement summaries, malformed CSV rows and unreadable rejection attachments no longer produce a usable payable. Quote errors survive the estimate workflow.
- **PDF review follows the file contents.** The saved `bill.extracted.json` contains SHA-256 digests of the PDF and CSV. Replacing either file invalidates the extraction even when timestamps look current. Earlier extractions without this record need a new review. This detects accidental changes. Anyone able to rewrite all three local files can also replace the record.
- **Both letter formats explain the net amount.** Each recognised claim deduction counts once, including split co-pays. Signed differences include small cuts and offsets. A supplied payment takes precedence in the older format. A valid letter can supply an omitted payment, and the audit names its source. An unexplained balance stops the calculation.
- **Reasons and requests receive separate checks.** Even a one-paisa deduction gets a reason check. The draft checker covers common explicit payment requests, missing disputed rows, unmatched legacy rows, required offset amounts and the 6,000-character limit. A reason-only challenge should request review without additional payment.
- **The report ranks reductions.** The engine groups the actual deductions once per row, then adds procedure limits, co-pay and remaining cover. The compact report states whether the insurer supplied itemised entries and retains the net calculation. The separate settlement preview also filters instruction-like file text.

## Live evidence

The eight-case run used isolated copies of the local working tree and synthetic inputs, the registered TrueForge agent, the available Azure DeepSeek V4.1 Flash 2 provider and scripted approvals. Each run started with `Audit claim <case_id>`. No messages left the mock outbox. Times include scripted approval and exclude setup. These are CLI session times. Human review and browser interaction take additional time.

| Case | Payable ₹ | Gap ₹ | Observed result | Seconds |
|---|---:|---:|---|---:|
| F01h | 31,900 | 60 | Grievance covered the incorrect waiting-period reason on row 1 and requested ₹60 | 20.98 |
| F02h | 24,800 comparison | 24,800 | Grievance separated ₹0 as written from the comparison. The chat initially misstated the availability of itemised evidence | 17.12 |
| F03h | 16,256 | 1,256 | Approved 14 extracted rows totalling ₹30,410 and requested identity proof | 19.75 |
| F04h | 41,280 | 1,120 | Previously interrupted case completed and requested the payment receipt and pharmacy bills | 18.25 |
| F04n | 17,100 | 2,000 | Grievance asked for a breakdown. Chat acknowledged the insurer's reasons were unknown | 14.20 |
| F07h | 29,500 | 1,500 | Grievance reconciled the payment. The first draft omitted a question about an unmatched row | 23.80 |
| F08h | 275,840.62 | 5,840.62 | The 300-row summary put ₹75,000 in room and ICU limits ahead of ₹68,960.16 in co-pay | 13.33 |
| F10h | — | — | Stopped on ₹4,950.01 versus ₹4,950.00. No action. The scorer initially rejected the valid letter figure | 7.45 |

All eight sessions completed with the expected action. The run used **382,995 tokens**, with five grievance receipts, two document requests and one safe stop. All seven saved drafts passed the checks in place at the time. The two explanation issues and the omitted question above show why completion alone is an incomplete measure.

The [session evidence](architecture-retest-2026-12-16.csv) preserves these attempts and three separate follow-ups after fixes. F02h explicitly showed the nine insurer entries. F10h still stopped and its explanation passed once the checker could read the conflicting total from the structured flag. F07h explicitly questioned row 18 and its ₹130 deduction. All three follow-ups passed numeric checks. The follow-ups used new local outboxes and are excluded from the eight-case token count.

### Hand checks

- **F01h** had ₹4,700 of row shortfalls. Subtract ₹1,000 paid above another row allowance, ₹3,500 in sub-limit difference, ₹40 in co-pay difference and ₹100 in remaining cover. That leaves ₹60.
- **F02h** had ₹28,450 of illustrative allowances before subtracting ₹2,845 co-pay and ₹805 for remaining cover. The ₹24,800 result depends on the illustrative comparison. The written waiting period gave ₹0.
- **F07h** had ₹1,780 in gross disputed cuts, including the unmatched row. Subtract ₹400 because the insurer took less co-pay. Add ₹120 because the payment implied by the sheet exceeded the recorded payment. The net shortfall was ₹1,500.

## Offline evidence

Run `python -m scripts.verify --count 1000 --seed 161226` from the project root. The randomized run matched the separate rubric implementation on 1,000 of 1,000 generated cases. After the final explanation and letter changes, the repeated suites passed 265 tests, 21 published scenarios, six holdouts and 30 reliability replays. The [35 new tests](../tests/test_audit_boundaries.py) cover the boundaries above. All 20 earlier panel inputs retained their recorded status, recommended action, payable and gap in a separate offline replay.

## Remaining priorities

1. **Reduce repeated output.** The PDF case used 68,507 tokens. The agent often reproduces the card, the entire Markdown table and another explanation. Measure a shorter model response with the complete evidence rendered by the application. Preserve row references, the approval text and accessible detail pages.
2. **Bind more of the letter to structured evidence.** Pattern checks can miss a paraphrased demand, an offset with the wrong sign or an unsupported assertion about why a deduction was made. Generate the monetary request and the signed reconciliation from structured fields, then validate that exact section at approval. Keep the reviewer responsible for wording.
3. **Test recovery across processes.** The outbox lock protects threads in one server. A receipt and its index are separate file writes. Test interruption between writes and concurrent workers before relying on retry protection across processes.
4. **Verify provider failover and rescore on unseen cases.** Only the available Azure provider ran here. A second working provider is still needed for a real switch test. A fresh timed panel should judge trust, usefulness and cost as well as completion. These checks use synthetic policy rules and do not establish real-world insurance entitlement.
