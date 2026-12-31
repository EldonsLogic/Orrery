# Session log: plt-028-last-checks

Date: 2026-12-30
Author: partner
Tool and model: claude-code / Claude Opus 5.5
Plan IDs: PLT-028

## Summary
Built README condition 20 (a) in the gateway audit spool (nothing wired): the check of every write now finds a main file or a `-wal` written over in place. Marked two release readings as (P) in comments. Kept the tenant id pattern as the gateway's and wrote down why. Did not build the clean close of a file whose write-through stopped: no founder's word covers it. Builder sub-agent of the coordinator; three advisor calls.

## Files touched
- services/gateway/spool/spool.py, reads.py: each own write clears the record of both files' size and time, the look after it records again, a rollback, a failed COMMIT or a failed checkpoint records at once; any other change stops the writer as `main_file_rewritten` or `wal_rewritten` with `.corrupt`, unless `owner.epoch` is higher than this writer's (another writer took over: `fenced`, no marker, as before). (P) A time set back at the same size is paged `file_time_set_back`, not stopped.
- services/gateway/spool/constants.py: the two new reasons; a note at `TENANT_ID_PATTERN`.
- services/gateway/spool/release.py: comments only; the `no_commit` coverage and the strict resumed run are marked (P).
- services/gateway/tests/test_plt_028_audit_spool_last_checks.py: new, eleven tests.
- Older tests changed, because they write into a running file outside the spool's calls and must now record after it:
  - test_plt_028_audit_spool.py: `raw()` connections clear the record after each write; new helper `outside_write_done()`.
  - slice2b: `seed()`; slice2b6d: `grown()`, and `test_an_older_copy_written_over_in_place` now expects both cases found; slice2b8: `plant_outcome` (also used by slice2b9); slice3: `test_a_twin_chained_under_a_key_of_no_file_does_not_settle`; slice3_fix1_reads: after its checkpoint; slice4: `cut_copy`; slice7_fix5: `test_a_cut_removed_or_replaced_wal_refuses`.
- docs/specs/gateway-audit-spool.md (3, 7.3), services/gateway/spool/README.md (conditions 18, 19 (c), 20 (a)), docs/runbooks/gateway-audit-spool-markers.md (two rows, one known gap), the PLT-028 row of docs/PLAN.md (text only).

## Decisions
- None by this session. Readings marked (P): a time set back at the same size pages and does not stop (an older copy of the same size put back with its times kept takes that branch too). The tenant id pattern stays as wide as the gateway's own; narrowing both is a condition for the wiring.

## Tokens or cost
Unknown.

## Next step
PLT-028 stays `doing`: a different-model review (Tier 3, stacked on the pull request of slice A); founders' answer on the clean close of a file whose write-through stopped; Q-927 text to update for condition 20 (a).
