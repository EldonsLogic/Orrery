# Session log: qa-014-dialog-controls

Date: 2026-12-29
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: QA-014,WEB-029

## Summary
#1058 joined with `main` at 5ba3b9aea (no conflict), and the open Medium of the partner side's review of da4895e84 closed: each condition of the confirm dialog check now has a page on which only that one is broken.

- Seven control dialogs: a sound one that must give no finding, and one each for focus outside on opening, Tab leaving, Escape doing nothing, focus not given back, the button being off, and faint text inside. Each must give exactly its own finding.
- axe reads the import dialog while it is open and its findings count. It ran before the dialog opened, and its findings were dropped.
- The control has a field without a label (second Low of our read of da4895e84).
- The exit rule of the run is a function with a test (a Low of the partner side's review).
- Pages `main` gained: the demo pages `/tools/`, `/accountant/`, `/search/` and `/reminders/` get the answers the web tests keep (real output of the service), so their content is checked. `/ask/` is checked before a question is asked.
- `/reminders/` says when it is loading or did not load, so it cannot count as checked in that state.

## Files touched
- web/scripts/a11y-browser/: control.mjs, flows.mjs, run.mjs, verdict.mjs; web/scripts/a11y-verdict.test.mjs
- web/app/src/components/practice/ReminderCard.tsx; web/app/src/components/shell/pageState.test.tsx
- docs/specs/qa-014-accessibility-audit.md; docs/PLAN.md (row WEB-029: five demo pages came to `main` without a recorded look)

## Tests
- Control pages in Chrome 159: green at the head; red with each of the six dialog conditions and the label rule taken out one at a time on a copy.
- vitest 3,936 passed; the script tests 303 passed; lint, types, both builds, the demo build and the engine-word check pass; message keys in English and Arabic are the same (app 3,152, marketing 385).
- Browser pass on the new pages, the import dialog and the email pages: 16 pages checked, 0 findings, 2 lines listed as open. The result of the full pass is in the pull request's `web` job.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
Open from the reviews: the cut-off builder row (`open.mjs`; its files are in #1093, #1087 and #1083); Chrome on the runner is not pinned; the 404 status, its headers and the header language link at an unknown address are to be seen on a preview. WEB-029: a look at the five demo pages, the two staff titles (files in #1083) and the sentence for an empty request list (file in all three demo pull requests).
