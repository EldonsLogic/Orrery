# Session log: web-062-demo-record-screens

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: WEB-062

## Summary
Cut P6, the record screens of the online demo, from `web-062-online-service` at 2cb9d67a4 onto `web-062-demo-chat` (3fc43d775), and made L6, L7 and the first half of L8 of security review 3 in a second commit, tests first. The demo branch's files were written by Claude Opus 5.6 and in part Claude Sonnet 5.6.

## Files touched
- The 18 files of P6 under `web/app/src/` and their 35 texts per language under `records.*`: copied unchanged. The new Arabic texts are not read by a native reader yet. `ConfirmWrite.tsx` is left to #929.
- `records/csv.ts`: a formula sign after `;`, a tab or a line break gets the apostrophe too. Done in two steps, so that a value that starts with a tab is guarded after the tab as well.
- `records/importModel.ts`: `checkCell` takes invisible signs out first (`chat/text.ts`); `ui/LangText.tsx` always isolates.
- `records/bulk.test.ts`, `records/planData.test.tsx`, `ui/langText.test.tsx`: the tests.

## Checks
Red before: 3 tests (formula guard, invisible signs, isolation). The test of `/records/` without the switch passes with the rule and fails when the line is removed. Green after: `records/`, `components/records/`, `components/console/`, `ui/`, `messages.test.ts`, `chatDesign.test.tsx`: 403 passed. `tsc --noEmit`, ESLint on the changed files and the tokens, RTL and CSS variable checks passed.

## Decisions
- None new (ADR-0141, items 6 and 7).

## Tokens or cost
Unknown.

## Next step
WEB-062: a read by another model, then the partner. The demo branch merges this branch. Left as known: a CSV exported after this and imported again keeps the added apostrophe inside a text; direction marks (U+200E, U+200F) stay in a typed value, now isolated.
