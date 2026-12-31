# Session log: bpl-050-close-the-row

Date: 2026-12-31
Author: partner
Tool and model: claude-code / opus-5.5
Plan IDs: BPL-050

## Summary
Second BPL-050 pull request: most of what is left of the row on our side; the bench case that needs #1244 on main, the
hand-set choice order witness and two tests (fix round 2) follow.
A production adapter now needs the field reorder with every new field on a type the site already holds; the phase order
has its two missing tests; the direct workflow endpoints refuse inside the engine outside dev and test machines; the
README states the hand-set choice order as a known limit.

## Files touched
- `apps/engine/change_engine/change_engine/adapter/engine.py`: `_unplaced_field_adds`, used by the plan on a production
  adapter for bound artifacts (`definition_conflict`), at plan, apply and rollback.
- `apps/engine/change_engine/change_engine/api/endpoints.py`: `apply_workflow_change` refuses with `DIRECT_WORKFLOW_CLOSED`
  after the role and site checks, before any workflow write, inside the engine on a machine that is not dev or test.
- `apps/engine/change_engine/change_engine/guarded_apply/rollback_engine.py`: `direct_workflow_closed` (fails closed), and
  the revert of a direct workflow deployment refuses with `DIRECT_WORKFLOW_CLOSED` (`direct_workflow_revert_closed`)
  before its hold under the same condition.
- `apps/engine/change_engine/change_engine/adapter/README.md`: the field rule, the scope of the phase rule, the direct
  workflow endpoints, and the hand-set choice order under the option known limits.
- `apps/engine/change_engine/change_engine/tests/test_bpl_050_close_the_row.py`,
  `apps/engine/change_engine/change_engine/tests/test_bpl_050_direct_workflow.py`: new; each guard switched off once turns
  a test red.
- `apps/engine/change_engine/change_engine/tests/test_ce_sec_011_non_ddl_lock_discipline.py`,
  `apps/engine/change_engine/change_engine/tests/test_ce_sec_011_review_fixes.py`: three tests that run the direct
  workflow endpoint inside the engine now name a test machine.
- `apps/engine/change_engine/change_engine/tests/test_phase3_workflow.py`: it runs with a stand-in engine site, so each of
  its tests now names a test machine (restored after each test); the endpoints are unchanged.
- `apps/engine/change_engine/change_engine/tests/test_erp_046_component_binding.py`: the production rollback test with a
  no-write inverse step gets the reorder the compiler derives for its added field (the refused step is now the second).
- `.github/workflows/tests.yml`: the two new files in the BPL-050 step.
- `apps/engine/change_engine/change_engine/tests/test_erp_046_component_binding.py`: also two test helpers that take
  the derived reorder out of the 0.3.0 sample (a patch from Eldon's side, #950 comment 8265423766); the new BPL-050 test
  file uses the same helper, so both files hold with the sample as it is and with the derived reorder added (that
  sample simulated here, as it is not written yet).
- `docs/PLAN.md`: the BPL-050 row, "Left" (fix round 1) and "Done" and "Left" (fix round 2), still `doing`.
- `docs/decisions/ADR-0197-new-fields-carry-their-reorder-and-workflows-change-only-through-the-adapter.md` (new,
  Proposed) and its line in `docs/decisions/INDEX.md` (fix round 2).

## Decisions
- Hand-set choice order: stated as a known limit, not refused (option lists have no stored witness of our last write,
  as the field order has; adding one is a change of its own).
- The field rule is scoped to a production adapter and bound artifacts (schema 0.3.0 and later): no artifact the
  compiler emits in the tests is refused; one hand-made test artifact needed the derived reorder.
- The direct workflow endpoints run only on dev and test machines; an unset or unreadable machine name counts as
  production.
- Tests: every step of the `tests-engine` job run here in its CI form, one process per step as CI runs it, is green
  (see Fix round 1); the adapter conformance suite passes on the engine and in-memory harnesses.

## Fix round 1 (review of dd565de8)
- Blocker 1: `test_phase3_workflow.py` runs alone in CI with a stand-in engine site, so the direct workflow endpoints
  saw a site inside the engine and refused, as they should. The test now names a test machine for each of its tests;
  the endpoints are unchanged.
- Low 1: a field reorder of another held type, an option step at the type's field list and a field reorder at an option
  list do not place a new field; only the same type's field reorder does. A step at any pointer other than a field's
  own is left to the pointer checks.
- Low 2: a rollback whose stored inverse adds a field the record no longer retains, on a held type and without its
  reorder, is refused before any write (`definition_conflict`); the README says the rule holds at rollback too.
- Low 3: the revert of a direct workflow deployment answers with its own code (`DIRECT_WORKFLOW_CLOSED`,
  `direct_workflow_revert_closed`) and says the direct workflow endpoints are closed on this site.
- Low 4: the comment says no workflow is written; the plan-only phase test is named for the plan.
- Low 5: the BPL-050 row's "Left" list names the README known limit, the matching engine comment and the removal of
  the three old 0.1.0 sample copies with their name test (Eldon's lane).
- Each new test fails with its guard switched off (15 switches, all fail a test).
- Every test step of the `tests-engine` job, in its CI form, one process per step: green (45 steps; the other five
  install libraries or choose the suites).

## Fix round 2 (review of a5d2158e, texts only)
- Finding 1 (Medium): new decision record `docs/decisions/ADR-0197-new-fields-carry-their-reorder-and-workflows-change-only-through-the-adapter.md`
  (Proposed; neither founder has read it) with its line in `docs/decisions/INDEX.md`: a production adapter refuses a new
  field on an entity the site holds when no reorder of that entity in the same artifact places it, and a workflow on a
  customer's site changes only through the adapter, so the direct workflow deploy and revert refuse. The contract
  sentence, its conformance case and the 0.3.0 add-field sample with its reorder follow in Eldon's contract 0.6.0 after
  this pull request and #1244; until then the contract's "adapter's guardrails" (5.3) covers it.
- Finding 2 (Low): the BPL-050 row in `docs/PLAN.md` names what this pull request adds under "Done", and "Left" now also
  lists the hand-set choice order, the contract 0.6.0 items and the two tests of finding 4.
- Finding 3 (Low): `adapter/README.md` says that a workflow the direct endpoint put on a machine that now runs as a
  customer's site is no longer reverted by that endpoint; with the name and type of a workflow the record holds, the
  next approved change of it through the adapter writes the Blueprint's definition over it (read, not run); one the
  record does not hold that is on blocks every workflow step on its type (`protected_subject`), so a person asks both
  founders (no plan row yet); one that is off and named otherwise stays as it is.
- Finding 4 (Low): both tests are listed under "Left" and go with the row's last pull request.
- No code or test changed in this round; the docs checks were run (see the pull request).

## Tokens or cost
Unknown.

## Next step
BPL-050: after #1244 is on main, the bench case of a single option removal in the compiler's shape with its rollback,
and the five engine test files and the phase-0 proofs script moved to the versioned 0.1.0 sample names (prepared, not
committed here); the hand-set choice order witness for option lists; the two tests of fix round 2 (a revert with the
record as the durable audit table keeps it, a fault between a new field and its reorder); in Eldon's lane the contract
0.6.0 items for ADR-0197 and the removal of the three old 0.1.0 sample copies; then the row can close.
