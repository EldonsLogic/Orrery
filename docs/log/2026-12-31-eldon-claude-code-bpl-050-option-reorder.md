# Session log: bpl-050-option-reorder

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / opus-5.6 (writer W74 for the coordinator of Eldon's side)
Plan IDs: BPL-050, ERP-046

## Summary
Taking one choice out of a list now carries its reorder in both directions, so an undo puts the choice back at its old place. Two last points of ERP-046 come with it: the old samples carry their version in the name, and the command line and Studio name the artifact form they want.

## Files touched
- `services/blueprint/compiler/incremental.py`: `_reconcile_order` derives an `option.reorder` for every change of an option list's members; the prediction is left to field lists.
- `services/blueprint/tests/compiler/test_cmp_option_membership.py` (new): 14 changes of members in the four artifact versions, apply and undo of each on the reference adapter, compensation, two plans undone in turn, the last option of a list, an artifact from before this change, and the changes that stay as they were.
- ERP-046: `services/blueprint/compiler/__main__.py` and `services/studio/session.py` (artifact schema 0.3.0; Studio states contract 0.3.0 with every engine call), `services/studio/tests/test_studio_artifact_form.py` (new), three samples `contracts/examples/compiled-artifact-v0-1-*.json` with the bytes of the old ones, `contracts/tests/test_compiled_artifact_sample_names.py` (new), and the tests and texts of our side that name the samples.
- `contracts/engine-adapter.md` 9.3, 9.4, 9.6 and 18 (0.5.1), `contracts/README.md`, ADR-0196 (Proposed) and its index line.

## Decisions
- Eldon, 2026-12-31, by button, on the partner's question (comment 8258426345 on #950): "Yes, back in its old place".
- ADR-0196 (Proposed) records it, because the change goes further than ADR-0072 point 5. ADR-0072 is not edited; its file still says Proposed.

- The samples are moved, not made new: ADR-0106 allows both (point 7), its consequences say "moves", the 0.3.0 samples of the same three changes exist already, and an adapter that lists 0.1.0 needs a sample of that form.
- Taking the two points into this change: asked for by the partner's side (comment 8259445589 on #950), agreed by Eldon's side (8259503754).

## Findings
- Before the change 29 of the first 80 new cases were red, all of them with a list that loses one single option. Every other change of an option list already had its reorder in both directions.
- The output of the compiler before and after was compared for 23 changes in four versions: only the plans in which a list loses one single option differ. No snapshot, sample artifact or golden hash changes.
- Field lists have the same gap on the engine: the undo of a single field removal leaves the field out of the Blueprint order until the next order write (engine adapter README, #985 H2). Not changed here. Eldon answered "Yes, same rule" (comment 8260880749 on #950), the partner's answer is open, and the engine adapter has to change first (ADR-0196).
- The read of 549234ca (Claude Sonnet 5.6) approved with one Low and three Infos; all four are settled in the texts.

- Studio stated contract 0.1.2 with every call, so a change that needs a derived reorder (an added field, a choice added or removed) was refused by the engine at apply. No Studio button makes such a change today; it applies now. In eight ordinary scenarios every answer of the Studio API is the same as before, apart from the technical number of the plan.
- Files of the partner's lane that still read the sample names without a version: `apps/engine/change_engine/change_engine/tests/`: `test_bpl_008_blueprint_rollback.py`, `test_bpl_012_engine_adapter.py`, `test_erp_012_frappe_adapter.py`, `test_erp_046_component_binding.py`, `test_sec_004_cross_tenant_isolation.py`; and `infra/dev/docker/run_phase0_proofs.py`. The old names stay as copies until those read the new ones.

## Tests
See the pull request.

## Tokens or cost
Unknown.

## Next step
The partner's files read the `v0-1-` samples, then the three old names are deleted. The partner's bench case for the rollback of a single removal, in the shape the compiler gives now (BPL-050, row of the partner).
