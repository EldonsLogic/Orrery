# Session log: ce-sec-021-deploy-read-back

Date: 2026-12-19
Author: partner
Tool and model: claude-code / claude-opus-5-5
Plan IDs: CE-SEC-021,CE-SEC-016

## Summary
CE-SEC-021 slice 1: a change-engine deploy result that was not really saved is held for recovery, never reported as applied.

**The gap was real on `dc1ac244a`.** `persist_final_outcome_and_audit` sent the UPDATE and committed without reading the
row back; only the revert path (CE-SEC-016) read it back. In memory it inserted a row for an unknown deployment id. Two
more defects in the same failure path:
- nothing rolled the unverified UPDATE back, so a later commit on the connection could publish it;
- the property setter, workflow and report engines answered `RECOVERY_REQUIRED` with `success: true` and an "applied"
  disposition.

**What changed**
- Every live outcome write is read back before its commit: exactly one main row with the status and outcome just written.
  Any failure rolls the UPDATE back and raises. The lock re-check stays on the revert path only.
- In memory an unknown deployment id is refused, not inserted.
- When finalization fails, the four engines answer `RECOVERY_REQUIRED` with disposition `FINALIZATION_FAILED`, and the
  three non-DDL engines now say `success: false` (the single-field engine returns no `success` key; its RPC sets it). The row stays `PREPARED` (non-DDL) or is marked `RECOVERY_REQUIRED`
  (single field); both block the target. `update_deployment_status` raises and leaves the stored row as it was.

**CE-SEC-016 set to done.** PR #541 merged on 2026-12-07. Eldon's approval (2026-12-07, head `93c33cd4`) says "No Blocker,
High or Medium is open" and asks, RULES 53: "set CE-SEC-016 to `done` and drop "awaiting Eldon Tier 3 security review"
(item 13), and add the review outcome to the session log (item 14)". On `persist_final_outcome_and_audit` it says: "Keep
it out of this PR, but add it to CE-SEC-021 or a new row so it is not lost." Both are done here.

## Tests
- Fail first: the new class L failed on the old code (38 failures, all in class L). It covers no row, two rows, another status, another outcome, a read error and an UPDATE that matched no
  row, on each of the four engines, plus `update_deployment_status`, a failed rollback and the in-memory refusal.
- Mutation checks in scratch copies: the read-back, its place before the commit, the rollback, the in-memory refusal,
  `success: false` in three engines and the disposition in four. Each removal fails class L. A `success` line in the
  single-field engine survived its removal (the RPC sets that value itself), so the line was dropped.
- 34 offline suites that use this code: 1190 passed, 1 skipped, 1 failed (next section). Baseline: 1184 passed.
- All 27 offline change-engine test steps of `tests.yml`, run locally as written: 26 pass; the CE-SEC-008 step has that
  same single failure (333 passed, 1 failed).

## Failed or not checked
- **One existing test fails and was not edited, so the CE-SEC-008 CI step fails until it is decided:** `test_ce_sec_008_review_fixes.py`,
  `test_every_audit_statement_is_restricted_to_main_rows`, expects exactly 5 audit statements. The read-back adds a
  sixth, and it carries the main-rows filter the test checks for. The brief allows changes to stubs only, and this is an
  assertion, so the coordinator decides. With 5 changed to 6 in a scratch copy the whole file passes (121).
- One stub changed: the mock database in `test_api_deployment.py` (test 10) now remembers the audit row it is given.
- Live bench not run: proven only by CI `real-bench-tests`. The tests here use a database double.
- `sec004_isolation_probe.py` was not run (it needs `frappe`).

## Limits
- A commit that raises after the server applied it stays ambiguous on all four engines: the caller is told
  `RECOVERY_REQUIRED`, while the row can say `APPLIED` and the target is then not held. On the single-field engine this
  needs the connection to be lost too, so that the recovery mark cannot run. A retry with the same key then replays
  `APPLIED`. The change did take effect in this case; nothing unsaved is reported as applied.
- `mark_recovery_required` stays best effort, without a read-back. The `PREPARED` row is the hold only when the commit did not apply.
- If the deployment row itself is gone there is nothing to hold; the caller is still told `RECOVERY_REQUIRED`.

## Files touched
- `apps/engine/change_engine/change_engine/api/endpoints.py`: read-back, rollback, in-memory refusal
- `apps/engine/change_engine/change_engine/guarded_apply/{property_setter_engine,report_engine,workflow_engine,schema_reconciler}.py`: the failed-finalization answer
- `apps/engine/change_engine/change_engine/tests/test_ce_sec_016_revert_hardening.py`: class L
- `apps/engine/change_engine/change_engine/tests/test_api_deployment.py`: stub only
- `docs/PLAN.md`: rows CE-SEC-016 and CE-SEC-021

## Decisions
- None. Advisor: one call before the approach, one before done.

## Tokens or cost
Unknown.

## Next step
CE-SEC-021 stays `doing`: restoring the earlier property setter, and the operator path that clears a hold (needs an ADR).

## Coordinator note (coordinator 190, Claude Opus 5.5)
The count in `test_every_audit_statement_is_restricted_to_main_rows` is changed from 5 to 6 in this PR. The sixth statement is the read-back, and the loop checks it like the other five. The file was run again after the edit; the result is in the PR description.

## Coordinator note 2 (coordinator 191, Claude Opus 5.5)
Round 1 and the RULES 42 review (Claude Sonnet 5.5) passed at `9562e4ab` with 1 Low and 1 Nit, both about wording. The limits and the `success` line above are corrected; no code or test changed.
