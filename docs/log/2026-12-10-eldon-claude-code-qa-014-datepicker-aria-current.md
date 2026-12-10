# Session log: qa-014-datepicker-aria-current

Date: 2026-12-10
Author: eldon
Tool and model: claude-code / sonnet
Plan IDs: QA-014

## Summary
The DatePicker grid now marks today's day button with `aria-current="date"`; QA-014 stays `doing`.

## Files touched
- web/app/src/ui/DatePicker.tsx: `aria-current="date"` on today's button (local date; Gregorian and Hijri grids)
- web/app/src/ui/DatePicker.test.tsx: four tests (written first, three failed before the change): only today marked, today also selected, month without today, Hijri grid in Arabic right to left

## Checks
- vitest 883 passed, `node --test web/scripts/*.test.mjs` 238 passed, `pnpm lint` and `pnpm typecheck` ok.
- Dev server, `/preview/`, Arabic, Hijri grid: exactly one button had `aria-current="date"`, today's.
- Grid semantics read in code, no change made: `role="grid"` with a month name, column headers with full weekday names, one roving tab stop, arrows swap in right to left.

## Decisions
- None. No new string.

## Tokens or cost
Unknown.

## Next step
QA-014, for the human screen-reader pass: whether "current date" is announced, and whether "selected" is announced (`aria-selected` is on the cell, focus is on the button inside it). Today has no visual marker; adding one is a design choice in `DatePicker.module.css`. The audit spec's "Not verified" line still lists the DatePicker grid.
