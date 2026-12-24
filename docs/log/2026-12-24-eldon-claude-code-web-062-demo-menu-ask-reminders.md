# Session log: web-062-demo-menu-ask-reminders

Date: 2026-12-24
Author: eldon
Tool and model: Claude Code, Claude Opus 5.6 (`claude-opus-5-6`); one writer on the branch, briefed by the coordinator
Plan IDs: WEB-062

## Summary
The online demo now has every page in one menu, questions and payment reminders for the practice company, users and roles, and the owner's own words in the chat.

## Files touched
- `web/app/demo-pages.json`, `SideNav.tsx`, `demoPages.ts`, `RouteTitle.tsx`: the menu and the page titles come from the one page list, in four groups, on every page.
- `services/studio/online_answers.py` (new), `online.py`, `demo_ai.py`, `pace.py`: `GET /v1/demo/reminders` and `POST /v1/demo/ask`, with the sign-in, origin, host, size, digest and limits of the other practice addresses.
- `services/studio/practice/`: reminders and answers take the digest of the approval; the month's line on invoice ages and the overdue answer say the same as Home and Reports.
- `web/app/src/app/(app)/ask/`, `(app)/reminders/` (new) and the links to them from Home, Reports, Approvals and the overdue answer.
- `styles/foundation.css`: one focus ring for every line or title that receives the focus from code.
- `PayrollViews.tsx`, `ConfirmWrite.tsx`: the question gets the focus, so a held Enter opens it and does not confirm it.
- `web/app/messages/{en,ar}.json`: the new lines, and "customers" on the staff console.
- Merges: the owner's-words branch (PR 899), the practice reminders and questions branch, and `main`.
- ADR-0141 (still Proposed) items 7 and 8, `services/studio/README.md`.

## Decisions
- Payment reminders have a page of their own in the menu, linked from Approvals, Home, Reports and the overdue answer.
- A typed question whose day limit or money limit is reached still gets an answer by buttons: the three nearest questions.
- ADR-0141 stays Proposed. The new texts of its items 7 and 8 need the partner's yes with the rest.

## Tokens or cost
Unknown. No real AI call was made.

## Next step
WEB-062: security review and line-by-line review of the new addresses, then the sector and VAT branch when the coordinator says so.
