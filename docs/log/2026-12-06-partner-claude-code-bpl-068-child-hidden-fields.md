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

## DENY-23 bench probe (Eldon review 6229687077, item 1a)
Date: 2026-12-08. Head before: `751f5dde`. Fixer: Claude Opus 5.5 (`claude-opus-5-5`), effort xhigh, implementation sub-agent; coordinator: Claude Opus 5.5; advisor: settings `advisorModel: "opus"` (Claude Opus; the advisor did not name its model), one call before the approach, the second is recorded below.

Basis: the partner's instruction 2026-12-08 to coordinator 102, "Focus for this thread: get #575 and #554 merge-ready"; RULES 53.

First: merged `origin/main` once (`7af2a085`, clean; only another session's log came in).

- 1a (High, DENY-23 read probe): new live module `apps/engine/change_engine/change_engine/tests/test_bpl_068_real_bench.py` (`110b5116`), on the CE-SEC-005 live base (skips offline, fails closed with `CE_SEC_005_REAL_BENCH=1`). Each probe reads one stored Sales Order (rows written with `db_insert`, synthetic) on five surfaces: desk form (`getdoc`), `frappe.client.get`, a list of its lines (`get_list` with `parent_doctype`), Report View child columns (`reportview.execute`) and REST `GET /api/resource/Sales Order/<name>` through the live worker and the route guard. Every negative read has a positive control on the same document and surface, and checks the hidden value appears nowhere in what any surface returned.
  - Engine facts, hand-written rules, no adapter (design note section 6 step 1): a `custom_` child field put on level 1 by a Property Setter is read on all five surfaces by a role reading the parent at levels 0 and 1 (its child-type rule stops at level 0), by no role reading the parent at level 0 only (its child-type rule grants level 1), and a role with child-type rules only is refused on all five; level-0 `qty` is read by every parent reader.
  - Fix B through `FrappeRuntimeBackend` `role.upsert` (step 3): a parent-only grant reads every level-0 child field (the accepted asymmetry) and writes no child rule; a child field moved by a Property Setter onto a granted parent level is read through the parent (the BPL-087 drift window, reproduced) until the next upsert gives that level up; a grant on the parent plus masked `sales_order_line` leaves no rule on Sales Order or Sales Order Item, keeps the unrelated Customer grant, and is refused on all five surfaces; read grants on every reviewed parent type (11) upsert on the real site with no `subject_missing`, and `_embedded_children` equals the test's own walk of the real table fields.
  - Results on a local bench (Compose project `c102-554-b1`, the repo's `docker-compose.dev.yml` pins; MariaDB 11.4 asserted by the base class): the module alone, 9 passed in 26.3 s; on a freshly provisioned site in one invocation with the runner's three CE-SEC-005 modules, 27 passed in 73.2 s, and the site was left with no rule, role, user, field, setter or row from the module; offline, both classes skip.
  - Fail on the old head: with `origin/main`'s change engine package put first on `PYTHONPATH` in the container (pre-fix adapter), the level give-up test and the masked-child test fail and the walk test errors (no `_embedded_children`); the engine-fact tests and the first two fix B tests pass there, as they do not depend on fix B.
  - Findings: no defect, so no code change. Two engine facts are firmer than the design note: `Meta.set_custom_permissions` skips table types, so rules written on a child type are not even loaded (E9); REST `read_doc` applies field levels unconditionally.
  - CI: the real-bench job (`.github/workflows/real-bench.yml:36`) runs `infra/dev/docker/run_real_bench_ci.py`, which names its three modules at `:434-436`; this module is not collected until one line is added there. That path is outside this task's owned paths (the task keeps `infra/` for PR #575's task), so it is not changed here.
- `docs/PLAN.md` BPL-068 row: the bench-proof clause now records the local pass and the missing runner line; the row stays `doing` (Eldon's review of the ADR-0051 amendment; dev-tenant re-apply after merge).

Not done: the runner line (above); the write probe (design note step 2; masked-entity create and write stay gated, RM-018); the dev-tenant re-apply (item 3, after merge); the ADR-0051 child-entities bullet still says bench proof under DENY-23 is owed, and DENY-23 in `docs/architecture/role-and-permission-mapping.md` still reads "Absent" (neither path is in this task).
- Second advisor call (before done, same advisor): no blocker; asked to keep the verbatim run output with the result, tear the bench down, record this call and the exact timing, and refresh the head. Done: at `110b5116` exactly the module alone ran 9 tests in 25.742 s, OK (the 26.3 s above was the run before the last test edits), and the old-adapter run at that content gave the same result (2 failures, 1 error). The bench (`c102-554-b1`, both sites, volumes and image) is torn down. The real-bench CI job on the new head runs only the existing suites; its result was not waited for.

## DENY-23 runner line and wording (follow-up to the DENY-23 bench probe)
Date: 2026-12-08. Head before: `5db2b3b0`. Fixer: Claude Sonnet 5.5 (`claude-sonnet-5-5`), effort high, implementation sub-agent; coordinator: Claude Opus 5.5; advisor: see the last line of this section.

- CI: `infra/dev/docker/run_real_bench_ci.py:437` adds `change_engine.tests.test_bpl_068_real_bench` to the one `unittest` invocation the real-bench job runs (`.github/workflows/real-bench.yml:36`, step "Stand up pinned bench; run CE-SEC-005 integration tests and the ERP-014/ERP-015 live valuation layers"), with the same `-e` set (`ENGINE_INTERNAL_TOKEN`, `CE_SEC_005_REAL_BENCH=1`, `CE_SEC_005_SITE`, `ENGINE_PORT=8000`) the module needs. The local combined run (27 tests, 73.2 s, above) is well inside `SEC005_TEST_TIMEOUT` (300 s). No runner offline test asserts the exact module list (`test_ce_sec_005_real_bench_ci.py:150` checks only that two modules are present), so none changed.
- `docs/decisions/ADR-0051-adapter-role-and-state-namespacing.md:32` (child entities bullet): "bench proof under DENY-23 still owed" now says the DENY-23 read side is proven on a real bench by `apps/engine/change_engine/change_engine/tests/test_bpl_068_real_bench.py`, with the write probe and DENY-38 still open.
- `docs/architecture/role-and-permission-mapping.md:134` (DENY-23): the "Expected" column keeps "Absent", since it is the expected result (the hidden field is absent), not a missing test; the row now adds that the read side is covered on a real bench by the same module.
- Checks: every runner offline test under `infra/dev/docker/tests/` (126 run, 10 skipped, 0 failures); the new module offline (both classes skip); `scripts/check_repo_hygiene.py`, `scripts/check_docs.py` and the pre-commit hooks on commit. Not checked: the real-bench job itself on the new head (it runs on push; its result was not waited for).
- Advisor: one call, before done, with the work committed (`b2f41a95`); settings `advisorModel: "opus"` (Claude Opus; the advisor did not name its model). No blocker; it agreed that keeping "Absent" is right and asked for this line, a lane check (`infra/` is the partner's lane in `scripts/lanes.json`) and a push without force. Left as is: `docs/architecture/role-and-permission-mapping.md:61` still calls child-field levels across parent forms and reports UNVERIFIED until DENY-23 and DENY-38 pass (now half stale; outside this task).

## 2026-12-08: CI mapping for the DENY-23 real-bench test (coordinator 102)
- python-tests failed on 15cefb66 with "Unmapped test: .../tests/test_bpl_068_real_bench.py" (tests.yml guard at :102). Fix: `.github/workflows/tests.yml` lists the file under the live-only suites that run in real-bench.yml (next to test_cmp_005_hijri_real_bench.py). Local check: the guard's `grep -Fq` now finds the path. Author: coordinator Claude Opus 5.5 (one-line wiring, no logic), advisor Opus 5.5 not called for this line.
