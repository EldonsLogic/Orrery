# Session log: bpl-061-test-adapter-modules

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / opus-5.6 (writer W64 for coordinator coord-1231-0426)
Plan IDs: BPL-061

## Summary
Third part of BPL-061, on top of #1206 at 767fa66c: the test adapter learns to apply artifact schema 0.5.0, in slices. No pull request yet; the row and the plan stay as they are. The contract and the compiler do not change.

## Files touched
- services/blueprint/adapter: `fake.py` split into `fake.py`, `fake_model.py`, `fake_plan.py` and `fake_run.py` (moves only, own commit); `fake_backward.py` is new.
- services/blueprint/tests/adapter: `test_adp_backward_steps.py` is new (ADP-C-077); one site in `test_fake_kept_documents.py` now has what its artifact names.

## Slices
- Split: the lines of the old file are the lines of the four new ones. `ADAPTER_ID`, `SUPPORTED_TYPES` and `ELIGIBLE_LEVELS` stay in `fake.py`, because a test and a check read or change them there.
- Slice 1, the duties of 0.4.0 (9.4 item 7, 5.6.4): a step that names an element which is not active when it runs is `blocked` with `subject_missing`, never for a built-in entity; relations and the workflow link are kept with a quarantined entity and wait for their own steps when it comes back; they are undone with their entity. `capabilities` states `splitLinkCycles`.
- The adapter does not list 0.4.0 or 0.5.0 yet. The cases run on a test build that does.

## Findings
- Found while testing, fixed: after a restore the kept relations stayed noted, so a relation removed later came back with the entity.
- The undo of an `entity.quarantine` in a 0.4.0 artifact has to bring back relations and link although no step of the inverse at that pointer has them; 5.6.4 does not say this in words. Built so, with a case.

- Security look by the author, one thing fixed: a definition of a shape that no compiler makes (a permission without an entity) raised in the new check; now the step is blocked.

## Tests
- Red first (46 for the duties, 1 for the kept relations, 5 for the unreadable definitions), then 14 checks broken once in scratch copies: 13 red, a case added for the one that stayed green.
- Blueprint suites, contracts, both engine harnesses, studio, the evals rehearsal and the operate report test: green. The last fix came after the engine, contracts and most studio runs; it is reached by 0.4.0 artifacts only.
- Not checked: CI, a real bench, Docker. No second model has read this.

## Tokens or cost
Unknown.

## Next step
The slices that are left are in the coordinator's result file for this part; the version lists change last.
