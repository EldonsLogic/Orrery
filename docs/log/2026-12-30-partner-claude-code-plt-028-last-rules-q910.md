# Session log: plt-028-last-rules-q910

Date: 2026-12-30
Author: partner
Tool and model: claude-code / Claude Opus 5.5
Plan IDs: PLT-028

## Summary
The last code slice of PLT-028, part A2: Q-910 (a). A security refusal found after a write's intent was recorded closes that intent with an outcome that carries the refusal's code. That outcome is a `security` record and goes to the platform stream; the company's own audit view keeps the start of the action and no end. Builder sub-agent of the coordinator, on top of part A1. Nothing is wired.

## Files touched
- services/gateway/spool/rows.py: the class of the record that closes a write, and the rule for which records close a write (a `write_through` outcome that is not a read's, or a `security` outcome that carries `status`, which only TX2 writes).
- services/gateway/spool/spool.py: TX2 (and TX10, through the same body) writes such an outcome as `security`; its unit stays on the company's own write share (corrected in fix round 1 of #1190, review 6563220337: the first version moved it to `security`, so one company could fill the room for every company's security refusals).
- services/gateway/spool/reconcile.py: recovery step 7 counts it as the write's end; a TX12 record never.
- services/gateway/spool/prune.py: pruning it needs its receipt, as for the write's other rows.
- services/gateway/spool/late_start.py, drain.py: the late file accepts it, and the drain sends a late one to the platform stream.
- services/gateway/spool/writes.py, `__init__.py`: docstrings.
- services/gateway/tests/test_plt_028_audit_spool_last_rules.py: five tests.
- docs/specs/gateway-audit-spool.md (sections 3 and 6.8), services/gateway/spool/README.md (points 2 and 17), docs/open-questions.md (row Q-910).

## Checks
- The spool package's tests: 1,031 passed (45 files, 16 workers).
- 8 mutants, one per new guard: each turns a test red.

## Decisions
- None taken here. The row Q-910 says whose word is on record.

## Tokens or cost
Unknown.

## Next step
Part B (cards 2 and 6), then both founders' reads (PLT-028).
