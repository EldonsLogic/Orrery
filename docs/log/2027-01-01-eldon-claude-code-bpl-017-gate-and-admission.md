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
- evals/gate/suites.py, thresholds.json: suite `factory_drafting`, both arms of the offline harness, 65 cases, no tolerance; a missing, empty or unreadable report blocks, and so does a case rewritten under its own id
- evals/gate/baseline.json, baseline-history.json: the new suite's measured run (36 oracle and 29 permissive cases, all as expected), recorded with `--update-baseline`; every other number is as on main
- evals/tests/test_gate_factory_drafting.py: new, written first
- evals/README.md: the set is described as part of the gate
- docs/PLAN.md: BPL-017 row, item (4) built, item (5) built at admission, its contract side open

## Decisions
- None. The contract file is unchanged because the refusal at admission needs no change to its text. A tightening of the contract's own patterns is a separate change with its own ADR and review; it stays open in the BPL-017 row, item (5).
- A baseline is added, so the partner is asked to review it. The floor check itself asks for nothing here: no floor is lowered and no known gap is added.

## Checks
- All of evals/tests (1056 passed, 22 known xfail); blueprint registry, compiler, compiler_snapshots, adapter, component_request, factory, factory_codegen and build_state tests; two operate toolapi test files. All passed locally.
- contracts/tests (1736), operate test_manifest_classes, the whole gate with `CI=1` and the engine import check: passed.
- After a review by a different model (claude-sonnet-5.6, wording findings and the rewritten case): the gate, factory drafting and registry tests and the whole gate ran again and passed.
- Not run: the remaining blueprint and operate tests, engine and web suites. The suites count from GitHub at the pushed head.

## Tokens or cost
Unknown. No model call was made by the evaluation.

## Next step
BPL-017 keeps items (1) host, (2) live run through the gateway, (3) running drafted tests (INF-014) and the contract side of (5).
