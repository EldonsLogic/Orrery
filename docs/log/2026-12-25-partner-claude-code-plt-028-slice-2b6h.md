# Session log: plt-028-slice-2b6h

Date: 2026-12-25
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (author of the code); committed by the coordinator (Claude Opus 5.6)
Plan IDs: PLT-028

## Summary
Slice 2b-6h of the gateway audit spool, stacked on #1044: the two answered questions of Eldon's line-by-line of #1034 (items 33 and 19) are built in code, spec, README and runbook, and the `-wal` looks no longer follow a symbolic link.

## Goal (quoted from the brief)
"GOAL: both rules in code, spec, README and runbook, for all spool files (tenant, `preauth`)."

## The answers (quoted from the brief)
Both founders' sides: Eldon's side on a general word, 2026-12-24; the partner's own message of 2026-12-24 22:47Z: "the rest accept whats most recommended for its practice in similar situations"; this card was one of "the rest", and its recommended option was yes to both.
1. "A hard link at the `-wal` or `-shm`: REFUSE the start, with its own reason and NO marker, so the next start serves once the link is gone. Accepted cost: after a hard-link backup a healthy start stops until a person removes the link."
2. "A passing read error at the start (SQLite itself reads or opens the file in step 4 or 7): stop WITHOUT serving, page, write NO marker, so the next start checks again. An error on `COMMIT` and a failed check of the rows KEEP their marker. The same rule covers the question of #947 on a full disk."

## Files touched
- `services/gateway/spool/spool.py`: `_hard_link_refused` (lstat only, `wal_hard_link` / `shm_hard_link`, `corrupt`, no marker) at three places in the start (before the `-wal` pin and the create, before SQLite's first statement, in `_check_main_file` while `starting`); `_start_failed` raises `StartInterrupted` for a passing SQLite error in step 4 or 7; `_raise_if_full` for `SpoolFull` in the usage rewrite and TX6 (#947) and for a passing error before COMMIT in the usage rewrite (an error on COMMIT is marked `at_commit` in `_transaction` and keeps `.failed`); `start()` pages `start_interrupted`; the three `-wal` looks use `follow_symlinks=False`, and the look after the open refuses a non-regular `-wal`.
- `services/gateway/spool/errors.py`: `StartInterrupted` (a `MainFileUnseen`) and `is_passing_read` (allowlist of primary codes; `IOERR_SHORT_READ`, `IOERR_DATA`, `IOERR_CORRUPTFS` excluded).
- `services/gateway/spool/__init__.py`: exports `StartInterrupted`.
- `services/gateway/spool/README.md` (line 27), `docs/specs/gateway-audit-spool.md` (section 3 paragraph on the file at the path, 7.4), `docs/runbooks/gateway-audit-spool-markers.md` (rows, a part on finding and removing a hard link, Known gaps: items 33 and 19 and the `-wal` link out, the remaining windows in).
- New test file `services/gateway/tests/test_plt_028_audit_spool_slice2b6h.py` (17 tests). CI runs it through `unittest discover`, so `.github/workflows/tests.yml` needs no line.

## Tests changed on purpose (they held the old behaviour)
- `test_plt_028_audit_spool_slice2a.py::test_item17_non_corrupt_error_in_step4_fails_closed_not_raised`: `SQLITE_IOERR_READ` in step 4 now raises `StartInterrupted` with no marker; `SQLITE_ERROR` still fails closed.
- `test_plt_028_audit_spool_slice2a.py::test_item17_usage_rewrite_failure_fails_closed_not_raised`: `SQLITE_FULL` in the usage rewrite now raises `StartInterrupted` with no marker; a `ValueError` still fails closed.
- `test_plt_028_audit_spool_slice2b5.py::test_local_error_at_start_is_a_local_volume_failure`: the `failed_closed` half now uses `SQLITE_ERROR` (an I/O error is passing and is tested in the new file).
- `test_plt_028_audit_spool_slice2b6f.py::test_hard_links_at_the_wal_and_shm_pass`, renamed `..._are_refused`: expects `wal_hard_link` / `shm_hard_link`, no marker, the linked file unchanged.
- `test_plt_028_audit_spool_slice2b6f.py::SweepTests.test_a_fresh_file`: the bound of failing looks that leave a first file cut off goes from 2 to 4 (the two link looks before SQLite's first statement are in that window; item 11 of #947, the runbook).

## Checks
Each new rule shown red once by switching it off (the link look itself, look 1, the look before SQLite's first statement, the look in `_check_main_file`, the passing rule, the usage-rewrite rule and its `at_commit` mark, the full-disk rule, the no-follow look of every write, the after-open `-wal` branch, the exclusion of damage codes). New file 17 OK; all `test_plt_028_*` 491 OK (474 before plus 17 new), run in 4 parallel groups under the two locks. check_docs 0 errors (1 old warning), scan_secrets 0 hits, check_repo_hygiene OK, compileall OK.

## Decisions
- Reading of answer 2 (to confirm): "an error on `COMMIT`" keeps its marker, every one but `SQLITE_FULL` (the I/O error and a ROLLBACK that did not take fail closed inside `_transaction` as before; any other error on `COMMIT` of the usage rewrite is marked `at_commit`); a `SQLITE_FULL` on `COMMIT` is rolled back cleanly and falls under #947's full disk, as #947's question put it ("for 'disk full' only; an I/O error on `COMMIT` keeps its marker").
- `SQLITE_CORRUPT` and `SQLITE_NOTADB` in steps 4 and 7 stay `corrupt` without a marker, as before this slice (there was no marker to keep).

## Tokens or cost
Unknown.

## Next step
PLT-028: step 5, TX6 (beyond a full disk) and the read of the source key under the same rule (if the founders want it); Eldon's line-by-line (ADR-0031) and the RULES 42 review of this slice.
