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

## After the first review (another model, 24 December)
- A question with a word that no list of `ask.py` has (a name, a place, a day, a condition) shows no figure: three buttons, and an AI's pick is only the first of them. Words of another time say that there is one month only.
- What one customer owes: each row is the open amount, and paid invoices are left out. A customer the month does not have is asked for.
- An invoice is late by the rule of the reports: the plan has a due date field and the invoice its own day.
- A company that was worked out before is taken only when both parts belong to this plan, this month and these approvals.
- Tests for the seven rules the review could take out unnoticed; one of them did nothing and is gone.

## After the second reading (25 December), by claude-sonnet-5-6
Claude Sonnet 5.6 reviewed the Opus code, then wrote these changes. A second model has not read them yet.
- A name where a customer or a supplier stands, which neither has ("Best Buy owes us", «كم لنا عند علي»), is said to be unknown, in both languages: no total.
- A document number lets an unknown word pass only for the question about that document's state.
- Two questions joined by "and" are both offered, none is dropped.
- An AI's pick is an answer only when a word of the visitor is about it; a greeting or a name alone gets the choice of questions.
- Checked: 913 tests of `test_practice_ask.py` and `test_practice_reminders.py` pass; of the sample phrasings only unknown names changed, from "which did you mean?" to "that name is not in the practice company".

## The unknown name, narrowed (25 December), by claude-sonnet-5-6
- A second reader found questions that name nobody and were told that the name is unknown. No name is looked for beside a document number, more ordinary words are known not to be names, and the sentence now says that not every word could be matched, which is true in both cases.
- The same change also covers «متى يدفع علي», «رصيد علي» and "when will Total pay", which still showed a figure; "how much do we owe for stock" gives the buttons, not the value of the stock.
- Checked: 1,171 tests of the ask, reminders and practice files pass; the new ones were red without the change. Not read by a second model yet.
