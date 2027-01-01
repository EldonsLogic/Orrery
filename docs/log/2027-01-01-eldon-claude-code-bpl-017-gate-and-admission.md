# Session log: bpl-017-gate-and-admission

Date: 2027-01-01
Author: eldon
Tool and model: claude-code / opus-5.6
Plan IDs: BPL-017

## Summary
The component registry takes ids, versions and capabilities only in the contract's exact form, and the factory drafting set is a suite of the release gate.

## Files touched
- services/blueprint/registry/admission.py: the whole-string match that logins have now also holds for id, version, provided and required capability, required component and the component named as replacement; refused with REG-001, never trimmed
- services/blueprint/tests/registry/test_registry_exact_names.py: new, written first (11 of 72 failed before the change)
- evals/gate/suites.py, thresholds.json: suite `factory_drafting`, both arms of the offline harness, 65 cases, no tolerance; a missing, empty or unreadable report blocks
- evals/gate/baseline.json, baseline-history.json: the new suite's measured run (36 oracle and 29 permissive cases, all as expected), recorded with `--update-baseline`; every other number is as on main
- evals/tests/test_gate_factory_drafting.py: new, written first
- evals/README.md: the gate's suite list names factory_drafting
- docs/PLAN.md: BPL-017 row, items (4) and (5) built

## Decisions
- None. The contract file is unchanged: its patterns already mean the whole string with the digits 0 to 9 (ECMA-262), and the other readers in the repo match them that way.
- The baseline change needs the other founder's review (Q-463).

## Checks
- All of evals/tests (1056 passed, 22 known xfail); blueprint registry, compiler, compiler_snapshots, adapter, component_request, factory, factory_codegen and build_state tests; two operate toolapi test files. All passed locally.
- contracts/tests (1736), operate test_manifest_classes, the whole gate with `CI=1` and the engine import check: passed.
- Not run: the remaining blueprint and operate tests, engine and web suites. The suites count from GitHub at the pushed head.

## Tokens or cost
Unknown. No model call was made by the evaluation.

## Next step
BPL-017 keeps items (1) host, (2) live run through the gateway and (3) running drafted tests (INF-014).
