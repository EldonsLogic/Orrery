# Session log: web-062-practice-ask-server

Date: 2026-12-24
Author: eldon
Tool and model: claude-code (claude-opus-5-6)
Plan IDs: WEB-062

## Summary
The practice company of the online judge demo answers typed questions and drafts payment reminders (server part). Built on `web-062-practice-reports` (#959). The pages follow in their own change, because they
stand on the pages of #958; the addresses of the online service that call this code follow with that service.

## Files touched
- services/studio/practice/ask.py: twenty fixed questions, the words that find them in English and Arabic, and an answer from the same functions as Home, Reports and the records
- services/studio/practice/reminders.py: a draft for each entered invoice past its due date, or for a later day of at most 90 days; a fixed text in both languages; nothing is sent
- services/studio/practice/month.py: the note under "not tested" says that each invoice has a due date and that this check compares what is owed as one total
- services/studio/README.md: the two calls
- tests beside each of them. The tests that compare with the web's words and fixtures come with the pages

## Decisions
- None that needs an ADR. A question about one named customer, supplier or item gets no figure of the whole company; the answer leads to the page where that record stands.

## Tokens or cost
Unknown. No AI call.

## Next step
- WEB-062: the pages Ask and Payment reminders, after #958.
