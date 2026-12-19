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

## Fix round (Eldon review 2026-12-18)
Eldon's review on head `3955dba` asked for changes: H1, M1, L1 to L3. Coordinator Claude Opus 5.5, advisor Opus 5.5. This round ran on Claude Opus 5.5.

- **H1, fixed with Eldon's option (b), engine only.** The problem: removing one option applied on the engine, but the rollback failed. On the engine adapter, `_evaluate` in engine.py now reads the forward's inverse. A forward is refused at plan, preview and apply (`blocked`, `definition_conflict`) when its inverse holds an `option.add` with no later `option.reorder` of the same list. That is the shape the compiler gives for a single removal.
  - The refusal names the forward option step on that list. If no forward step is on that list, it names the first step. It fails closed: an inverse whose steps cannot be read also blocks.
  - The rule lives in a new helper, `option_lists_without_reorder` in frappe_backend.py. `_check_option_reorders` now uses it and stays as the second line at prepare.
  - The in-memory adapter is not affected.
  - The compiler shape was checked read-only with a scratch script outside the repo (`customer.customer_type`, removing the first, middle and last value). It gave forward `[option.quarantine]` and inverse `[option.add]`, matching the review.
  - Follow-up: option (a), the compiler fix in `services/blueprint/` (Eldon's lane). It derives `option.reorder` in both directions for every option membership change; contract 9.3 may need new wording. That fix lifts this refusal. Until then, an option removal cannot be applied on the engine in dev or test.
  - Known limit 3 earlier in this log ("Rollback is covered by the derived reorder") is wrong for a single removal. This section replaces it.
- **M1, fixed.** In engine.py, the adapter's own production lock (`no_write`) now covers `ENGINE_NO_WRITE_KINDS | ENGINE_OPTION_KINDS`. This closes known limit 2.
- **L2, fixed.** `_write_options` calls `_refuse_protected_entity(segs[1])` before it reads the engine.
- **L1, follow-up for slice 2b.** An add of a value the engine already holds, or a quarantine of a value it does not hold, still succeeds silently. The fix needs an engine drift check first.
- **L3, follow-up for slice 2b.** Plan still answers `auto_approved` for an option step on a native field, and apply then refuses it (known limit 1).

### Tests (this round)
- New tests in test_bpl_050_value_keys.py:
  - H1: refused at plan, preview and apply for the first, middle and last value, with no effect on the adapter or the engine;
  - H1: the refusal lifts when the inverse carries the reorder, and the in-memory adapter is not refused;
  - H1: the first-step fallback, plus unit checks of the helper;
  - M1: a production adapter over a backend built in test, with a durable stand-in store and no monkeypatch of `_production`;
  - L2: `gl_entry` and `account` give `protected_subject`, not `subject_missing`.
- Changed test: the rollback case of `..._an_add_with_no_later_reorder_of_its_list_is_refused_before_any_step`. It now forces the plan check open with a monkeypatch to apply the forward, then checks the prepare refusal on rollback (`failed_clean`).
- Mutation check: each fix was disabled by hand in turn, and its tests failed each time:
  - H1 off: 4 tests failed;
  - fallback off: 1 failed;
  - M1 off: 1 failed;
  - L2 off: 1 failed.
  - Files restored, checked with `diff`.
- Results:
  - `change_engine/tests` (local Python 3.12, `-n 8`): 2763 passed, 70 skipped, 40 errors. Before this round: 2756 passed and the same 40 errors (real-bench files that cannot be collected locally), with identical ERROR lines.
  - test_bpl_050_value_keys.py and test_erp_046_component_binding.py: 352 passed.
  - `services/blueprint/tests/adapter`: 385 passed on the in-memory harness, and 385 passed on `make_frappe_harness` with `CHANGE_ENGINE_ENV=test`.
  - ADP-C-075 run 2, the refusing harness (`-k adp_c_075`): 29 passed.
  - `check_repo_hygiene.py`: OK.
- Addendum to this fix round:
  - The docstring of `test_on_the_engine_a_quarantined_option_comes_back_at_its_former_index_through_the_derived_reorder` is corrected. Its add + reorder inverse is the shape once option (a) lands, not what the compiler emits today. The add-without-reorder test now names the compiler's current shape. Its forced-open plan check is scoped with `monkeypatch.context()`, so `CHANGE_ENGINE_ENV` stays set.
  - Eldon asked for "a test that rolls back a compiler-emitted artifact". Under option (b) that artifact never applies on the engine, so there is nothing to roll back. `test_h1_on_the_engine_a_single_option_removal_...` pins the compiler's current shape, hand-built to match the read-only probe. A real rollback test of a compiler-emitted artifact belongs with option (a).
  - New tests this round: 5 functions, 7 cases.

## Fix round 2 (Eldon line-by-line at eec15454, item 39; 2026-12-19)
- Item 39: the stale comment in `adapter/engine.py` now says the option kinds run on the engine in dev and test only and `field.reorder` has no branch. Comment only, no behaviour change. All other 42 items were accepted at eec15454.
- Fixer: Claude Opus 5.5 (coordinator 188), no advisor call. Tests: CI on the new head; none run locally for a comment.
