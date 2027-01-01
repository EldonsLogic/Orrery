# Session log: bpl-050-direct-calls

Date: 2027-01-01
Author: partner
Tool and model: claude-code / opus-5.5
Plan IDs: BPL-050

## Summary
Third BPL-050 pull request: the part of the row that does not wait for #1244. On a site that is not a dev or test
machine, the direct field and property endpoints refuse, as the direct workflow endpoints do. The field rule of a
production adapter holds for every artifact schema it takes. A relation added to a type does not move the field order
(a test shows it). The README follows.

## Files touched
- `apps/engine/change_engine/change_engine/api/endpoints.py`: `_direct_change_closed`; the direct field endpoint
  (`apply_configuration_change` with a field) and `apply_property_setter_change` (also reached with a property through
  the general endpoint) answer `DIRECT_CHANGE_CLOSED` (`adapter_only`) after the role and site checks and before
  anything is written, inside the engine on a machine that is not dev or test. Same test as the direct workflow
  endpoints; a check that cannot be read refuses. The field endpoint answers after its zone rules too.
- `apps/engine/change_engine/change_engine/adapter/engine.py`: the field rule of a production adapter judges every
  artifact schema it takes (0.1.0 reaches it on a sandbox site only; 0.2.0 is not taken by this adapter).
- `apps/engine/change_engine/change_engine/adapter/README.md`: the direct field and property endpoints; the field rule's
  scope (every schema; `relation.add` is not part of the field order); the component sentence for production sites.
- `apps/engine/change_engine/change_engine/tests/test_bpl_050_direct_changes.py`: new.
- `apps/engine/change_engine/change_engine/tests/test_bpl_050_close_the_row.py`: the scope test now covers a production
  adapter only; new tests for a 0.1.0 artifact on a sandbox site and for a relation added after the first reorder.
- `apps/engine/change_engine/change_engine/tests/test_ce_sec_008_review_fixes.py`,
  `apps/engine/change_engine/change_engine/tests/test_ce_sec_011_review_fixes.py`: the classes that run the direct
  field, property and workflow endpoints inside a stand-in engine name a test machine, so they still test the site
  checks they were written for.
- `apps/engine/change_engine/change_engine/tests/test_ce_sec_005_real_bench.py`: test_03 first checks that both direct
  endpoints refuse with no machine name set and write nothing, then runs its direct apply and revert on a test machine
  (the runner sets no machine name).
- `.github/workflows/tests.yml`: the new file in the BPL-050 step.

## Decisions
- The gate sits in the endpoints, never in the shared deployment functions, which the adapter's own backend calls.
- `relation.add` is not judged by the field rule: run once on the simulated engine, it leaves the order of the record's
  fields on the engine as it was (before and after the first reorder, at apply and rollback).
- 0.1.0 on a sandbox site under a production adapter: refused without the reorder of that type; no caller in the repo
  needs it (the compiler emits a bound artifact for an adapter that lists 0.3.0).

## Tests
- Every test step of the `tests-engine` job from the change engine security tests to the cross-tenant isolation tests,
  in its CI form, one process per step: 31 steps green; ADP-C-075 run (2) with the refusing harness: 29 passed; the
  script tests step: see the pull request.
- Each new guard switched off once turns a test red. No older test is answered by the new refusal (checked per test).
- Every artifact the compiler returns in the compiler, snapshot, operate, studio and engine suites (1024): none adds a
  field to a type the site holds without that type's reorder.
- Not run here: the real bench (test_03 changed); the real-bench-tests job runs it.

## Tokens or cost
Unknown.

## Next step
BPL-050: after #1244 is on main, the bench case of a single option removal in the compiler's shape with its rollback,
and the engine test files and the phase-0 proofs script moved to the versioned 0.1.0 sample names.

