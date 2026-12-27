# Session log: web-062-demo-menu

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
Cut the frame around the pages of the online demo into its own pull request on main, from `web-062-online-service` at 7d3c26c3d: the menu in four groups, the line that says whose data a page shows, and a title of its own for each page. The first of three; the check of the session and the bar of the demo stand on this one, the words of the pages are the third.

## Files touched
- `web/app/src/components/shell/`: `SideNav.tsx` (the menu from the page list), `MenuBelow.tsx`, `GroupNotice.tsx`, `DemoConsole.tsx`, `AppShell.tsx`, styles.
- `web/app/src/demo/DemoArea.tsx`, `demo/company.ts` (`readName`), `lib/demoPages.ts` (which pages say themselves that their data is made up), `web/app/demo-pages.json` (six pages that main has and the list did not name).
- `web/app/src/components/RouteTitle.tsx`: titles for the other pages, and the title stays after a full load.
- `web/app/src/components/console/ConsoleShell.tsx`: the strip of the staff realm can stand inside the demo's frame.
- `practice/PracticeScreen.tsx`, `CompanyLine.tsx`, `approvals/ApprovalsScreen.tsx`, `factory/FactoryScreen.tsx`: the sentence that the data is made up stands once on each page.
- Messages in both languages: `shell.group`, `shell.nav.approvals`, `practice.nav`, five page titles, `console.factory.demoNote`.

## Decisions
- None. The frame is drawn only with `NEXT_PUBLIC_DEMO_ONLINE=1`; the titles are for every build.

## Checks on this machine
- The touched test folders: 786 tests, all pass after two adaptations; types, ESLint and the four style checks clean. Whole suite, builds and Python: GitHub's runs on the pull request.
- The menu's tests name each ready page of the list once, in its group and order, in both languages; every page of the demo is opened in both languages and says exactly once that its data is made up.

## Left for the pull requests after this one
- Menu entries, titles and the phone dock of the five pages in open pull requests: `/accountant/`, `/tools/`, `/search/` (#981), `/ask/`, `/reminders/` (#1038).
- The check of the session, the bar with Start again and Sign out, the wait for a busy service.

## Tokens or cost
Unknown.

## Next step
WEB-062: the session and the bar, stacked on this branch; then the words of the pages.

## After the first review (claude-sonnet-5-6)
- The pages of the demo are named in the tab only in a build of the demo; in every other build their addresses are not found and keep the product's name.
- "No real system has been built." stands in the line above every page of the practice company, also in the short one, once (ADR-0141 item 7). The notifications page leaves the sentence to that line.
- The sentence about a test email is whole when the person has no name to show.
- The pull request is Tier 3: in a build of the demo it puts a fixed owner where the product's session stands. Such a build goes online only together with #1067.

## After the partner's review of 2026-12-25 (3 Medium, 6 Low, claude-opus-5-6)
- `main` at 1aa1271f is in. The payroll run, the four salary file pages, the work order and the table of a bill of materials say themselves that their data is made up, so the line above them is short.
- M1: only the demo's menu scrolls to the open page; the product's own menu does not move. M2: `DemoArea.tsx` and `(app)/layout.tsx` say that there is no session check before #1067 and that such a build must not go online; the check in the build comes with #1067, which has the session check. M3: a page that nobody has listed gets the careful line of the sample pages.
- L1: the button "More pages below" hands the focus to the last page of the menu when it goes. L2: only `/console/controls/` is titled as the staff controls. L3: the strip of the staff area says "In real use, customers never see this area" in the demo. L4: tests for both layouts, for the fixed owner and for a title that follows the address. L5: a test holds the service's sentence and the one of the page in the same words; without an approved plan the line speaks of no records.
- L6 stays: the bar of #1067 stands above the chat too, so the height is needed there; the guide "Getting started" is a sample page and nothing in it is the visitor's plan; the fixture of the staff console in a normal build is on `main` already.
- Eleven one-line breaks of the changed lines: each turns a test red.
