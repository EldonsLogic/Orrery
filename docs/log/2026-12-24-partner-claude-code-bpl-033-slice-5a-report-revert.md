# Session log: bpl-033-slice-5a-report-revert

Date: 2026-12-24
Author: partner
Tool and model: claude-code / opus-5.5
Plan IDs: BPL-033

## Summary
BPL-033 slice 5 A: our update of an existing report can now be taken back through the revert endpoint (`revert_configuration_change`). Before, that revert was always held: it wrote the stored old row with its older `modified`, which the engine refuses as stale after our own write (frappe 15.131.0, `frappe/model/document.py` 717 and 1014-1022), and its reader rows kept the names of rows our write had deleted, which the engine updates by name and silently skips (593-623, 2370-2395). Now the old row is written without those, each report deployment stores the row it wrote, and the revert refuses a report changed since (Eldon's ask on #953). One bench run on a fresh site: 19 tests, OK, 0 skipped. Built by one builder session, no subagents, no git writes.

## Files touched
- apps/engine/change_engine/change_engine/guarded_apply/report_engine.py: `restorable_report`, `report_fingerprint`, `ReportChangedSinceCheck`; the APPLIED outcome stores `written_report`; Step 5's fallback read no longer swallows a failed read.
- apps/engine/change_engine/change_engine/guarded_apply/rollback_engine.py: before the hold, a report restore is refused when the report changed since our write or went away (`report_changed`) or the record has no stamp (`report_unverifiable`); the restore passes the stamp to the write; the hold keeps `written_report`.
- apps/engine/change_engine/change_engine/api/endpoints.py: `get_report` raises on a failed read; `apply_report` writes a restorable copy, returns the row read again in the same transaction, and with `expected` writes only over the checked row under a row lock (never inserts).
- apps/engine/change_engine/change_engine/adapter/frappe_backend.py: the backend's `get_report` answers a failed base read as a side-effect-free `engine_unavailable` (slice 4's extra exists check kept).
- apps/engine/change_engine/change_engine/tests/test_bpl_033_slice5a_report_revert.py (new, 21 tests) and its line in .github/workflows/tests.yml.
- apps/engine/change_engine/change_engine/tests/test_bpl_027_fixture_real_adapter.py: bench tests 13 to 15; #977 round 1 Low items 1 to 4.
- Three older test fakes (test_ce_sec_008_deploy_path_durability.py, test_ce_sec_011_review_fixes.py, test_ce_sec_016_revert_hardening.py) answer the read after the write.
- infra/dev/docker/run_real_bench_ci.py: BPL027_MINIMUM_TESTS 16 to 19.
- apps/engine/change_engine/change_engine/adapter/README.md, docs/runbooks/adapter-recovery-required.md.

