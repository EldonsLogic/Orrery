# Session log: web-062-practice-coins-and-ordered-goods

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
One push on the practice company's stock, bank and reports (PR 959) after the line-by-line of 24 December: payments in currencies with three decimals, goods ordered from suppliers in "low stock", and the missing test for a very large purchase limit.

## Files touched
- services/datasets/plan_month.py: the total of a document and every made-up payment are rounded once, in the smallest coin of the plan's currency (0.001 in KWD, BHD, OMR and JOD)
- services/studio/practice/month.py: a payment may have three decimals where its currency has them, also in the tool list the test month runs on
- services/studio/practice/stock.py: `arriving`, what is ordered from suppliers and not received, as a column of the stock table and in the rule for low items
- services/studio/tests/test_practice_three_decimals.py (new), and tests in test_practice_stock.py, test_practice_figures.py and services/datasets/tests/test_plan_month.py

## Checks
- Tests first: 107 of 276 failed without the change, all 276 pass with it.
- Old code against new, 104 companies in AED, SAR, EGP, QAR and USD at four stages of approval: 1,314,529 values, 0 differ, apart from the new column and the number of low items.
- Own calculation in exact fractions against the service: 41,976 comparisons in AED, SAR, EGP and QAR and 79,792 in KWD, BHD, OMR and JOD, 0 differ.
- The change as the line-by-line wrote it was not enough: the plan's own tool list refuses a payment with three decimals, and then the figures counted the three payments without anyone's approval. The tests found it; the test month now widens that one amount in its own copy of the list.

## Decisions
- Eldon, 24 December: "Yes, count them". Low stock counts goods already ordered from a supplier: on hand, less what is promised to customers, plus what is ordered and not received. A purchase order that waits for a person does not count. None that needs an ADR.

## Open
- The plan template gives every amount of money two decimals, whatever the currency. A real company with books in KWD, BHD, OMR or JOD could not record a payment of 4,153.616. The template and its engine mapping have to follow the currency; this needs a home in the plan.
- The figures count every document that does not wait as entered, also one the stand-in refused. No plan of the interview gets there; a refusal in `run_month` would close it.
- An invoice can be approved, and paid, while its order still waits, on both sides. Eldon has not decided.
- The Arabic for the new column and the new sentence has not been read by a native reader.

## Tokens or cost
Unknown.

## Next step
- WEB-062: the pages branch takes over the column `arriving` (it refuses a table with a column it does not know), the new sentences and the new sample answers; the demo branch changes the words of Ask and one test. The text of PR 959 names the lines.
