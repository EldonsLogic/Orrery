# Session log: plt-028-last-checks-fix2

Date: 2026-12-30
Author: partner
Tool and model: claude-code / Claude Opus 5.5
Plan IDs: PLT-028

## Summary
Fix round 2 of 2 (the last) on the pull request of the PLT-028 last checks (README condition 20 (a)). It answers the second read: one Medium and two Lows. The finding was first reproduced. An outside change that lands while a write waits for SQLite's lock is now found, so writing stops as the runbook, the spec and README 20 (a) already said. Builder sub-agent of the coordinator; two advisor calls.

## Files touched
- services/gateway/spool/spool.py:
  - the look again once `BEGIN` holds the lock, before the record is cleared and before the epoch read;
  - no new record after a `BEGIN` or a look there that failed;
  - `PRAGMA data_version` around the checkpoint at `close()`, where a read that fails, also for lack of memory, never keeps the lock;
  - a time put back by more than 1 microsecond pages every time (Low 1);
  - comments and docstrings.
- services/gateway/spool/reads.py: `PRAGMA data_version` around the checkpoint of the WAL truncation.
- services/gateway/tests/test_plt_028_audit_spool_lock_wait.py (new): eleven tests.
- services/gateway/tests/test_plt_028_audit_spool_last_checks.py: the Low 1 test now expects the second page; the interrupt test counts the new look.
- services/gateway/tests/test_plt_028_audit_spool_slice2b6b2.py, test_plt_028_audit_spool_slice2b6d.py: they now expect the two new reads, and the second one leaves out the `-shm` read marks when it compares bytes.
- docs/specs/gateway-audit-spool.md (section 3), services/gateway/spool/README.md (condition 20 (a)), docs/runbooks/gateway-audit-spool-markers.md (two rows, one known gap).

## Measurements (a probe outside the repo, kernel 7.0, SQLite 3.45.1, ext4)
- The `sqlite3` tool is not installed here, so the restore used Python's backup API (its `.restore` uses the same API) into the running file, with a 5 s wait for the lock. There were 20 runs, with a writer committing records without pause.
- Before the fix: 6 of 20 served on after the restore (11 to 19 more writes), and in 3 of them the next start served the older copy (48 to 50 records gone). 1 was found by the rule of 20 (a). 13 were found only by other checks (a cut main file, a missing open row).
- After the fix: 20 of 20 stopped at the first write after the restore. 15 stopped as `wal_rewritten` and 5 at the older check of a cut main file. Each left its marker.
- With the gateway idle: 20 of 20 found, before and after.
- An outside `DELETE` committed while a write waited for the lock: 0 of 20 found before, 20 of 20 after.
- Cost: one more look per write (two `stat`, about 7 microseconds in the test setup). The median write went from 0.52 ms to 0.54-0.55 ms on tmpfs, and stayed at about 2.5 ms on ext4.
- No false alarm on the final code, on ext4 and on tmpfs: 3,000 rounds each, with four readers, an outside reader holding a snapshot, 104 rollbacks after a spill, 131 own truncations (81 busy) and 20 closes and restarts. A run without truncations had the automatic checkpoint (5 times in one run). No alarm, and every start served.
- A really full disk (a 24 MiB tmpfs in a user namespace, 42 rounds of fill and free): each round a refused write and a truncation that failed with `SQLITE_FULL`. No stop, no alarm, and the next start served.

## Decisions
- None by this session. Whether a same-size file with an older time should stop the writer stays the founders' question. Whether a fenced file gets a marker stays the open item 54 (Q-927 (5)), so the planted copy with a higher epoch (Low 2) is left as stated.

## Tokens or cost
Unknown.

## Next step
A short re-check of the joined head by the reviewer, then the founders' answer on the open question above, the RULES 42 security review and Eldon's line-by-line reading.
