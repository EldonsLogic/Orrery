# Session log: web-029-campaigns-try-plan

Date: 2026-12-28
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-029,QA-014

## Summary
The design pass on the last screens whose files this pull request holds, two console titles, and the two Lows of the read of 65a4d7699.

Every route of `web/app` was compared with the recorded passes. Looked at in headless Chrome, 1280 and 375 wide, English and Arabic:
- Changed: campaigns list and record; `/approval/try/`; the staff pages Customers and Country pack publishing.
- Meet the standard as they are: `/payroll/exports/` egypt-forms, qatar-wps and saudi-mudad (their files are in #1083); `/console/controls/`, `/demo/`, `/preview/`, `/login/preview/`, which had no recorded pass.
- Left, so WEB-029 stays `doing`: the title of Audit trail and Support access while the view is not recorded (`AuditViewer.tsx`, `GrantsScreen.tsx`, both in #1083), and a sentence for a component request list without requests (file in #1142).

## Files touched
- web/app/src/components/marketing/: room between channel badges, all three columns in view on a phone, room under the record's section titles and the same columns in each section, the four tabs on one line of a phone; tests. The badge rule is word for word that of #1083, so that the two join without a clash.
- web/app/src/approval/TryPlanPage.tsx, web/app/src/components/approval/Approval.module.css: "Try again" on its own line with room above it; tests
- web/app/src/components/console/TenantList.tsx, web/app/src/components/packpublish/PackPublishScreen.tsx: the title stays while the view is being recorded, when it could not be, and (packs) without access
- web/app/src/components/records/DemoScreens.tsx, web/app/src/components/practice/PracticeStates.tsx, web/app/src/home/PracticeState.tsx, TryPlanPage.tsx: the screens that stand in for a page say so (`data-page-state`)
- web/scripts/a11y-browser/: whether Tab rightly leaves the page is read when the page's own key handlers have run; four new control pages
- web/app/src/components/shell/pageState.test.tsx, web/app/src/records/planData.test.tsx
- docs/specs/qa-014-accessibility-audit.md, docs/PLAN.md (row WEB-029)

## Tests
- vitest 3,577 passed; the script tests 291, theme 13, public 130 and storefront 196 passed; licences, lint, tokens, types, both builds and the engine-word check pass. Two steps were run file by file, because Node 22 here does not take a folder after `--test` (the runner has Node 20).
- With the old sources 11 of the changed cases fail; with the old focus rule the control page `/menu-last` is reported falsely.
- Browser pass on the changed pages: 36 visits checked, 0 findings, 6 listed as not checked. `/approval/try/` with an answering stand-in service, six states in both languages: 96 looks, 0 findings.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
WEB-029: when #1142 is merged and this branch takes `main` in, add the sentence for the empty request list; the two titles after #1083 or in its own next push. Then the row can be set `done`.
