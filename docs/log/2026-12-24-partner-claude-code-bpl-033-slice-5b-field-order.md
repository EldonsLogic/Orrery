# Session log: bpl-033-slice-5b-field-order

Date: 2026-12-24
Author: partner
Tool and model: claude-code / opus-5.5
Plan IDs: BPL-033

## Summary
BPL-033 slice 5 B: the owner adds a field. The engine adapter now writes `field.reorder` (the type's whole field order, one type-level setter) through the guarded property setter writer, so a compiled field add plans, applies, reads back and goes back on the real bench (BPL-027 class, test_16 to test_20 and test_18b). A field order a person set is refused at plan, again under the writer's locks and once more by one locking read in the write's own transaction (also on a type with no setter yet); it is never overwritten. Only fields the adapter placed move, as few as possible, and a hand-made field inserted after one of ours is never torn off it.

## Findings before the change
- Contract: `field.reorder` is in the contract since 0.1 (phase 6, `order` + `previousOrder`); its inverse is a reorder at the same pointer. No contract change.
- Compiler: one appended field compiles to `field.add` + a derived `field.reorder` (ADR-0072), artifact schema 0.3.0 with the adapter's list; the inverse is a reorder then `field.quarantine`. 0.2.0 is refused by the adapter's version list by design (only a sandbox compile without `artifact_schemas` emits it). No compiler change.
- Engine: before this slice the backend refused `field.reorder` (`unsupported_step_kind`). Our custom fields carry no `insert_after`, so the engine sorts them to the top; v1 is not in Blueprint order on the engine until a reorder is written.

## Files touched
- apps/engine/change_engine/change_engine/adapter/frappe_backend.py: `field.reorder` branch, placement rule, drift checks, read-back, stamp check.
- apps/engine/change_engine/change_engine/adapter/engine.py: plan refuses a person's field order (`definition_conflict`).
- apps/engine/change_engine/change_engine/guarded_apply/property_setter_engine.py: internal `execute_field_order_deployment`; the public path stays closed.
- apps/engine/change_engine/change_engine/guarded_apply/rollback_engine.py (slice 5 A's file): import line and one early refusal block for `dep_fo_` deployments (`adapter_rollback_only`).
- apps/engine/change_engine/change_engine/adapter/simulated_frappe.py: the engine's field sort rule, type-level setters.
- tests: new test_bpl_033_slice5b_field_order.py (43 offline tests); test_bpl_027 class test_16 to test_20 and test_18b; three older tests that expected the refusal.
- infra/dev/docker/run_real_bench_ci.py: `BPL027_MINIMUM_TESTS` 19 to 25. .github/workflows/tests.yml: the new test file.
- adapter README and docs/runbooks/adapter-recovery-required.md: the field order notes.

## Checks
- Offline: the new file 43 passed; all 43 fail against the base code (11 on behaviour, 32 on a new name or simulator feature that is missing). 26 one-line breakages of the new checks, each caught by a named test.
- Real bench (fresh site, REQUIRE_BPL027_LIVE=1, image ce-sec-005-a4cf95ce-engine, frappe 15.131.0): run 4 Ran 25 tests, OK, 0 skipped, judge exit 0 (see the bench result below). Run 1 failed test_16 on a test helper error (three engine-native Blueprint fields named as custom fields; the write was right). Run 2 was green on 23 tests; the review before done then found two gaps (no locking read before the first setter existed; a hand-made field next to ours could be moved), fixed with test_18b and test_20 added. Run 3 was green on 25; the last review then found that the placement step could skip past a Blueprint field; fixed with two placement cases, and run 4 proves the shipped files. The type-we-made branch is covered offline only.
- check_docs, scan_secrets, check_repo_hygiene, check_plan_independence, check_engine_app_imports: pass.

## Decisions
- None new. Production enablement of `field.reorder` and the layout-reset case are put to the founders in the PR text.

## Tokens or cost
Not measured.

## Next step
BPL-033 slice 5 C (child tables, relations, attachment, stock report) and slice 5 D (rest of the row).
