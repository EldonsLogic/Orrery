# Session log: web-062-practice-ask-pages-round1

Date: 2026-12-25
Author: eldon
Tool and model: claude-code (claude-opus-5-6)
Plan IDs: WEB-062

## Summary
The partner's first review of the pages Ask your practice company and Payment reminders (#1038): one Medium and seven Low points, no Blocker, no High. All are taken in, and the partner's question about typed words that leave has its sentence on the page. The server part (#1036) is merged in after its own round.

## Files touched
- web/app/src/components/practice/AskPort.ts: a time limit of 30 seconds, joined to the caller's signal
- web/app/src/components/practice/AskPanel.tsx, AskAnswer.tsx: words typed meanwhile stay, a second press gets a sentence, busy buttons keep the focus, the AI line only when an AI picked, a document's own wording
- web/app/src/components/practice/ReminderCard.tsx: every call ends with the page, the second try keeps its button, one line names the day the drafts are of
- web/app/src/components/practice/Ask.module.css: the empty status line stays where a screen reader listens; a title that only gets the reading place has no frame
- web/app/messages/en.json, ar.json: the sentence about the AI service, "if nobody pays by then", the new lines
- the tests of the two pages and of Reports; four more examples of real server output

## Decisions
- None that needs an ADR. The sentence about the AI service says what ADR-0141 item 7 says and what `open_words` does: digits and the exact names of the practice company's customers, suppliers and items are hidden; other and misspelt names go as typed.
- A slow answer gets the same sentence as one that did not arrive.

## Tokens or cost
Unknown. No AI call by the product.

## Next step
- WEB-062: the partner's line-by-line read of #1036 and #1038. ADR-0141 item 8 still says that the hiding of supplier and item names is not built; that line has to follow once #1036 is on main.
