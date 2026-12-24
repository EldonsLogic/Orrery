# Session log: bpl-033-slice-2-phantom-steps

Date: 2026-12-24
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder for coordinator 233)
Plan IDs: BPL-033

## Summary
BPL-033 slice 2: a field or relation property change is written on the engine and read back, or refused at plan before
any write; no step answers "applied" with nothing written (Eldon's D21 on #917). Property changes only on fields the
adapter placed (Eldon's D2 on #916). An older site with a field recorded as `attachment` cannot plan a step whose undo
would lock it (F2, F5 on #917).

## Files touched
- `apps/engine/change_engine/change_engine/adapter/frappe_backend.py`: `WRITTEN_PROPERTIES`, `HELD_ONLY_PROPERTIES`,
  `UNSET_VALUES`, `unwritten_property`; the set_property execute branch writes only listed properties, and an unset
  writes the unset value when deleting the setter leaves another; `_adapter_placed`, `_refuse_unplaced_field`,
  `_refuse_unheld_constraint`, `inspect_property_plan` (plan, readiness, execute), also for a removal and for an add
  that would restore a field the adapter did not place; `field.quarantine` and mapped `entity.quarantine` of a field
  with no engine type refused; `/labels/ar` no longer written into the engine label; `/labels` with only Arabic changed
  refused.
- `adapter/engine.py`: the plan asks the backend's `inspect_property_plan` for field and relation add, set_property and
  quarantine (`_engine_field_reason`).
- `adapter/simulated_frappe.py`: the audit-table count the placed check reads.
- `adapter/README.md` (new): the table of written and refused properties.
- `tests/test_bpl_033_slice2_phantom_steps.py` (new): the schema walk and items 2, 3, 6.
- `tests/test_bpl_033_nothing_ignored.py`: a known `/type` change is now refused too; removing an unheld reference is
  now refused at plan (`rejected`), not at readiness.

- `tests/test_sec_022_review_followups_4.py`, `_5.py`, `_7.py`, `tests/test_bpl_031_entity_add_existing_doctype.py`: the
  engine backend now refuses these properties at plan; an older site that took a type change is emulated, and the
  allow-list controls switch only the backend's own refusal off.

## Decisions
- Refused rather than written: `/type`, `/precision`, `/maxLength`, `/min`, `/max`, `/computed`, `/visibleToRoles`,
  `/target`, `/onDelete`, `/id`, `/labels/ar` (the engine holds one label, the English one). `/labels` writes `en`.
- A set from nothing, or an unset, of a property the engine cannot unset is refused (its undo would fail and lock).
- "Placed by the adapter" read on the engine: own type's DocField, entity-field journal `created`, or an `APPLIED`
  audit row of a `dep_cf_` deployment for this site (covers sites built before this slice).

## Tests
- BPL-033 (5 files), BPL-027, BPL-008 and the set_property suites; then the whole engine test folder without the bench
  files: 3217 passed, 70 skipped, 24 failed, all in four existing test files; the coordinator (234) then
  applied the builder's tested change to them and added the new file to `.github/workflows/tests.yml`.
- 14 breaks in scratch copies, each caught by a named test (result file c233-BPL-033-s2-result.md).

## Tokens or cost
Unknown.

## Next step
- BPL-033 slice 3: in-place fix of an old `stock_on_hand` binding; #402 undo cases after a clean refusal; Lows 5 and 7
  (not examined in this slice).
