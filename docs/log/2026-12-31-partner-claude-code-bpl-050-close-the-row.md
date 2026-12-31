# Session log: bpl-050-close-the-row

Date: 2026-12-31
Author: partner
Tool and model: claude-code / opus-5.5
Plan IDs: BPL-050

## Summary
Second BPL-050 pull request: everything left of the row on our side except the bench case that needs #1244 on main.
A production adapter now needs the field reorder with every new field on a type the site already holds; the phase order
has its two missing tests; the direct workflow endpoints refuse inside the engine outside dev and test machines; the
README states the hand-set choice order as a known limit.

## Files touched
- `apps/engine/change_engine/change_engine/adapter/engine.py`: `_unplaced_field_adds`, used by the plan on a production
  adapter for bound artifacts (`definition_conflict`).
- `apps/engine/change_engine/change_engine/api/endpoints.py`: `apply_workflow_change` refuses with `DIRECT_WORKFLOW_CLOSED`
  after the role and site checks, before any write, inside the engine on a machine that is not dev or test.
- `apps/engine/change_engine/change_engine/guarded_apply/rollback_engine.py`: `direct_workflow_closed` (fails closed), and
  the revert of a workflow deployment refuses with `adapter_rollback_only` before its hold under the same condition.
- `apps/engine/change_engine/change_engine/adapter/README.md`: the field rule, the scope of the phase rule, the direct
  workflow endpoints, and the hand-set choice order under the option known limits.
- `apps/engine/change_engine/change_engine/tests/test_bpl_050_close_the_row.py`,
  `apps/engine/change_engine/change_engine/tests/test_bpl_050_direct_workflow.py`: new; each guard switched off once turns
  a test red.
- `apps/engine/change_engine/change_engine/tests/test_ce_sec_011_non_ddl_lock_discipline.py`,
  `apps/engine/change_engine/change_engine/tests/test_ce_sec_011_review_fixes.py`: three tests that run the direct
  workflow endpoint inside the engine now name a test machine.
- `apps/engine/change_engine/change_engine/tests/test_erp_046_component_binding.py`: the production rollback test with a
  no-write inverse step gets the reorder the compiler derives for its added field (the refused step is now the second).
- `.github/workflows/tests.yml`: the two new files in the BPL-050 step.
- `docs/PLAN.md`: the BPL-050 row, "Left" only (still `doing`).

## Decisions
- Hand-set choice order: stated as a known limit, not refused (option lists have no stored witness of our last write,
  as the field order has; adding one is a change of its own).
- The field rule is scoped to a production adapter and bound artifacts (schema 0.3.0 and later): no artifact the
  compiler emits in the tests is refused; one hand-made test artifact needed the derived reorder.
- The direct workflow endpoints run only on dev and test machines; an unset or unreadable machine name counts as
  production.
- Tests: the engine test folder, with the four test changes above, has the one failure main already has
  (`test_erp_025_render_worker`); the adapter conformance suite passes on the engine and in-memory harnesses.

## Tokens or cost
Unknown.

## Next step
BPL-050: after #1244 is on main, the bench case of a single option removal in the compiler's shape with its rollback,
and the five engine test files and the phase-0 proofs script moved to the versioned 0.1.0 sample names (prepared, not
committed here); then the row can close.
