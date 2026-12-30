# Session log: web-029-last-five-pages

Date: 2026-12-30
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-029,QA-014

## Summary
The last parts of WEB-029, inside PR #1058. Five demo pages were looked at in Chrome at 375, 768, 1024 and 1440 px, in English and Arabic, light and dark, with their loading, error, empty and refused views.

- `/search/`: the two fields stay level when a message shows; the button ends their row at its own width; "Search as the next role" is a second button. What the role picker does is unchanged.
- `/tools/`: the three figures stand in one row or one under another, level with each other, with the sentences about them right below.
- `/accountant/`: the values lie on a surface like the other lists; a text keeps the reading width.
- `/ask/`, `/reminders/`: right as they were. One thing on both: a link inside a message has the colour of the message, as on the other pages.
- Audit trail and Support access keep their title and introduction while the view is not recorded.
- A component request list without requests has its own sentence, and no filter.
- The payslip page (`/payroll/runs/[id]/payslips/[employee]`) had no look of its own on record. Looked at in the same sizes, languages and themes: right as it is.

After the read of #1058 (Claude Sonnet 5.6, up to 6c8eecfc1, only low findings), for QA-014:
- The skip link's second half, that it leads into the main area, has a broken control page.
- Each of the four `/records/` visits must show what its address asks for. With a misspelt address they gave the overview and counted; now they are 4 pages not shown.
- A question the pass has no answer for is a finding. Without the company or the next steps the run is red. The phone answer is gone: no page asked for it.
- Tests for the two "refused" page marks, the link colour and the layout of the search row and the value lists. Each was seen red with its code taken out.
- The spec's "Not checked" names what stays open: answers written by hand, a comparison of names and types only, findings without a control page.

## Files touched
- web/app/src/practice-tools/: sheet, the three pages, planToolsDesign.test.tsx
- web/app/src/components/practice/Ask.module.css
- web/app/src/components/console/AuditViewer.tsx, GrantsScreen.tsx; web/app/src/components/shell/pageState.test.tsx
- web/app/src/components/factory/FactoryScreen.tsx, backToList.mounted.test.tsx; web/app/messages/en.json, ar.json (`console.factory.list.none`)
- docs/PLAN.md: row WEB-029
- web/scripts/a11y-browser/: demo-answers.mjs, run.mjs, checks.mjs, verdict.mjs, control.mjs; web/scripts/a11y-demo-answers.test.mjs (new), a11y-verdict.test.mjs
- docs/specs/qa-014-accessibility-audit.md

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
None for WEB-029. `ToolList.tsx` is also changed by PR #1011: whichever merges second keeps both.
