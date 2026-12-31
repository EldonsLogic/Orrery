# Session log: bpl-061-test-adapter-documents-jobs

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / opus-5.6 (writer W68 for coordinator coord-1231-0646)
Plan IDs: BPL-061

## Summary
Third part of BPL-061, slices 6 and 7: open work blocks a switch-off and unfinished documents are counted by kind and state, jobs of a module stop while it is off, and the harness opens the module cases to any adapter that lists artifact schema 0.5.0. The findings of the read of slices 4 and 5 are closed. The test adapter now lists contract 0.4.2 and artifact schema 0.4.0. It does not list 0.5.0 yet. No pull request yet; the contract, the compiler, the row and the plan do not change.

## Files touched
- services/blueprint/adapter: `fake_documents.py` and `fake_jobs.py` are new; `harness.py` has seven new doors with a default, `testkit.py` states 0.4 and 0.5 for such an artifact, `README.md` names both; changes in `fake.py`, `fake_model.py`, `fake_plan.py`, `fake_run.py`, `fake_modules.py`, `fake_mapping.py`, `fake_rights.py`, `fake_backward.py`.
- services/blueprint/tests/adapter: `test_adp_module_documents.py`, `test_adp_module_jobs.py` and `test_adp_module_restored.py` are new; changes in `conftest.py`, `module_build.py`, `test_fake_kept_documents.py`, `test_fake_selfcheck.py`, `test_adp_module_off.py`, `test_adp_module_mapping.py`, `test_adp_backward_steps.py`.
- services/blueprint/tests/compiler: `module_samples.py` loses the document rules, which the adapter has now, with their cases in `test_cmp_module_samples.py`; the round trip in `test_cmp_props.py` runs with 0.3.0 and 0.4.0.

## Slice 6 (5.6.6)
- A submitted work order that is not finished, and unbilled billable hours while `projects` bills them, block a `module.disable`, in a plan, in a rollback and in the forward part of a run. A draft work order does not block and is not counted.
- The undo of a failed run runs past them to its end, keeps them and counts them.

## Slice 7 (5.6.6 rule 3, 15.1)
- A job of a module that is off has no effect; after the module is back, only jobs that fall due from then on run.
- The cases ADP-C-080, 083 and 085 ask any adapter that lists 0.5.0 through the harness. An adapter without it keeps its harness as it is, and the cases show as expected to fail.

## Findings of the read of slices 4 and 5
- An entity that was removed while its module is off and comes back: what its roles get beyond the right they had last is `module_off`.
- `module_off` is for an entity that a concept of a module binds, known from the mapping or from what the adapter kept, while that module is off or was never on. A right on an entity with no entry in the mapping and no record that the adapter built or builds is `protected_subject`, in every version. Every other custom entity (`credit_note` in the trading template) is an ordinary plan. This follows the partner side's answer on the rights point.
- Whether a field is required builds nothing new. A step of the stored undo passes when it turns its forward step round and the field still holds what that step left; a step marked `reversible: false` never does, so the rollback of a longer `maxLength` on an entity whose entry goes with the module is refused.
- The right probe follows the Blueprint alone on an entity without an entry in the mapping.
- The plan of the stored undo and the rollback answer the same for a stated count of irreversible steps.

## Version lists
- 0.4.0: every duty of 4.3 and 9.4 item 7 has a case (ADP-C-077).
- 0.5.0 is not listed: a plan that is judged as a rollback has to say so, and `plan.schema.json` has no field for it.
- What the practice build of the demo shows and sends is the same with the old and the new lists, compared for three plans.

## Tests
- Each new check was broken once in a copy; for each one that no case noticed, a case was added, or the check was taken out.

## Decisions
- None of this session; the three points of the read were decided by the coordinator on Eldon's general word.

## Tokens or cost
Unknown.

## Next step
The coordinator's result file for this part has what is left before the pull request.
