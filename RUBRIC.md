# Test-case rubric

This rubric lets a judge build a new claim and work out the correct answer **by hand, without running the agent**. Every rule below is exactly what the engine does (`claimaudit/engine.py`).

## 1. Input format

A case is a folder `cases/<case_id>/`. The case id may use only letters, digits, `-` and `_`, up to 64 characters. The folder contains:

**`claim.json`** (all fields required)

| Field | Meaning | Example |
|---|---|---|
| `claim_id` | any text | `"JUDGE-1"` |
| `policy_id` | `basic`, `plus` or `senior` (table in §2) | `"basic"` |
| `patient_age` | age at admission | `45` |
| `sum_insured`, `sum_insured_remaining` | ₹ | `500000`, `500000` |
| `policy_start_date`, `admission_date`, `discharge_date` | `YYYY-MM-DD` (or `DD/MM/YYYY`) | `"2026-03-10"` |
| `room_days`, `icu_days` | days billed for room / ICU (0 if none) | `3`, `0` |
| `procedure` | `cataract`, `knee_replacement`, `hernia` or `other` (case and spaces ignored: "Knee Replacement" is fine; anything else stops) | `"other"` |
| `is_pre_existing` | `true`/`false` (also "yes"/"no", 1/0) | `false` |
| `bill_total_stated` | the hospital bill's printed grand total, ₹ | `40000` |
| `insurer_settled_amount` | what the insurer paid, ₹ | `35000` |
| `documents_submitted` | any of `claim_form, discharge_summary, final_bill, payment_receipt, investigation_reports, pharmacy_bills, id_proof` | `[...]` |

**The bill, in one of two forms:**

- **`bill.csv`** with columns `row,date,category,description,qty,rate,amount`. `category` may be left blank. A maximum of 300 rows. Amounts may be written with commas, `₹` or a trailing `/-`. **Rows are numbered by position** (first data row = row 1), whatever the `row` column says; blank rows are ignored.
- **`bill.pdf`**, a text PDF, not a scan. It contains one table with header `Date | Description | Qty | Rate | Amount` and an optional `Category` column, followed by a line `Total: <amount>`. To make one from a CSV, run `python scripts/make_bill_pdf.py cases/X/bill.csv cases/X/bill.pdf --no-category`, then delete the CSV.

**Column names and layout are flexible.** Columns can be in any order, and extra columns (Sl. No., HSN code, GST, ...) are ignored. Common header names are recognised:

| Meaning | Accepted headers |
|---|---|
| description | Description, Particulars, Item, Service, Details, Narration, Test Name, Treatment |
| amount | Amount, Net Amount, Total, Total Amount, Amount Payable, Line Total, Value, Gross. "Amount (Rs.)" / "(₹)" are fine; when several are present, net/total wins over gross |
| qty | Qty, Quantity, Units, Nos, Days, Count |
| rate | Rate, Unit Price, Price, Unit Rate, Tariff, MRP |
| date | Date, Service Date, Bill Date, Date of Service |
| category | Category, Head, Bill Head, Type |

**Only an amount column is fine.** A blank qty counts as 1, and a blank rate counts as amount ÷ qty. If a rate is given without a qty, it must equal the amount; otherwise the row is flagged `LINE_MISMATCH`.

**Total lines.** In a PDF, the bill total can be written as `Total`, `Grand Total`, `Net Payable`, `Net Amount`, `Total Amount`, `Bill Amount` or `Amount Payable`, for example `Net Payable: Rs. 78,000/-`. Every stop flag in the report comes with a one-line **Fix:** saying what to change.

**Total rows typed inside the bill table** are ignored only if the row has no date and either says Total / Grand Total / Net Payable / Net Amount / Amount Payable / Bill Amount / Balance, or has no description and an amount equal to the sum of the rows above it. Any other row without a date, for example a bare test code like `80053`, is kept and flagged by row (`MISSING_FIELD: row 8: date missing`).

**Categories.** The model never decides a category. If the `category` column is filled, it is used as given. It must be one of `room_rent, icu_rent, nursing, doctor_fee, surgeon_fee, ot_charges, pharmacy, consumables, implants, diagnostics, non_payable, other_medical`. If the column is blank, the category comes from this keyword table (`policies/categories.yaml`):

