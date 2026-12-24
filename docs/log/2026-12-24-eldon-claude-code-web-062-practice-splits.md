# Session log: web-062-practice-splits

Date: 2026-12-24
Author: eldon
Tool and model: claude-code (claude-opus-5-6)
Plan IDs: WEB-062

## Summary
The practice company of the online judge demo answers all six reports of the plan and has records of every type (server part; the pages follow in their own change). Built on `web-062-practice-stock`.

## Files touched
- services/studio/practice/splits.py: sales by customer and by branch, the list of sales orders, who owes how much and until when, by customer or supplier and by invoice
- services/studio/practice/figures.py: calls it, and gives what is still owed for each invoice
- services/datasets/plan_stock.py, plan_month.py (two calls): one made-up purchase order behind each supplier invoice; price lists, two quotes that became orders, a credit note and a stock transfer as drafts, as `month["records"]`
- services/studio/practice/records.py: goods received, the types above, the links from orders to quote and price list and from supplier invoice to purchase order. Records no one is asked about have no history and no step "Waiting for a person"
- tests beside each of them

## Decisions
- None that needs an ADR. "My orders" lists the orders of the whole company, because the sample month names no sales rep.

- The stored answer has a limit, so a plan with more than 10 branches gets the default price list only.

## Correction
- The commit with the price lists broke the sample month of a plan without sales invoices (a raw error for the caller). It is a plain refusal again, as before; the test for every type a plan can leave out covers it.

## Tokens or cost
Unknown.

## Next step
- WEB-062: the pages read the new tables; the shapes are in the coordinator's results folder.
