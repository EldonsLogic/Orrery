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
