# How the audit handles large bills and incomplete claims

The biggest improvement was separating **the evidence the engine saves** from **the answer TrueForge displays**. On the [300-row bill](../evaluation/reliability-2026-12-14/j07x/bill.csv), the revised session finished in **7.8 seconds** and used **93.1% fewer tokens**. It retained all 300 rows and identified all 150 duplicates.

## Where the original design failed

The engine calculated the right payment, ₹10,192.50. The conversation still failed. The intake preview was 65,393 characters and the audit response was 72,001 characters. Each exceeded TrueForge's 24,000-character tool response limit. The agent tried alternate routes because its instructions required the entire card and report in the final answer. It could retrieve the total, but could not show the evidence as instructed.

| J07X live measurement | Before, commit `386fdb1` | Revised |
|---|---:|---:|
| Session result | Incomplete report | Passed |
| Duration | 111.3 s | 7.8 s |
| Tokens | 280,945 | 19,475 |
| Evidence available in chat | Payment summary only | Summary, duplicate ranges and seven detail pages on request |

## How the revised design works

```mermaid
flowchart TD
    A[Claim and itemised bill] --> B[Validate inputs]
    B -->|Invalid or unresolved| C[Record stop and request review]
    B -->|Valid| D[Audit every row and calculate benefits]
    C --> E[Save audit.json atomically]
    D --> E
    E --> F{Does the full response fit?}
    F -->|Yes| G[Detailed card and report]
    F -->|No| H[Compact summary with grouped flags]
    H -->|Request a page| I[Recompute and match report ID]
    I -->|Matches| J[Return the requested evidence]
    I -->|Changed| K[Require a fresh audit]
```

1. **Intake** omits oversized row previews. The engine still loads the original bill and applies the same rules to every row.
2. **The audit tool** saves the result before choosing the display format. A detailed card stays intact when the serialized response fits 18,000 characters. The compact view has an 11,000-character budget. These internal limits leave room for transport overhead. If even the compact view exceeds its budget, the tool asks for human review.
3. **The summary** reports the payment, sources and grouped flags. In J07X, rows 151–300 repeated rows 1–150. Removing the repeats left ₹11,325 admissible from ₹22,650 billed. A ₹1,132.50 co-pay left ₹10,192.50 payable. The insurer had paid exactly that, so no grievance was needed.
4. **The detail tool** regenerates the report and checks its content identifier before returning a page. A regression test joined the seven pages and verified an exact match with the full rendered report. The live run used the summary.

See the [tool implementation](../claimaudit/server.py), [response sizing and paging](../claimaudit/views.py) and [agent workflow](../agent/instructions.md).

## Other system design changes

| Area | Before | Revised behavior |
|---|---|---|
| Inconsistent coverage | ₹5,000 insured and ₹10,000 remaining produced a ₹9,000 grievance recommendation. | The engine stops before calculating a payment and asks the user to verify cover. |
| Bill parsing | An unnamed ₹9,999.50 row after ₹10,000 could disappear as a total. Embedded currency text such as `10Rs00` became a number. | An unnamed total must match the running sum to the paisa. Malformed amounts and incomplete items trigger review. |
| Unknown categories | The conversation could stop before saving an audit when four rows were unknown. | Intake records the stop when unknown rows exceed the three-question limit. J10X named rows 2–5 and made no filing. |
| PDF review | A single large preview could exceed the tool limit. | The agent presents pages before requesting save approval. A changed preview invalidates continuation. A local test covered 100 rows. |
| Audit freshness | A changed accident confirmation or extracted bill could leave an earlier audit marked current. | Both files count when checking whether an audit needs to run again. |
| Concurrent retries | Two workers could both pass the duplicate check before either recorded the filing. | A process lock covers the check and publication. Four simultaneous requests produced one mock grievance with a shared reference. |
| File writes | A reader could see partially written JSON. | Audit, filing and index files are each written to a temporary file and atomically replaced. The filing and index remain separate writes. |

## Why the live score changed

The same [30 cases](../evaluation/reliability-2026-12-14) went from **26/30 to 30/30**. All 26 earlier passes remained successful. J07X and J10X required execution fixes. Two other changes corrected the [explanation scorer](../claimaudit/score.py).

- **J04X** cited a valid ₹40,000 cataract cap even though the admissible amount was lower. The checker now reads the limit for the applicable procedure.
- **J08X** correctly stopped because the settlement rows implied ₹9,000 while the letter stated ₹8,999.99. The validator now preserves the computed net for checking that explanation.

The original numerical checker still flagged those two revised replies. The extra evidence is available only to the explanation checker. It cannot authorize a figure in a grievance. The [regression tests](../tests/test_reliability.py) also reject the unrelated amounts ₹40,001 and ₹9,001.

## What the measurements establish

Across the [30 paired sessions](../evaluation/reliability-live-2026-12-14.csv), total tokens fell from 1,243,336 to 990,467, a 20.3% reduction. **J07X drove the savings.** Token use increased in 27 cases, and the hard PDF case took 44.4 seconds compared with 21.7 seconds previously. Each version ran once per case, so these timings describe this replay only.

The tests used synthetic claims, scripted approvals and a mock outbox on one server. The process lock cannot coordinate multiple servers or recover a crash between the filing and index writes. The [reliability review](reliability-2026-12-14.md) describes the remaining deployment work and how to reproduce the offline checks.
