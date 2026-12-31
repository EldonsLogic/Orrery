# Session log: bpl-061-test-adapter-mapping-rights

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / opus-5.6 (writer W66 for coordinator coord-1231-0646)
Plan IDs: BPL-061

## Summary
Third part of BPL-061, slices 4 and 5: the test adapter keeps the mapping of each revision and takes a module back only as it was, and rights on an entity whose entry went with its module follow engine-adapter.md 5.6.6, the undo included. The three Lows of the reads of slices 1 to 3 are closed first. The adapter still lists artifact schema 0.3.0 at most. No pull request yet; the contract, the compiler, the row and the plan do not change.

## Files touched
- services/blueprint/adapter: `fake_mapping.py` (slice 4) and `fake_rights.py` (slice 5) are new; hooks in `fake.py`, `fake_model.py`, `fake_plan.py`, `fake_run.py`; the order checks in `fake_backward.py` and `fake_modules.py`.
- services/blueprint/tests/adapter: `test_adp_module_mapping.py` is new, `test_adp_module_off.py` has the role part of ADP-C-081, `module_build.py` builds a site through several revisions; cases for the Lows in `test_adp_backward_steps.py`, `test_adp_module_node.py` and `test_adp_module_steps.py`.
- services/blueprint/tests/compiler: `module_samples.py` loses `returned_conflicts` and the role rules, which the adapter has now; `test_cmp_module_samples.py` asks the adapter.

## The Lows of the reads
- Relations of a new entity out of order, or after its workflow link, are `invalid_request` before and after a fault alike (15.3, 5.6.4).
- Module steps out of order, in the change or in its undo, are `invalid_request` before anything is applied (9.4, 15.3).
- A rollback looks at the `reversible` flag of each step, whatever number `risk.irreversibleSteps` states (9.5).

## Slice 4 (9.4 item 8; engine-mapping.md rule 11)
- `use_mapping(mapping, revision)` gives a mapping from that revision on. What the mappings said when the records were built is kept, also for a run that failed and was undone.
- `definition_conflict`: concepts of a new entity that the module steps do not bind, an entity that a concept would move to another record, a module that comes back with a changed entry, operation, grant or setting. `unsupported_value_type`: something new on an entity whose entry is gone.

## Slice 5 (5.6.6)
- What a role loses ends at once, what it gains is `module_off` with `moduleOff`. A probe reads the right on the site itself.
- The stored undo of the artifact the site is on, by its digest, is judged as the rollback is. Every other undo is `rejected` in `plan`, and `apply` refuses each one (agreed on #950, not in the contract text yet).

## Tests
- Each check was broken once in a copy; for each one that no case noticed, a case was added, or the check went where it did nothing.
- Own security look at the diff: two gaps in the role check, closed with a case each (a permission given twice, a base revision without any mapping).

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
Slices 6 and 7 are in the coordinator's result file for this part; the version lists change last.
