# Claim reconciliation and regression checks

14 December 2026 · Local working tree · Synthetic claims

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
