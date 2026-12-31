# Session log: bpl-061-contract-text-and-0-5-0-list

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / opus-5.6 (writer W69 for coordinator coord-1231-0921)
Plan IDs: BPL-061

## Summary
Last part of the test adapter for BPL-061: the text of engine adapter contract 0.5.0 as agreed on #950, the two plan fields it needs, what the agreed conditions ask of the test adapter, and the 0.5.0 lists in a commit of their own. The findings of the read of slices 6 and 7 are closed. The row stays `doing`: the compiler does not put a step that cannot be undone in a plan of its own yet.

## Files touched
- contracts: `engine-adapter.md` (4.3 to 5.9, 6, 8.2, 9.4 to 9.6, 14, 15.1, 18), `engine-adapter/plan.schema.json`, a new sample `examples/engine-adapter-plan-stored-undo.json`, `tests/test_compiled_artifact_modules.py`.
- services/blueprint/adapter: `fake.py`, `fake_plan.py`, `fake_run.py`, `fake_backward.py`, `fake_modules.py`, `fake_mapping.py`, `fake_rights.py`, `fake_model.py`, `fake_documents.py`, `README.md`.
- services/blueprint/tests/adapter: `test_adp_module_undo.py` and `test_adp_module_first_try.py` are new; changes in the other module files, `module_build.py`, `test_adp_binding.py`, `test_fake_kept_documents.py`, `test_fake_selfcheck.py`.
- services/blueprint/tests/compiler: `test_cmp_props.py`; two older rollback tests in `test_cmp_incremental.py`, see below.
- services/studio: `session.py` and `tests/test_studio_incremental.py`, see below.
- docs: ADR-0192 (Proposed) with its index line, Q-1038 and Q-1039, the row BPL-061.

## What is new in the adapter
- The plan of the stored undo says `carriedOutBy: rollback`; an undo of something else has `undo_not_current` on every step. A plan that `rollback` would refuse says `cannotBeUndone` before anybody approves it.
- An undo step marked not reversible refuses the rollback, at every version. This changes what is right for the plan that makes a text field longer, so two older tests leave the longer field out and a new one holds the refusal.
- An artifact of schema 0.5.0 in which a step has no other half is refused before it runs.
- A first switch-on that was undone may come again with corrected settings, as long as nothing on the site can hold the old ones.
- A range that was narrowed while an entity was away does not come back with it. The entity is compared with every range that the role had since it left.

- Studio read only the forward steps when it said "can be rolled back". It reads the undo too now, in all three places. No screen edits a field, so nobody could reach the difference. For such a plan the line under "compile" would give the reason of a first build ("no stored inverse"), which is not the reason here; the words are left for a later change.

## Version lists
- The test adapter lists contract and artifact schema 0.5.0. No adapter that a customer uses does. The same code with the older lists still refuses every module artifact (a case holds that).

## Decisions
- ADR-0192 (Proposed). The four contract points were answered on #950 by both sides; Eldon's side was decided by the coordinator on Eldon's general word.
- Open: billing switched off with unbilled hours (Q-1038), signed e-invoices while a site is being changed (Q-1039), ADR-0187 open points 2 and 4.

## Tokens or cost
Unknown.

## Next step
BPL-061: the compiler makes two plans when a change switches a module on and also has a step that cannot be undone (engine-adapter.md 9.5). Then the row is read again word by word.
