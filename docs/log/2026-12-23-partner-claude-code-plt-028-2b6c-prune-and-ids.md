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

## Fix round 2 (coordinator 228, Claude Opus 5.5; Eldon's line-by-line at aa54170e and our round 2 at the same head)
- Base: c80f9bd95, the merge of `origin/main` (1c7e408dd) into this branch; it settled the `docs/open-questions.md` conflict Eldon named.
- **Change 1:** `apply_ack` refuses a `wm_seq` above `head_seq`, also for a replay; `head_seq` is read in the same transaction under the writer lock (`prune.py`). Spec 6.3 sentence.
- **Change 2:** one call deletes at most `READ_BATCH_RECORDS` (500) rows; a longer range is pruned in steps, each with only its own receipts. Spec 6.3 sentence. No caller outside the slice2b6c tests, and none of those prunes more than 8 rows.
- **Change 3:** the `receipt_rejected` page goes out inside the transaction, before COMMIT. `_page` swallows a pager's `Exception`, so a failing pager cannot roll the deletion back; a slow pager holds the writer lock, and README 18 already requires a pager that only queues.
- **Change 4 and our Low:** README 17: the 8,192 limit is shared by every company of the file; a security refusal without an id leaves no record; two conditions before wiring; the wiring exports `audit_ids_refused` and `issued_unused()`.
- **Change 5:** README 12 and spec 7.2: on a completely full disk TX5 and `truncate_wal` fail too, nothing is lost, someone must free space first.
- **For the connecting slices:** README 19 (audit id in a receipt; a rule for `receipt_version`, condition only, because a fixed bound does not stop a stuck floor) and README 20 (#893's D2, D3, D5, D10, D16 and D17, which were not listed before).
- Tests: 5 new cases and one changed (`test_every_seq_in_the_range_must_exist`). 5 mutations in a scratch copy, all caught: no head check, the head check after the replay exit, no row limit, `>=` for `>`, the page back after COMMIT. The old `through_seq > head` line can no longer be reached; it stays as a guard, and no test catches its removal. Final run under both locks: all 13 `test_plt_028_*` files plus `test_edge_gateway`, 430 tests, OK.
- Decisions: none.
