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

## Review round 3 (Eldon review 6229687077)
Date: 2026-12-08. Head before: `f01fb0c0` (Eldon's review by Claude Fable 5.2, CHANGES_REQUESTED). Fixer: Claude Opus 5.5 (`claude-opus-5-5`), effort xhigh, implementation sub-agent; coordinator: Claude Opus 5.5; advisor: 2 calls (model not stated).

Partner's decisions (2026-12-08), verbatim choice: "In #554 + re-apply dev". As given in the coordinator's task: item 1b, "the ADR-0051 item 3 amendment (child entities plus the request-7 asymmetry) goes in THIS PR"; item 3, "managed roles applied before #554 are handled by re-applying the dev tenants (synthetic data only, no customer tenants before G1) ... no migration".

First: merged `origin/main` (`docs/PLAN.md` conflict only; main's BPL-051 and BPL-079 rows kept, this PR's BPL-068 text kept; owner and status equal on both sides).

Per item:
- 1a (High, DENY-23 bench probe): not done. It needs a live bench (real-bench or SEC-004 run), outside this task; still owed, so BPL-068 stays `doing`.
- 1b (High, ADR-0051 item 3 amendment): written as the "Child entities" bullet of item 3, `docs/decisions/ADR-0051-adapter-role-and-state-namespacing.md:32-39`, between "Field levels" and "Built-in rules kept" (clear of PR #450's hunks). ADR-0051 is Proposed (owner partner), so it is edited, not superseded. Pending Eldon's review.
- 1c (High, request 6): yes. `_upsert_role` (`adapter/frappe_backend.py:1591-1603`) reconciles only the role it upserts, so a role written before this PR keeps its child-type rules and embedding-parent grants until it is upserted again; the next upsert of the same definition zeroes both (test at `tests/test_bpl_068_child_entity_grants.py:267`). Remedy: item 3.
- 2 (Medium, transitive walk): `_embedded_children(f, doctype, meta)` (`frappe_backend.py:1723`) walks nested table fields with a visited set, and a type is never its own child; used for the parent withhold (`:1658-1662`, `:1678`) and the reserved levels (`:1817-1825`). A hidden table field taints the child it holds and every type nested under it (`:1670-1674`). Tests: `:199`, `:208`, `:218`, `:229`.
- 3 (Medium, roles applied before this PR): partner's decision: dev tenants are re-applied after merge (every managed role upserted again; synthetic data only), no migration. Recorded in the ADR-0051 bullet, the BPL-068 row and here. Not run in this session (no tenant access in scope); owed by the partner's lane after merge.
- 4 (Low, `istable` on the simulator): `SimulatedMeta` reads it from the spec (`adapter/simulated_frappe.py:657`), the six line types are table types (`:154-157`), an inserted DocType keeps it (`:333`); `tests/ci_engine_fake.py` no longer overrides it. Test: `:286`.
- 5 (Low, drift-window row): new row BPL-087 (partner, G2, `todo`, Depends BPL-068), worded "detect on read or by a scheduled check".
- 6 (Low, tests): hidden id reaching a table field through `CONTRACT_NATIVE_FIELDS` (`:180`) and through `custom_<id>` (`:190`), each asserted on the second parent; nested tables (`:199`, `:208`, `:218`, `:229`); clearing child-type rules left by the old adapter (`:267`).
- 7 (Low, this log): corrected below.
- 8 (Low, asymmetry): stated in the BPL-068 row and in the ADR bullet ("Asymmetry (accepted until fix A)").
- 9 (Low, missing child type): `role.upsert` is refused with `subject_missing` before any write (`frappe_backend.py:1660-1662`, `:1671-1673`, `:1817-1819`); `role.disable` reserves every level and still clears the role's own rules (`:1820`). Tests: `:245`, `:255`.

Corrections to the entries above (append-only, Eldon's request 5): the module had 13 tests at `5f975efa`, not eight (Files touched and Checks above), and `.github/workflows/tests.yml` does list it (now line 395) in the step with `test_sec_022_bpl_032_roles.py` (the "CI gap" line above is wrong). After this round it has 23 tests. Per the coordinator's live log (cited in the triage), commits `5f975efa` and `f01fb0c0` were made by Claude Sonnet 5.5, not only by Opus 5.5 as the header says.

Checks (scratch venv, Python 3.12, pytest 9.2.0, `PYTHONPATH=apps/engine/change_engine` plus the repo root):
- Triage modules (test_bpl_068, test_sec_022_bpl_032_roles, review followups 2, 4, 5, 6, 7, test_bpl_032_purchasing_mapping, test_erp_012_frappe_adapter): 202 passed.
- Fail on the old head: on a scratch copy with `c9ac7eb6`'s adapter, simulator and fake, the nested grant, nested levels, nested taint, cycle, missing child (both subtests), re-apply and simulator tests fail; the two hidden-id tests and the revocation test pass there (they guard mutations and the revoking path).
- Mutations of the new adapter, each caught by its test: `_hidden_tables` without the contract-native name, without the `custom_` twin, raw id only; no self-exclusion in the walk; refusal on revocation; no nested taint under a hidden table.
- `scripts/check_repo_hygiene.py`, `scripts/check_docs.py`, `scripts/check_plan_independence.py`: pass.

Not done: DENY-23 bench probe (1a); the dev-tenant re-apply (3, after merge); Eldon's review of the amendment text.

Corrections and additions to the round 3 checks (2026-12-08, same session, after the second advisor call):
- The re-apply test fails on the old head only because the old test fake overwrote `istable`, so the old-adapter state was never produced there; the old head already cleared on re-upsert. Its real evidence: with `_upsert_role` planning only the granted types (`sorted(set(grants))`, without `_rule_doctypes`), the re-apply test and `test_adding_a_child_grant_later_zeroes_the_parent_rules_already_written` fail; with the shipped code they pass.
- The CI step for this module as configured in `tests.yml` (`PYTHONPATH=apps/engine/change_engine` only): 195 passed. Every engine test module that uses the simulator (29 modules): 1119 passed, 37 skipped. The other modules that use the backend (`test_bpl_031_review_fixes`, `test_bpl_041_check_ready_refusals`, `test_bpl_043_unmapped_constraint_refusal`, `test_bpl_046_field_length_ddl`, `test_ce_sec_011_review_fixes`, `test_erp_026_pr126_review_fixes`): 90 passed, 15 skipped (they need MariaDB).
- Not checked: on a real site the existence probe runs for every table field of every granted type (the fake has one `items` field per parent); a child type with no table of its own (for example a virtual one) would refuse the whole upsert with `subject_missing`. The `real-bench-tests` CI job on the new head is the check.
