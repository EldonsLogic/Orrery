# Session log: sec-021-rq-worker-filter

Date: 2026-12-18
Author: partner
Tool and model: claude-code (Model: Claude Opus 5.5)
Plan IDs: SEC-021

## Summary
SEC-021 slice 2a: an RQ Worker row now shows its running job (`current_job_id`) only when that id is this site's exact `<site>::` id. This closes the last known R-032 leak: before, site `x` read the running job ids of its prefix twin `x.sa`.

## What was built
- Upstream check (pinned frappe v15.131.0, commit 60bcacf2d515f87b31365c9c236740c1d9d938bb; https://raw.githubusercontent.com/frappe/frappe/60bcacf2d515f87b31365c9c236740c1d9d938bb/frappe/core/doctype/rq_worker/rq_worker.py, accessed 2026-12-18): `serialize_worker` line 90 keeps `current_job_id` when it starts with the site name without `::`. Upstream does not already match exactly, so the slice is not just the live check. `serialize_worker` has no other caller at the pin (grep of the commit tarball). The System Health Report reads workers through `frappe.get_all("RQ Worker")`, which runs the controller's `get_list`, so the override covers it as well.
- A correction to the brief. Workers are shared by every site on the bench, so the worker list and count are not per site. Filtering them would empty the list for most tenants and break the System Health Report. Only `current_job_id` is per site, so the override re-checks that value and leaves the list and count as upstream returns them.
- `rq_worker_controller.py`, which is new. `SiteScopedRQWorker(RQWorker)` overrides `load_from_db` and `get_list`. Each one first checks that the site is readable, then calls upstream, then re-checks `current_job_id` with `site_job_ids`, the predicate the RQ Job override uses. The check fails closed. When the site is None, empty, not a string or contains `:`, the read raises `frappe.PermissionError` before upstream runs, whether the worker is busy or idle.
- `hooks.py`: adds `"RQ Worker"` to `override_doctype_class`.
- `test_sec_021_rq_worker_scope.py`, which is new and offline. It stubs the upstream read path, including line 90 exactly, inside `patch.dict(sys.modules)` for each test. The tests cover:
  - a control that shows the stub reproduces the leak;
  - the list and the single read with own, odd-own (`a.sa:::`), twin (`a.sa.sa::`, `a.saX::`, `a.sa2::`) and idle workers;
  - the shorter site against the longer twin's job;
  - upstream paging and count kept;
  - a missing worker staying not-found;
  - fail-closed for five unreadable sites, with the worker busy and idle and no upstream read;
  - the hooks entry;
  - both read paths being overridden.
- `.github/workflows/tests.yml`: the new file is added to the existing "Change engine deploy-path durability" pytest step, so the Unmapped test guard passes.
- `live_sec_004_bench_attacks.py`: new `PrefixTwinWorkerLeak`. T runs a 30-second job (`frappe.utils.background_jobs.test_job`, which exists at the pin). T sees the job on a worker before A's reads and again after them, so a job that ended early is inconclusive rather than a pass. A's list and single read of that worker must not carry the job id. `tearDownClass` waits for the job to end so later job waits do not starve. The module docstring is updated.

## Tests and results
- `PYTHONPATH=apps/engine/change_engine python3 -m pytest .../test_sec_021_rq_worker_scope.py .../test_sec_004_live_helpers.py -q`: 53 passed, 1 failed. The failure is `test_sec_004_live_helpers.py::RqJobSiteScopeTests::test_hooks_route_list_count_and_cleanup_through_the_override`. It uses `assertEqual` on the whole `override_doctype_class` dict, so the new `RQ Worker` entry turns it red. That file is not in this task's owned paths, so it was not edited (see Next step).
- The whole tests.yml step with the new file and its pinned dependencies: 336 passed. The per-test stubs do not leak into the other files.
- The CI form, `python3 -m unittest .../test_sec_004_live_helpers.py`: 45 run, 1 failure, the same one.
- Live: `python3 infra/dev/docker/isolation/run_isolation_suite.py --project sec004-w86p2 --port 18452` (fresh stack from the pinned base image digest, torn down afterwards; its frappe version was not read from the running stack, so it is UNVERIFIED: the pin manifest says 15.131.0): 34 tests run, all OK, including `PrefixTwinWorkerLeak`, with no expected failure and no skip. Its positive controls passed, so T saw its own running job before and after A's reads. The live check was not run with the fix removed; the offline mutation checks cover that.
- `check_docs.py`: 0 errors, 1 old warning in an Eldon log from 2026-12-07. `scan_secrets.py`: 0 hits. `check_repo_hygiene.py`: OK.

## Mutation checks
Each check was run against the new test file, and every file was restored byte-identical (`cmp`):
- Removing the list re-check: 2 tests fail (list and shorter-site).
- Removing the single-read re-check: 4 fail, counting subtests.
- Removing the fail-closed guard: 10 fail, counting subtests.
- Removing the hooks entry: the hook test fails.
- `main` without the controller, with hooks as on main: 18 fail and 1 passes, counting subtests.

## Advisor calls
- Call 1, before writing code, on the approach. It confirmed the reading of upstream line 90, corrected the "filter workers" claim, flagged the ownership conflict in the helpers test, and set the fail-closed order (refuse before upstream) and the live-check controls.
- Call 2 before done (see the result file).

## Decisions
- None. No ADR. ADR-0099 2.2 (fail closed) and the RQ Job predicate are reused as they are.

## Not checked or open
- Workers' bench-wide metadata (pid, queue names, success and failure counts, working time, utilisation) stays visible to every tenant's System Manager. That is shared infrastructure data, not a job id, and is out of this slice's scope. It is flagged for the coordinator and the R-032 owner.
- `test_sec_004_live_helpers.py` needs a one-line change: add `"RQ Worker": "change_engine.rq_worker_controller.SiteScopedRQWorker",` to the expected dict at line 172. The coordinator must extend this task's owned paths, or the PR stays red.

## Next step
SEC-021: the coordinator decides the helpers-test line. Then comes the security review by a different model (RULES 42, tenancy) and Eldon's line-by-line review (Tier 3).

## Fix round (Eldon review 2026-12-18)
Eldon's review of head `b72394cb` (CHANGES_REQUESTED, review by Claude Sonnet 5.5): H1, M1, L1-L5. Coordinator Claude Opus 5.5, advisor Opus 5.5; this fix round by Claude Opus 5.5. Earlier lines above are kept as written; where this section contradicts them, this section holds.

- **H1 (fixed, Eldon's option 1, relayed by the coordinator's brief; not a decision taken here).** ADR-0099 section 4 sets that shared worker data "is withheld from tenants, not scoped" on all three paths, and this slice now does that. `rq_worker_controller.py`: the list returns no rows, the count returns 0, and a by-id read of any worker name raises `frappe.DoesNotExistError`, the same answer as a missing worker, without reading Redis. The fail-closed site check (ADR-0099 2.2) still runs first on all three paths. The System Health Report reads the list with `get_all` and loops over the rows, so with none it reports 0 workers and divides by nothing (`system_health_report.py:165-179` at the pin, https://raw.githubusercontent.com/frappe/frappe/60bcacf2d515f87b31365c9c236740c1d9d938bb/frappe/desk/doctype/system_health_report/system_health_report.py, accessed 2026-12-18). A grep of the apps in a local engine image (frappe 15.131.0) found no other server-side reader of "RQ Worker". The desk list view would show its upstream "No RQ Workers connected" text; the ERP-020 route guard blocks that route anyway. Withdrawn from the lines above: "closes the last known R-032 leak" (Summary; see L4), "a correction to the brief" and "out of this slice's scope" for the worker metadata (What was built, Not checked). Section 4 is met, not narrowed, so there is still no new decision: no ADR, no PLAN or R-032 change.
- **M1 (tests fixed; the CI dispatch is owed).**
  - Live: `PrefixTwinWorkerLeak` now runs both directions, one after the other (T runs a sleeping job and A reads, then A runs one and T reads). The runner's own reads are checked too. On each reader, every list route (v1, v2, `client.get_list`, `reportview.get`, `reportview.get_list`, `client.get_value`) answers no rows. Every count route (v2, `client.get_count`, `reportview.get_count`) answers 0. Every by-id route (v1, v2, `client.get`, `form.load.getdoc`) answers a real busy worker exactly as a missing one. The busy worker is found on the operator side (bench CLI, upstream class), before and after the reads. The route tables are `sec021_worker_list_routes`, `sec021_worker_count_routes` and `sec021_worker_by_id_routes`.
  - Guard-on: new offline `GuardOnTests` in `test_sec_021_rq_worker_scope.py` sends every route of those three tables through the real ERP-020 request hook (`route_guard.enforce_internal_only`), with and without the gateway token. Each gets the fixed plain 404; an allowed route passes as the control. This runs the hook, not a served bench. The served guard-on check of these routes (`test_10` in `test_ce_sec_005_live_http.py`, outside this task's paths) stays owed by name under the SEC-021 combined guard-on run.
  - The `sec-004-live-isolation.yml` dispatch on the final head is the coordinator's to run (no workflow file changed).
- **L1 (fixed).** The "53 passed, 1 failed" and "the PR stays red" lines above are stale: the helpers-test line was added before review, and at `b72394cb` the two offline files gave 54 passed. After this round: see Tests below.
- **L2 (fixed).** The class no longer overrides `setUpClass` or `tearDownClass`. Each test enqueues its job and registers the wait for its end with `addCleanup` right after the enqueue, so the wait runs even when a later step fails.
- **L3 (fixed).** The controller docstring now names each read path and the method it reaches (`client.get_value` through `get_list`), and `get_count` now refuses an unreadable site like the other two.
- **L4 (follow-up, not fixed here).** Upstream `frappe.utils.doctor.any_job_pending` (`doctor.py:84-96` at the pin) still matches a bare `startswith(site)`. The caller Eldon's review found is the bench CLI (operator only); not re-checked here. It is a named open R-032 item; no "last known leak" claim is made.
- **L5 (follow-up, not fixed here).** The fail-closed `frappe.PermissionError` is rendered by upstream, not the fixed plain 404 used for ADR-0016. Eldon's review found no served request that reaches it; not re-checked here.
- Also stale, outside owned paths: the `hooks.py:67` comment still says a row shows its running job by the exact id. A one-line comment fix for whoever owns that file.

### Tests (this round)
- `test_sec_021_rq_worker_scope.py` and `test_sec_004_live_helpers.py` with pytest: 55 passed, 134 subtests passed.
- The tests.yml "deploy-path durability" step that includes the new file, with its pinned dependencies: 337 passed.
- Mutation checks, each caught: the old controller, no `get_count` override, by-id calling upstream, list without the site check, and the route guard allowing RQ Worker.
- Live isolation suite, local throwaway stack (`run_isolation_suite.py --project sec004-c188fix3 --port 18463`), on the final code of this round: 35 tests, OK, no skip or expected failure, stack torn down. Two earlier runs this round: the first was cut by a server restart and gave no result; the second completed with 35 OK, before the `reportview.get_list` route was added.
- `check_repo_hygiene.py`: OK. `check_docs.py`: 0 errors, 1 old warning in an Eldon log from 2026-12-07.
- Advisor calls this round: 2 (one before the approach, one before done). The frappe version in the live stack was not read from it, so it is UNVERIFIED (the pin manifest says 15.131.0).

## Fix round 2 (2026-12-19, coordinator 190, Claude Opus 5.5)
- Item 2 of Eldon's line-by-line at 5c97a22f (review 2026-12-19 11:53Z): the comment above `override_doctype_class` in `hooks.py` now carries his wording: RQ Worker data is withheld from tenants. Comment and log only; no code or test changed. He accepted the other 12 items.
- The live isolation workflow is dispatched again on the new head; its result is recorded on the PR.