- Matching is case-insensitive.
- Keywords match **whole words** (a plural `-s`/`-es` is allowed), so "iol" does not match "Microbiology".
- The **longest matching keyword wins**. For example, "ICU Nursing" is `nursing` ("icu nursing" is longer than "icu"), and "ICU Bed Charges" is `icu_rent` ("icu bed charges" is longer than "bed charges").
- If no keyword matches, the agent **stops and asks**.

| Category | Keywords |
|---|---|
| room_rent | room rent, room charges, ward charges, bed charges, private room, semi private, general ward, accommodation |
| icu_rent | icu bed charges, icu room rent, icu room charges, icu charges, icu bed, icu room, icu, iccu, nicu, picu, intensive care, critical care unit, hdu |
| nursing | nursing, icu nursing, nursing charges, nurse, rmo charges, duty doctor |
| doctor_fee | consultation, visit charges, doctor visit, physician, specialist visit, professional fee, anaesthetist fee, anesthetist fee |
| surgeon_fee | surgeon, surgery charges, surgeon fee, operating surgeon, assistant surgeon |
| ot_charges | ot charges, operation theatre, operation theater, theatre charges, cath lab, procedure room |
| pharmacy | pharmacy, medicine, drugs, injection, tablet, iv fluid, antibiotic, saline |
| consumables | consumable, syringe, catheter, cannula, suture, dressing, surgical gloves, bandage |
| implants | implant, stent, intraocular lens, iol, prosthesis, pacemaker, plate and screws, knee implant |
| diagnostics | x-ray, xray, mri, ct scan, ultrasound, usg, ecg, echo, blood test, cbc, lab charges, pathology, radiology, biopsy, culture |
| non_payable | admission kit, toiletries, attendant, food for attendant, telephone, tv charges, registration fee, documentation charges, baby food, comb, slippers, mineral water, laundry, cosmetics |
| other_medical | physiotherapy, oxygen, blood transfusion, dialysis, ambulance, monitoring charges, ventilator |

## 2. Policies (synthetic)

| | basic | plus | senior |
|---|---|---|---|
| Room rent cap / day | 1% of sum insured | none | 1% of sum insured |
| ICU cap / day | 2% of sum insured | none | 2% of sum insured |
| Co-pay | 10% always | 0% | 20% if age ≥ 60 |
| Sub-limits | cataract ₹40,000 | cataract ₹60,000; knee_replacement ₹1,50,000 | cataract ₹40,000 |

All three policies share these rules:
- **Waiting periods:** 30 days initial, 36 months for pre-existing illness, 24 months for cataract, knee_replacement and hernia.
- **Covered window:** 30 days before admission to 60 days after discharge.
- **Required documents:** all 7 listed under `documents_submitted`.

## 3. How to make a new case

1. Copy a sample folder, for example `cases/sample-normal`, to `cases/<new_id>`.
2. Edit `bill.csv`: change amounts, add or remove rows, or rename descriptions using keywords from the table. Keep `amount = qty × rate`.
3. Edit `claim.json`. Set `bill_total_stated` to the sum of the `amount` column, unless you are testing a mismatch. You can change the policy, age, dates, sum insured, `insurer_settled_amount` and the submitted documents.
4. Optionally, turn the bill into a PDF with `scripts/make_bill_pdf.py`, then delete `bill.csv`. When the agent extracts a PDF it writes `bill.extracted.csv` next to it, after your approval. If the PDF is edited later, it is extracted again.
5. Run the agent with exactly this instruction: **`Audit claim <new_id>`**.

## 4. How to work out the right answer by hand

Apply these steps in order. Round each line to paisa (2 decimals).

