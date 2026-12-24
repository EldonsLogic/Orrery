# Session log: plt-028-2b6e-start-and-overwrite

Date: 2026-12-24
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder of coordinator 235)
Plan IDs: PLT-028

## Summary
PLT-028 slice 2b-6e, after #934: the audit spool pins its file before SQLite opens it at start (Eldon's item 14), a look at the path that fails at start ends the start without a marker (item 16), the two doors and the lock check (N1, Eldon's D19), at most one `main_file_unseen` page a minute with `ready` false meanwhile (D14), no "the -wal is left" page for an empty `-wal` (item 20), and the other three short tests of item 40 (TX9, TX5, TX7). README 20 (a), a file written over in place, was measured on Linux with no false alarm; its build waits as a patch for the next slice, because this slice reached its size.

## Files touched
- services/gateway/spool/spool.py: `_pin`, `_at_path`, `_stop_for_start`, the pinned `_open`; `_raise_if_unseen` in steps 4 to 7; D14 in `_unseen`, also for the start's own look; `_wal_left` in `close()`.
- services/gateway/spool/stops.py: `ready` (D14); the lock gate on `self.reason` too (N1, D19 (b)); a missing lock file counts as ours (D19 (a)).
- services/gateway/spool/errors.py, __init__.py, reads.py: `MainFileUnseen`.
- services/gateway/spool/README.md (conditions 18, 20), docs/specs/gateway-audit-spool.md (sections 1, 3).
- services/gateway/tests/test_plt_028_audit_spool_slice2b6e.py: new.
- services/gateway/tests/test_plt_028_audit_spool_slice2b6d_fix1.py: two tests turned round, where the behaviour changes: the lock file moved away now leaves the marker (D19 (a)); the second `main_file_unseen` page within a minute is not sent (D14).

## Decisions
- None new. Built in Eldon's words (D19, D14, items 14, 16, 20, 40). Item 40's other three tests are not named in his reviews: TX9, TX5 and TX7 were taken, as the brief says.
- `fail_closed` on a file whose marker is withheld returns without raising (the stop and `marker_withheld` both page): kept as for the gone or cut marker of #934.

## Tokens or cost
Unknown.

## Next step
PLT-028: the item 6 patch (README 20 (a); `_resee` after the old tests that write into a running file through a second connection, at least `seed` of slice 2b and the owner-epoch test of 2b6b2, the full list not confirmed; first rule out a backup tool that puts file times back), the runbook (Eldon's item 5, with D19 and N2), item 54 and Q-927 (1) to (4) when the founders answer.
