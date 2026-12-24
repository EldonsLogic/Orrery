# Session log: web-062-practice-stock

Date: 2026-12-24
Author: eldon
Tool and model: claude-code (claude-opus-5-6)
Plan IDs: WEB-062

## Summary
The practice company of the online judge demo counts its stock and knows its bank and cash balance (server part; the pages follow in their own change). Built on `web-062-demo-figures` (#945).

## Files touched
- services/datasets/plan_stock.py, plan_month.py (one call): made-up opening stock for the plan's own warehouses, and the deliveries and receipts of the month's invoices, as `month["stock"]`; the documents stay as they were
- services/studio/practice/stock.py: opening less delivered plus received, with the rule for when goods count read off the plan's tool list
- services/datasets/plan_bank.py, plan_month.py (one call): a made-up opening balance for the bank and the cash box, as `month["bank"]`; and, in a commit of its own, one made-up payment to a supplier, so 16 items wait instead of 15
- services/studio/practice/bank.py: opening balance plus and less the payments a person approved; the amount for Home and Accounting and the table of every payment
- services/studio/practice/figures.py: the report "Stock on hand by warehouse", three figures for Inventory, and beside the read contract `reports.tables`, `reports.without` and `names`
- services/studio/practice/records.py: delivery notes, the stock of each item, the delivery date of a delivered order
- figures.py and records.py, the small points of the review of #945: the waiting part beside VAT and the amounts owed, "You" as the one who approved, "Paid" for a sales invoice nothing is owed on
- services/studio/practice/__init__.py, month.py, records.py, figures.py, stock.py, the partner's review of #945, in a commit of its own: records take only a named list of keys from the checked copy of the month, each checked by its field; a fault in records or figures leaves as a plain refusal, with type and place in the log only; plan, month and released ids are read once; the approved digest must be exact text and is compared in constant time; one rule for VAT in Departments and in the VAT report; tests for the VAT left to pay and for a department figure that is absent when nothing waits
- tests beside each of them

## Correction
- The commit for the partner's review refused the records of a plan without sales orders, because its invoices still name one. A commit of its own puts that right, with a test for every type of record a plan can leave out.
- The logs `web-062-practice-records` and `web-062-practice-figures` of #945 name web files that are not in that pull request.

## Decisions
- None that needs an ADR. Goods move without a person where the plan's own rules let that tool run (coordinator, 2026-12-24).

## Arabic lines not yet read by a native reader
- "أنت" (You), "الرصيد الافتتاحي (افتراضي)" (Opening balance (made up))

## Tokens or cost
Unknown.

## Next step
- WEB-062: the pages read the new keys; the shapes are in the coordinator's results folder.
