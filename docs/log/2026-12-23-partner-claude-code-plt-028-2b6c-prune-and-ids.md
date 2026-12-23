# Session log: plt-028-2b6c-prune-and-ids

Date: 2026-12-23
Author: partner
Tool and model: claude-code (Claude Opus 5.5), implementation sub-agent of coordinator 218
Plan IDs: PLT-028

## Summary
Built PLT-028 slice 2b-6c, stacked on #893. It adds TX5 (`apply_ack`, spec 6.3) and the ids of Q-925 option (a): the spool issues each `audit_id` itself and keeps used key ids in a `used_keys` table. It also adds the `staffSubject` rule for the operator of `reconcile_missing` (README condition 16) and the own-file rule of `stop_write_through`, and fixes a flaky edge-gateway cookie test. Nothing is wired.

## Files touched
- `services/gateway/spool/prune.py` (new): TX5, `AckReceipt`.
- `services/gateway/spool/{spool,writes,buffer,ledger}.py`: `issue_audit_id`, the issued-id check on TX1, `begin_read`, TX3, TX12 and path R, and `used_keys` written at creation and in TX7.
- `services/gateway/spool/{schema,constants,recovery}.py`: the `used_keys` table, schema version 2, and the step 4 check.
- `services/gateway/spool/stops.py`: the own-file rule of `stop_write_through`.
- `services/gateway/spool/reconcile.py`: the `staffSubject` pattern for the operator id.
- `services/gateway/spool/{__init__.py,README.md}`: conditions 7, 11, 12, 16, 17 and 18 updated, numbering kept.
- `docs/specs/gateway-audit-spool.md`: sections 1, 2, 3, 4.4, 4.5 and 9, each edit marked "Q-925, option (a), both founders 2026-12-20".
- `services/gateway/tests/test_plt_028_audit_spool_slice2b6c.py` (new). Existing `test_plt_028_*` files: the issued-id helper and expected values. `test_edge_gateway.py`: the cookie value.

## Decisions
- None new. Q-925 option (a) was decided by both founders on 2026-12-20. Where it or spec 6.3 leaves a choice open, the code takes the refusing side, and each such choice is listed as a question in the result for the coordinator.

## Tokens or cost
Unknown.

## Next step
Cross-model review of this PR (Claude Sonnet 5.5) and the RULES 42 security review. The founders answer the new questions (a bound on issued ids, ids per file, the receipt choices in 6.3). PLT-032 then calls `apply_ack`. What is left of PLT-028 is listed in the PR body.

## Fix round 1 (coordinator 220, Claude Opus 5.5; review round 1 by Claude Sonnet 5.5)
- **H1:** TX12 takes over the id of a read that `begin_read` holds for the same tenant, decided in its transaction; the commit ends the read and frees its place. `record_security_refusal` ends the read also when nothing is written (`writes.py`, `security.py`).
- **H2:** a held read is its own record (`Ledger.reads`); TX3 and TX12 decide under the writer lock after any rollback's undo; TX3 frees its place on COMMIT; `end_read` never frees a TX3's own place (`ledger.py`, `writes.py`, `buffer.py`, `spool.py`). Also fixed: path R took a TX3's own place for a held read, which led to a TX9 drop.
- **M1:** `ISSUED_UNUSED_CAP` = 8,192 per file, provisional (P), not a founder's decision; `AuditIdsExhausted`, `audit_ids_refused`, the `audit_ids_exhausted` page, and `release_audit_id` (`constants.py`, `spool.py`, `ledger.py`, `__init__.py`).
- **M2:** path R ends the read when it buffers its id (`buffer.py`).
- **M3:** new row Q-938 in `docs/open-questions.md` (owner both, no answer). The spec keeps "Q-925, option (a), both founders 2026-12-20" only on what option (a) says, and marks our readings (P).
- **L1:** spec 6.3 names the choice. **L4:** the tx11 test computes the expected operator from the pattern.
- Tests: 12 new cases in `test_plt_028_audit_spool_slice2b6c.py` (H1 x3; H2 for TX3, TX12 and path R; the TX3/path R race; a duplicate that must free nothing; a rolled-back TX3 that must not end a later read; M2; M1 x2), all failing at e7125242; 12 of 13 mutations of the fix caught (the survivor is a guard that cannot be reached). `test_plt_028_audit_spool_slice2b5_tx11.py` (L4). Final run: 13 `test_plt_028_*` files plus `test_edge_gateway`, 419 tests, OK.
- Decisions: none. Every new choice is (P) and listed in Q-938.