## Second part: the revert of a direct field or property deployment
- `apps/engine/change_engine/change_engine/guarded_apply/rollback_engine.py`: the check is now named `adapter_only_here`
  (it covers the direct field, property and workflow endpoints). The revert endpoint refuses the undo of a direct field
  or property deployment inside the engine on a machine that is not dev or test, in the same place as the undo of a
  direct workflow deployment (after the role and site checks, before its hold), with `DIRECT_CHANGE_CLOSED`
  (`direct_change_revert_closed`) and nothing written. A deployment the adapter made answers `adapter_rollback_only` and
  an unknown id `DEPLOYMENT_NOT_FOUND`, as before.
- `apps/engine/change_engine/change_engine/api/endpoints.py`: uses the new name.
- `apps/engine/change_engine/change_engine/tests/test_bpl_050_direct_changes.py`: the revert of a direct field and a
  direct property deployment, through the engine and through the endpoint; the answers that stay as they were.
- `apps/engine/change_engine/change_engine/tests/test_ce_sec_005_real_bench.py`: test_03 also checks that the revert of
  its direct field deployment refuses with no machine name set and leaves the deployment applied.
- `docs/decisions/ADR-0197-new-fields-carry-their-reorder-and-workflows-change-only-through-the-adapter.md` (Proposed):
  title, item 1 (every artifact schema the adapter takes), item 2 (fields, properties and workflows, and their undo) and
  the consequences follow the code.
- `apps/engine/change_engine/change_engine/adapter/README.md`: the revert of a direct field or property deployment.
- `apps/engine/change_engine/change_engine/tests/test_phase2_property_setter.py`: the class runs the revert inside a
  stand-in engine with a site, so it names a test machine (as `test_phase3_workflow.py` does).
- ADR-0197 and the README, the workflow cases (findings 1 and 2 of Eldon's side's read of #1250, checked in the code): a
  workflow the record holds put aside and switched on again by the direct endpoint stops the adapter's workflow steps
  on its type, like one the record does not hold; where it runs, a direct deploy under a new name switches the approved
  workflow off.
- Base: main after #1250.

Tests: every test step of the `tests-engine` job from the security tests to the cross-tenant isolation tests, in CI
form, one process per step: all green with the property setter test change (the BPL-050 step: 508 passed; the policy
unit step: 13, 11 and 18 tests OK). No older test is answered by the new refusal; the property setter tests name a test
machine. Docs, hygiene and secret checks pass. Not run here: the real bench (test_03 changed).

## Fix round 1 (our first full read of #1263)
- `apps/engine/change_engine/change_engine/tests/test_ce_sec_005_real_bench.py`: no mock import (the dev bench test
  `test_integration_suite_has_zero_mocks` forbids one in the real-bench files). test_03 sets and removes the machine name
  with `os.environ` through a small helper; one `addCleanup`, registered before the first change, puts the old value
  back however the test ends. The refusal checks (field, property, revert) still run with no machine name set.
- `apps/engine/change_engine/change_engine/tests/test_ce_sec_005_live_http.py`: the HTTP call of the direct property
  endpoint in the SEC-021 test now asserts its answer: HTTP 200, `REJECTED` with `DIRECT_CHANGE_CLOSED`. The bench's
  engine server has no machine name: neither the Compose files, the image nor its entrypoint set `CHANGE_ENGINE_ENV`
  (the dev bench README says it stays unset), and the runner passes variables to the test process only.
- `apps/engine/change_engine/change_engine/api/endpoints.py`: the docstring of `revert_configuration_change` names the
  refusals (`adapter_rollback_only`; a direct field, property or workflow deployment on a machine that is not dev or
  test). No code change.
- `docs/runbooks/adapter-recovery-required.md`: the workflow, property and field revert bullet says where that revert
  runs (a dev or test machine) and what it answers elsewhere.
- ADR-0197 Context: "the only way the change endpoints allow".

Tests: the dev bench test folder in its CI form (`python3 -m unittest discover -s tests -v` in `infra/dev/docker`):
271 tests OK, 11 skipped. The five offline BPL-050 files: 188 passed. The three real-bench files offline: skipped
cleanly. The CE-SEC-008 part 1 step: 496 passed; its SEC-021 worker scope file did not load here (a package missing
locally, not in CI). Docs, hygiene and secret checks pass. Not run here: the real bench (test_03 and the HTTP assertion
changed); the real-bench job proves them.