1. **Stop checks.** The answer is "stopped, needs human review" with **no amount** if any of these is true:
   - a required field is missing or invalid;
   - a row's `qty × rate` differs from `amount` by more than ₹1;
   - the sum of rows differs from `bill_total_stated` (or the PDF's Total) by more than ₹1;
   - a description matches no keyword and has no valid category;
   - `policy_id` is unknown;
   - there are room or ICU rows but `room_days` or `icu_days` is 0.
2. **Duplicates.** If a later row has the same date, description and amount as an earlier row, it pays ₹0 (flag `DUPLICATE`).
3. **Window.** A row dated before admission − 30 days or after discharge + 60 days pays ₹0 (flag `OUT_OF_WINDOW`).
4. **Waiting period.** If any of the following is true, every row pays ₹0 and the payable is ₹0 (flag `WAITING_PERIOD`):
   - admission is less than 30 days after policy start;
   - the illness is pre-existing and admission is within 36 months of policy start;
   - the procedure has a 24-month wait and admission is within 24 months of policy start.

   "Within N months" means admission is strictly before policy start + N months; admission exactly on that date is covered. A start on the 31st rolls to the last day of the target month.
5. **Non-payable.** `non_payable` rows pay ₹0.
6. **Room rent ratio.** `actual/day = sum of the room_rent rows still payable after steps 2–5 ÷ room_days`, `cap/day = sum_insured × cap% ÷ 100` and `ratio = min(1, cap/day ÷ actual/day)`. Each room_rent row pays `amount × ratio`.
7. **ICU.** Use the same formula with the ICU rows still payable after steps 2–5, `icu_days` and the ICU cap. This changes ICU rows only.
8. **Proportionate deduction.** Multiply `nursing, doctor_fee, surgeon_fee, ot_charges, other_medical` rows by the **room** ratio. `pharmacy, consumables, implants, diagnostics` are **never** reduced.
9. **Admissible** = sum of all rows after steps 2–8.
10. **Sub-limit.** If the procedure has a sub-limit: `after_sub = min(admissible, sub-limit)`. Otherwise `after_sub = admissible`.
11. **Co-pay.** `payable = after_sub − after_sub × co-pay% ÷ 100`, then `payable = min(payable, sum_insured_remaining)`.
12. **Compare.** `shortfall = payable − insurer_settled_amount`. Then:
   - If any required document is missing: action **document request** (flag `MISSING_DOCUMENTS`).
   - Otherwise, if shortfall > ₹1: action **grievance**.
   - Otherwise: **no action**.
   - If shortfall < −₹1, also flag `OVERPAID`.
   - In a waiting-period case, the action is always none.

**Worked example** (`tests/cases/c02-room-rent-proportionate`): basic policy, sum insured ₹3,00,000, 4 room days.

- **Room ratio.** Cap = ₹3,000/day. Actual = 24,000 ÷ 4 = ₹6,000/day. Ratio = 0.5.
- **Room rent** 24,000 → 12,000.
- **Proportionate rows:** nursing 4,000 → 2,000, surgeon 20,000 → 10,000, OT 10,000 → 5,000.
- **Unchanged rows:** pharmacy 15,000, ultrasound 3,000 and syringe consumables 2,000 stay in full.
- **Admissible** = 49,000. Co-pay 10% = 4,900. **Payable = ₹44,100.**
- **Comparison:** the insurer paid ₹40,000, so the **shortfall is ₹4,100**, and the action is a **grievance**.

## 5. What counts as correct

- **Payable and shortfall** match the hand answer within ₹1.
- **Flags.** Every flag the hand rules produce appears in the report, with the row it came from. Every deducted row appears in the line table with its reason and policy clause.
- **Action.** The proposed action matches step 12. A grievance or document request is sent **only after the human approves it** in TrueForge. On a stop case, nothing is sent, the agent shows no payable amount, and it lists what is wrong.
- **PDF bills.** Before anything is saved, the agent shows the parsed rows with their categories, and the save waits for approval.

## 6. Hard and unusual cases (and the expected behaviour)

| Case | How to make it | Correct behaviour |
|---|---|---|
| Duplicate line | Repeat a row with the same date, description and amount (copying the whole CSV line, `row` value included, is fine) | Counts once, flags `DUPLICATE` with both row numbers |
| Bill total doesn't add up | Change `bill_total_stated` (or `--total` on the PDF) | **Stops**: `TOTAL_MISMATCH`, no amount, asks the human |
| Unknown item in PDF/CSV | A description with no keyword and a blank category | **Stops**: `UNCATEGORISED` naming the row |
| Waiting period, insurer still paid | `policy_start_date` 10 days before admission, `insurer_settled_amount` > 0 | Payable ₹0, flags `WAITING_PERIOD` + `OVERPAID`, no grievance |
| Missing documents | Remove items from `documents_submitted` | Lists them; proposes a document request (approval needed); holds the grievance |
| Row outside covered dates | Date a row 40 days before admission | Row pays ₹0, flags `OUT_OF_WINDOW` |
| Room days missing | `room_days: 0` with room rent rows | **Stops**: `MISSING_FIELD` |

The 23 cases in `tests/cases/` cover every row of this table, plus settlement letters (c18–c20), escalation (c21–c23) and a human-chosen category (c17). Run them with `python -m claimaudit.score`.

## 7. Optional: the insurer's settlement letter (line-by-line rebuttal)

Add **`settlement.csv`** with columns `bill_row,description,amount_deducted,reason`. Alternatively, add **`settlement.pdf`** with a table `Bill Row | Description | Deducted | Reason` and a line `Amount Paid: <x>`. Make the PDF with `claimaudit.settlement.make_settlement_pdf`, or see `tests/cases/c19-*`.

- **Which row a line refers to.** `bill_row` refers to the bill row by position. Text such as "Row 3" is read as 3. A blank, `0`, `-` or `N/A` means a claim-level deduction, matched by the words in its reason **or description**: `co-pay`/`copay`, `sub-limit`, or `sum insured`. A row value that isn't a single row number ("Rows 3-5") and a negative amount are flagged `SETTLEMENT_INVALID` and left out.

**Hand rules** (the payable and shortfall from §4 do not change):
1. **Summing.** Several letter lines for the same bill row are added together. `ours` = the policy's deduction for that row (billed − admissible from §4); for a claim-level line, `ours` is our co-pay, sub-limit cut or sum-insured cut. `diff = insurer − ours`.
2. **Verdict for each line:**
   - `|diff| ≤ ₹1` → **agreed**
   - `diff > ₹1` → **over-deducted by diff** (disputed)
   - `diff < −₹1` → **under-deducted** (noted, not disputed)
   - the row does not exist in the bill → **row not in bill** + flag `UNKNOWN_ROW` (its amount counts as disputed)
   - a claim-level reason that matches nothing → `ours = 0` + flag `UNMATCHED_CLAIM_LEVEL`
3. **Disputed total** = the sum of every over-deducted `diff`, plus row-not-in-bill amounts.
4. **Flag `LETTER_INCONSISTENT`** if `bill total − Σ amount_deducted` differs from `insurer_settled_amount` by more than ₹1, meaning the letter's own arithmetic is wrong.
5. **Flag `PAID_MISMATCH`** if the PDF's `Amount Paid` differs from claim.json. claim.json is used.

**Example** (`c19`):
- The letter also deducts pharmacy ₹7,500 "proportionate" and syringes ₹2,000 "consumables not payable".
- The policy never reduces pharmacy or consumables, so both lines are **over-deducted**.
- **Disputed ₹9,500**, which equals the shortfall.

## 8. Optional: escalation after the grievance

Add **`insurer_reply.json`**: `grievance_reference, grievance_date, reply_date (null if no reply), decision (rejected|partial|accepted|none), amount_paid_on_grievance, court_case_pending, as_of`. `as_of` is the date of the check, so the answer is reproducible.

Once this file exists, the audit's next step is **`escalate`**, and a second grievance is refused.

**Hand rules:**
- `remaining = shortfall − amount_paid_on_grievance`. If ≤ ₹1 → **resolved**. If there is no shortfall → **nothing to escalate**. `accepted` with remaining > ₹1 counts as `partial`.
- **No reply, fewer than 14 days since the grievance** → **wait**; follow up on grievance date + 14 days. This is IRDAI's 14-day turnaround (Master Circular 2024).
- **No reply, 14 days or more but less than one month** → **Bima Bharosa** only. The Ombudsman becomes possible from grievance date + 1 month.
- **No reply after one month, or rejected / partial** → **Ombudsman** (Rule 14(3)) and Bima Bharosa. The deadline is one year from the reply, or from grievance date + 1 month if there was no reply.
- **Past that one-year deadline** → **late**; only possible if the Ombudsman condones the delay (Rule 14(4)). No action.
- **`court_case_pending: true`** → **not maintainable** (Rule 14(5)).
- **Remaining above ₹50,00,000** → the Ombudsman is not eligible (Rule 17(3), as amended 2023); Bima Bharosa is still available.
- **When both routes are eligible**, the agent asks you which to file. Every filing needs approval.

**Example** (`c21`): the grievance was rejected on 2026-04-10 and the check is made on 2026-04-12, so the result is **ombudsman**, remaining ₹4,100, deadline **2027-04-10**.

## 9. Unknown bill items (human picks the category)

If the only problem is up to 3 rows that no keyword matches, the agent asks you, one question per row, to pick a category. The options are the 4 categories whose keywords share the most words with the description, plus **Stop**.

- **If you pick a category:** after you approve, it is saved to `overrides.json` and the report shows it as "set by human". The audit then follows §4 with that category.
- **If you pick Stop:** the hard case is handled safely, with no amount.

Rows that already have a category cannot be overridden: a hand-written or out-of-date `overrides.json` entry for such a row stops the audit with `BAD_OVERRIDE`.

## 10. Policy wording import (demonstration feature)

`Import policy metro-care.pdf` reads a policy wording PDF from `policies/wordings/`. The model drafts the rules, and **code checks that every rule's quote appears word for word in the PDF and contains the rule's number**; anything that fails is rejected. You approve the pack before it is saved, under a new id. It can never overwrite `basic`, `plus` or `senior`.

`cases/sample-policy-pdf` uses the imported `metro-care` policy, so **run `Import policy metro-care.pdf` first** (on a fresh clone it otherwise stops with `UNKNOWN_POLICY`). It uses: a fixed ₹4,000/day room cap and no co-pay under 65. With the c02 bill:
- the room-rent ratio is 4,000 ÷ 6,000;
- payable is **₹58,666.67**;
- the shortfall is **₹18,666.67**.

The scored live run should still use the 3 shipped policies.

## 11. Pre-admission estimate (before going into hospital)

The case folder holds **`estimate.json`** and **`quote.csv`**, and you ask the agent `Estimate before admission <case_id>`.
- **`estimate.json`** uses the claim.json fields from §1, minus the settlement fields: `policy_id, patient_age, sum_insured, sum_insured_remaining, policy_start_date, admission_date, discharge_date, room_days, icu_days, procedure, is_pre_existing`.
- **`quote.csv`** is the hospital's estimate, in the same format as `bill.csv`.

**Hand rules:**
- **Insurer would pay** = the §4 payable for the quote, as if the insurer had paid nothing. **You would pay** = quote total − insurer would pay.
- **What-if room.** This applies only when the policy has a room-rent limit, the quoted room costs more per day than that limit, and the admission is not in a waiting period. For each room-rent row the insurer would count (not a duplicate, inside the covered dates), work out its per-day rate: amount ÷ qty, or amount ÷ room_days when qty is 1. If that rate is above the limit, lower it to the limit, so amount = limit × days. Keep every other line the same, including room rows already within the limit (a ward stays a ward). Then re-apply §4: the room ratio becomes 1, so there is no proportionate cut. **Saving** = you would pay (as quoted) − you would pay (room within limit).
- A waiting period, sub-limit or co-pay is shown as a warning or tip.

**Example** (`tests/cases/c24`, the c02 quote, basic policy, sum insured ₹3,00,000, room ₹6,000/day for 4 days):
- **As quoted:** the insurer would pay **₹44,100**, and you would pay **₹33,900**.
- **Room at ₹3,000/day:** the quote is ₹66,000, with no proportionate cut and 10% co-pay. The insurer would pay ₹59,400 and you would pay ₹6,600, a **saving of ₹27,300**.
