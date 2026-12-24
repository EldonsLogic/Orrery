# Session log: plt-028-2b6b2-wal-truncation

Date: 2026-12-20
Author: partner
Tool and model: claude-code / Claude Opus 5.5
Plan IDs: PLT-028

## Summary
Audit spool slice 2b-6b, second half: the WAL truncation after a drain (3, M6) and the two accessors of 6.6 that no slice had, `units_per_tenant` and `late_rows`. Stacked on PR #892. No record is deleted and nothing is wired into the gateway.

## Files touched
- services/gateway/spool/reads.py: `truncate_wal`, `units_per_tenant`, `late_rows`; a read refuses an empty main file
- services/gateway/spool/constants.py, __init__.py, spool.py: the numbers of 3 (M6), docstrings
- services/gateway/spool/README.md: conditions 1, 11 and 18
- services/gateway/tests/test_plt_028_audit_spool_slice2b6b2.py: new; test_plt_028_audit_spool_slice2b6b.py: `units_per_tenant` joins the table of read calls
- docs/open-questions.md: Q-926 points 4 and 5 (interim only); Q-927 is new

## Decisions
- No ADR. What the spec leaves open is in Q-926 and Q-927; the refusing side is built for each.
- Units are counted from the rows, not from the mirror or `usage`: under `key_missing` the mirror is empty and `usage` is not corrected.
- Found while closing the "no test" point of round 2 of #892: a read of a main file that was emptied made SQLite delete the live `-wal` (measured with SQLite 3.45.1). The code of #892 has this too; it is fixed here.

## Tokens or cost
Unknown.

## Next step
PLT-028 slice 2b-6c: TX5 `apply_ack` with the memory of used ids and keys, after the answer to Q-925. `report_confirmed` with the 30 s alert (6.5) is in no slice yet.

## Review round 1 of #893 (reviewer Claude Sonnet 5.5, fixes Claude Opus 5.5)
- H1: the test of an index entry without its row asserts the safe result of either SQLite: 3.45.1 serves and stops at the first read through the index, 3.50.4 stops the file at start, as on the CI runner. The truncation itself does not notice this damage on 3.45.1.
- M1: a main file smaller than one of its own pages is refused by every read, by the truncation and at start; the `-wal` stays as it is, byte for byte. A file of 2 bytes up to one byte under a page was served at start before, if the log held every page; it is now `corrupt`.
- M2: `main_file_lost` pages once, until the file is whole again. Writes go on: Q-927 (5) is corrected and still open.
- L1: one `stat`, every error is a `SpoolError`. L2: the truncation compares device and inode with the file opened at start; a copy written over the file in place is still not noticed. L3: two tests. L4: `WAL_TRUNCATE_BUSY_TIMEOUT_MS`. Info: a missing `checkpoint` row stops the file in `units_per_tenant`.
- Files: spool/reads.py, spool.py, constants.py, README.md (18); the slice 2b-6b2 test; Q-926 (6) and Q-927 (5).

## Review round 2 of #893, N1 (fix by Claude Opus 5.5)
- N1 Low: a main file of 512 to 4,095 zero bytes whose `-wal` holds every page passed the header check (a page field of 0 leaves the floor at 512), and `start` raised `SpoolError` from `_find_main_file`. `_open` now compares the file's size with the page size SQLite reads after it opens the file, and stops it as `corrupt` (`file_under_one_page`). A file that is gone or cannot be looked at at start still raises `SpoolError`, as before; reads and the truncation are unchanged.
- Test: `test_a_start_leaves_a_zeroed_header_and_its_log_alone` (512, 600 and 4,095 bytes): it failed without the fix (`SpoolError`) and passes with it; the main file and the `-wal` are byte-identical after the refused start, and `main_file_lost` does not page.
- Files: spool/spool.py; the slice 2b-6b2 test. README 18 now holds as written.

## Merge of #892 (2026-12-23)
Coordinator 218, Claude Opus 5.6. No behaviour of this PR changes.
- Three commits, so that the merge is git's automatic result: one before it takes #892's text where both PRs changed the same lines, one after it puts this PR's wording back (README 18, Q-926, one import in `reads.py`).
- README 18 and Q-926 now hold both PRs' sentences: the marker rules of #892 and the truncation, own-file and `late_rows` rules of this PR.

## Eldon's line-by-line review of #893, changes 1 to 4 (2026-12-24)
Coordinator 220; fixes by Claude Opus 5.5, to be checked by Claude Sonnet 5.5. Change 5 (the writer's own check of Q-927 (5)) is not built, as he asked.
- Change 1: a read, step 7 and the truncation compare the device and inode at the path with those of the file opened at start, before `sqlite3.connect`. Another file there is never opened: the writer stops as `fenced` (`main_file_replaced`), without a marker, and the call raises `EpochFenced`. The truncation's own second check, under both locks, now stops the same way instead of retrying.
- Change 2: `close()`, under the writer lock and before the file lock is released, tries each unwritten marker once more (not in a fenced file) and checkpoints a serving file only if the file at the path is the one opened, at least one page long; a second `stat` after the checkpoint pages a file that went in between. Then it pages `marker_unwritten_at_close` and `main_file_lost`. No descriptor of the main file is opened; `_read_lock` is not taken.
- Change 3: README condition 18 as he wrote it. Change 4: Q-927 (5) as he wrote it, with its new deadline.
- Also (Eldon, approval of #892): the `_marker_wait` docstring in `stops.py` names both uses.
- The new tests fail without their change (run on copies): without change 2 the `-wal` was emptied. All 344 spool tests pass.
