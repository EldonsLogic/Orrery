# Session log: bpl-027-bench-recovery

Date: 2026-12-24
Author: partner
Tool and model: claude-code (Claude Opus 5.5)
Plan IDs: BPL-027

## Summary
The BPL-027 bench class gains five real-bench tests (test_09 to test_12, after test_08): a failed apply that recovers, the change the owner sees, a report made by hand, and an update of our own report. Final full class run on a fresh bench site on this machine: 15 tests, 0 skipped, 14 passed, 1 failed (test_12, a real defect, below). Three earlier iterations were red in test_09 and test_11 because of test setup, since fixed (a missing gate approval, a hand column our own DDL gate refused first, the error detail shape). The report update failed the same way in all four class runs and in the drill. Base: branch bpl-033-slice-4 at f5d4c56b (slice 4, not yet merged).

## Bench run
- Commit f5d4c56b plus this branch's two changed files (test file sha256 e97ad9db..., runner sha256 90e21c2d...). Project bpl027c245, image ce-sec-005-a4cf95ce-engine retagged (frappe 15.131.0, erpnext 15.129.2, hrms 15.64.8, change_engine 0.1.0; engine-pins.json unchanged since 33223bd).
- Final class run 2026-12-24 14:06:49 to 14:09:25 (+02:00), site provisioned from 14:01:19, REQUIRE_BPL027_LIVE=1: `Ran 15 tests in 155.625s`, `FAILED (failures=1)`, no skip. Full output kept outside the repo with the coordinator.
- Cleanup: containers, volumes, network and the image tag of bpl027c245 removed by name; scratch copies deleted.

## What is proven on the bench
- test_09: the engine itself refuses step 2. A hand-made Supplier field whose default is not one of its choices makes the engine's own check raise ("Default value for custom_hand_stage must be in the list of options") after the row insert and before the column is added. Step 1 is put back (hidden, column kept), the status is `compensated`, the site is `ready`, the export hash and the engine rows are as before (apart from step 1's hidden field), no second field and no column exist (read from information_schema). Once the hand field is fixed, a new field on the same type applies and rolls back to v1. The clean path is the field writer's verified baseline from slice 1, not slice 4's new property-setter and report path.
- test_09b: the same, with the refusal injected at the engine's insert call (recipe as written).
- test_10: for a compiled second revision (customer.city becomes required), the preview `delta`, the Blueprint diff (services/blueprint/diff, run on its own) and the compiled steps name the same change. After the apply, the rows compared (Custom Field, Property Setter, Report, report roles and Custom DocPerm, ignoring timestamps) differ by exactly one new row (Property Setter Customer-custom_city-reqd = 1). The compiled inverse brings the engine rows back to v1 exactly.
- test_11: a report made by hand under a new Blueprint report id (module Selling, and module Change Engine with no deployment of ours) is refused (`plan_rejected`, protected_subject). The apply ends `compensated`, the site is `ready`, and the hand report is unchanged (every value, `modified` and roles included).

## What failed (finding, test left red)
- test_12: updating an existing report of ours ends `recovery_required`. Slice 4's compare is not the cause: both reads of `modified` are the same `datetime` (shown below). The report write commits; then recording the outcome fails, because `baseline_snapshot.previous_report_data` is the old report's `as_dict()` (datetime values) and `json.dumps` in endpoints.py `_persist_outcome` refuses it. The hold that follows fails the same way. This code was already there before slice 4 (git blame: 3b92d55565, 2026-11-06). The engine then holds the new roles (auditor gone) while the adapter's record still says v1. Offline tests missed it because the simulated engine's report row holds no datetime values: the regression test needs real datetimes in the fake row. BPL-027's earlier runs never updated an existing report, so they never hit it.
- Raw values: as_dict `datetime.datetime(2026, 12, 24, 15, 0, 15, 272039)`; `get_value(..., for_update=True)` `('receivables_aging', datetime.datetime(2026, 12, 24, 15, 0, 15, 272039))`. With zero microseconds, both read `datetime.datetime(2026, 12, 24, 10, 0)` and their str forms are equal. A report that does not exist reads `None`. Applying an update twice: the first, with a zero-microsecond `modified`, got past the compare to the write and then ended recovery_required at finalization. The second was refused at plan (`recovery_required`), so it never reached the compare. REPORT_CHANGED did not appear on the first update. A second update in a row is NOT TESTED.
- Smallest fix (slice 4's files, not built here): in guarded_apply/report_engine.py Step 5, store `"previous_report_data": json.loads(json.dumps(prev_report, default=str)) if prev_report else None`, leaving `prev_report` itself for the compare. Or fix it once for every writer: `json.dumps(outcome, default=str)` in endpoints.py `_persist_outcome`. The fix was not run: rerun test_12 to confirm. Found by reading, not run: workflow_engine.py builds `previous_workflow_data` the same way (line 623), and rollback_engine.py:388 feeds `previous_report_data` back into `apply_report`, old `name` and `modified` included. UNVERIFIED whether that save is then refused as stale.

## Other bench findings
- A compiled second revision that adds a field cannot be applied today. Without a schema list the compiler emits artifact 0.2.0 (a derived `field.reorder`), which the adapter refuses (`unsupported_contract_version`; it speaks 0.1.0 and 0.3.0). With the adapter's own list it emits 0.3.0, and the plan blocks `field.reorder` (`unsupported_step_kind`: the engine backend has no write for it).
- Drill (probe section 3 step 5, run once on its own site, not a test): the engine raised after the second field's row and column were written. The apply ended `applied`, both steps applied, both fields visible with columns. The field writer reconciled from the live schema and found the field present as asked. This is what the bench did once. It is not a claim of automatic recovery for other partial writes.

## Still left out (not the whole trading template)
Child tables, the attachment type, the stock report binding (stock_on_hand) and the unique customer and supplier codes are still taken out of the fixture before apply (`apply_ready`). Arabic labels on new fields are recorded, not written (slice 4 card).

## Files touched
- apps/engine/change_engine/change_engine/tests/test_bpl_027_fixture_real_adapter.py: test_09, 09b, 10, 11, 12 and their helpers (compiled revision, engine rows, information_schema column check).
- infra/dev/docker/run_real_bench_ci.py: BPL027_MINIMUM_TESTS 10 to 15.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
Slice 4 (BPL-033): the report baseline fix above (not run here), then rerun this class to confirm test_12. A `field.reorder` engine write (or a compiler option) before a field can be added by a second revision.
