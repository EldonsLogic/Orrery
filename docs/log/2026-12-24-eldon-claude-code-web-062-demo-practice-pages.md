# Session log: web-062-demo-practice-pages

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: WEB-062

## Summary
Cut the practice company's pages (part P8 of the demo: build, test month, approvals, Home, Reports, Departments) from `web-062-online-service` at c75747a49 into `web-062-demo-practice-pages`, on `web-062-demo-chat` at 70701c3ca.

## Files touched
- Taken as at c75747a49: `components/practice/` (without the question and reminder files), `components/approvals/`, `components/departments/`, `components/reports/ReportsView.tsx`, `home/`, `components/home/`, `departments/demoPort.ts`, `reports/demoPort.ts`, `lib/demoPages*`, the `/practice/` and `/approvals/` pages, the logs `web-062-practice-pages` and `web-062-practice-wiring`.
- Cut back, because the page or frame it needs is not in this part: links to `/reminders/` and `/ask/` (Home, Reports, Approvals) and the style `.also`; the link to `/records/` under the approvals; in `demo-pages.json` the entries `ask` and `reminders`; the tests of those links.
- `PracticeScreen.tsx` always shows the service's sentence about whose records these are, because the line above the page that repeats it is not here.
- `practiceHome.aging`: its first two sentences only. The third names Payment reminders, and the older sentence says the month has no due dates, which its invoices do have.
- Messages: `practice.*` without `practice.nav`, `practiceHome.*` without `also`, `approvals.title` and `intro`, `home.*`, `shell.group.welcome`.

## Decisions
- None.

## Checks
- `pnpm typecheck`, `pnpm lint`, `pnpm check:tokens`: pass.
- vitest, the folders of this part with `demo`, `shell` and `i18n`: 15 files, 324 tests pass.
- Full suites and build: GitHub. No browser walk of this head.

## Tokens or cost
Unknown.

## Next step
WEB-062: the frame part brings `GroupNotice`, the menu and page titles with `shell.group.*`, `shell.nav.approvals` and `practice.nav`; the questions part brings the links, `practiceHome.also`, the full `aging` sentence and `approvals.reminders`; the record screens bring the `/records/` link.
