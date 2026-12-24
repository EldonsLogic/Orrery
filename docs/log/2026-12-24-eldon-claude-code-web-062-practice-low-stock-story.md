# Session log: web-062-practice-low-stock-story

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
One small push on the practice company's figures (PR 959) after the independent second read: a judge sees low items while a purchase order for them waits, and none of them once it is approved; and the two missing tests the read named.

## Files touched
- services/datasets/plan_stock.py, plan_month.py: `reorder_levels`. The items of a purchase order that waits for a person get as their reorder level what is left of them while it waits: opening stock, less the sales orders and plus the purchase orders nobody has to decide on. Every other item keeps the 20 of the dataset
- services/studio/practice/stock.py, figures.py: `low_table`, the low items with their numbers, on the stock report and on the Inventory page, absent when none is low. The rule for "low" itself is unchanged
- services/datasets/tests/test_plan_month.py, test_plan_stock.py, services/studio/tests/test_practice_stock.py, test_practice_splits.py, test_practice_figures.py
- services/studio/tests/test_practice_bank.py, test_practice_beside.py: both took the stock report's first table, or no department table at all, for granted; they now ask by name. They were not run before the first push, and GitHub was red for it (14 tests); no figure was wrong

## Checks
- Tests first: 38 of 307 failed without the change; 346 pass with it (some tests were added on the way). The story is held in SAR, AED, EGP and QAR for six sizes: 1, 2 and 50 branches, usual, low and large limits.
- Old code against new, 117 companies (four countries, one with books in KWD; without VAT, on top, inside; 1, 2 and 50 branches; usual, low and very large limits) at four stages of approval: 2,756,505 values. What moves: the reorder level of the items of a waiting purchase order (in the month and in the item's record), the number of low items, and the new table. Nothing else.
- Ten rules turned round one at a time: each turns its test red. Among them half-up to half-even, and the guard "more paid than owed" taken out.

## Decisions
- None that needs an ADR. All items of a waiting order are low, because the company has one reason to order them all; one item by name would be a special case.

## Open
- A company that lets much larger sales orders pass than purchase orders (for example 100,000 against 20,000, or 50,000 against 5,000) has promised more than one approval brings: its items stay low after it. That is what the figures say, and it was so before.
- The usual answer of the interview to "Do you set a reorder level per item?" is No. A company built with the usual answers has no reorder levels, and so no low stock to show. Eldon or the demo script has to say Yes there.
- Not read again by another model; the second read passed at 7c931e76.

## Tokens or cost
Unknown.

## Next step
- WEB-062: the pages (PR 958) take over the columns `arriving`, `left` and `reorder_level`, the unit `number` and the table `low_stock`; the demo branch changes the words of Ask and its sample.
