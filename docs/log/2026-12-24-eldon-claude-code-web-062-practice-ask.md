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

## Later the same day: the reminders look ahead (Claude Sonnet 5.6, claude-sonnet-5-6)
The practice month ends on its last day, so with 30 payment days no invoice is late there and the reminders page was empty.
- `reminders(plan, month, released, on=None)`: `on` is a day after the month's last day, at most 90 days later, and gives the drafts of that day if nobody paid until then. It only reads. Anything else is refused (`PRACTICE-DATE`, its own message in both languages, kept in `reminders.py`).
- Without `on`, when nothing is late and an entered invoice falls due within 90 days, the answer names `ahead`: the day after the due date of the third such invoice, or of the last one if there are fewer.
- The card offers "See the drafts for <date>", says above the list that it is a look ahead, and goes back. Keyboard focus and a screen reader message follow the change.
- Route for the wiring: `GET /v1/demo/reminders?on=YYYY-MM-DD`.


Checks of this part: `services/studio/tests` 1419 passed, 7 skipped; web lint, types, the practice folder (96) and the whole vitest suite (2104, before a last style-only line) passed; docs, hygiene, plan, lanes and secret scan clean. Pictures of the offer, the drafts, going back and a failed load in both languages at 375 and 1280 were looked at (`remind-ahead-*`), made with an online build, a scratch page that is not in the repo and a local stand-in that calls `reminders()`. No real `online.py` route, screen reader or phone was tried.
