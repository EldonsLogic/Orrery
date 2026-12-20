# Session log: plt-028-2b6b2-wal-truncation

Date: 2026-12-20
Author: partner
Tool and model: claude-code / Claude Opus 5.5
Plan IDs: PLT-028

## Summary
Audit spool slice 2b-6b, second half: the WAL truncation after a drain (3, M6) and the two accessors of 6.6 that no slice had, `units_per_tenant` and `late_rows`. Stacked on PR #892. No record is deleted and nothing is wired into the gateway.

## Files touched
- services/gateway/spool/reads.py: `truncate_wal`, `units_per_tenant`, `late_rows`; a read refuses an empty main file
- services/gateway/spool/constants.py, __init__.py, spool.py: the numbers of 3 (M6), docstrings
- services/gateway/spool/README.md: conditions 1, 11 and 18
- services/gateway/tests/test_plt_028_audit_spool_slice2b6b2.py: new; test_plt_028_audit_spool_slice2b6b.py: `units_per_tenant` joins the table of read calls
- docs/open-questions.md: Q-926 points 4 and 5 (interim only); Q-927 is new

## Decisions
- No ADR. What the spec leaves open is in Q-926 and Q-927; the refusing side is built for each.
- Units are counted from the rows, not from the mirror or `usage`: under `key_missing` the mirror is empty and `usage` is not corrected.
- Found while closing the "no test" point of round 2 of #892: a read of a main file that was emptied made SQLite delete the live `-wal` (measured with SQLite 3.45.1). The code of #892 has this too; it is fixed here.

## Tokens or cost
Unknown.

## Next step
PLT-028 slice 2b-6c: TX5 `apply_ack` with the memory of used ids and keys, after the answer to Q-925. `report_confirmed` with the 30 s alert (6.5) is in no slice yet.
