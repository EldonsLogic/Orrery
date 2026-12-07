# Session log: ce-sec-016-item-9

Date: 2026-12-06
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (implementation child, security task, 2 advisor calls)
Plan IDs: CE-SEC-016

## Summary
Fixed Eldon's round-3 items 9 and 13 on PR #541: the guarded outcome write (the revert hold and the revert's final status) is now read back on the same connection, under the lock, before the commit; zero rows, several rows, a different status or outcome, or a failed read refuse, so the revert answers `HOLD_NOT_RECORDED` and reverts nothing. The in-memory adapter refuses a guarded outcome for an unknown deployment instead of inserting a row.

## Files touched
- apps/engine/change_engine/change_engine/api/endpoints.py: `_read_audit_rows` (all main rows of one deployment; `_read_audit_row` now uses it, same behaviour), `_require_outcome_recorded` (read-back check), called in `_persist_outcome` for the guarded path before the lock check and commit; in-memory guarded path refuses an unknown id.
- apps/engine/change_engine/change_engine/tests/test_ce_sec_016_revert_hardening.py: `TestKGuardedOutcomeIsReadBack`, 8 tests (zero matched rows, read-back mismatch with 4 cases, read-back error, unknown id on the live and in-memory paths, record lost before the hold in memory, and two happy paths). 10 of them (with subtests) failed on 86ce9f87.
- docs/PLAN.md: CE-SEC-016 back to `doing`, awaiting Eldon's Tier 3 security review of the item 9 fix.

## Decisions
- Scope: only the guarded path (`persist_guarded_outcome`) changed. `persist_final_outcome_and_audit` (unguarded, used by the deploy engines) keeps its current behaviour, including the in-memory insert for an unknown id; Eldon to rule whether it should follow.
- The driver row count is not used: nothing in endpoints.py reads it and its matched-versus-affected meaning was not verified offline. The read-back covers a zero-match UPDATE.

## Tests run (uv offline, Python 3.14)
- test_ce_sec_016_revert_hardening.py: 47 passed, 45 subtests passed.
- The 13 rollback and security files from the round-2 fix-check: 375 passed, 437 subtests passed.
- test_phase4_report.py: 1 failed (test_9, line 403), the same failure with the old endpoints.py; excluded from CI.
- compileall, git diff --check, check_repo_hygiene.py: passed.

## Tokens or cost
Unknown.

## Next step
Eldon's Tier 3 security review of the item 9 fix on PR #541; then CE-SEC-021.
