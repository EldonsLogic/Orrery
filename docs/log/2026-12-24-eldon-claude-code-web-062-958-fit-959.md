# Session log: web-062-958-fit-959

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: WEB-062

## Summary
One push on PR 958 so that its pages fit the changed server half (PR 959, `web-062-practice-reports` at 82708ceb1). 958 needs 959.

## Files touched
- `web/app/messages/en.json`, `ar.json`: the low-stock label counts goods still to deliver; "تجريبي" for the made-up stock and cash; the reminders link is "تذكيرات السداد"; "Before VAT" and "Made up" under single figures.
- `PracticeParts.tsx`, `DepartmentPage.tsx`, `reports/page.tsx`: those two marks; "before VAT" under the stock table; on a phone the amount of an unpaid invoice stands before its due date.
- `practiceParts.fixture.json`: real output of the new server (6 late invoices in `late`); `practiceParts.test.tsx`, `Records.test.tsx` (empty history).

## Decisions
- The columns move in the page on a phone, so screen and screen reader keep one order.
- Home's "Go to" keeps its links: `/records/` and `/reminders/` have no page on this branch.

## Checks
- New tests red before (14), green after. vitest `app/src/home` and `Records.test.tsx`, `tsc`, lint: pass. Full suites: GitHub.
- Switch-on build with a fake service, headless Chrome: Home with overdue (EN 1280, AR 375), stock (EN 1280), receivables (EN and AR 375).

## Tokens or cost
Unknown.

## Next step
Native read of the Arabic. Not tried with a screen reader, a real phone or the real service.
