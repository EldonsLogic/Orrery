# Session log: plt-028-last-checks-gap

Date: 2026-12-30
Author: partner
Tool and model: claude-code / Claude Opus 5.5
Plan IDs: PLT-028

## Summary
The gap the fix-check of round 2 of the PLT-028 last checks left open (README condition 20 (a)): a restore by the backup API while the gateway writes was not seen in some runs. The reviewer's cause was checked against the code, pinned with tests that need no timing, and closed with the smallest change that holds: the writer carries `PRAGMA data_version` from one write's lock to the next. Builder sub-agent of the coordinator; two advisor calls.

## Cause (checked against the code)
- A commit writes its frames into the `-wal` and only after its sync makes them count, in the `-shm`.
- `_transaction` (`spool.py`) clears the record once `BEGIN` holds the lock and records again at the look after `COMMIT`. When a restore wrote its frames during the gateway's automatic checkpoint after `COMMIT`, that look, and the one before the next `BEGIN`, recorded the restore's size and time as the gateway's own.
- The restore then committed while `BEGIN` waited. That changed only the `-shm`, so the look under the lock passed.
- With an older copy from an earlier start (a lower epoch), every miss here was caught only by the epoch read right after it: `fenced`, with no marker, and in some the next start served the older copy. With a copy of the same epoch, misses were caught only by later checks (a missing open row, a cut main file), the reviewer's pattern.

## Files touched
- services/gateway/spool/spool.py:
  - `_version`: `PRAGMA data_version`, read once `BEGIN` holds the lock (TX0's at start).
  - Each TX compares under its lock, after the look and before the record is cleared and the epoch read. A move stops the writer as `wal_rewritten` with `.corrupt`.
  - A version that cannot be read there refuses the write as a look that cannot `stat` does, and the version carried stays.
  - `close()` compares the carried version before its checkpoint, so the `-wal` stays, and after it.
  - `_resee` and a failed `COMMIT` read the version again after the rollback.
  - The fix-check's Low: a failed look under the lock plus a failed ROLLBACK now fails closed.
  - Docstrings, including the one that cited spec 3 for something it did not say. Spec 3 now says it.
- services/gateway/spool/reads.py: the WAL truncation compares the carried version, and reads it again after a failed checkpoint.
- services/gateway/tests/test_plt_028_audit_spool_version.py (new): ten tests. CI runs it: the gateway step runs `unittest discover -s services/gateway/tests`, a folder.
- services/gateway/tests/test_plt_028_audit_spool_lock_wait.py: the close test now lands its commit at the checkpoint; one new test (a commit after the look at `close()` keeps the `-wal`); the memory test reads twice and expects the page.
- services/gateway/tests/test_plt_028_audit_spool.py: `outside_write_done` and the `raw()` connection also clear the version.
- services/gateway/tests/test_plt_028_audit_spool_slice2b6b2.py: the lock-order test counts one version read fewer.
- docs/specs/gateway-audit-spool.md (section 3), services/gateway/spool/README.md (condition 20 (a)), docs/runbooks/gateway-audit-spool-markers.md (one row, one known gap).

## Measurements (a probe outside the repo, kernel 7.0, SQLite 3.45.1, ext4, 88 cores)
- Restore: Python's backup API from a separate process into the running file, with a 5 s wait for the lock (the `sqlite3` tool is not installed here), of a larger older copy (700 records with their outcomes, a lower epoch). The writer commits intent and outcome pairs. The same set-up before (the head of fix round 2) and after.
- Loaded: three more processes writing and syncing 256 KiB in a loop; no more than six processes at once. The machine's own load average was 9 to 12.
- Writer without pause, loaded: before, 48 of 180 restores passed every look and were caught only by the epoch read, as `fenced` without a marker. In 16 of them the next start served the older copy; in 32 it found a cut main file. After, 265 of 265 stopped at the first write after the restore as `wal_rewritten`, with the marker. On the final code (TX0's read now fails as its other statements), 48 of 48 more.
- Same-epoch copy (taken from the running file right after its start), writer without pause, loaded: before, 24 of 138 passed every look (16 then stopped only by the check for a missing open row, as `failed_closed`; 8 by the check of a cut main file); none served on in this set-up. After, on the final code, 270 of 270 stopped at the first write after the restore as `wal_rewritten`.
- Writer pausing 1 to 20 ms, loaded, and no load added: 48 of 48 caught, both before and after. An earlier, slower set-up (each run built its own copy) missed 6 of 59 loaded and 6 of 22 with no load added before, and caught 22 of 22 and 28 of 28 after.
- 0 of 583 after (318 on the final code) bounds the rate at about 0.5% (95%), not at zero.
- Cost: a `PRAGMA data_version` read, about 3 microseconds (4.7 at the 99th percentile). On tmpfs, the 99th percentile of a write went from 0.70-0.79 ms to 0.70-0.73 ms (three runs of 2,000 writes each, alternating). On ext4 the sync swamps it: 9.0-13.1 ms before, 9.1-12.8 ms after.
- Probes, SQLite 3.45.1: the number does not move for the writer's own commits, a full disk at `COMMIT` or in the automatic checkpoint. It moves by 2 after a cache spill on a full disk (already inside the failed transaction, stable after the rollback). The automatic checkpoint inside a `COMMIT` that returned OK, with the `-wal` over 1,000 frames and a full disk, hit ENOSPC on the main file (strace) and did not move it, nor did three more refused commits; a free-disk control grew the main file. An outside UPDATE that changes nothing commits nothing and moves nothing.
- No false alarm on the fixed code: six runs of 650 rounds on ext4 (two on the final code) (rollbacks after a spill, own truncations, half of them busy behind an outside reader holding a snapshot, closes and restarts). On a full 24 MiB tmpfs in a user namespace: four runs of 400 rounds (two on the final code), each with 8 refused writes whose spill moved the number; each was taken again, no stop. The same run with the version not taken again after a rollback stopped an honest writer as `wal_rewritten` at round 40. Three runs without truncations (ext4, tmpfs, full tmpfs) in which the automatic checkpoint ran 12, 6 and 7 times: no alarm.
- Tests: ten new tests; eight of them are red on the head of fix round 2 (the other two check that the writer's own rollbacks are no alarm). Each of ten guards, taken out alone, turns at least one test red. All 46 `test_plt_028_*` files, one process each, side by side: 1,031 tests green.
- Old tests changed: the test helpers that write into a running file outside the spool (`raw()`, `outside_write_done`) also clear the version, as they already cleared the record; the truncation's lock-order test counts one version read fewer; two close tests of round 2 (see above).

## Decisions
- None by this session. The founder question of card 60 (a time set back at the same size) is not changed. Whether a fenced file gets a marker stays the open item 54 (Q-927 (5)).

## Tokens or cost
Unknown.

## Next step
A fix-check of this change by a different model, then the founders' answer on the open question above, the RULES 42 security review and Eldon's line-by-line reading.
