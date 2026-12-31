# Session log: plt-028-last-rules

Date: 2026-12-30
Author: partner
Tool and model: claude-code / Claude Opus 5.5
Plan IDs: PLT-028

## Summary
The last code slice of PLT-028, part A1 (of A1, A2 and B): the founders' answers that the audit storage can build now, each with a test that turns red without it. It is built on the fix round 2 of the last checks (its files copied in). Builder sub-agent of the coordinator. Nothing is wired. Some founders' words are still open; the questions file says whose.

## Files touched
- services/gateway/spool/constants.py: `cross_tenant_refused` in the closed set of security refusals (Q-911 (a)).
- services/gateway/spool/rows.py:
  - an identity text becomes the placeholder only when the record then fits, longest first; otherwise every one is put back (the fix-check of #1178, Low 1).
- services/gateway/spool/admission.py: the file cap counts the main file's pages in use plus the real size of the `-wal` (README 12 (a)).
- services/gateway/spool/buffer.py, `__init__.py`: docstrings.
- services/gateway/tests/test_plt_028_audit_spool_last_rules.py (new): six tests.
- services/gateway/tests/test_plt_028_audit_spool_answers_fix2.py: two tests of #1178 N1 now expect the new rule.
- services/gateway/tests/test_plt_028_audit_spool_slice2b.py: the size reading test reads pages in use.
- services/gateway/tests/test_plt_028_audit_spool_slice2b6d.py, test_plt_028_audit_spool_last_checks.py: Low A and nit B of review 6554211835.
- services/gateway/tests/test_plt_028_audit_spool_slice2b3.py: a comment.
- docs/specs/gateway-audit-spool.md: sections 3, 4.8, 5.3, 7.3 and 10.
- services/gateway/spool/README.md: points 2, 4, 12, 14 and 21.
- docs/runbooks/gateway-audit-spool-markers.md: the `file_cap` row, a step after the destroy.
- docs/open-questions.md: rows Q-911, Q-914, Q-916, Q-917, Q-1013, Q-1017 and Q-634.

## Checks
- The spool package's tests: 1,026 passed (45 files, 16 workers).
- 5 mutants, one per new guard: each turns a test red.

## Decisions
- None taken here. Whose word is on record and whose is open is written in each question row.

## Tokens or cost
Unknown.

## Next step
Part A2 (Q-910 (a): the outcome of a write that names a security refusal is a `security` record), part B (the stop marker for a replaced file, card 2, and every damaged stop leaving the marker, card 6), then both founders' reads (PLT-028).
