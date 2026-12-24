# Session log: web-062-practice-splits

Date: 2026-12-24
Author: eldon
Tool and model: claude-code (claude-opus-5-6)
Plan IDs: WEB-062

## Summary
The practice company of the online judge demo answers all six reports of the plan (server part; the pages follow in their own change). Built on `web-062-practice-stock`.

## Files touched
- services/studio/practice/splits.py: sales by customer and by branch, the list of sales orders, who owes how much and until when, by customer or supplier and by invoice
- services/studio/practice/figures.py: calls it, and gives what is still owed for each invoice
- tests beside each of them

## Decisions
- None that needs an ADR. "My orders" lists the orders of the whole company, because the sample month names no sales rep.

## Tokens or cost
Unknown.

## Next step
- WEB-062: the pages read the new tables; the shapes are in the coordinator's results folder.
