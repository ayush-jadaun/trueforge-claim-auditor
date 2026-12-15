# Claim Auditor improvements and system design

14 December 2026 · Synthetic claims · [Compare the eight commits from 7c811f9 to 386fdb1](https://github.com/ayush-jadaun/trueforge-claim-auditor/compare/7c811f9...386fdb1)

## Biggest improvement

**The auditor now stops before recommending a grievance when the insurer's payment totals disagree, even by one paisa.** Previously, the same ₹1 allowance covered both rounding on individual lines and conflicting totals. A claim could pass validation even when the letter contradicted its own rows.

In the J05 stress case, the insurer's rows showed ₹5,700 paid and a ₹100 claim-level deduction. That leaves ₹5,600. The letter stated ₹5,599.

| Decision | Before | After |
|---|---|---|
| Reconciliation | Accepted the ₹1 difference | Flagged `SETTLEMENT_TOTAL_MISMATCH` |
| What the claimant saw | ₹6,800 payable and a ₹1,201 shortfall | A request to check the conflicting totals, with no payable amount shown |
| Next action | Recommended a grievance | Paused for human review |

The ₹1 allowance still applies to ordinary line rounding. The distinction matters because a rounded unit price can explain a small line difference, while two sources reporting different payments leave the amount paid uncertain.

## What changed in the system design

| Area | Before | What changed | Why it matters |
|---|---|---|---|
| Bill intake | The rubric listed MRP as a rate, but the parser ignored it. | [Header mapping](../claimaudit/headers.py) gives charged rates priority and uses MRP only if there is no charged-rate column. | A ₹3,000 MRP against a ₹2,800 charge with no other rate now prompts a check. A separately stated ₹2,800 unit rate explains the charge. |
| Financial validation | CSV, PDF and settlement checks repeated arithmetic and tolerance decisions. | [Shared reconciliation functions](../claimaudit/reconciliation.py) convert parsed numbers to decimals before arithmetic. The calling rule selects exact equality or a line tolerance. | Billing and settlement checks have an explicit reason for accepting or rejecting a difference. |
| PDF advances | A ₹1 discount could disappear inside the allowance for matching gross, advances and net. | [PDF intake](../claimaudit/pdfbill.py) checks gross less advances exactly and flags nonzero footer discounts for itemisation. | A payment can reduce the outstanding balance without reducing the billed charges. A discount needs to be assigned to the affected charges. |
| Approval identity | Row count and total could stay unchanged even when individual rows changed. The save tool also accepted replacement rows. | [The MCP server](../claimaudit/server.py) computes a review ID from the PDF bytes and parsed rows. On save it parses again, checks the ID, revalidates the rows and refuses replacement rows. | A changed document or category requires fresh review even when the total stays the same. |
| Policy categories | The hand-written table and runtime keywords disagreed on surgical gloves and private nursing. | [The rubric generator](../scripts/sync_rubric.py) builds the table from [the category rules](../policies/categories.yaml). Verification detects a stale table. | Judges and the engine can use the same keyword list. These two cases changed the documentation, not the payout calculation. |
| Claim dates and occupancy | The engine could proceed without reconciling declared and billed room days against the stay. | [The engine](../claimaudit/engine.py) checks the coverage start, counts distinct accommodation rows and allows a shared ward-to-ICU transfer day. | Inconsistent dates or impossible occupancy pause the calculation before a payout is shown. |

## How review and approval work

For a PDF claim, two decisions occur at different times. Saving the extracted rows confirms what the bill contains. Filing a mock grievance requires a separate approval after the audit.

```mermaid
flowchart TD
    A[Read PDF and validate rows and footer] --> B{Consistent?}
    B -->|No| H[Stop and show the reason]
    B -->|Yes| C[Show rows and request approval to save]
    C -->|Approved| D{Same PDF and rows on recheck?}
    D -->|No| E[Request fresh review]
    D -->|Yes| F[Save rows and audit the claim and settlement]
    F -->|Conflicting evidence| H
    F -->|Supported shortfall| G[Request approval for a mock grievance]
    G -->|Approved| I[Record the mock filing]
```

The review ID detects changes to the evidence. TrueForge handles the human decision. The diagram follows the grievance path. Missing documents, waiting periods and claims with no shortfall can lead to other outcomes under the [decision rules](../RUBRIC.md).

## How the test process changed

The original clone passed all 38 supplied scenarios and 1,500 generated checks. Independent reviewers still found five disagreements in 30 new inputs. Three needed changes to validation and two exposed conflicting category documentation. The later test suite uses different fixtures, so its pass count cannot measure an accuracy increase over the earlier suite.

The revised checks cover three different questions.

- **Does the arithmetic match an independent calculation?** [Reconciliation tests](../tests/test_reconciliation.py) calculate expected answers in integer paisa for 500 synthetic claims.
- **Does the workflow stop safely?** [Workflow tests](../tests/test_workflows.py) cover changed PDF evidence, persisted stop reasons and missing grievance history.
- **Can the parser handle unfamiliar layouts?** The [generated cases](../scripts/redteam.py) exposed two split-word PDF failures. The same seeds were replayed after correction. Results and reproduction commands appear below.

## Implementation plan and decisions

1. Reproduce the five Round 2 discrepancies against the current rubric. Preserve the original judge inputs and expected answers for comparison.
2. Resolve headers before calculating. CSV and table PDFs share the same priority rules. A charged rate wins over MRP. If only MRP is provided, check it against the charge. An unexplained mismatch pauses the claim so a reviewer can obtain the actual unit rate.
3. Apply one set of arithmetic checks in [reconciliation.py](../claimaudit/reconciliation.py). Convert parsed operands to decimal before addition, subtraction or multiplication. Keep the ₹1 tolerance on ordinary bill and settlement lines. Require exact equality for full settlement totals and gross less advances. An explicit nonzero footer discount needs an itemised bill.
4. Validate PDF rows on review and again on save. A failed check must leave no new extraction. Only rejoin a split description within a table cell when it forms a published keyword. Unknown terms still require review.
5. Check the outcomes with independent integer-paisa calculations, fixed fixtures, generated inputs and in-process MCP calls.

The numeric checks use [Python decimal arithmetic](https://docs.python.org/3/library/decimal.html). Existing input parsing and policy calculations still use floating point. This change concerns reconciliation of parsed values. It does not provide arbitrary-precision accounting throughout the application.

## What changed in the judge replay

| Input | Observed result |
|---|---|
| J03 discount plus advance | TOTAL_MISMATCH before extraction |
| J05 inconsistent settlement | SETTLEMENT_TOTAL_MISMATCH, no payable shown |
| J06 MRP without charged rate | LINE_MISMATCH, no payable shown |
| J04 gloves and private nurse | The local rubric already listed both as non-payable. Payables remain ₹1,400 and ₹2,375. The original judge's table gave ₹4,000 and ₹6,375. |
| J08 initial wait with no accident answer | ACCIDENT_UNCONFIRMED, awaiting human confirmation |

The in-process MCP replay covered 30 inputs. One failed PDF validation as intended. The other 29 returned a card and report and agreed with the offline pipeline on payable, action and flags. This compares delivery paths, not independent correctness. It did not exercise the hosted model, TrueForge approval UI or live timing.

## Repeatable checks

Run from the repository root with the project dependencies installed.

```sh
python -m pytest -q
python -m claimaudit.score
python -m claimaudit.score --cases evaluation/holdout-2026-12-13
python -m scripts.sync_rubric --check
python scripts/redteam.py --n 1500 --seed 121426
python scripts/redteam.py --n 1700 --seed 41
python scripts/redteam.py --n 1700 --seed 610
python scripts/redteam.py --n 1700 --seed 721
python scripts/redteam.py --n 1700 --seed 884
python scripts/redteam.py --n 1700 --seed 1259
```

The local suite passed 199 tests, including one deterministic 500-claim loop in [test_reconciliation.py](../tests/test_reconciliation.py). It generates expected values in integer paisa and varies ordinary line rounding independently from total discrepancies. The project scorer passed 20/20 scenarios and 6/6 holdouts.

The generated reference now accounts for the displayed MRP when it is the only rate. The first 10,000-case run had two failures on seed 884, cases 322 and 1419. Narrow cells split PHYSIOTHERAPY across two lines. A real table PDF now tests the repaired word, a valid phrase and an unknown item together. Generated tests share project assumptions and do not establish real-world accuracy.

After the PDF change, all six seeds passed on rerun (10,000/10,000). A separate temporary copy of the local source, without the previous review directory or ignored runtime state, also passed `python -m scripts.verify` including 300 cases on seed 19. Both runs used the existing Python environment.
