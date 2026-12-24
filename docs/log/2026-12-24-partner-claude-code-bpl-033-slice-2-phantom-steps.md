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
  audit row of a `dep_cf_` deployment for this site (covers sites built before this slice). Fix round 1 replaced this:
  see below.
- Correction (fix round 1): `/indexed`, `/hidden`, `/description` and `/label` are not Blueprint field properties, so
  the SEC-022 allow-list refuses them at plan before the backend is asked; "held only" applies to `/unique` alone. The
  unset was delete then write, and the delete was not the guarded writer; fix round 1 made it one write or one delete.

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

## Fix round 1 of #938 (coordinator 234, review by Claude Sonnet 5.5; builder Claude Opus 5.5)
- M1: "placed" counts only for the Custom Field the engine holds now: an `APPLIED` `dep_cf_` audit row of this site
  (or its older host-name alias) finalized no earlier than that field's `creation`; no readable creation time is
  refused. The entity-field journal is no proof of its own any more (no time column; its fields come through the same
  guarded writer, so they keep passing on the audit row; since 88fd78aee a journal row is written only for a field
  the same step then creates through it). Both times are taken to UTC: `creation` from the site's zone (System
  Settings), `NOW(6)` by the database offset read now; unknown is not placed. Bench: the real reads.
- M3: the audit read is one narrow `SELECT` (no `LIKE`); prefix, status, site, type and field are checked again in
  Python with exact case. A test runs the statement on sqlite3 with case-blind columns, case by case.
- M2: the SEC-022 field and relation refusal checks switch the backend's own refusal off on the engine adapter too.
- M4 (the coordinator's choice under the partner's delegation; Eldon confirms in his line-by-line read): a refused
  `/type` passes and writes nothing when the engine field already holds the target type (read at plan, readiness and
  execute); its undo during compensation puts back the record alone (also a held `/unique`). An older site rolls back
  a recorded `/type` string to text whole; the attachment site's rollback now also applies (the engine holds Data).
- Lows: an unset is one write or one delete, never both; a test for the `entity.quarantine` line in `execute_step`;
  README and this log corrected (see Decisions).

## Fix round 2 of #938 (coordinator 236; fix-check by Claude Sonnet 5.5, line-by-line read by Eldon; builder Claude Opus 5.5)
- Placed proof (the check's new Medium, Eldon D9 and D10): the guarded field writer now reads back the Custom Field's
  exact `creation` (DATETIME(6), microseconds) and stores it in the outcome of the `APPLIED` `dep_cf_` row, in the same
  statement and commit that marks it `APPLIED`, under the deployment's locks (`_FieldDeploymentAdapter`); the Custom
  Field itself is committed earlier by the engine's own DDL, so "same transaction" means the finalize. "Ours" is now
  exact equality; no clock, time zone or change of country is read. An older row with no stored value proves nothing
  (fails closed; nothing is live). Pinned engine source read: `now()` keeps microseconds (frappe/utils/data.py:313-363,
  `TIME_FORMAT` :42), `creation` is set only for a new document (model/document.py:721-726), Customize Form saves a
  Custom Field in place (custom/doctype/customize_form/customize_form.py:500-521), a customization sync copies
  `creation` from its file (modules/utils.py:144-157: fails closed). No BPL-033 or ERP-026 real-bench test places a field
  through this backend, so no bench assert was added; the BPL-027 live class of the real-bench job does, so that job is
  the first MariaDB run of the store path (UNVERIFIED until it runs). The High's path on the engine:
  frappe/__init__.py:1823-1876 sets `validate_fields_for_doctype` before `insert`, then property_setter.py:54-60, then
  doctype.py:1370-1391.
- Test gap (D6): a written `/labels` and `/required` step is undone on the engine; a held `/unique` on the record alone.
- Eldon 18, 25 (High): a default the engine would refuse (`check_illegal_default`, core/doctype/doctype/doctype.py:
  1370-1391, run by every Property Setter save, custom/doctype/property_setter/property_setter.py:54-60) is refused at
  plan, readiness and before the write, on the field as the earlier steps leave it, the step's `before` and the stored
  inverse included. The simulated engine now runs the same check.
- Eldon 21, 30, 32: a yes/no default "on" is written as 1 (and a new yes/no field on by default holds "1"); the walk
  runs on a choice field and a yes/no field too.
- Eldon 2, 45, D3, D19: README, PR text and the sqlite test description corrected (what is still answered "applied"
  and not written; the time-zone sentence is gone with the time compare).
- Tests: 5 BPL-033 files, SEC-022 follow-ups 4, 5, 7 and BPL-031: 281 passed, 1398 subtests. 18 deliberate breaks in
  one scratch copy, all caught (two survived at first, two tests added); copy deleted.

## Fix round 3 (one push asked by Eldon)
- Change A: a `field.add` or `entity.add` whose field the engine still holds only puts it back and writes no default, so
  plan, readiness and the write no longer judge its default (his points 1 and 2, plus the bare-id native field
  `entity.add` leaves alone, in the plan and at the write). His four cases: clean, clean, rolled back, accepted.
- README sentence in his words. Simulated engine: the default check runs on every field of the type, a new type's
  insert included (N1). Tests for his list, N1, two adds of one field, the failing step last and a second plan.
- Tests: the ten files, 294 passed, 1408 subtests. 9 breaks in one scratch copy, all caught (one survived at first, a
  test added); copy deleted. N3 and N4 wait for the next slice.
