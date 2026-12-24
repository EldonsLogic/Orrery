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
