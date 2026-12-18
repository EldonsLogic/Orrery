# Session log: bpl-050-engine-option-writes

Date: 2026-12-18
Author: partner
Tool and model: claude-code
Plan IDs: BPL-050

Model: Claude Opus 5.5 (builder sub-agent, coordinator brief w86 pick 1). Advisor: 2 calls (one before the approach, one before done).

## Summary
BPL-050 slice 2a: the engine backend now writes `option.add`, `option.quarantine` and `option.reorder` on the engine, in dev and test only. It reads the select field's options, changes them by `value` and writes the whole list back as one property setter. It is tested offline on the fake engine harness. The bench proof, the contract change and the engine.py follow-ups are slice 2b.

## What was built
- `frappe_backend.py`:
  - New `ENGINE_OPTION_KINDS`, accepted by `engine_accepts_step_kind` only when `production is False`, like the six no-write kinds. `ENGINE_NO_WRITE_KINDS` is unchanged.
  - New `execute_step` branch, guarded by the backend's own `_production is False` as a second lock.
  - New `_write_options`:
    - Pointer shape: `/entities/<e>/fields/<f>/options[/<value>]`.
    - Only a select field this adapter added is changed: a custom field, or a field of a type this adapter made. A native field gives `protected_subject`, and a missing one gives `subject_missing`.
    - The engine's current list must be Blueprint ids, each once. Anything else (for example a leading blank choice) is refused and never rewritten.
    - Values must match `contracts/blueprint.schema.json` `$defs/id` (`^[a-z][a-z0-9_]{1,63}$`), so a newline cannot add a second engine option. The `definition.value` must equal the pointer value.
    - A reorder must list exactly the engine's values, each once. This catches engine drift, which the plan's check on the adapter document cannot see.
    - An add of a value already present writes nothing, and so does a quarantine of an absent value.
    - Every refusal comes before the write and is side-effect free.
- `check_ready` gains `_check_option_reorders`: every `option.add` needs a later `option.reorder` of the same list in the same artifact. Otherwise it fails clean at prepare (`definition_conflict`). The reason: the engine cannot put a restored option back at its former index (the retained copy and its index live in the adapter), so it appends, and the derived reorder (contract 9.3, emitted for every add since artifact schema 0.2.0) puts the option back in place.

## Where pick5.md was wrong or incomplete
- The pick5 fixture field `customer_type` is the engine's own Customer select field, not one this adapter added: on the fake engine there is no `custom_customer_type`. A write keyed by the adapter's name (`custom_customer_type`) would be dropped, or refused by the property-setter engine, while the adapter reported `applied`. A write keyed by the raw id `customer_type` would rewrite ERPNext's own choices. Both are now refused (`protected_subject`), and the positive tests use a new field `tier`.
- "Restore puts it back at its former index" holds on the engine only through the derived reorder. A restore without a reorder of its list (slice 1's hand-built L3 inverse) is refused on the engine, but still runs on the in-memory adapter.
- `services/blueprint/tests/adapter` needed no edit and stayed green (385 passed). The `stepKinds` capabilities risk did not fire.

## Known limits for slice 2b (not fixed here: engine.py is pick 4's file)
1. The plan says `auto_approved` for an option step that the backend then refuses at apply: a native field, or an add without its reorder. `_judge` calls `inspect_step_plan` only for `field.add`. The apply fails clean or compensates with no effect, but plan and apply disagree.
2. `engine.py` `_plan` imports only `ENGINE_NO_WRITE_KINDS` as the adapter-side production lock. A production adapter with a dev or test backend would plan option steps. In a real deployment both read the same environment, and the backend's own lock refuses the steps.
3. Compensation can leave the engine order different from the adapter. If a forward that only quarantines an option fails later, the restore appends on the engine while the adapter puts the option back at its former index. Only the order differs; nothing is lost. The rollback path is covered by the derived reorder.
4. The comment in `engine.py` near lines 1205-1207 ("the backend has no `option.*` ... branch yet") is now stale.
5. UNVERIFIED, for the bench: the engine probably validates a Select value against its options when a record is saved. If so, a record holding a quarantined value cannot be saved until that field is changed. No data is lost, but the quarantine has a visible effect that the adapter's document does not show.
6. The ownership check accepts any Custom Field row under our `custom_<id>` name, including one an admin made by hand under the same name. The existing field-restore path uses the same test.

## Tests
- `PYTHONPATH=apps/engine/change_engine python3 -m pytest .../test_bpl_050_value_keys.py .../test_erp_046_component_binding.py .../test_bpl_012_engine_adapter.py -q`: 360 passed, 32 subtests passed.
- `services/blueprint/tests/adapter` exactly as both CI jobs run it (tests.yml lines 487-500): with the in-memory harness (`make_harness`), 385 passed; with the engine harness (`make_frappe_harness`, `CHANGE_ENGINE_ENV=test`), 385 passed. No edit.
- The 10 other engine test files that exercise the changed functions (the bpl_033 three, bpl_041, bpl_043, sec_022 follow-ups 4 to 6, sec_021 virtual field options, erp_012): 163 passed, 1566 subtests passed.
- Against main's `frappe_backend.py` (copied in, then restored and compared byte-identical): 33 of the new or flipped tests fail. The new production-lock tests pass on main, because main refuses these kinds everywhere; they guard the lock rather than the new behaviour.
- Mutation checks: each of 12 guards was removed in turn from a copy and the file restored byte-identical. All 12 were caught:
  - the production gate in `engine_accepts_step_kind`;
  - the second lock in `execute_step`;
  - custom-field ownership;
  - ownership of a type this adapter made;
  - Select only;
  - the current list being Blueprint values;
  - the exact reorder set;
  - the value pattern;
  - the definition value;
  - the `check_ready` add-needs-reorder rule;
  - the pointer shape;
  - the same-list pointer in that rule.
- Tests moved: `test_on_the_engine_backend_a_kind_it_does_not_run_never_plans_or_applies` becomes `..._an_option_step_on_a_native_field_never_applies`. `_REFUSED_ON_ENGINE` becomes `field.reorder` only, and a new `_OPTION_KINDS` holds the option kinds, which are refused in production. The final-`else` parametrize drops the option kinds, and `test_an_option_or_reorder_step_never_reports_applied_on_the_engine_adapter` is replaced by production-lock tests.

## Files touched
- apps/engine/change_engine/change_engine/adapter/frappe_backend.py: the option kinds, `_write_options`, `_check_option_reorders`.
- apps/engine/change_engine/change_engine/tests/test_bpl_050_value_keys.py: the slice 2a engine tests.
- apps/engine/change_engine/change_engine/tests/test_erp_046_component_binding.py: the option refusals flipped, and the kind lists split.

## Decisions
- None new. The production gate follows the pick5 recommendation, confirmed by the advisor.

## Tokens or cost
Not measured.

## Next step
BPL-050 slice 2b:
- bench proof on a real site;
- in engine.py: plan-time inspection of option steps, adding `ENGINE_OPTION_KINDS` to the adapter's production lock, and the stale comment;
- contract and artifact 0.2.0 (Eldon);
- lifting the dev-and-test gate after the bench proof.
