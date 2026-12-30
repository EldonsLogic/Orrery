# Session log: qa-014-demo-pages

Date: 2026-12-30
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: QA-014,WEB-029

## Summary
#1058 joined with `main` at 462aef9d1 (the demo pull requests #1093, #1087 and #1083 are in it), and the browser pass now covers the demo pages it had listed as not checked.

- The join had five clashes in web code, solved by hand. The demo's new words stay ("busy" in place of "did not load"), and each stand-in screen keeps its mark: `PracticeStates.tsx`, `home/PracticeState.tsx`, `records/DemoScreens.tsx`, `records/ExportDialog.tsx`. `Marketing.module.css` keeps the shared badge rule once, and the campaign facts and the phone tabs of this branch.
- The pass answers in place of the demo's server with files the tests keep. `/demo/`, `/approval/try/`, `/approvals/`, `/notifications/`, `/practice/` and `/records/` show their content and are checked, and so is the demo's form of home, chat, Blueprint, approval, reports and the sales department. `/records/` is visited as overview, list, record, form and form with lines.
- The practice company of the pass is real output of the service. A test of the service compares its shape, not its words and figures, so a change to the sample plan does not need a new file.
- The skip link check kept the path of a page and dropped its query, which would have turned a demo record into the overview. It keeps both.
- The email builder's block row wraps on phones (A-37). `open.mjs` lists nothing any more.
- An unfinished draft on the demo's `/approval/` and `/blueprint/` carries the mark.
- The closing lines of a run, and of each part, have a unit test.
- The Web check uses one fixed Chrome for Testing, by version and checksum.

## Files touched
- web/scripts/a11y-browser/: demo-answers.mjs (new), run.mjs, checks.mjs, open.mjs, verdict.mjs; web/scripts/a11y-verdict.test.mjs
- web/app/src: approval/LiveApproval.tsx, components/blueprint/LiveBlueprint.tsx, components/email-builder/EmailBuilder.module.css, components/shell/pageState.test.tsx, records/company.fixture.json (new)
- services/studio/tests/test_online_practice.py; .github/workflows/web.yml
- docs/specs/qa-014-accessibility-audit.md; docs/PLAN.md (row QA-014)

## Tests
- Browser pass: the whole pass on the joined tree, local Chrome 159, 3 parts, about 9 minutes: 239 pages checked, 0 findings, nothing listed as open, no page listed as not checked. Before the repairs, on the joined tree: 0 findings, the builder row listed as open, 12 pages not checked.
- vitest 4,188 passed; the web script tests 304 passed; lint, types, builds, the demo build and the engine-word check pass; message keys in English and Arabic are the same (app 3,197, marketing 385).
- The fixed Chrome has not run here: its archive is for Linux. Its checksum was taken from the download and the archive is sound. The first run is this pull request's `web` job.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
QA-014: by a person, the screen-reader script, a real phone, Firefox and Safari, a native look at the Arabic, the contrast axe cannot decide. The marketing 404 status on a preview. An agent can still walk more record types and forms, Qatar payroll, and what follows a press in the demo.
