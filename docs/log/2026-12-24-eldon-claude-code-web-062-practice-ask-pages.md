# Session log: web-062-practice-ask-pages

Date: 2026-12-24
Author: eldon
Tool and model: claude-code (claude-opus-5-6)
Plan IDs: WEB-062

## Summary
Two pages of the online judge demo: "Ask your practice company" and "Payment reminders". They read the answers of `services/studio/practice/ask.py` and `reminders.py`. Both exist only in the online demo; the
product itself answers in the chat. Until the online service has the two addresses, the pages say that they could not load.

## Files touched
- web/app/src/components/practice: `AskPanel`, `AskAnswer`, `AskPort`, `ReminderCard`, `ReminderCardPort`, their styles, examples and tests. The examples are real output of the server; a test there compares them
- web/app/src/app/(app)/ask, reminders: the two addresses
- web/app/demo-pages.json: the two pages in the menu
- Home, Reports and Approvals: the ways to these pages
- web/app/messages: `practiceAsk`, `practiceReminders`, `approvals.reminders`, and the sentence about the age of what is owed (`practiceHome.aging`)

## Decisions
- None that needs an ADR.

## Tokens or cost
Unknown. No AI call.

## Next step
- WEB-062: the online service with the addresses of both pages.

## After the first review (another model, 24 December)
- Reports leads to the payment reminders under the report of what customers owe, also when that report has its tables.
- "Which customer?" says so when an AI picked the question.
- Links that stand alone are as high as a finger needs. Each button of a draft names its invoice for a screen reader.
- The reminders page says that every name and figure is made up, and a copied text starts with a line that says it is a draft of a made-up company.
- The partner's Low from #958: a test holds that a broken number of late invoices is not named on Home.
