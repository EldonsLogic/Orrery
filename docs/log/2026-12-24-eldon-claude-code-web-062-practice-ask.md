# Session log: web-062-practice-ask

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / Claude Opus 5.6 (claude-opus-5-6)
Plan IDs: WEB-062

## Summary
Packages H and I of the online judge demo, as new files that another change mounts: a judge asks the practice company a question in English or Arabic and gets a figure, how it was worked out and the page that shows it; and payment reminder drafts for late invoices, with nothing that can send. Based on `web-062-online-service` at ae0b89354.

## Files touched
- `services/studio/practice/ask.py`: finds the question in typed words (14 questions), works out the answer with the functions of Home, Reports and the records, and holds the fixed list from which an AI may choose one id when the code is unsure.
- `services/studio/practice/reminders.py`: reminder drafts from fixed texts for entered invoices past their due date.
- `services/studio/tests/test_practice_ask.py`, `test_practice_reminders.py`: written first.
- `web/app/src/components/practice/Ask*`, `ReminderCard*`: the panel, the card, their readers, tests and fixtures (real output of the two Python files).
- `web/app/messages/{en,ar}.json`: two new blocks, `practiceAsk` and `practiceReminders`.

## Decisions
- No ADR: this follows ADR-0141 item 7. Code answers; the AI gets masked words without names or numbers of our records and may return one id of the list; anything else counts as none, and then the visitor chooses from three buttons.
- An answer never repeats the visitor's words. The page shows them from its own memory, as text.
- No sentence holds a number. Figures stand in their own fields, so a test can compare each with Home, Reports and the records.
- The code says "unsure" instead of guessing when words fit two questions ("sales to Al Khaima").
- Reminders use their own short texts: those of OPR-016 count days and need Arabic plural forms.
- `ask.py` is longer than the 500-line guide because the brief names one file; about a third is the two languages' texts.

## Checks
- `services/studio/tests`: 1373 passed before the last two small changes of `ask.py`; after them its two new files again: 456 passed.
- Web: whole vitest suite 2094 passed (this folder 86), script tests 273 passed, lint, types and the normal build clean. An online build with both parts on scratch pages also passed; the scratch pages are not in the repo.
- Docs, hygiene, plan independence, lanes and secret scan: clean.
- Phrasings: 290 in the tests. On a second list of 81, written after the rules, the code was right in 78, unsure in 3 and wrong in none; the same writer made both lists.
- Pictures in both languages at 375 and 1280 were looked at. Fixed from them: amounts keep their column when a name is long; no ring round the heading of an answer.
- No real AI call was made.

## Tokens or cost
Unknown.

## Next step
The change that wires the demo adds `POST /v1/demo/ask` and `GET /v1/demo/reminders`, the `/ask/` page, the reminder card on the approvals page and the menu entry (WEB-062). A native reader checks the new Arabic lines.
