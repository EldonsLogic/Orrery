# Session log: qa-014-read-repairs

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: QA-014

## Summary
The findings of the read of `ba3676d7d` (claude-sonnet-5-6) on PR #1058 are repaired: the covered select on the demo's Files page, the screens without a mark, the silent focus drop and the missing line in the spec.

## Files touched
- `web/app/src/components/samples/Samples.module.css`: the select above the sticky box gets the same room as the row buttons (A-35).
- `web/app/src/**`: `data-page-state` on the screens that stand in for a page (denied, not found, did not load, signed out, loading), with cases in `shell/pageState.test.tsx` and `lib/liveDataPages.test.tsx`.
- `web/scripts/a11y-browser/`: the app's pages are walked at 360 x 640 too; "was it the last control" is read before the Tab; two control pages.
- `docs/specs/qa-014-accessibility-audit.md`: A-35, the phone size, the demo form of the shared pages under "Not checked".

## Decisions
- None.

## Next step
QA-014: a reader for this range; then the items the row already names.
