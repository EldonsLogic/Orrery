# Session log: bpl-050-closing

Date: 2027-01-01
Author: partner
Tool and model: claude-code / opus-5.5
Plan IDs: BPL-050

## Summary
Closing pull request of BPL-050 on the partner's side, after #1244 (the compiler derives the option reorder both ways for
a single option removal) and #1263. The engine tests and the phase-0 proofs script read the versioned 0.1.0 sample
names; the bench has the single option removal in the compiler's shape; a removed field with its reorder both ways goes
back to its old place; a bound document type names its component; the run book, the adapter README and ADR-0197 follow the code.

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
- The hand-set choice order follows in the second commit of this pull request.

## Tests
See the pull request.

## Tokens or cost
Unknown.

## Next step
BPL-050: the hand-set choice order (second commit). In Eldon's lane: the three old 0.1.0 sample copies and their name test removed;
contract 0.6.0 as planned, with a sentence for the binding rule and the field removal's reorder.
