# Session log: web-062-practice-ask-round1

Date: 2026-12-25
Author: eldon
Tool and model: claude-code (claude-opus-5-6)
Plan IDs: WEB-062

## Summary
The partner's first review of the questions to the practice company (server part, #1036): two Medium and six Low points, no Blocker, no High. All are taken in but one Low (L4), which holds in the pages (#1038).

## Files touched
- services/studio/practice/ask.py: a document's number beside a question about money gives what is still open on that invoice, or the buttons; the approved plan is checked before a word is read; two questions are both offered whatever sign stands between them; who owes a customer is not what the customer owes us
- services/studio/practice/reminders.py: a company with a part missing is refused with the package's own error
- services/studio/tests/test_practice_ask_documents.py: new, the tests of these points
- services/studio/README.md: the line about `ask`

## Decisions
- None that needs an ADR. `ask.open_words` now takes the plan and its approved digest: `open_words(text, plan, month, approved_digest=...)`. The online service calls it with the text and the month alone and has to change with its next merge.
- An invoice that still waits for a person has no open amount in the practice month, so a question about its money gets the buttons, its state first.

## Tokens or cost
Unknown. No AI call by the product.

## Next step
- WEB-062: the same round for the pages (#1038), then the partner's line-by-line read of both.
