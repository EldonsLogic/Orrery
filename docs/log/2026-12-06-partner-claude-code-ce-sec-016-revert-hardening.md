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
