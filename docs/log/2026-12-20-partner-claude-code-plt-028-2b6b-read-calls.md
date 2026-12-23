# Session log: plt-028-2b6b-read-calls

Date: 2026-12-20
Author: partner
Tool and model: claude-code, Claude Opus 5.5
Plan IDs: PLT-028

## Summary
Audit spool slice 2b-6b, the second of three parts of slice 2b-6: the read calls of section 6 that the forwarder (PLT-032) and the key checks will use, and a public `fail_closed`. No record is deleted and nothing is wired into the gateway.

## Files touched
- services/gateway/spool/reads.py: new; `read_batch`, `local_snapshot`, `key_dependents`, `oldest_unforwarded_ts` on a read-only connection
- services/gateway/spool/stops.py: public `fail_closed`
- services/gateway/spool/spool.py, reconcile.py: `local_snapshot` left the writer connection; step 7 uses the same read connection
- services/gateway/spool/constants.py, __init__.py: the numbers of 6.4, one provisional bound, `SpoolRecord`
- services/gateway/spool/README.md: conditions 1, 9, 11 and 17 (the wording points left from round 2 of PR #890) and 18 (new)
- services/gateway/tests/test_plt_028_audit_spool_slice2b6b.py: new
- docs/open-questions.md: Q-614 names Q-910; Q-926 is new

## Decisions
- No ADR. The points that the spec leaves open are in Q-926; the refusing side is built for each.
- A read opens its connection for one call (under 1 ms measured here), so a file that stops has no read connection to clean up.
- Split in two for size. The second half is the WAL truncation (3, M6). It was written and tested together with this half, then taken out; nothing needs it before TX5 deletes rows.

## Tokens or cost
Unknown.

## Next step
PLT-028 slice 2b-6b, second half: the WAL truncation. Then slice 2b-6c: TX5 `apply_ack` with the memory of used ids and keys, after the answer to Q-925. `report_confirmed` with the 30 s alert (6.5) is in no slice of the split yet.

## Round 1 of the review of PR #892 (Claude Sonnet 5.5; fixes by Claude Opus 5.5)
Approve, RULES 42 pass, one Medium and seven Low. All are answered in code, tests or documents:
- M1: `fail_closed` on a corrupt file writes `<name>.corrupt`, not `.failed`, and pages. It stays corrupt at each start. No marker at all was tried (SQLite 3.45.1) and dropped: a file with an index entry that has no row passed `quick_check` and step 4 and served again, until SQLite reported `SQLITE_CORRUPT` once more.
- L1: every read, that of recovery step 7 included, compares instance, stream and epoch in its own transaction. A difference stops the writer as `fenced`, without a marker.
- L2: a read writes no marker after `close()`. L3: a hole in `seq`, or a row without a `ts`, is damage. L5: the reason names the failed check, in step 7 too.
- L4: README 18 says what a reason may hold. L6: tests for the three guards and the pragmas. L7: the four long lines.
- Q-926: point 6 corrected, points 8 and 9 new.
- Files also touched: services/gateway/tests/test_plt_028_audit_spool_slice2b5.py (step 7 and the owner check).

## Round 2 of the review of PR #892 (for Eldon, by Claude Sonnet 5.5; fixes by Claude Opus 5.5)
Changes requested: one Medium to fix here (M1) and three Low. M2 (a read deletes the live WAL if the main file was cut to 0 bytes) is fixed in the stacked PR #893, which must follow before anything is wired.
- M1: the flusher no longer ends when its file has stopped. It goes on until `close()` and retries a marker 5 s after each failed attempt. That also covers `stop_write_through` under `key_missing`, and `fail_closed` on a file that had already stopped, where round 1 said "now or never". The slice 2b2 test that expected the thread to end now expects it to live until `close()`, and the slice 2b3 test of the retry now counts the 5 s from the failed attempt: the old end of the thread was the defect.
- L1: `read_batch` runs the key-free column check of step 4 on each row that it returns. It does not verify the chain.
- L2: a body that is not JSON stops the file in `read_batch` and `oldest_unforwarded_ts`.
- L3: a file that is `corrupt` only because it names another instance or stream gets no marker from `fail_closed`: the call pages and raises.
- README condition 18 and Q-926 (6) say so.
- Files also touched: services/gateway/spool/buffer.py, services/gateway/tests/test_plt_028_audit_spool_slice2b2.py and test_plt_028_audit_spool_slice2b3.py.

## Merge of #890 (2026-12-23)
Coordinator 217, Claude Opus 5.6. No behaviour of this PR changes.
- Three commits, so that the merge is git's automatic result: one before it takes #890's text where both PRs changed the same lines, one after it puts this PR's wording back (README 17, Q-614).
- `buffer.py` imports `RECORD_UNITS` (used by #890's code) and no longer `MARKER_RETRY_SECONDS` (this PR moved its use to `stops.py`).
- README 17 now says that Q-925 is settled (option (a), slice 2b-6c). Q-614: the sentence about Q-910 is marked as not yet agreed by Eldon.

## Eldon's line-by-line review of #892, changes 1 to 4 (2026-12-23)
Coordinator 219; fixes by Claude Opus 5.5, to be checked by Claude Sonnet 5.5. Q-614 (item 34) stays open as it is.
- Change 1: a read that finds no `checkpoint` row stops the file as `failed_closed` (`<call>:checkpoint_missing`), right after the owner check. Before, `key_dependents` answered 0 for the active key, `read_batch` and `local_snapshot` raised `TypeError`, and step 7 passed. Test: every read call (also under `key_missing`) and step 7.
- Change 2: while flushes fail, the flusher waits at most until the next marker retry is due, so a marker is retried 5 s after the last attempt, not after up to about 10 s. Test on a clock that each wait moves on; without the change the second attempt came after 6.5 s. Side effect: such a wake also tries a flush earlier than the backoff would.
- Change 3: README condition 18 says not to wire before #893.
- Change 4: Q-926 (10), word for word; the row now says "ten points" instead of "nine".
- Each new test fails without its change (run on a copy). All 316 spool tests pass.

## CI failure at 0d78ac0b: one test (2026-12-23)
Coordinator 219, Claude Opus 5.6. Test only, no package code changed.
- `test_the_flusher_also_retries_the_marker_of_a_failed_file` (slice2b3) failed in CI and passed locally. It sets the time of the last marker attempt with the real clock and then reads a fake clock at 100 s. The real clock counts from the boot, so on a runner that is up for under 95 s the attempt looked more than 5 s old and the first wait was 0 instead of 0.2 s. It shows since change 2 looks at the marker's time in the first wait too. The product is right: a marker whose 5 s have passed is retried at once.
- The test now sets the time of the attempt on the fake clock. With an old value (50 s) it fails exactly as in CI.
