# Session log: ce-sec-016-revert-hardening

Date: 2026-12-06
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (implementation child, security task, 2 advisor calls; coordinator commit and PR)
Plan IDs: CE-SEC-016, CE-SEC-021

## Summary
Change engine revert hardening (CE-SEC-016, found in the #338 review): only APPLIED deployments revert; a RECOVERY_REQUIRED hold is committed before the first revert write; every failure after the hold returns a stable code (revert_failed, finalization_failed, session_discarded), never raw exception text.

## Files touched
- apps/engine/change_engine/change_engine/guarded_apply/rollback_engine.py: allow-list (REVERTIBLE_STATUSES), pre-write hold via guarded persist, stable codes, rollback of uncommitted work.
- apps/engine/change_engine/change_engine/api/endpoints.py: guarded outcome write used by the hold and the final status.
- apps/engine/change_engine/change_engine/tests/test_ce_sec_016_revert_hardening.py: 21 tests, each failing before the fix (red run 26 failed, 7 regression guards passed).
- .github/workflows/tests.yml: new test file in the deploy-path durability step.
- docs/PLAN.md: CE-SEC-016 done; new row CE-SEC-021.

## Decisions
- New row CE-SEC-021 (partner): property-setter revert deletes the earlier setter instead of restoring it (Medium, pre-existing, outside this row), and no code clears a held deployment (Low).
- Still open from #338 Low 1: workflow read-back covers tabWorkflow only.

## Tests run (child, Python 3.12, pytest, venv with the CI engine deps, on main ec24dd74)
- New file 21 passed; security-mock group 61 passed; durability group plus new file 256 passed; full offline change_engine/tests 1912 passed, 86 skipped. Patch re-applied cleanly on main 5178fa89; CI re-runs the groups.

## Tokens or cost
Unknown.

## Next step
Cross-vendor security review (Codex). Then CE-SEC-021.

## Review round 1 fixes (child, Claude Opus 5.5; Codex review of f41ab076)
- Medium, target hold: the revert now reads `is_target_in_recovery_required` for the site and DocType under the same lock, before the hold; a held target, a failed lookup or a missing lookup refuses with no write.
- Medium, hold update: when updating the hold's reason fails after the UPDATE was sent, the transaction is settled again before the lock is released; a failed rollback discards the session and answers `session_discarded`.
- Medium, inspection errors: `execute_rollback` answers every error before its first write with the fixed `engine_unavailable` refusal (adapter build, first read, lock wait parse, locked read). The RPC re-raises only the authorization refusal asked for with `raise_on_unauthorized`, decided by the roles, never by the exception class.
- Low, fallbacks: the revert requires the adapter's guarded mutators for its kind before the hold and no longer writes or commits through Frappe directly; the swallowed delete is gone. `frappe.clear_cache` stays (no database write).
- Tests: 11 new tests in test_ce_sec_016_revert_hardening.py, all failing at f41ab076 (20 failures with subtests) and passing now. The 13 rollback and durability test files: 330 passed, 16 skipped, 1 failed (test_phase4_report.py:403, the same failure as on merge base 5178fa89).

## Review round 1 fixes, follow-up (child)
- A deployment record that is not a mapping is answered with the fixed `engine_unavailable` refusal (test failed first); the endpoint imports from rollback_engine in one statement.
- No caller of `execute_rollback` or `revert_configuration_change` outside the endpoint and its whitelist/route guard. The 13 files plus test_bpl_012 and test_erp_012: 346 passed, 16 skipped, 1 failed (test_phase4_report.py:403, pre-existing).

## Review round 2 (child, Claude Opus 5.5; Codex fix-check of 9606aab4)
- Medium, legacy site spelling: a row recorded under the tenant site's host name is now reverted under the authoritative tenant id for both the target lock and the recovery-hold lookup (`endpoints.canonical_site_id`, the read-only inverse of the `_read_site_ids` alias, from the server-side site and resolver, never from the caller). The locked reread still compares the recorded spelling. A resolver error refuses with the fixed `engine_unavailable` code before any lock.
- Low, malformed record: only `None` is "not found"; any other non-mapping or empty result (empty list, tuple, string, dict, 0, False) refuses with `engine_unavailable`.
- Tests: 6 new tests in test_ce_sec_016_revert_hardening.py (both spellings for record and hold, lock key, reread, resolver error, falsey records); 10 failures at 9606aab4, all pass now (39 passed). Full offline change_engine/tests: 1932 passed, 86 skipped, 0 failed (test_phase4_report.py passed in this environment).
