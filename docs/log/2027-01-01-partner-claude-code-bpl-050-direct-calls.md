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
