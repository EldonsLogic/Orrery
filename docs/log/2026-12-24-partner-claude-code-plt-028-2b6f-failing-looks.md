# Session log: plt-028-2b6f-failing-looks

Date: 2026-12-24
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder, coordinator 260); advisor consulted twice
Plan IDs: PLT-028

## Summary
PLT-028 slice 2b-6f: one failing look at the disk anywhere in a start ends that start with one page and no marker, and the next start tries again; a pipe, socket, folder or link planted at a path of the spool file is refused as `corrupt` without hanging the start; an old file whose `-wal` is missing pages `wal_missing_at_start`; a runbook for markers and pages (Eldon's line-by-line of #947 and our review of #947, M1 and L1 to L6).

## Files touched
- services/gateway/spool/spool.py: one guard in `start` for `MainFileUnseen` from any step; `_mode`/`_present` raise on any error but "not found" (markers, late file, main file, `-wal`, `-journal`); `_pin` with `O_NONBLOCK`, refusing what is not a regular file and a link (`ELOOP`); `_create_pinned` (planted file is `main_file_planted`); a non-regular `-journal` refused before SQLite opens it; the `-wal` pinned before the create; `wal_missing_at_start`; the first `-wal` stat and any other look in `_open` become `MainFileUnseen`; `_wal_left` says nothing when there is no `-wal`.
- services/gateway/spool/errors.py: `MainFileUnseen.of` names the errno, never the path.
- services/gateway/spool/reads.py, stops.py: the same for `_find_main_file` and the folder look of the stop markers.
- services/gateway/tests/test_plt_028_audit_spool_slice2b6f.py: new, 18 tests (a sweep that fails each look of a good start in turn, on an old file with an open row and on a fresh file).
- services/gateway/tests/test_plt_028_audit_spool_slice2b4.py and slice2b6d.py: one line each, for the two behaviour changes (an empty `-wal` restored with the main file; no "left" text for a gone `-wal`).
- services/gateway/spool/README.md, docs/specs/gateway-audit-spool.md: text of items 3, 4, 5, 12, our L1 and L6.
- docs/runbooks/gateway-audit-spool-markers.md (new) and its line in docs/runbooks/README.md.

## Decisions
- Item 11 (older, the first start that was cut off): the runbook's way, not create-and-rename (a rename that never replaces and a `-wal` named after the final path are not small). Builder's choice, in the PR for Eldon.
- A FIFO at the `-journal` hangs the start (probed), so a non-regular `-journal` is refused before the open, without a marker (beyond Eldon's list, needed for the slice goal).

## Tests
`test_plt_028_*`: 454 OK. 19 breakages of the new checks in a scratch copy: all caught by a named test.

## Tokens or cost
Not measured.

## Next step
Eldon's line-by-line of this slice; then the slice with the item 6 patch (file written over in place). Founders' open answers: a full disk at a start after a crash, item 54, Q-927 (1) to (4).

## Fix round 1 (review of b98d35f: 1 Medium, 9 Low)
- Delegated to: implementation sub-agent, Claude Opus 5.5 (advisor consulted twice). Result: every point fixed or answered.
- M1 (hard link at `-wal`/`-shm`): not changed, Eldon's choice; named in README 18 and the runbook gaps; one test holds today's behaviour; the two ways and their costs are in the PR text.
- L6: a failing `pread` in `_under_one_page` now ends the start as a failing look (was swallowed). L9: the `-wal` pin's `fstat` is named as the `-wal`; `O_NOCTTY` at the pins.
- L1, L5: tests for `journal_without_database` and the fresh start's pages. L2, L3, L4, L7, L8: README 18 and runbook text; every reason word checked against the code.
- Tests: new file 22 OK; `test_plt_028_*` 458 OK under both locks; 7 breakages of the fixes, all red.
- Fix-check at 884953f4 (Claude Sonnet 5.5): L1 to L9 fixed, no new Blocker or High. Its text points are closed in the next push (coordinator, Claude Opus 5.6, text only): what a `-wal` linked to the main file does without a store (every record in the file is lost at `close()`, with a page and a marker), and three gaps in the runbook's marker table. No code changed.
