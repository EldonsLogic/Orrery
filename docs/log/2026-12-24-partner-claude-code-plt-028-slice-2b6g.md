# Session log: plt-028-slice-2b6g

Date: 2026-12-24
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (builder, coordinator 266); advisor consulted twice
Plan IDs: PLT-028

## Summary
PLT-028 slice 2b-6g, stacked on #1034. Goal as given: "the two Mediums of the code and the two of the runbook are closed, with the Lows. Done means: each item is fixed with a test that is red without it (show it red once), or answered with the reason." From Eldon's line-by-line of #1034: item 3 (no look at the main file follows a symbolic link), item 7 (the lock file is taken inside the guarded part of the start), items 22 and 21 (runbook: removing a cut-off new file, and `main_file_unseen` on a running gateway), and the Lows 21, 20, 10, 24 and 15.

## Files touched
- services/gateway/spool/spool.py: `_at_path` and `_main_file_now` stat the main file without following a link; `_take_lock` runs inside the guarded part; only `BlockingIOError` is `SpoolLocked`, any other error of the lock file is `MainFileUnseen` (one page, no marker).
- services/gateway/spool/reads.py: `_find_main_file` does not follow a link; a link there is `main_file_replaced`, not a cut file.
- services/gateway/spool/errors.py: `error_name`, shared by `MainFileUnseen.of` and the pages of stops.py.
- services/gateway/spool/stops.py: `stop_marker_undeleted` and `*_marker_unwritten` name the error, never the path; `write_through_stopped` prints only known marker reasons and counts the others (they still stop write-through).
- services/gateway/tests/test_plt_028_audit_spool_slice2b6g.py: new, 10 tests (4 link, 3 lock with 11 error cases, 3 page text); all red before the fix but "another writer" (holds behaviour) and the link swapped in after the open's compare (a probe of the new path in `_find_main_file`).
- services/gateway/tests/test_plt_028_audit_spool_slice2b6f.py: `/dev/fd` (L24); the sweep now fails the lock file's look too.
- docs/runbooks/gateway-audit-spool-markers.md, services/gateway/spool/README.md: items 22, 21 and the Lows.

## Decisions
- None. Items 33 (hard link) and 19 (passing read error) wait for the partner's answer; their texts and tests are unchanged, but for one fact in the hard-link bullet: `cp -a` keeps hard links, so "a copy always has a link count of 1" was untrue.

## Tokens or cost
Unknown.

## Next step
PLT-028: items 33 and 19 after the partner's answer; Eldon's own line-by-line of #1034.

## Fix round 1 (2026-12-25, coordinator 268)
Round 1 of #1044 (Claude Sonnet 5.5, at `e3a046db`): one Medium, six Lows. Builder Claude Opus 5.5; advisor consulted twice.
- **M1, runbook step 2:** `cp -a` copies a link as a link. New text: for each link (`l` in `ls -l`), `readlink -f`, `ls -lL` (copy only a plain file; a pipe, folder or dangling link is written down), then `cp -a` the target and its `-wal` and `-shm` into a new folder per link (copying onto the link's name in the copy writes through it, or fails as "the same file", tried); keep the log folder's own `-wal` and `-shm`; never open a link in the copy (step 4 too). Tried once on a throwaway folder: absolute, relative, dangling and pipe links.
- **L1:** a read looks again (no-follow, identity) after its own `connect`, before its first statement (`reads.py:61`); a link put in between is `fenced`, nothing made beside the target. The swap and swap back around it is named under Known gaps. Test red before (`SQLITE_IOERR_SHORT_READ`).
- **L2:** (c) says it cannot tell a cut-off start from a first run whose `-wal` was lost; (d) added: the gateway's own log shows that start never became ready. Nothing writes such a line today (the spool logs nothing, pages no `ready`, nothing uses it), so (d) cannot be checked and the file is kept.
- **L3 and L4:** the cut look and `_find_main_file` after the open's compare are one no-follow look (`spool.py:370-379`): another file or a link returns a fenced spool (`main_file_replaced`), as the compare does, never a raise out of `start` and never `file_under_one_page`. Two tests red before. Correction of this log's Summary: "no look at the main file follows a symbolic link" was too wide; the README now lists the looks that still follow one: at the main file the volume floor's measure (admits or refuses a record; the next write's check fences) and `late_rows`' presence look, neither deciding whether the file serves; at the `-wal` the looks after the open and in the write check, which do decide by the target's identity (a link to the writer's own moved `-wal` passes until the next start's `wal_symlink`, tried by Eldon's side: for the next slice), and `_wal_left`, which only words a page.
- **L5:** `short_error` (`errors.py:49`): `buffer_flush_failing`, `aggregates_failing` and `key_rotation_failed` print the type and the OS or SQLite code, never the text; a wrapped error (`SpoolFull` from SQLITE_FULL) takes the code of its cause. Three tests red before. `reconcile_list_unusable` keeps its text: `MalformedList` holds the spool's own check name by contract, and two tests rely on it. Audit ids in tamper reasons: #825's review raised them as I3 ("decide with SEC-008 whether the marker may hold ids; soften the docstring"); only the docstring was done, so they are known, not accepted, and open for SEC-008; unchanged.
- **L6:** a test starts two writers at the same moment (barrier): one serves, the other `SpoolLocked`, no page on either side, no marker, the next start serves. Green before (holds behaviour); red once with the `flock` line removed, restored and checked with `cmp`. Item 19 named in the runbook's Known gaps, undecided.
- Tests: the 2b6g file (15) and 2b6f; all `test_plt_028_*`: 473 OK, run under `flock -s` (the exclusive quiet lock was not free after 10 minutes). check_docs 0 errors (1 old warning), scan_secrets 0, check_repo_hygiene OK.
- Eldon's side's findings (posted during this round, passed on by coordinator 269): runbook row for `guard_refusing`, `buffer_flush_failing` and `aggregates_failing` (checked in `buffer.py`, `admission.py`, `stops.py`: `ready` and `writes_ready` do not depend on the guard); the full-disk note in the `main_file_unseen` part, "watch `ready`" only for that page; `main_file_gone` row: check the mount; step 1 names the `*_marker_unwritten` pages and the three new ones; spec section 3 (`gateway-audit-spool.md:104`): step 1 to step 7 with the lock file. Their tried `-wal` link case is named under Known gaps, not fixed here.
- Not done: items 33 and 19 themselves (the partner's answer); a no-follow look at the `-wal`.
