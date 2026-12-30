# Session log: qa-014-merge-main

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: QA-014

## Summary
PR #1058 has `main` at `45bd5069b` (with #1060, #1064, #1066, #1013 and #1021), the browser pass sees the demo pages again, and the screens those pull requests brought have the repairs of this one.

## Findings
- **Why `web` was red at `e91076d44`:** `main` moved, and the pass did not follow.
  - Since #1067 every demo page first asks the demo's server for a session. The pass has no such server, so each demo page showed only "could not ask". That screen had no mark, so it counted as the page. Stale entries of `open.mjs` turned the run red. It has a mark now, and the pass answers "signed in" and serves no data.
  - `/approval/try/` is a demo page with another switch; it was visited in the product build ("page not found"). It needs the demo's server, so it is listed as not checked.
  - `/preview/`: a false alarm. Tables that do not scroll are no tab stop any more, so the calendar is the last control there, and Tab rightly leaves the page. The control pages prove both cases now.
- **With the demo pages in view again:** the example invoice no longer scrolls sideways (entry removed). On "Files" the sticky box still covers focused row buttons, in Arabic at 1280 x 800 too: repaired (A-35).
- **The clash:** `DocumentTemplatesScreen.tsx` only. `main`'s new states stay; "did not load" and "sign in again" carry the mark of this PR.

## Files touched
- `web/app/src/components/settings/documents/DocumentTemplatesScreen.tsx`: the joined lines; focus after the two buttons that go away (A-36)
- `web/app/src/components/factory/FactoryScreen.tsx`, `web/app/src/demo/DemoArea.tsx`, `web/app/src/approval/TryPlanPage.tsx`: marks only
- `web/app/src/components/samples/Samples.module.css`: A-35
- `web/scripts/a11y-browser/`: `run.mjs`, `open.mjs`, `checks.mjs`, `in-page.mjs`, `control.mjs`
- `web/app/src/components/shell/pageState.test.tsx`: seven more cases
- `docs/specs/qa-014-accessibility-audit.md`, `docs/PLAN.md` (QA-014)

## Decisions
- None.

## Next step
QA-014: the builder's row text at 320 px (still cut after #1039); the partner's answer on the 404 page and the home animation; the parts that need a person (spec).
