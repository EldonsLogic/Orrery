# Session log: bpl-068-child-hidden-fields

Date: 2026-12-06
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (`claude-opus-5-5`), implementation sub-agent of the partner's coordinator
Plan IDs: BPL-068

## Summary
Implemented fix B for child-entity hidden fields (partner's choice, 2026-12-06: "Proceed with the recommendations", that is "B now, A later") in the engine adapter, with offline tests on the simulated engine; bench proof is UNVERIFIED and the ADR-0051 item 3 amendment is drafted outside the repo for both founders.

## Files touched
- `apps/engine/change_engine/change_engine/adapter/frappe_backend.py`: `_role_grants` taints a child type (a grant on a table type, or a hidden field whose representation is a table field) and withholds the role's grant on the child and on every granted type that embeds it, parent read included; new helpers `_embedded_children` and `_hidden_tables`; `_plan_rules(P)` adds every non-zero field level of each embedded child to `reserved`.
- `apps/engine/change_engine/change_engine/tests/ci_engine_fake.py`: the six mapped child types are table types (`istable`), each embedded in its parent through an `items` table field; `add_field` takes `fieldtype` and `options`; `child_fields_read_through` is an independent reading of the engine rule (a child row is judged on the parent's rules and levels).
- `apps/engine/change_engine/change_engine/tests/test_bpl_068_child_entity_grants.py`: eight tests with a child shared by two parents (including revocation of parent rules already written); all eight fail on origin/main's adapter (assertion failures) and pass after.
- `docs/PLAN.md`: BPL-068 row set to `doing` (partner) with a status note.

## Delegated tasks
- None (this session is itself the delegated implementation task).

## Decisions
- Fix B as chosen by the partner (design note outside the repo). Read literally: any grant on a table type withholds the embedding parents, masked or not (a child grant narrower than the parent cannot be enforced while the parent grants write). This is coarse; flagged for the founders.
- Withholding is silent, the same as ADR-0051 item 3's unresolved hidden field: no plan-visible reason exists for any withheld grant, and adding one needs `adapter/engine.py` and `adapter/mapping.py` (outside this task's paths). Recorded as a gap, not done.
- Not edited: ADR-0051 (amendment PR #450 is open on it). The item 3 amendment text is drafted in the coordinator's result file for both founders.

## Checks
- Offline: the new module (8 passed, run from the repo root with `PYTHONPATH=apps/engine/change_engine` as CI does) and every module that uses the simulated engine (14 modules: 282 passed, 10 skipped, 1654 subtests passed; `test_sec_022_review_followups_4` needs the repo root on `PYTHONPATH`).
- CI gap: `.github/workflows/tests.yml` runs engine test modules by name and lists neither this module nor `test_sec_022_bpl_032_roles.py`; adding them needs a workflow edit (outside this task's paths).
- Real engine levels: in the local image (frappe 15.126.0, read 2026-12-06), no shipped child type embedded by Customer, Item, Sales Order, Sales Invoice, Delivery Note, Purchase Order/Receipt/Invoice, Supplier, Item Price or Price List has a field above level 0, so the new reserved levels change nothing on a fresh site (custom fields and property setters on a live site not checked).
- Bench: UNVERIFIED. The only harness (`infra/dev/docker/docker-compose.dev.yml` with the BPL-027 override) needs named volumes, a read-write bind mount of the engine app and a full site install, which the task's no-writes-outside-a-throwaway-container rule excludes.

## Tokens or cost
Unknown.

## Next step
- BPL-068: bench read probe (DENY-23, design note section 6 steps 1 and 3) on a throwaway bench; both founders agree the ADR-0051 item 3 amendment after PR #450 settles; then fix A (joint parent/child layout) with BPL-032.
- Cross-model review of this branch (a non-Claude model).
