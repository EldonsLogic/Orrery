# Session log: qa-025-live-run-table-region

Date: 2026-12-10
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: QA-025,QA-014

## Summary
The table wrapper in `ui/Table` scrolls, so it is now a keyboard tab stop named by the caption (new QA-014 finding, WCAG 2.1.1, not in the audit spec). This screen-only PR is also the QA-025 live run: `scripts/read_tier1.py` read on it while open (result below). QA-025 and QA-014 stay `doing` in this PR.

## Files touched
- web/app/src/ui/Table.tsx: wrapper gets `role="region"`, `aria-labelledby` (the caption, id from `useId`) and `tabIndex={0}`
- web/app/src/ui/Table.module.css: token-only `:focus-visible` ring on the wrapper
- web/app/src/ui/ui.test.tsx: two tests, written first and failing before the change (visible and visually hidden caption)

## Checks
- vitest 926 passed; `pnpm lint` (tokens, RTL, CSS vars, contrast) and `pnpm typecheck` ok.
- Focus containment in `ConfirmWrite` and the phone drawer selects buttons and links only, so the new tab stop does not change them; the dialogs that hold a table (`ExportDialog`, `ImportWizard`) have no focus trap.

## QA-025 live run
- PR #668, open, base `main`, head `0dee5165cffd6d1e689565c4af8e3b5fedc47341` (the code commit; files: `web/app/src/ui/Table.tsx`, `Table.module.css`, `ui.test.tsx` and this log). The `screen-pr-first-pass` job passed on that head.
- `python3 scripts/read_tier1.py --pr 668` from main's script, first read inside the settle period: `tier1=no` ("PR changed near or after the run less than 300s ago"), as designed.
- Read again after the settle period: `tier1=ok`, `tier1_sha=0dee5165cffd6d1e689565c4af8e3b5fedc47341`, exit 0.
- This log edit makes a new head; the reader is run again on it and the result goes in the PR body (Tier 1 only if `tier1=ok` there).

## Decisions
- None. Every table now has one extra tab stop, even when it does not overflow (usual pattern for scrolling regions); Eldon may prefer a tab stop only when it overflows (needs a resize observer).

## Tokens or cost
Unknown.

## Next step
- QA-025: after merge, a separate docs PR flips the row to `done` (live run logged here).
- QA-014: add the Table finding to `docs/specs/qa-014-accessibility-audit.md` in that docs PR; screen-reader checks stay human.
