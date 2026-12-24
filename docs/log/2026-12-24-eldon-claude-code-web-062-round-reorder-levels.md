# Session log: web-062-round-reorder-levels

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
The practice company's reorder levels become round numbers (PR 959). Until now the items of a purchase order that waits had as their level exactly what was left of them (2,098), which looks made up. Now it is the round number just above (2,100). The items are still low until the order is approved, and not after.

The same push closes the partner's review of 9afc09bc1 (approved, no Blocker or High): L1, L2 and L3. The reading "what does not wait counts as entered" is now safe, because a month in which the practice system does not take a document is refused. Main is merged in before that, without another edit.

## Files touched
- services/datasets/plan_stock.py: `_round_above` and `STEPS` (100, 50, 10, 5): the largest step that fits the size of the number, the next smaller one where the level would reach what is left after the approval, and what is left itself where no round number fits. `reorder_levels` works out that room: what the smallest waiting order of the item brings, less every waiting sales order
- services/datasets/tests/test_plan_month.py, services/studio/tests/test_practice_stock.py. The second also holds `pages_fixture_text`, which writes the sample of the web pages (PR 958) again
- services/studio/practice/records.py: L1, a sales order has a delivery date only from a delivery that counts. services/studio/practice/month.py: L2, after the run every step must be ok or held; the check for a posting without a draft is gone with it, because there can be none
- services/studio/tests/test_practice.py, test_practice_stock.py, test_practice_records.py, test_practice_figures.py: tests for L1 and L2; L3, one test for the one answer (no quotes) that changes the plan, in place of five of which four ran the same company
- docs/decisions/ADR-0141-online-judge-demo.md (still Proposed): the header says that the partner said yes to item 7 on 2026-12-24, with the link

## Checks
- Tests first: 31 of 47 failed without the change. The story (low until the approval, never after with the usual limits) is held in SAR, AED, EGP and QAR for 1, 2 and 50 branches, and for low and large limits.
- New levels against exact ones, 60 companies (four countries, one with books in KWD; 1, 2 and 50 branches; usual, low and larger limits) at three stages of approval: 1,020,561 values of the figures, the records and the approvals. Only the reorder level moves: in the item's record and in the table of the low items. No count of low items moves.
- Six rules turned round one at a time. Four turned a test red at once. Two did not (the smallest of several orders; the sales orders that take more than the order brings), so a test by hand was added for three companies with other limits, and both turn it red.
- The partner's points: the delivery date and the refused document each have two tests, red without their fix (four rules turned round one at a time). L2 also closed a real case in plans cut by hand: without customers, suppliers or items the practice system took no invoice, and the figures counted them all as entered. Such a plan is refused now (test_practice_records.py). No plan of the interview is one. Checked that four of the five interview answers give the same plan and the same month.

## Decisions
- An invoice may be entered and paid while its order still waits for approval: decided by Eldon on 2026-12-24, as the partner recommends. The figures stay as they are; the page of the invoice says that its order still waits (PR 958).
- L4 of the review (VAT rounded for each row of the stock) stays by design.

## Open
- Egypt with 50 branches keeps one exact level (177 pallets of copy paper): the order brings 3, so 180 would leave the item low after the approval.
- As before: a company that lets much larger sales orders pass than purchase orders keeps some items low after the approval.
- The figures carry no mark of their own that stock value, items in stock, low items and cash position are made up (M1 of the review). The pages say it beside each of them (PR 958).
- ADR-0141: the branch web-062-online-service has a fuller header with the status Accepted. When the two are merged, its header is the one to keep.

## Tokens or cost
Unknown.

## Next step
- WEB-062: the pages (PR 958) take the sample again from this code.
