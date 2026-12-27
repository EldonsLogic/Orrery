# Session log: plt-028-slice-2b6h-fix1

Date: 2026-12-25
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (implementation sub-agent of coordinator 274, Claude Opus 5.6)
Plan IDs: PLT-028

## Summary
Fix round 1 of #1063 (PLT-028 slice 2b-6h, stacked on #1044): the reviewer's two Mediums and six Lows, Eldon's side's items 2, 3 and 5 on #1063, Eldon's five Lows on #1044 and our own N1 to N5 on #1044. The goal from the brief: "the start refuses, pages and recovers exactly as the runbook says, and the owed small points of #1044 are gone."

## Files touched
- `services/gateway/spool/errors.py`: `_DAMAGE_IOERR` becomes `_NOT_PASSING` and also holds `READONLY_ROLLBACK`, `READONLY_DBMOVED`, `CANTOPEN_SYMLINK` (#1063 L1); the comment says what a real EIO becomes in SQLite 3.45.1 (#1063 M2); label "#1044 L5".
- `services/gateway/spool/reads.py`, `spool.py`: labels "#1044 L1", "#1044 L3, L4" (comments only).
- `services/gateway/spool/README.md` (item 18): passing codes, CORRUPTFS and the three new codes, restart with a growing wait, FULL on COMMIT marked as the coordinator's choice; labels.
- `docs/specs/gateway-audit-spool.md`: 4.4 rows 4 and 6 and 7.2 now agree with 7.4 (TX6: a full disk only); 7.4 lists the codes that are never passing.
- `docs/runbooks/gateway-audit-spool-markers.md`: rows 15, 20, 21, 22, 35 (the marker file still missing, the page comes once), 36 (`aggregates_failing` repeats every 60 s), `findmnt -T` in three places, the hard-link part (0-byte `-wal`, the copy-and-move step for several backups, the exception in "Never do this"), "above", `readlink -f` on the link in the log's folder, the gap between look 1 and the pin.
- `services/gateway/tests/test_plt_028_audit_spool_slice2b6h.py`: three codes added to `test_damage_keeps_what_it_did`; new class `Fix1Tests` (look 1 before the pin; a plain copy swapped in before a read's `connect`).

## What was tried
- EIO with `strace` fault injection (SQLite 3.45.1, Python 3.12, 2026-12-25): main file reads 1 to 3 `SQLITE_IOERR_CORRUPTFS` (8458), reads 5 and 10 `SQLITE_CORRUPT`; a `-wal` with frames (279 reads before the result): reads 1 to 240 `SQLITE_IOERR_CORRUPTFS`, reads 260 to 279 `SQLITE_CORRUPT`. A main file cut short gave `SQLITE_CORRUPT`, so the earlier text "CORRUPTFS: a shorter file" was dropped.
- The new runbook steps on throwaway spools (no mount, no root): a `cp -al`-style backup of a stopped log (0-byte `-wal`) with `rm` of the other name; a link made while serving and a normal restart (0 bytes) with `rm`; three backups with copy, `cmp`, `mv`; a real WAL (process killed, 197,792 bytes, `377f 0682`) with `rm` and with copy, `cmp`, `mv` and two backups. Each: refused `wal_hard_link` first; after the step (and `rm` of the log's own `-shm`) the start served with every record (2 and 6 records).
- Each new test red once with its rule switched off: the three codes taken out (6 subtests red), look 1 switched off, the read's second compare removed.

## Decisions
- None by a founder. Coordinator's choices under the partner's delegation (2026-12-25), to be confirmed by both founders: `IOERR_CORRUPTFS` stays `.failed` (#1063 Q2); `SQLITE_FULL` on COMMIT leaves no marker once the rollback is proved (Q1); scope stays (step 5, TX6 beyond a full disk and `source_key` keep `.failed`, Q3).

## Not built (brief)
- Eldon's side items 1 and 4 on #1063 (a passing error in step 5, TX6 and the source key; `MemoryError`): Eldon's side recommends yes; asked of the partner; next slice.
- #1063 L2 (removing the empty file that this start created): named in Known gaps and the PR text only.

## Tokens or cost
Unknown.

## Next step
Round-2 fix-check of #1063 by the reviewer; Eldon's line-by-line (ADR-0031) of #1034, #1044 and #1063; founders' answers to Q1 to Q3 and Eldon's items 1 and 4.