## Correction to the BPL-027 bench recovery log (#977 round 1, Low 5)
In docs/log/2026-12-24-partner-claude-code-bpl-027-bench-recovery.md, the Summary paragraph ("Final ... 1 failed", "Base f5d4c56b") and the heading "What failed (finding, test left red)" describe the first run only. Its second-run section supersedes them: 16 tests, OK, 0 skipped. Also (#977 round 1, Low 1 and 4), on the same log's wording: the preview `delta`, the Blueprint diff and the compiled steps of test_10 are not independent of each other, and "run on its own" is dropped; the independent proof is the engine rows and `reqd == 1`. test_09b is not "the same" as test_09: it raises at `get_doc` before the Custom Field row exists, so the guarded writer's row rollback is not exercised there, and no later apply runs on that type. That log is not edited (logs are append-only).

## Decisions
- "Changed since our write" compares content (`report_fingerprint`: without times, owner, row names, places and order), not `modified`: after two updates and the revert of the newer one, `modified` differs while the content is what the older one wrote.
- A deployment recorded before this slice has no stamp; its restore is refused (`report_unverifiable`), never unchecked.
- The revert of a new report still only disables it, unchecked (unchanged).
- A change that lands between the hold and the write's row lock leaves the deployment held (only a finished revert replaces a hold, CE-SEC-016). The locked read takes the report and its reader rows with the lock (frappe document.py 292, 317-324), so a person's save that changes only readers is seen there.
- Limits: the old failure was reproduced offline on a fake that copies the engine rules, not on the bench; bench tests 13 to 15 call the endpoint in the site's process as Administrator, not over HTTP; deployments recorded before this slice cannot be reverted through the endpoint (`report_unverifiable`), a new forward change is the way out.

## Tests
- Offline: the 23 test files that use report deploy, revert or report steps, or import the three edited fakes (the new file among them): 606 passed, 62 skipped (bench only). infra/dev/docker/tests/test_erp_031_real_bench_valuation.py: 31 passed. Of the new file's first 20 tests, 13 failed against the old write and revert (only the fingerprint helper added); the 21st (the backend wrapper) came later and is proven by breakage 17.
- 17 one-line breaks in a scratch copy: 16 caught by named tests; the 17th (dropping a defensive deep copy) is no defect (the rows are rebuilt anyway). Copy deleted.
- Bench: Ran 19 tests in 174.245s, OK, 0 skipped (log kept outside the repo).
- check_docs 0 errors (1 old warning), scan_secrets 0, hygiene, plan independence, engine app imports OK.

## Tokens or cost
Unknown.

## Next step
BPL-033 slice B (owner's field add: `field.reorder` and contract 0.2.0), then C (child tables, attachment, stock report), then D (the rest of the row).

## Fix round 1 (#979 round 1 review), appended
Same session file, a later builder session (Claude Opus 5.5). The review found four Medium and four Low points; none held the merge.
- M1 and its class: before the hold, every link of the old version must still exist on the engine (`missing_report_links`, read from the engine's meta of Report and its child tables, custom fields included: at frappe 15.131.0 ref_doctype, module, letter_head, roles.role and doctype_to_sync.doc_type, all checked by the save's `_validate_links`, document.py:1121-1134). A gone reader role is refused with `report_role_missing`, any other gone link with `report_link_missing`; nothing written, no hold. A failed read refuses (`engine_unavailable`, nothing written). These fields cannot fail this way: reference_report is plain text, Report Filter and Report Column have no links, and the cancelled-link check applies only to submittable records (Report is not). An empty link in a child row is refused too (stricter than the engine). Not a link, not fixed: an old version that was a Query or Script Report would need the caller to hold Script Manager at the save (report.py validate), so a revert by a caller without it would end held (by reading, not run).
- M2: the revert is also refused while a later deployment of the same report is still APPLIED (`report_newer_deployment`, `later_report_deployments`: any id, any record type, the same or a later `created_at`), also when that one wrote the same content (V1, V2, V3, V2 again).
- M3 (open question for Eldon, not decided): the endpoint revert leaves the adapter's own record on the change. The README now says the owner's export can be wrong until the adapter's rollback of the same revision runs; what the next forward apply does after an endpoint revert has not been traced.
- M4: the report's Custom Role readers are part of the stamp and of both checks (`get_report_state`, `custom_role_readers`); the row lock covers the report and its reader rows, the Custom Role is read again but not locked; the revert never writes a Custom Role, and while one exists it still decides who reads.
- L1: an end-to-end test of a person's save between the check and the row lock (held, their report kept, second revert `DEPLOYMENT_ON_HOLD`), and the runbook entry for that hold. L2: tests for the stamp kept in a live record's hold, the in-memory locked check, and the row read back (not the row sent). L3: only reader rows are compared in any order; columns and filters count in their order; the docstring says what is left out, and an engine upgrade's new field reads as a change. L4: each refusal before the hold logs one fixed line (deployment, code, record type), with no audit row, like the other refusals before the hold; the runbook says the old failure was shown offline only.
- Tests: the new file has 41 tests; the report-related offline set 2185 passed, 51 skipped (bench only); runner tests 31 passed. 40 one-line breakages in a scratch copy, all caught by named tests: 23 in the first pass (4 of them on the role check since replaced), then 17 on the link check. Bench: two runs on fresh sites, both Ran 19 tests, OK, 0 skipped: project bpl033c254f (before the link check) and bpl033c254g (final engine code); test 14 also proves `report_newer_deployment` on the real engine.
- Not covered: a role deleted or a Custom Role added on the bench (offline only); a gone letter head, module or record type is tested offline only (the bench runs the all-present path).
