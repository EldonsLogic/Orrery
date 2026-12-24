# Session log: web-062-demo-stock-pages

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: WEB-062

## Summary
Pages of the judge demo for stock on hand, bank and cash, all six reports, who owes how long, and the rest of Home and Departments (quick links), on `web-062-demo-practice-pages` at 6932f57a9.

## Files touched
- `web/app/src/home/practiceParts.ts`: reads the new parts of the figures (tables, waiting amounts, cash, reports left out); a broken part is refused whole.
- `web/app/src/components/practice/PracticeParts.tsx` and its styles: tables, waiting amount under a figure, "Go to" links, the broken-part line.
- Reports page, `ReportsView`, `DepartmentPage`, `DepartmentsView`, `HomeScreen`, `home/port.ts`, `home/types.ts`, `home/practice.ts`, `home/Practice.module.css`.
- Both message files (`practiceHome`). The new Arabic has not been read by a native reader.
- `home/practiceParts.test.tsx` and `.fixture.json`: real output of `services/studio/practice` at 1ef14b357. `practice.test.tsx`: one line follows the quick links.

## Decisions
- None.

## Checks
- vitest on home, departments, reports, i18n, practice, approvals and demo; `tsc`; lint: pass. Full suites: GitHub.
- A build with the switch on and a fake service, in headless Chrome: each changed page in English and Arabic at 375 and 1280 px, two in dark.

## Tokens or cost
Unknown.

## Next step
WEB-062: the server sends `overdue` on the receivables figure (the page already shows it); merge into `web-062-online-service`; native read of the Arabic.
