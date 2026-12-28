# Session log: web-062-practice-reports

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
One pull request on main for the server half of the practice company's stock, bank and cash, and all six reports: the own changes of `web-062-practice-stock` (3f883b9f1) and `web-062-practice-splits` (1ef14b357), merged unchanged, and in a commit of its own what the independent review (Claude Sonnet 5.6) found.

## Files touched
- services/studio/practice/stock.py: where prices include VAT, each row of the stock table is valued without it, by the rule of the invoices, and the value shown is the sum of the rows; quantities may be as long as the plan's largest limit; "low stock" counts what is left once the goods still to deliver are taken off
- services/studio/practice/records.py: a credit limit may have one digit more than the largest order limit; customers, suppliers and items have no history line, which was the same on each of them
- services/studio/practice/figures.py, splits.py: Home counts the late invoices, from the table of the report
- services/studio/practice/bank.py: the Arabic word for "made up"
- tests beside each of them, with one for the size of the largest company in the store

## Checks
- The merge: the diff of the two branches and the diff of this branch before the fixes are the same text, and so are main's own changes on both sides (compared by hash).
- Own calculation against the service: four countries, with and without VAT, prices with and without VAT inside, 1 and 50 branches, usual and low limits, four stages of approval: 32,168 comparisons, 0 differ. On the old head 582 of 9,688 differ (one country), so it finds what was wrong.
- Size of the stored answer: at most 263,388 characters of 400,000 (Saudi Arabia, books in KWD, VAT, 50 branches, limits 20 / 900 / 0.01 %, general manager as approver, nothing approved); one and a half times that is 395,082. Before the saving the same kind of plan stood at 267,526.
- Ten rules turned round one at a time: each turns its test red.

## Decisions
- None that needs an ADR. A plan whose sales orders name no warehouse gets no low-stock figure, because it cannot say what is still to deliver from where. No answer of the interview makes such a plan.

## Open
- A supplier can be paid while the purchase order behind the invoice still waits (only with a low limit for purchase orders). The payment is made before the purchase orders are, and the module of the stock does not know the plan's limits, so this is not a small change there. It needs the invoice to wait for its order in the test month, with a message of its own.
- The figures for stock and for the bank and cash box have no made-up mark of their own; the pages say it beside them.
- "تجريبي" has not been read by a native reader.

## Tokens or cost
Unknown.

## Next step
- WEB-062: the pages branch takes over the new sentence for low stock and the new sample answers; the demo branch takes over the fix commit.
