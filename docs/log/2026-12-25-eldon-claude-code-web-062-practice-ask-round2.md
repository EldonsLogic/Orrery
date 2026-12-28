# Session log: web-062-practice-ask-round2

Date: 2026-12-25
Author: eldon
Tool and model: claude-code (claude-opus-5-6)
Plan IDs: WEB-062

## Summary
Two Low points from our own second reading (Claude Sonnet 5.6, at 47cc09100, pass) of the questions to the practice company (#1036). "How much was paid on INV-0003" has the payments as its figure, 1,606.00, with the total and the open amount below it. More signs between two questions count, so none is dropped without a word.

## Files touched
- services/studio/practice/ask.py: `Found.money` says "paid" or "left"; `_its_money` answers both; `MARKS` holds `:` `/` `|` `\`, a dash with a space beside it, a long dash, bullets, a tab and dots in a row
- services/studio/tests/test_practice_ask_documents.py: the tests of both, red first

## Decisions
- None that needs an ADR. A plain yes or no ("is it paid"), money that is still to come ("how much must be paid") and a question for both amounts keep the open amount as the figure; the payments stand below it.
- A credit note does not count as a payment: it enters no books in the practice month.

## Tokens or cost
Unknown. No AI call by the product.

## Next step
- WEB-062: the partner's line-by-line read of #1036 and #1038.
