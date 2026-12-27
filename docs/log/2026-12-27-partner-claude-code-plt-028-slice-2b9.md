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
