# Session log: plt-028-last-checks-fix1

Date: 2026-12-30
Author: partner
Tool and model: claude-code / Claude Opus 5.5
Plan IDs: PLT-028

## Summary
Fix round 1 of 2 on the pull request of the PLT-028 last checks (README condition 20 (a)), answering the seven findings of its first read. Each finding was first checked by a run. A healthy file whose times a backup tool puts back through a float or rounded to a microsecond is no longer stopped: a time at most 1 microsecond later at the same size is paged like a time put back. Builder sub-agent of the coordinator; two advisor calls.

## Files touched
- services/gateway/spool/constants.py: `FILE_TIME_ROUNDING_NS` (1,000 ns), with the measured rounding.
- services/gateway/spool/spool.py: the size and time rule per file with that allowance, the reason named by the first file that fails, the page words for a time later or back, `MemoryError` caught in the epoch read, the unused record after TX0's rollback removed, three docstrings (the check of every write, the epoch read and its page-cache dependence, the file look).
- services/gateway/spool/signin.py: one docstring line that holds with and without the fitting of over-long records.
- services/gateway/tests/test_plt_028_audit_spool_last_checks.py: ten new tests; three old ones move their outside change past the allowance.
- docs/specs/gateway-audit-spool.md (section 3), services/gateway/spool/README.md (condition 20 (a), with the "not probed" list back), docs/runbooks/gateway-audit-spool-markers.md (two rows, one known gap), docs/open-questions.md (Q-927 text only).

## Measurements (a probe outside the repo, kernel 7.0, SQLite 3.45.1, ext4 and tmpfs)
- Rounding of a restored time, 20,000 tries on a file: through a float up to 119 ns later, to the nearest microsecond up to 625 ns, through a float to microseconds up to 738 ns (862 ns by calculation over 200,000 values).
- Outside writes of the same size after the writer's look: in the spool, 3,000 on each disk (about 750 of them at once into the `-wal`, the rest after up to 4 ms or into the main file), none inside 1 microsecond (smallest 90 microseconds on tmpfs, 4.8 ms on ext4). A bare file with no SQLite between write and look: 9 of 40,000 inside 1 microsecond. So it can happen; such a write is paged, not stopped.
- An older `-wal` of the same size copied back with its time kept (tmpfs, default settings): one page, 144 of 3,015 records lost (130 written before the copy was taken, all 14 after), and the next start found the file `corrupt` at `quick_check`. The same run without the copy back lost none.

## Decisions
- None by this session. Whether a same-size file with an older time should stop the writer stays the founders' question; the result file for the coordinator says what it would take.

## Tokens or cost
Unknown.

## Next step
Round 2 of the review of the pull request (fix-check by the same reviewer model); then the founders' answer on stopping a same-size file whose time went back.
