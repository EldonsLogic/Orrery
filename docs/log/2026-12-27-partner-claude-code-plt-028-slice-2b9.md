# Session log: plt-028-slice-2b9

Date: 2026-12-27
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (author of the code); committed by the coordinator (Claude Opus 5.6)
Plan IDs: PLT-028

## Summary
Slice 2b-9 of the gateway audit spool: the open small findings of 2b-7 and 2b-8 (the read of #1108 and the fix-check of #1112). Nothing new is wired.

## Files touched
- `outcomes.py`, `buffer.py`: the graceful stop looks at its 30 s before each kept outcome, not only between rounds (Low 1); an attempt already running is not cut short. The `record_outcome` docstring names the None that the stop drain or TX10 causes without a page (Low 4 probe: the docstring was wrong).
- `spool.py`, `buffer.py`, `outcomes.py`, `late.py`: after a TX2 or TX9 COMMIT that took or may have taken (an I/O error on it, a ROLLBACK that did not end it, a file that left its path after it), no page says "never written" or "in memory only" (N1): `outcomes_held`, `buffered_records_held`, `late_file_refused`, `late_rows_written`, `outcomes_lost`, `buffered_records_lost`.
- `late.py`: `outcome_in_main_file` says the row's chain was not checked (the M1 residual).
- README condition 11 and the runbook (`buffered_records_held` row, new `outcome_in_main_file` row). The spec: unchanged.
- Tests: new `test_plt_028_audit_spool_slice2b9.py` (14 tests); slice2b6d_fix1: one assertion now carries the new words.

## Checks
17 one-line breaks in one scratch copy, each red by its named test (C2, C3, C5, C6, C15, C16, Low 3, Low 4 and each change of points 1 to 3). Test files and repo checks: see the result file.

## Correction to the 2b-8 log
Open Low L5 there was larger than stated: 48 kept outcomes of 4.9 s each made `close()` take 235 s (fixed here).

## Questions (recommended answer in the PR text)
1. The stop may run past 30 s by one attempt. 2. A cheap check of the row the look finds (its `seq` and chain). 3. A share of the 256 write places per company.

## Next step
Review of this slice (Eldon's line-by-line, RULES 42); then slice 3: the start check of the late file and its recovery.

## Fix round 1 of #1114 (appended; Claude Opus 5.5)
The round-1 read (Claude Sonnet 5.5): 2 Medium, 5 Low. All seven answered.
- F1 (Medium): the 30 s of the graceful stop now start when `close()` begins. The flusher's round of `retry_outcomes()` ends at the first attempt after that, the flusher starts no flush and no counts after it, and the join counts towards the 30 s (`buffer.py`, `outcomes.py`). Still past 30 s by one attempt at most; TX4, TX10 and the checkpoint of `close()` run once each after it.
- F2 (Medium), F6: "may have written" only about what the COMMIT that stopped the file carries: TX9's batch for `buffered_records_held`, a kept outcome's TX2 for `outcomes_held` (never a direct `write_outcome`, never TX1 or another TX).
- F3: fixed on the corrupt path: "did not take" only where our ROLLBACK ended an open transaction; no transaction left, or a ROLLBACK that failed, is unknown. Left for the errors after which the file keeps serving (BUSY, FULL; probe J of the read): failing closed there goes against 7.2, and marking those ids would skip the look and could write a settled outcome twice. Real SQLite after a COMMIT that took: UNVERIFIED.
- F4: `_buffer_unknown` and `_kept_unknown` are set in `_stop_writer`, with the state, so no page and no other thread's TX10 comes first. The marks set after the transaction (in `flush_batch`, `_attempt`, `_after_failure`) are removed.
- F5: runbook rows `buffered_records_lost` and `buffered_records_held` no longer say "only in memory".
- F7: pins for B2 and B9 (shown red by their break).
- Tests: new `test_plt_028_audit_spool_slice2b9_fix1.py` (13 tests, 11 red on the old head; the 2 pins red by their break).
- Question 2 of the PR text: its option (b) rests on a claim the read disproved in simulation; the PR text now says so.

## Fix round 2 of #1114 (appended; Claude Opus 5.5)
The fix-check (Claude Sonnet 5.5): F2 to F7 closed; F1 open only because of N1 (Medium).
- N1: the flusher's counts step (one TX4 per company) now starts no TX4 once `close()` has begun; the companies not reached keep their window start, and the drain writes their counts with `_stopping` set (`aggregates.py`, `_last_counts`). The flusher's late write (TX10) after a flush that stopped the file does not start either; `close()` runs TX10 once (`buffer.py`). A running TX2 that stops the file still makes its own TX10 attempt (harmless: the drain does not run in a stopped file).
- The drain keeps at least 25 s after the join (`SHUTDOWN_FLUSH_FLOOR_SECONDS`, (P)), so one slow last operation of the flusher (a hanging fsync, say) alone cannot use up the drain's time; if the drain's own attempts are slow too, outcomes not reached are still paged lost. After a join of up to 5 s the 30 s from `close()` hold as before.
- Words: `close()` and drain docstrings, README condition 11: the counts are one TX4 per company, with no deadline.
- B6 and B7 of the fix-check pinned (simulated COMMITs).
- Tests: new `test_plt_028_audit_spool_slice2b9_fix2.py` (8 tests, 5 red on 4579b45; the 2 pins red by their break; one more break, the window start of a skipped company, red too).

## CI red on ad14176a: a test read the real clock (coordinator, Claude Opus 5.6)
- `python-tests` failed on `test_the_counts_step_starts_no_tx4_after_close_begins` (0 starts, expected 1). Cause: the test sets the last 60 s step to 900 on the fake clock, but `aggregates._monotonic` was not patched, so the step compared it with the machine's own uptime; a CI machine up for under 16 minutes had no step due. Shown by running the file with a clock of 200 s after boot: the same one failure; with the machine's clock 8 of 8 pass.
- Fix, test file only: the fake clock is also given to `aggregates`. No product code changed. In the same run `test_eight_slow_tx4_at_close_lose_no_outcome_and_no_record` now really does its first write in the join on every machine.
- Checked: all 25 `test_plt_028_audit_spool*.py` files with the machine's clock and with the clock of 200 s after boot: all pass.
