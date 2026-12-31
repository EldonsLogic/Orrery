# Session log: erp-013-due-dates-follow-up

Date: 2026-12-31
Author: partner
Tool and model: claude-code; builder Claude Opus 5.5, reviewer to be a different model
Plan IDs: ERP-013, ERP-052

## Summary
A small follow-up to ERP-013 PR 3 (#1228), from our own read of it and from the review for Eldon's side. Two
messages are made true, an unknown argument is no longer named back, a Hijri date gets the date message, and the
points left open are put on the switch-on list. The live switch stays off.

## Files touched
- `importer/entry.py`: an argument a stage does not take is refused with `IMP-SCHEMA` and no field; a name the
  caller sent is never named back, whatever its length or characters (our read, Low 1).
- `importer/live_check.py`: a due date the books did not keep as approved, found at the read-back before the
  commit, is now `IMP-DUE-DATE-KEPT` (list, rows, field `due_date`) instead of `IMP-RECONCILE` (our read, Low 3).
- `importer/validation.py`: a due date in a Hijri year (for example 1447-09-15) is `IMP-DUE-DATE`, not
  `IMP-DUE-DATE-EARLY`, through the pre-validation's own date check (`parse_date`), no new rule (Eldon's side,
  Low 1).
- `importer/errors.py`: `IMP-DUE-DATE-KEPT` in English and Arabic, saying nothing was posted; both date texts say
  the date is Gregorian, year-month-day; the Arabic example date sits in a left-to-right isolate so it shows as
  the import takes it. No engine name, no amount. The Arabic still needs a native reader.
- `importer/README.md`: Due dates and Engine entry point follow the code; switch-on point 10 worded more
  generally; points 6 and 10 list what is still open (our read, Lows 2, 4, 5; Eldon's side, Low 2: Q-946, no route
  or session provider yet, later routes pinned to `entry.call`, the "Also left" points carried by ERP-052).
- `docs/PLAN.md`: the ERP-052 row (point 6 worded more generally, one clause pointing to the open points) and the
  ERP-013 row (what is left in the row).
- Tests in `test_erp_013_live_switch_on.py`: an unknown long name and names with line breaks, on a preview and an
  apply; the read-back code and its text; Gregorian in both date texts; the Arabic example's order; Hijri years;
  a date with a space or a tab or a line break around it (Eldon's side, note).

## Checks
- Offline: the ERP-013 test files, 1161 passed and 30 skipped (the bench classes skip offline).
- In a scratch copy with the four fixes undone, 19 of the new or changed tests went red: unknown argument named,
  `IMP-RECONCILE` at the read-back, a Hijri year let through to the early check, the bare example date. A planted
  trim of the due date turned the 4 space tests red.
- `check_repo_hygiene.py` OK, `check_docs.py` 0 errors (1 older warning), `scan_secrets.py` 0 hits,
  `check_off_until_checked.py` OK.
- Not run: the bench (no bench test changed and none asserts the read-back code), a native reader for the Arabic.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
ERP-013: Eldon's own line-by-line review (Q-303). The open points are on the switch-on list that ERP-052 owns.
