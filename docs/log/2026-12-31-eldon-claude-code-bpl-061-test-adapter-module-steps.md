# Session log: bpl-061-test-adapter-module-steps

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / opus-5.6 (writer W65 for coordinator coord-1231-0646)
Plan IDs: BPL-061

## Summary
Third part of BPL-061, slice 2: the test adapter runs the three module steps. It does not list artifact schema 0.5.0 yet, so no caller can reach them; the cases run on a test build that lists it. No pull request yet; the row and the plan stay as they are. The contract and the compiler do not change.

## Files touched
- services/blueprint/adapter: `fake_modules.py` is new; small hooks in `fake.py`, `fake_model.py`, `fake_plan.py`, `fake_run.py`; the names a module step has in `fake_backward.py`.
- services/blueprint/tests/adapter: `module_build.py` (the shared test build) and `test_adp_module_steps.py` (ADP-C-079) are new. `test_fake_kept_documents.py` and `test_adp_module_off.py` lose the module steps they lent to the adapter and use its own.
- services/blueprint/tests/compiler: `module_samples.py` loses `after`, `failed_run`, `_without_provenance` and the module part of `refusal`, which the adapter has now; the cases of a failed run moved to the adapter's tests, where a real run is stopped at each step.

## Slice 2 (9.4 item 8, 9.5 to 9.7, 5.8)
- Plan: the three kinds are always held for the gate with `storage_not_additive`; `subject_exists`, `subject_missing`, `subject_in_use` and `definition_conflict` as the contract says; a named component, entity, role or location has to be there.
- Apply: a module that goes off is kept as `disabled` and comes back only as it was; each module is read back and compared; the undo of a failed run runs to its end, also through a state that a plan refuses.
- Export: modules by key, without provenance, and no key at all when none is on.

## Tests
- 18 checks broken one at a time in copies: 16 turned a case red, and a case was added for each of the other two.

## Tokens or cost
Unknown.

## Next step
Slices 4 to 7 are in the coordinator's result file for this part; the version lists change last.
