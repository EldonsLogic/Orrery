# Session log: bpl-050-slice-1

Date: 2026-12-17
Author: partner
Tool and model: claude-code / sonnet-5-5
Plan IDs: BPL-050

## Summary
BPL-050 slice 1 (adapter side only, no contract change): the engine adapter now keys option elements by `value` (not `id` or `order`) in `_walk`, reorder, quarantine, add or restore and `order_equals`, so the in-memory adapter plans, applies, rolls back and re-applies option steps; the plan-time active-key check (from ERP-046) and the engine backend's closing `else` that refuses an unknown step kind were already in place and are now pinned by tests. The engine writes for `option.*` and `*.reorder`, contract and artifact 0.2.0, the `inverse.artifactSchema` check, ADP-C-072 and the real bench are slice 2.

## Files touched
- apps/engine/change_engine/change_engine/adapter/engine.py: `_element_key` (new), `_walk`, `_exec` (reorder, quarantine, add or restore), `_evaluate_pc` (`order_equals`), `_order_is_active`; removed the blanket plan refusal of `option.reorder` (the engine backend still refuses it through `_engine_runs`)
- apps/engine/change_engine/change_engine/tests/test_bpl_050_value_keys.py: new unit tests (value keys, active-key check, in-memory apply, rollback and re-apply, the backend's closing `else`)
- apps/engine/change_engine/change_engine/tests/test_erp_046_component_binding.py: the in-memory option-step test now expects the steps to run (they were pinned as refused until BPL-050); the engine-backend refusal tests are unchanged
- docs/PLAN.md: BPL-050 status cell `todo` to `doing` (owner already partner)

## Decisions
- None. Left for slice 2 (needs the engine read-modify-write and a real bench, or a contract change): `option.*` and `*.reorder` branches in `frappe_backend.py` (the engine adapter keeps refusing them), contract 0.2.0 and artifact 0.2.0, `_prechecks` mixed-minor and `inverse.artifactSchema` checks, the ADP-C conformance case, bench proof.

## Tokens or cost
Not measured.

## Next step
BPL-050 slice 2: engine branches with bench proof, then the contract change last (Eldon's lane).

## Fix round 1 (pre-review by Claude Fable 5.2, findings M1 and L1 to L4)
Built by Claude Sonnet 5.5 (advisor Claude Opus 5.5). H1 (CI wiring of the new test file) was fixed earlier at 05d440cd.
- M1: `_judge` now refuses `definition_conflict` for `option.*` when the key is not one: for `option.add` and `option.quarantine` `subject.id` (where present) must equal the last pointer segment, and for `option.add` `definition.value` too; for `option.reorder` the pointer must end in `options` and a present `subject.id` must be the field (the segment before it). Same shape as the `field.add` refusal.
- L1: an `option.add` that would restore a retained copy while the value is active again is refused `subject_exists`.
- L2: `_order_is_active` also requires each key once in both lists (a duplicate in either fails).
- L3: new end-to-end test: apply the quarantine of the middle option, roll back, the option is back at index 1.
- `engine.py` only (`frappe_backend.py`, `ENGINE_STEP_KINDS` and the `_engine_runs` check untouched); `test_bpl_050_value_keys.py` now has 33 tests (was 24).
- Tests: the new file, ERP-046 and BPL-012 files: 323 passed; `services/blueprint/tests/adapter` 385 passed on `make_harness` and on `make_frappe_harness`. The six new refusal tests fail on the old `engine.py` (checked).
