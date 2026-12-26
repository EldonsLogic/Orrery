# Session log: erp-022-e1a-2-check

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-fable-5-2
Plan IDs: ERP-022

## Summary
Independent trial-balance check (E1A-2) of the partner's hand-run sale test (ERP-022, made-up data): every figure is the same.

## Who did the check and how
- Checker: Claude Fable 5.2 (`claude-fable-5-2`), an AI model, different from the partner's (Claude Opus 5.6).
- It worked out the trial balance from sections 2 and 4 of `docs/specs/golden-path-trading-sale.md` only and wrote it down at 2026-12-24 20:28:49 +0200. It got the reports after that and compared them at 2026-12-24 20:30:42 +0200; the hand calculation was left unchanged. It had seen no expected results.
- Said openly, as the partner asked: the coordinating session (Claude Opus 5.6) had opened the files before the partner's instructions reached it, and saw the expected totals in the run sheet. It therefore did not do the check; the checker was told neither.
- This log was written by Claude Sonnet 5.6 from the checker's two files (hand calculation and comparison). The exported reports are not in the repo.
- Read for the comparison: trial balance, general ledger, stock balance and receivable report, and the settings read-backs.

## Comparisons (closing balances; own figure against the report's figure, debit / credit)
- Bank: own 0.00 / 0.00; report has no trial balance row and no general ledger entry, so 0.00 / 0.00: same.
- Accounts receivable (`Debtors - GTC`): own 150.00 / 0.00; report 150.00 / 0.00: same.
- Inventory (`Stock In Hand - GTC`): own 900.00 / 0.00; report 900.00 / 0.00 (movement 1,000.00 debit, 100.00 credit): same.
- Cost of goods sold (`Cost of Goods Sold - GTC`): own 100.00 / 0.00; report 100.00 / 0.00: same.
- Sales (`Sales - GTC`): own 0.00 / 150.00; report 0.00 / 150.00: same.
- Opening equity (`Temporary Opening - GTC`, matched by role): own 0.00 / 1,000.00; report 0.00 / 1,000.00: same figure.
- Total debit: own 1,150.00; report closing 1,150.00: same.
- Total credit: own 1,150.00; report closing 1,150.00: same.
- Stock quantity, ITEM-001 in W1: own 90 pieces; report 90.0: same.
- Stock value: own 900.00; report 900.0: same.
- Value per piece: own 10.00; report 10.0: same.
- Stock value against the ledger's stock account: own 900.00 = 900.00; stock balance report 900.0 = `Stock In Hand` closing 900.0: same.
- What the customer owes: own 150.00; report outstanding 150.0 (invoiced 150.0, paid 0.0, credit note 0.0): same.
- What the customer owes against the ledger: own 150.00 = 150.00; receivable report 150.0 = `Debtors` closing 150.0: same.
- Stock movement: own in 100 / 1,000.00, out 10 / 100.00; report in 100.0 / 1000.0, out 10.0 / 100.0: same.

## Checks inside the reports
- General ledger: six entries in three documents (stock receipt, delivery note, sales invoice), each balanced; total 1,250.00 / 1,250.00 equals the trial balance movement total; no entry outside the five accounts. The invoice has no stock or cost line.
- Settings read-backs: Moving Average, Commercial Rounding, `enable_immutable_ledger = 1`, perpetual inventory = 1. None contradicts the hand calculation.

## Odd, without changing a sum
- The opening credit is in "Temporary Opening", where the spec says Opening equity. It is matched by its role (credit side of the opening stock entry), because the reports show no account type; the match is not certain.
- No Bank row in the trial balance (no movement on the account).
- The invoice due date is 2026-12-24 against a posting date of 2026-01-12, so its age is 0 and the whole 150.00 sits in the first ageing range.
- Trial balance opening columns are all 0.00; the opening stock shows as a movement in the period (stock receipt dated 2026-01-05).
- Posting dates (2026-01-05, 01-11, 01-12) are back-dated against the run date; the spec gives no dates.
- No field links the delivery or the invoice to a sales order, or the invoice to the delivery. The delivery's ledger lines name no customer.
- The settings lines carry no time. One of the four (perpetual inventory) has no field name or "OK" mark and is read only once.
- The reports state no period, as-of date or filter.

## What these reports cannot show
- That the sales order existed and that the delivery and invoice were made from it.
- That moving average is really in force (one cost layer gives 10.00 under any method), or rounding (no amount needed it).
- That the ledger is in fact unchangeable, and that the settings were read before posting.
- Account types and the chart structure, including whether "Temporary Opening" is an equity account.
- The discount and cancellation steps: the reports were made at step 8, before them, so they are not in the files and are not checked here.
- That the files are unedited exports.

## Result
- E1A-2: PASS all figures the same (trial balance 1,150.00 / 1,150.00, stock 90 pieces at 10.00 = 900.00, customer owes 150.00); "Temporary Opening" matched to Opening equity by role; checked with Claude Fable 5.2

## Files touched
- `docs/log/2026-12-24-eldon-claude-code-erp-022-e1a-2-check.md`: this log.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
The partner links this entry from the ERP-022 run log (run sheet section 10).
