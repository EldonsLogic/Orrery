# Session log: bpl-050-closing

Date: 2027-01-01
Author: partner
Tool and model: claude-code / opus-5.5
Plan IDs: BPL-050

## Summary
Closing pull request of BPL-050 on the partner's side, after #1244 (the compiler derives the option reorder both ways for
a single option removal) and #1263. The engine tests and the phase-0 proofs script read the versioned 0.1.0 sample
names; the bench has the single option removal in the compiler's shape; a removed field with its reorder both ways goes
back to its old place; a bound document type names its component; an option list keeps an order a person set by hand
(a witness of the options the adapter wrote last); the run book, the adapter README and ADR-0197 follow the code.

## Files touched
- `apps/engine/change_engine/change_engine/tests/test_bpl_008_blueprint_rollback.py`, `test_bpl_012_engine_adapter.py`,
  `test_erp_012_frappe_adapter.py`, `test_erp_046_component_binding.py`, `test_sec_004_cross_tenant_isolation.py` and
  `infra/dev/docker/run_phase0_proofs.py`: the 0.1.0 samples by their versioned names (`compiled-artifact-v0-1-*.json`),
  byte for byte the same files as the old names.
- `apps/engine/change_engine/change_engine/tests/test_bpl_050_options_real_bench.py`: test_9, a single option removal
  in the shape the compiler emits (checked against a compile of the trading Blueprint: forward derived reorder then the
  quarantine, inverse the add then the reorder back, the compiler's post-conditions both ways), of a middle and of the
  last option: apply and rollback read on the engine. test_6 is the older artifact (no reorder), still refused at plan.
- `apps/engine/change_engine/change_engine/tests/test_bpl_050_value_keys.py`,
  `test_bpl_050_options_production.py`: names and docstrings say which shape is the older one.
- `apps/engine/change_engine/change_engine/adapter/engine.py`, `frappe_backend.py`: comments on the single option removal
  follow the compiler; `POSTING_ENTITY_IDS` and `_unbound_posting_steps`: on a production site, and on every site of a
  production adapter, an `entity.add` of a document type that posts to the ledger or to stock needs a binding in its
  definition that names a component (forward and stored inverse, before any handler, `component_not_eligible` with the
  step's pointer); an id is judged by the engine type it resolves to (the mapping contract's posting types, pinned by a
  test, and the engine's other posting types); a step whose entity cannot be read is refused the same way; a finished
  run sent again keeps its stored outcome.
- `apps/engine/change_engine/change_engine/adapter/frappe_backend.py` (second commit): every `options` write of a select
  field goes through `_apply_options` with a witness of the options this adapter wrote last (`_option_last`, the place
  `optionSeq` stored with each `APPLIED` write, taken under the writer's locks); the plan's option read compares it too;
  `read_options`; the locking re-read just before the write.
- `apps/engine/change_engine/change_engine/guarded_apply/property_setter_engine.py` (second commit): the writer runs the
  caller's options check under its locks, and a refusal at the last locking read ends the write `FAILED_CLEAN`.
- `apps/engine/change_engine/change_engine/tests/test_bpl_050_options_production.py` (second commit): the stamps and
  their places; a person's order after our write, between plan and apply, between apply and rollback, at each later read
  of the write; an older site with no stamp; two option steps in one change.
- `apps/engine/change_engine/change_engine/tests/test_bpl_050_close_the_row.py`: a removed field with its reorder both
  ways (both adapters; a middle and the last field); the same removal without a reorder still applies; a form layout a
  person saved refuses the removal that carries a reorder and its rollback, with nothing written; a fault at the reorder
  after a new field (a clean refusal is compensated, an unexpected error stops as `recovery_required`); the binding rule
  on the engine.
- `apps/engine/change_engine/change_engine/tests/test_erp_046_component_binding.py`: the binding rule (four document
  types, every operation, malformed binding lists, the stored inverse, a type that does not post, sandbox and production
  adapters, an unreadable entity, a finished run sent again) and the test that pins the list to the mapping contract.
- `apps/engine/change_engine/change_engine/tests/test_bpl_050_direct_workflow.py`: the revert refuses too when the record
  is read as the durable audit table keeps it (no `deployment_type`).
- `apps/engine/change_engine/change_engine/adapter/README.md`: the single option removal, a removed field's way back,
  the binding rule, the workflow wording.
- `docs/runbooks/adapter-recovery-required.md`: a step for a direct field or property deployment that applied on a
  machine that is not a dev or test machine.
- `docs/decisions/ADR-0197-*.md` (Proposed): the partner's answer and Eldon's (by button, items 2 and 3), the items marked as founder decisions,
  reports keep their direct endpoint and its undo, the workflow wording and one sentence against ADR-0193.
- `docs/decisions/INDEX.md`, `docs/PLAN.md` (BPL-050): follow the record and the change (by the coordinator, Claude Opus 5.6).

## Decisions
- A removed field's way back needs no new adapter code: the contract's field reorder with `derivedFrom` already carries
  it, and the adapter plans, applies and rolls it back. A form layout a person saved refuses such a removal (the
  adapter never writes over it); this stays strict.
- The list of document types that post is the engine mapping contract's `ledgerEffect`, pinned by a test.
- The hand-set choice order uses the field order's mechanism (a stamp with its place, the same refusal code); a field
  with no stamped write yet is not judged, so an older site is not blocked.

## Tests
See the pull request.

## Tokens or cost
Unknown.

## Next step
BPL-050 closes on our side with this pull request (the real bench runs on it). In Eldon's lane: the three old 0.1.0 sample copies and their name test removed;
contract 0.6.0 as planned, with a sentence for the binding rule and the field removal's reorder.

## Fix round 1 (first read of the pull request, round 1 of 2; Claude Opus 5.5)
- The field's own row (Medium): the engine's own form saves a custom select field's options in the field's own row,
  not in a property setter (frappe 15.131.0, `customize_form.py` `update_in_custom_field`, read at the pinned commit
  2027-01-01, not run on the bench), and any save of that form copies the options shown into that row. Once the adapter
  has a stamped options write on the field, the own row is judged too: it must hold what our last stamped write found
  there (`optionOwn`, stored with the stamp) or that write's value, at plan, before the write, under the locks and in
  the locking read; else `definition_conflict` with nothing written. Before the first stamped write nothing is judged:
  the options a field was created with are stored only inside a hash, so an order set by hand before then is taken as
  the list (README, Known limits). A form save that only copied our options is not refused, and an older site whose
  writes have no place is not blocked.
- On a rollback the binding check judges the inverse, the part that runs (Medium); plan, preview and apply judge both.
- A stamp stores its field's `creation`; a stamp of an earlier field of that name is no witness (Low).
- A stored outcome that is not an object is skipped (Low).
- A crash between the options write and its stamp: a test pins it (held, the next write of that list refused until the
  stamped list is shown again), and the run book says what a person does (Low).
- `field.set_property` of `/options` with no value (Low): no compiler emits it; on a field whose own row holds no
  options it still removes our setter unjudged (on any other field it writes the empty list through the witness), and
  the README now says so instead of "every write". Refusing it would change a documented path of
  `test_bpl_033_slice2_phantom_steps`, which this pull request does not own.
- Tests for the guards no test noticed: a stamp landing between the first read and the locks, a hand-set list before the
  write (calling `_apply_property_setter` directly, as `field.set_property` with a value does), a place of 0 or less, a
  step where only the subject's id posts (Low).
- Each new check was switched off alone in a copy and turned tests red, except three: the "non-empty inverse" condition
  of the rollback's binding check (the schema refuses an empty or missing inverse first; kept to match how a rollback
  picks the part it runs), the pair compare in the check under the locks (the witness check there also sees an own-row
  change), and the refusal to finish a stamp with no own row (the check always sets it).
- README: the unlocked read on a type the adapter made, with its consequence (Low).
