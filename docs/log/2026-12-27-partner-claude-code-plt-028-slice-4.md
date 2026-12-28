# Session log: plt-028-slice-4

Date: 2026-12-27
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (author of the code); committed by the coordinator (Claude Opus 5.6)
Plan IDs: PLT-028

## Summary
Slice 4 of the gateway audit spool: the local half of leaving `failed_closed` (spec 7.4 steps 1 and 2), as a separate entry `drain(...)` that nothing calls yet. Steps 3 and 4 (destroy, release keys), the sender to the store and an operator command are not built.

## Files touched
- New `drain.py`: holds the file's lock and the late lock for the whole run (refused by name if either is held), opens nothing before the `file_guard` checks, reads with `readonly_shm=1`, writes nothing. Needs `.failed`, the `store_mismatch` marker or a key that does not load; a verified spool-admin with step-up; the store's checkpoint; a platform stream that takes the start. Hands a sender records verified from the anchor (after a 4.7 mismatch only up to the store's watermark), believed late rows, `unknown_after_failed_closed` for each verified open row with no believed late outcome, and every other row as flagged evidence to the platform stream only (routing of 6.8). Keys come from the bytes read, so a rerun hands on the same keys; the report counts what was handed on and held back, and why.
- `late_start.py`: `check_late_file(..., lock_held, shm_ro)` for the drain, and bad rows kept with their reason. `file_guard.ro_uri(..., shm_ro)`.
- README condition 11; runbook: a new section "Leaving `failed_closed`" and the `.failed`, `late_file_empty` and `late_*` rows. The spec: unchanged.
- Tests: new `test_plt_028_audit_spool_slice4.py` (39 tests; one SIGKILLs a child mid-run), with the pin that the late `-wal` walk has no `older_frames_read` (the Low of the fix-check of #1116).

## Checks
`readonly_shm=1` probed on SQLite 3.45.1: the `-shm` stays byte-identical; frames cut or damaged after a good log header give the same rows as the plain read; a log header that does not hold gives SQLITE_PROTOCOL (on a checkpointed file the plain read gives the main file's rows alone) and a missing `-shm` SQLITE_CANTOPEN: both refused by name. The advisor's read before done found that rows at or under a moved anchor went out as records, keys changed with the verdict, a 4.7 mismatch found now was not passed on, open rows under the anchor could become unknowns, and planted key ids reached the secret store: all fixed and pinned. 44 one-line breaks in one scratch copy: all red by a named test (two first survived and were pinned). 787 tests OK.

## Questions (recommended answer in the PR text)
1. A `.corrupt` file is not drained. 2. Late rows after a 4.7 mismatch are evidence only. 3. A local chain that differs at the store's watermark leaves nothing verifiable. 4. The drain is run by a spool-admin with step-up and audited to the platform stream, refused if the start cannot be told. 5. A missing `-shm`, or a tenant log header that does not hold, refuses the drain rather than letting SQLite write a `-shm`.

## Next step
Review of this slice (Eldon's line-by-line, RULES 42); then slice 5: the sign-in window (4.6).
