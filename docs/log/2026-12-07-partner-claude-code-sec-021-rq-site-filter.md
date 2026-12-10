# Session log: sec-021-rq-site-filter

Date: 2026-12-07
Author: partner
Tool and model: claude-code (implementation: Claude Opus 5.5; packaging and checks: Claude Sonnet 5.5)
Plan IDs: SEC-021

## Summary
SEC-021 slice 1: the change engine app now scopes the background-job (RQ Job) list, count and failed-job cleanup to the exact `<site>::` job-id prefix, closing the R-032 prefix-twin leak (`x` vs `x.sa`, `acme` vs `acme2`) without editing upstream code. The SEC-004 `expectedFailure` marker on the prefix-twin test is removed. The SEC-021 row stays open (see Next step).

## Files touched
- `apps/engine/change_engine/change_engine/rq_job_scope.py` (new, standard library only): `site_job_ids(job_ids, site)` keeps only ids starting with the exact `<site>::`; fails closed on a missing, empty, non-string or `::`-containing site and on non-string ids.
- `apps/engine/change_engine/change_engine/rq_job_controller.py` (new): `SiteScopedRQJob(RQJob)` overrides `get_matching_job_ids`, `get_list` (rechecks every fetched id) and `get_count`; `remove_failed_jobs` keeps the System Manager check and batches of 100 but deletes only this site's exact ids.
- `apps/engine/change_engine/change_engine/hooks.py`: `override_doctype_class` for "RQ Job" and `override_whitelisted_methods` for upstream `remove_failed_jobs`.
- `.../tests/test_sec_004_live_helpers.py`: `RqJobSiteScopeTests` (both directions, dotted twin, fail-closed cases, hooks and controller shape read with ast).
- `.../tests/test_ce_sec_005_real_bench.py`: `TestSec021RqJobSiteScope` (planted failed jobs with crafted ids; list, matching ids, count, single read and cleanup are exact in both directions).
- `.../tests/test_ce_sec_005_live_http.py`: `test_10_background_job_routes_are_not_served_through_the_guard` (12 background-job routes answer 404 through the ERP-020 guard, with and without the internal token; positive control on an allowlisted route). Regression lock: it was never red.
- `.../tests/live_sec_004_bench_attacks.py`: `expectedFailure` removed from `test_prefix_twin_jobs_invisible_to_a`; `PrefixTwinJobLeak` now plants markers on both A and T with list positive controls on both, scans every bucket for both sites, and adds `test_a_jobs_invisible_to_prefix_twin` and `test_prefix_twin_job_by_id_refused_both_ways`; module docstring updated.

## Tests run
- Offline (uv venv with the tests.yml engine dependencies, pytest): test_sec_004_live_helpers 16 passed; test_erp_020_route_guard 39; test_ce_sec_003_security 30; test_erp_009_record_events 25; test_cmp_005_hijri_dates 28 passed, 1 skipped; test_erp_007_bilingual_tax_invoice 23 passed, 1 skipped; test_erp_016_branded_templates 179.
- Live SEC-004 three-site suite, local Docker (`CI_REQUIRE_LIVE_SEC004=1 run_isolation_suite.py --project sec004-sec021 --port 18421`): `Ran 28 tests ... OK`, no expected failures (was 25 tests, expected failures=1).
- Real-bench CI runner, local (`run_real_bench_ci.py --compose-project ce-sec-005-sec021`): CE-SEC-005 step 21 tests OK (includes the 4 SEC-021 tests and live_http test_10); ERP-014 7 OK; ERP-015 10 OK.
- Other modules that reference the edited files: test_ce_sec_005_real_bench_ci 10, test_sec_004_live_isolation 5, test_inf_015_redis_hardening 16, test_inf_015_redis_auth 18, evals test_redteam 217 passed and 22 pre-existing xfailed, test_sec_004_cross_tenant_isolation 5, test_ce_sec_007_live_suite_opt_in 2.
- `python3 -m compileall apps/engine` ok; `python3 scripts/check_repo_hygiene.py` OK.
- The live three-site suite runs in CI only on schedule or workflow_dispatch (`sec-004-live-isolation.yml`); a dispatch on this branch is owed as CI evidence.

## Decisions
- None taken. Open: whether this tenancy change needs its own ADR under RULES 42 (no accepted or proposed ADR covers the override; ADR-0006 covers site-per-tenant only). Draft open-question entry is with the coordinator (not added to the repo here).
- Review tier: Tier 3 (tenancy, ADR-0035), so a cross-vendor security review and human line-by-line review apply.

## Findings and open items
- High, fixed here, not previously in R-032: upstream `remove_failed_jobs` deletes the failed jobs of prefix-twin sites (from code reading, not reproduced against unpatched upstream).
- Medium, not fixed: upstream `rq_worker.py` about line 90 (RQ Worker doctype) has the same `startswith(site)` bug, showing a twin site's current job id; the ERP-020 guard blocks the route today. Follow-up slice under SEC-021.
- Low, not fixed: `truncate_failed_registry` caps the failed registry bench-wide, so one tenant's failures can evict another's oldest failed jobs.
- The override applies only on sites with change_engine installed (all ERP-003 tenant sites).
- `test_failed_job_cleanup_deletes_only_this_sites_jobs` deletes the bench site's own failed jobs; run it only on throwaway benches.

## Tokens or cost
Unknown.

## Next step
- SEC-021 stays open: gateway route blocking (PLT-024); canonical hostname validation (PLT-003, blocked on Q-832); a full three-site run with the ERP-020 guard on (needs infra/dev/docker/isolation changes); the RQ Worker follow-up; the builtin `PermissionError` to HTTP 500 item from the SEC-004 log.
- Coordinator: update docs/risks.md R-032 (add the remove_failed_jobs variant and mitigation status) and the SEC-021 plan row.

## 2026-12-07: round-1 security review fixes (Claude Opus 5.5)
Review: Codex gpt-6.2-sol (high) at head `4b2f72d9`, verdict CHANGES (one Medium, one Low).
- **Medium, fixed (alternate dispatch reaches the unscoped upstream cleanup).** The upload callbacks (`upload_file` on v1 and v2, legacy `uploadfile`) call the `method` form value without resolving `override_whitelisted_methods`. Found while fixing it: upstream test modules import the upstream cleanup by name, so `/api/method/frappe.tests.test_background_jobs.remove_failed_jobs` and `frappe.core.doctype.rq_job.test_rq_job.remove_failed_jobs` (the same applies on v2 and through a `cmd` form value) reached the unscoped function even on the RPC route. Reproduced on the raw SEC-004 bench at `4b2f72d9`: A's Administrator deleted T's (`x.sa`) failed job through `upload_file` and through each alias. Fix: a second `before_request` hook, `rq_job_controller.refuse_override_bypass`, registered after the ERP-020 guard, so the SEC-004 harness (which drops only the guard) keeps it. It refuses with PermissionError (403) any request whose dispatch names (the `/method/` path parts, `cmd`, `method`) end in an overridden function's name, unless the name is our replacement or the exact upstream path on RPC dispatch. Pure check: `rq_job_scope.bypasses_override` (standard library). Narrowing: `/api/v2/method/RQ Job/remove_failed_jobs` is now refused; the v1, v2 and `cmd` routes with the exact upstream path still clean this site's jobs.
- **Low, fixed (by-id existence disclosure).** `SiteScopedRQJob.load_from_db` now rejects an id without this site's exact `<site>::` prefix before Redis is read. Foreign and missing ids raise the same bare `DoesNotExistError` from one place, with no chained exception, so GET and DELETE answer 404 with the same body. Delete, stop and cancel load through it.
- **Tests.** Offline: `RqJobSiteScopeTests` adds hook order and load shape checks, and new `OverrideBypassTests` covers the supported routes, the upload callbacks, the aliases and non-string values. Real bench: `test_single_read_is_exact` now expects `DoesNotExistError` and checks that a foreign id's refusal equals a missing id's (class, args, cause, context); it previously expected PermissionError. New `test_override_bypass_refused_in_process`. Guard-on HTTP `test_10` adds the upload callbacks and the aliases (404 through the guard). Live SEC-004: `test_prefix_twin_job_by_id_refused_both_ways` now requires 404 and identical status and body for an existing foreign id and for missing ids (foreign and own prefix), on GET and DELETE, and checks that the refused DELETE left the owner's job. New `test_failed_job_cleanup_spares_prefix_twin_on_every_route`: it plants a real failed job on T, attacks through 8 routes as A and checks T's job and its failed-registry entry after each one. It then plants a failed job on A for each of the 3 supported routes and checks A's job is gone and T's is kept.
- **Evidence (local Docker).** Live SEC-004 at `4b2f72d9` code with the new tests: FAIL (T's failed job deleted through `/api/method/upload_file`; by-id 403 vs 404 on GET and DELETE, both ways). Each alias route also deleted T's job when run alone. With the fix: `Ran 29 tests ... OK` twice (fresh bench and the same bench after a restart), no skips. Real-bench runner: CE-SEC-005 22 OK, ERP-014 7 OK, ERP-015 10 OK. Offline: test_sec_004_live_helpers 22; with test_erp_020_route_guard, test_ce_sec_005_real_bench and test_ce_sec_005_live_http, 61 passed and 22 skipped (the offline bench skip); infra test_ce_sec_005_real_bench_ci and test_sec_004_live_isolation 15 passed.
- **Not fixed, noted.** If server scripts were enabled (off by default and not enabled here), a System Manager script could call an alias through `frappe.call`, which runs outside the request this hook checks. PLAUSIBLE from code reading, not run: a System Manager may create a Scheduled Job Type whose `method` is the upstream cleanup and trigger it with `execute_event`. The worker then runs it with no whitelist check or override. It needs a different mechanism and is left to the coordinator. The RQ Worker and failed-registry cap stay in the next SEC-021 slice.

## 2026-12-07: rounds 2-4 (summary appended in round 5; Eldon item 26)
Corrections to the round-1 text above (lines 12 and 48 stay as written; the log is append-only):
- The bypass refusal is no longer a PermissionError (403). Since round 2 it is the route guard's fixed plain 404 "Not Found" (`text/plain`), with the detail in the internal log only (ADR-0016).
- The site predicate refuses a site containing any `:`, not only `::` (round 2, ADR-0099 2.2).
- Round 2 (`f2696c2a`, Claude Opus 5.5; 1 of 2 advisor calls, the before-done call failed on overload) answered the Codex gpt-6.2-sol fix-check at `967db11d`:
  - the single-colon refusal and the plain 404 above;
  - route tables shared by the guard-off live tests and the guard-on `test_10`;
  - cleanup tested in both directions;
  - the suite docstring now names the open RQ Worker leak.
  - SEC-004 run 47794191628: 29 offline and 32 live tests OK.
- Round 3 (`53310d99`, Claude Opus 5.5, 2 advisor calls): sibling tables for v2 copy, `reportview.get` and `reportview.get_list`; the owner's stop control requires exactly 200 with no exception. SEC-004 run 47799287005: 29 offline and 32 live tests OK. Fix-check by Gemini 4 Neon: APPROVE.
- Round 4 (`e4c1965f`, Claude Opus 5.5, 1 advisor call): offline pins for the sibling tables and `list_rows` unit tests (32 offline tests). Fix-check by Gemini 4 Neon: APPROVE.
- Partner decisions recorded on the PR on 2026-12-07 (comment 7477945264): Q2, #575 merges after #579 (met: #579 merged 2026-12-07); Q3, a public upstream report after #575 merges; Q8, the Scheduled Job Type route goes to the next slice. Q8 is superseded in round 5 (below).
- Correction to the last round-1 bullet above: the Scheduled Job Type route is no longer "PLAUSIBLE ... left to the coordinator". Eldon confirmed it (item 27), and round 5 fixes it here.

## 2026-12-08: round 5, Eldon's line-by-line review 6220411292 at `e4c1965f`
Partner decision, 2026-12-08, verbatim, on item 27: "Fix it in #575". It supersedes the partner's Q8 deferral of 2026-12-07.
- **Item 27, fixed (`1fdc9068`).**
  - `rq_job_controller.refuse_override_bypass_job` is a `before_job` hook (`hooks.py`). It refuses a job whose method, or whose `job_type` (Scheduled Job Type) or `function` (`frappe.enqueue` from a template or script) kwarg, names an overridden upstream function by its last part.
  - The rule is `rq_job_scope.job_bypasses_override`, which is `bypasses_override` applied as a non-RPC name. Jobs never apply the override, so the exact upstream path is refused too; only the replacement passes.
  - `refuse_overridden_scheduled_job` is a Scheduled Job Type `validate` hook. It refuses the same names on insert and on save, with the route guard's plain 404, because with the guard off it can be an HTTP answer.
  - No `scheduler_events` entry in frappe, erpnext or hrms names `remove_failed_jobs` (checked in the pinned image), so migrate is unaffected.
  - Tests, offline: `JobOverrideBypassTests` and `JobAndScheduledJobHookTests`.
  - Tests, real bench: `test_jobs_naming_the_upstream_cleanup_are_refused_before_they_run` runs jobs through upstream `execute_job` as the worker does. `test_forced_run_of_a_saved_upstream_row_spares_the_twins` inserts a row past validate, forces it with `execute_event` and runs the queued job; every planted failed job survives, and a forced replacement row deletes only this site's job. `test_scheduled_job_type_naming_the_upstream_cleanup_is_refused_on_save` covers the save refusal.
  - All of these tests fail on `e4c1965f`. There the forced run executes the upstream cleanup and the hooks are absent.
- **New 2, fixed (`1fdc9068`).** Every refusal logs through `_log_refusal`, which writes `rq_job_scope.log_value`: `repr` cut to 200 characters per value, never raising. Tests: offline `LogValueTests`, plus the ast check that no refusal calls the logger directly; real bench `test_bypass_refusal_logs_each_value_cut_to_200_characters`.
- **Item 10, fixed (`05d2ce8c`).**
  - `sec021_more_by_id_routes` adds these routes, which the guard-off by-id test and the guard-on `test_10` both use:
    - `frappe.desk.form.load.getdoc`;
    - v1 `run_doc_method` (by dt/dn, by `docs`, and by `docs` with `__islocal`);
    - v2 `/method/run_doc_method` (`document`) and v2 `/document/RQ Job/<id>/method/add_comment`;
    - v1 GET and POST `run_method`;
    - v1 PUT and v2 PATCH.
  - `add_comment` is an inherited whitelisted method; `stop_job` is not whitelisted.
  - A foreign id gets exactly a missing id's answer: 404, except 200 `[]` from `getdoc` and 403 from the `__islocal` form.
  - The comparison ignores the random `__frappe_exc_id` the engine adds to a raised message (`stable_answer`; offline `StableAnswerTests`).
  - The owner's answers were pinned from a local raw-bench run (`SEC021_OWNER_ANSWER`), and the owner's job stays readable after each call.
  - These are regression locks: every listed path already loads through `SiteScopedRQJob.load_from_db` at `e4c1965f`.
- **New 1, confirmed reachable; not fixed in this PR (stopped and reported).**
  - On a local raw SEC-004 bench (guard off), A's Administrator stored an Email Template and rendered it through the whitelisted `frappe.email.doctype.email_template.email_template.get_email_template`. Each of these deleted T's (`x.sa`) failed job:
    - `{{ frappe.call('frappe.tests.test_background_jobs.remove_failed_jobs') }}`;
    - `{{ frappe.call('frappe.handler.upload_file', method='frappe.core.doctype.rq_job.rq_job.remove_failed_jobs') }}`, which needs no alias.
  - The exact upstream path through `frappe.call` went through the override, and T's job was kept.
  - With `"disable_render_safe_exec": 0` set on the same bench, templates get the restricted render globals and there is no `frappe.call`. All three renders failed ("module has no attribute 'call'"), and T's jobs survived.
  - The fix Eldon named is that key in the common site config that `infra/dev/docker/entrypoint.sh` writes. That path is outside this round's allowed paths, so it waits for the coordinator. The change is bench-wide, so the print-format render tests (ERP-007, ERP-016) need a rerun with it.
  - The async form, `frappe.enqueue` in a template (`function` kwarg), is already refused by the item 27 hook (real-bench test above).
  - By reading only, not run: no route on the ERP-020 allowlist renders stored template text.
- **Item 26, fixed:** the section above and this one.
- Not blocking, unchanged: `remove_failed_jobs` stays GET-callable as upstream; the unused `UPSTREAM_REMOVE_FAILED_JOBS` constant stays.

### Per-operation dispatch paths (ADR-0099 3.3; Eldon item 10)
Tests: "off" is `live_sec_004_bench_attacks.py` (raw bench, guard off, both directions); "on" is `test_ce_sec_005_live_http.py::test_10` (guard on, plain 404); "bench" is `test_ce_sec_005_real_bench.py::TestSec021RqJobSiteScope` (in-process).

| Operation | Paths | Tests |
|---|---|---|
| List | v1 `/api/resource/RQ Job`; v2 `/api/v2/document/RQ Job`; `frappe.client.get_list`; `frappe.desk.reportview.get` and `get_list` | off `test_prefix_twin_list_and_count_on_every_route_both_ways` and the bucket scans; on `test_10`; bench `test_list_and_count_show_only_exact_site_ids_both_ways` |
| Count | v2 `/api/v2/doctype/RQ Job/count`; `frappe.client.get_count`; `frappe.desk.reportview.get_count` | the same three tests |
| Read by id | v1 and v2 GET; `frappe.client.get`; v2 `/copy`; `frappe.desk.form.load.getdoc` | off `test_prefix_twin_job_by_id_on_every_route_both_ways`; on `test_10`; bench `test_single_read_is_exact` |
| Delete, stop | v1 and v2 DELETE; v1 and v2 `rq_job.stop_job` | the same by-id tests |
| Doc method on a loaded job | v1 `run_doc_method` dt/dn; v2 `/document/RQ Job/<id>/method/<m>`; v1 GET and POST `run_method`. `cancel`, `delete` and `stop_job` are not whitelisted on RQ Job; `add_comment`, `submit` and `rename` are inherited and whitelisted. | off and on, by-id table |
| Doc method on a dict-built document | v1 `run_doc_method` `docs`; v2 `/method/run_doc_method` `document`. Without `__islocal`, `check_if_latest` loads the job through `load_from_db` (foreign id: 404). With `__islocal`, nothing loads. Every RQ Job operation that touches the job (`delete`, `stop_job`, `cancel`) reads `self.job`, and `_job_obj` is set only in `load_from_db`, so a dict-built document cannot act on any job. The whitelisted `add_comment`, `submit` and `rename` never read `self.job` (by reading). | off and on, by-id table |
| Update | v1 PUT; v2 PATCH. The loader runs first; `db_update` is a no-op on RQ Job. | off and on, by-id table |
| Failed-job cleanup, served | `/api/method/<upstream path>` (v1 and v2) and `cmd`, resolved to the override | off `cleanup_spares_other_site` (both directions); bench `test_failed_job_cleanup_deletes_only_this_sites_jobs` |
| Failed-job cleanup, refused before dispatch | upload callbacks (v1 and v2 `upload_file`, `uploadfile`); the two aliases on v1, v2 and `cmd`; v2 `/method/RQ Job/remove_failed_jobs` | off `cleanup_spares_other_site` (plain 404, twin kept); on `test_10`; offline `OverrideBypassTests`; bench `test_override_bypass_refused_in_process` |
| Cleanup in-process, background job (item 27) | job method, Scheduled Job Type `job_type`, `frappe.enqueue` `function` | bench `test_jobs_naming_the_upstream_cleanup_are_refused_before_they_run`; offline `JobOverrideBypassTests` |
| Cleanup in-process, Scheduled Job Type row (item 27) | insert or save of a row (any route: REST, Desk, import); forced run through `execute_event`, or the scheduler | bench `test_scheduled_job_type_naming_the_upstream_cleanup_is_refused_on_save` and `test_forced_run_of_a_saved_upstream_row_spares_the_twins` |
| Cleanup in-process, template (New 1) | `frappe.call` in any stored template that a whitelisted route renders, for example Email Template through `get_email_template` | reachable with the guard off (probe above); fix pending in `infra/dev/docker/entrypoint.sh` |
| Cleanup in-process, Server Script | `frappe.call` in a Server Script | not reachable: server scripts run only with `server_script_enabled` in the common site config, which the entrypoint does not set |

### Round 5 tests and models
- Offline `test_sec_004_live_helpers`: 41 OK.
- Local raw SEC-004 bench, `TestSec021RqJobSiteScope` run in the engine container: 9 OK. With the three runtime files reset to `e4c1965f`, the 4 new tests fail and the 5 old ones pass.
- Fixer: Claude Opus 5.5 (effort xhigh). Coordinator: Claude Opus 5.5. Advisor: the harness's advisor tool (model not named to me), called before the approach and before done.
- Owed: a SEC-004 `workflow_dispatch` on the new head (ADR-0099 3.3).

### Round 5 final runs and a model correction (appended)
- Local SEC-004 three-site live suite on the final code (raw bench, guard off, `run_isolation_suite.py`): `Ran 32 tests ... OK`.
- Local real-bench CI runner on the final code (`run_real_bench_ci.py`, guard on): CE-SEC-005 `Ran 26 tests ... OK`, which includes `test_10` with the item 10 rows and the 4 new `TestSec021RqJobSiteScope` tests; ERP-014 7 OK; ERP-015 10 OK; exit 0.
- Correction to the round-5 "Advisor" line above: the advisor tool runs on Claude Fable (the partner's Claude Code settings name it), so Fable is an author model of round 5 under ADR-0102. Two advisor calls: before the approach and before done.

### Round 5 corrections after the before-done advisor call (appended)
- **New 1, correction.** The item 27 hook refuses the template's `frappe.enqueue` only when it queues a job. `frappe.enqueue(<alias>, now=True)` in a template runs `frappe.call`, and so `execute_cmd`, in the request. No job is made and `before_job` never runs.
  - On the local raw bench (guard off), a template with `{{ frappe.enqueue('frappe.tests.test_background_jobs.remove_failed_jobs', now=True) }}`, rendered through `get_email_template`, deleted T's failed job.
  - With `"disable_render_safe_exec": 0`, the render failed ("module has no attribute 'enqueue'") and T's job was kept. Upstream `render_safe_globals` has neither `call` nor `enqueue`, so the same key closes both forms.
  - The New 1 path-table row covers `frappe.call` and `frappe.enqueue(..., now=True)` in a template; the item 27 row covers queued jobs only.
  - "Not reachable with the guard on" rests on reading the ERP-020 allowlist only. Renders started by doc events, notifications, print or scheduled jobs were not checked.
  - New 1 stays open and blocked: its fix needs `infra/dev/docker/entrypoint.sh`, which is outside this round's allowed paths.
- **New 2, addition (`e6da06ad`).** The engine sets a module logger to ERROR unless `DEV_SERVER` is set, so the WARNING refusal record was dropped on every bench. The round-2 "detail in the internal log" held only on a dev server.
  - `_log_refusal` (`rq_job_controller.py:135`) now logs at ERROR.
  - `test_bypass_refusal_logs_each_value_cut_to_200_characters` (`test_ce_sec_005_real_bench.py:1224`) attaches a real `logging.Handler` to the engine logger. The earlier mock broke the CE-SEC-005 zero-mocks rule (`infra/dev/docker/tests/test_ce_sec_005_real_bench_ci.py`). The test fails with WARNING and passes with ERROR on the raw bench.
- **Where each item is:**
  - 27: `rq_job_controller.py:104` and `:119`, `rq_job_scope.py:60`, `hooks.py:68` and `:92`; tests `test_sec_004_live_helpers.py:412` and `:465`, `test_ce_sec_005_real_bench.py:1136`, `:1166` and `:1190`.
  - New 2: `rq_job_controller.py:135`, `rq_job_scope.py:74`; tests `test_sec_004_live_helpers.py:445`, `test_ce_sec_005_real_bench.py:1224`.
  - 10: `live_sec_004_bench_attacks.py:79`, `:84`, `:94` and `:137`; test `test_sec_004_live_helpers.py:350`.
- **Test counts.** "The 4 new tests fail" on `e4c1965f` (above) was 7 failures and 1 error, counting subtests.
- **Tests after `e6da06ad`:**
  - pytest over every engine module that reads the changed files (`test_sec_004_live_helpers`, `test_ce_sec_003_security`, `test_ce_sec_005_live_http`, `test_ce_sec_005_real_bench`, `test_cmp_005_hijri_dates`, `test_cmp_005_calendar`, `test_erp_007_bilingual_tax_invoice`, `test_erp_009_record_events`, `test_erp_016_branded_templates`, `test_erp_020_route_guard`, `test_erp_020_wsgi_guard`, `test_sec_004_cross_tenant_isolation`, `test_ce_sec_007_live_suite_opt_in`): 400 passed, 28 skipped;
  - `infra/dev/docker` unittest discover, as CI runs it: 126 OK, 10 skipped;
  - `scripts/tests/test_check_no_engine_imports.py`: 23 passed;
  - `TestSec021RqJobSiteScope` on the raw bench: 9 OK.
  - The real-bench runner and live suite results above ran before `e6da06ad`, which changes only the log level and this test.

## 2026-12-08: round 6, New 1 fixed (bench config)
- **Fix.** `infra/dev/docker/entrypoint.sh:56` writes `"disable_render_safe_exec": 0` into `common_site_config.json`; the comment is at `:41`. The coordinator extended this item's allowed paths to the entrypoint and its tests (partner lane, RULES 53).
  - Upstream frappe v15.126.0, read in the bench image: `utils/safe_exec.py:48` and `:88-89` make `is_render_exec_enabled()` = `not bool(common_site_config.get("disable_render_safe_exec", 1))`. `utils/jinja.py:16-17` and `:38-41` then give every render without an explicit `restrict_globals` the restricted `render_safe_globals` (`safe_exec.py:399`), which has neither `call` nor `enqueue`. The default 1 gives `exec_safe_globals` (`safe_exec.py:532`, alias `get_safe_globals` at `:1001`).
  - The name reads inverted: 0 means restricted. The value must be a number, because the string "0" is truthy and leaves renders unrestricted. Upstream reads the key from the common config only, so a site config cannot undo it.
  - The dev stack, the SEC-004 isolation stack and the headless real-bench stack all build the same `Dockerfile`, which copies this entrypoint.
- **Side effects, by reading upstream.**
  - The engine's print path keeps working: jinja hook methods such as `render_frappe_sales_invoice_html` are added after the globals (`jinja.py:43-45`), and a bench test asserts it.
  - The standard print macros use the restricted forms upstream provides (`safer_get_meta`, `safer_get_visible_columns`).
  - One upstream template breaks: erpnext `templates/includes/address_row.html:10` (`frappe.get_doc(doc).get_display()`, the portal address list). It is not on the ERP-020 allowlist.
  - Many upstream renders of user text already force the restricted globals, among them notifications, auto repeat and dunning.
- **Tests.**
  - Offline `infra/dev/docker/tests/test_engine_entrypoint.py:140` `RenderGlobalsConfigTests` runs the real script with a private HOME, no Docker. It fails on the `dcc6000f` entrypoint ("key not found") and passes now. Infra `unittest discover`, as CI runs it: 127 OK, 10 skipped.
  - Real bench `test_ce_sec_005_real_bench.py:1258-1328`, four tests in `TestSec021RqJobSiteScope`. They store an Email Template and render it through the whitelisted `get_email_template` under a real werkzeug POST request object (upstream `handler.py:99-110` reads the request's method). One test per route: the `frappe.call` alias, `frappe.call` through `upload_file`, and `frappe.enqueue(..., now=True)`. Each asserts every planted failed job survives and the call fails with "module has no attribute". The fourth asserts the config and the globals, with positive controls: a benign template renders and the ERP-007 hook stays a global.
  - On the SEC-004 stack built from `dcc6000f`: those 4 fail ("digit_twin failed job was deleted"; "the bench config leaves Jinja renders unrestricted"), and the class's other 9 pass.
  - Local real-bench runner on a stack built from the new entrypoint (guard on): CE-SEC-005 `Ran 30 tests ... OK` (26 before plus 4); ERP-014 7 OK; ERP-015 10 OK.
  - Local SEC-004 live suite on a rebuilt stack: `Ran 32 tests ... OK`.
  - The round-5 HTTP probes on that rebuilt stack, as A's Administrator through `get_email_template`: the alias, `upload_file`, the exact path and `enqueue(now=True)` templates each fail with "module has no attribute 'call'" or "'enqueue'", and T's failed job survives every time.
  - Offline `test_sec_004_live_helpers`: 41 OK.
- **Path table, appended row.** "Cleanup in-process, template (New 1)" is now fixed by `entrypoint.sh:56`, covered by the bench tests above and the offline config test. This supersedes "fix pending" in the round-5 table.
- **New finding, not fixed here (needs runtime paths outside this item's allowed paths).** Virtual-field `options` run with the full exec globals.
  - frappe `model/document.py:2128-2135` evaluates a virtual field's `options` with `frappe.safe_eval(..., eval_globals=get_safe_globals())`. Those are the full exec globals with `frappe.call`, and the render key does not touch them. `safe_eval` (`safe_exec.py:132-158`) blocks only `NamedExpr` and `Lambda`.
  - On the local raw bench (guard off), A's Administrator added a virtual Custom Field on ToDo with `options` = `frappe.call('frappe.tests.test_background_jobs.remove_failed_jobs')`, then created and read a ToDo through REST. T's failed job was deleted. The `frappe.enqueue(..., now=True)` form also deleted it. A control with harmless `options` kept it.
  - The same happens on the stack with `disable_render_safe_exec: 0`.
  - Not checked: reachability with the guard on, and whether a Blueprint apply can create a virtual field.
- **Models.** Fixer: Claude Opus 5.5 (effort xhigh). Coordinator: Claude Opus 5.5. Advisor: Claude Fable, 2 calls (before the approach and before done), so Fable is an author model of this round under ADR-0102.

## 2026-12-08: round 7, H1 (virtual-field `options`) closed at the sink; not pushed, a rule conflict needs the founders
- **Basis.** The partner's instruction on 2026-12-08 to coordinator 102: "Focus for this thread: get #575 and #554 merge-ready". RULES 53 (fix findings in the same PR). ADR-0102 (no deferral of a security finding). The partner made no separate decision on this finding.
- **Answers Eldon's review at `595c72db`** (Claude Sonnet 5.5, REQUEST_CHANGES). It closed New 1 and opened H1, the virtual-field `options` route.
- **Status.** Commits `8136b1d7` (fix and tests) and `789e7c61` (live test both ways) are local and not pushed. See "Rule conflict" below.
- **Severity, checked on `595c72db` runtime files.**
  - Guard on, step one: the allowlisted adapter `apply_property_setter_change(doctype="Sales Order", fieldname="last_scanned_warehouse", property_name="options", value="frappe.call('<cleanup alias>')")` ran in-process as Administrator on a clean SEC-004 tenant site. It returned `APPLIED` / `PROPERTY_SETTER_APPLIED`. Reading a Sales Order then deleted the twin's failed job.
  - Guard on, step two, through HTTP on the real-bench stack: a GET `/api/resource/Sales Order/<name>` through the guard deleted the twin's job twice. Once by a plain Sales User (through the job's Redis client), once by a System Manager with Sales User (through the cleanup alias). The adapter RPC on that CI site refused with `site_unresolvable`. The likely cause, UNVERIFIED, is earlier tests leaving rows under another identity (CE-SEC-011 F). So the test writes the same property setter in-process, and an end-to-end guard-on HTTP apply is not claimed.
  - The Blueprint `is_virtual=1` refusal (`guarded_apply/safety_guardrails.py:409`) blocks only creating such a field. It does not block a property setter on an existing standard virtual field.
  - A non-Administrator System Manager over HTTP (guard off), with an API token: POST a Custom Field, POST a ToDo, and the twin's failed job was deleted.
- **Inventory** (frappe 15.126.0, erpnext 15.124.5, hrms 15.64.8, rq 1.15.1, read in the bench image).
  - **Routes from a name or a sandbox to a call:**
    - R1-R3 RPC v1, upload callback and v2 (whitelist check; override on the exact name only);
    - R4 `frappe.call` in the exec globals;
    - R5 `frappe.enqueue` in the exec globals, which returns the RQ `Job`;
    - R6 Scheduled Job Type `execute` (`get_attr(method)()`, no whitelist check);
    - R7 a live document's `queue_action(..., enqueue_after_commit=False)`, which returns the `Job`;
    - R8 the RQ Job document's `job`.
  - **Sandboxes that get exec globals or a live document:**
    - virtual-field `options` (`model/document.py:2128-2135`, no `server_script_enabled` check);
    - Notification, Webhook, Service Level Agreement and Inventory Dimension conditions;
    - Jinja given a live document.
  - **Callables:**
    - C1 `remove_failed_jobs` and its two test-module re-exports (prefix filter `rq_job.py:185`);
    - C2 the upstream list and count;
    - C3 `doctor.purge_pending_jobs()` (every queue of every site);
    - C4 `truncate_failed_registry` (the default `on_failure`, which trims every site);
    - C5 the raw `Job`, Queue or Redis client reachable from a sandbox;
    - C9 rq `Callback` given a dotted name (the worker imports and calls it with the raw Redis client; shown with `builtins.print`).
  - **Not changed:**
    - C6 the by-id actions (exact upstream);
    - C8 `enqueue(deduplicate=True)` (own namespace);
    - C7 read-only prefix leaks: `doctor.any_job_pending` and the RQ Worker current job id. These belong to the next slice per ADR-0099.
  - **Shown unreachable:**
    - R9 `search_widget` (calls with 7 positional arguments; a zero-argument cleanup raises TypeError);
    - R10 Report `execute_module` (the path is built from a standard report's module only);
    - R11 operator hooks only.
- **Fixes in `8136b1d7`.** New module `CE/sec_021_rq_sinks.py`, installed on import. `rq_job_controller.py:27` imports it, and the `before_request` and `before_job` hooks import the controller first.
  - S1, for C1 and C2 by every name and route: `filter_current_site_jobs` is rebound to the exact `<site>::` predicate (`sec_021_rq_sinks.py:47`, install `:94`).
  - S2, for C4: the failure callback trims only the failing job's site (`:52`).
  - S3, for C9: `FunctionCallback` refuses a dotted-name callback (`:65`).
  - S4, for C5: RestrictedPython and the Jinja sandbox refuse every attribute read on `Job`, `Queue`, `BaseRegistry`, `Worker` or `Redis` (`:44`, `:74`, `:84`). The refusal is by type.
  - S5, for C3: `HookOnlyScheduledJobType.execute` runs only a method registered in `scheduler_events` (`rq_job_controller.py:146`, `hooks.py:65`, `rq_job_scope.py:75`).
- **Tests, one per route.**
  - Real bench, `test_ce_sec_005_real_bench.py`:
    - `:1420` every name, called as a function object;
    - `:1438` virtual field to cleanup alias;
    - `:1447` virtual field to Redis client, through 3 receivers;
    - `:1463` Notification condition;
    - `:1494` Jinja with a live document;
    - `:1511` Scheduled Job Type `purge_pending_jobs` (in-process, `run_scheduled_job`, and a forced worker run);
    - `:1546` string callbacks;
    - `:1568` failure callback;
    - `:1191` changed (a non-hook row no longer runs; the positive control is now a hook method).
  - Live raw bench: `live_sec_004_bench_attacks.py:1143`, both ways, 3 options each.
  - Guard on: `test_ce_sec_005_live_http.py:417`.
  - Offline: `test_sec_004_live_helpers.py:507` `SinkTests`, plus the `override_doctype_class` pin.
- **Red runs (runtime wiring equal to `595c72db`).**
  - Real-bench class on a fresh stack, worker stopped, final test versions: 21 tests, 15 failures, 0 errors, each the expected reason.
  - Live suite, both ways: 4 failures (A on T, all 3 routes; T on A, the Redis-client route only, because the upstream prefix filter never matched A from T).
  - Guard-on CI stack: CE-SEC-005 41 tests, 15 failures. `test_11` with the in-process setter: 2 failures.
  - An earlier raw-suite red also showed 3 count failures. They came from stale ids left by the previous red run's Redis-client deletion, not from a regression, and are excluded.
- **Green runs.**
  - Offline helpers: 45 OK.
  - Infra unittest discover: 127 OK, 10 skipped.
  - Hygiene: OK.
  - From `8136b1d7` on fresh stacks: `run_real_bench_ci.py` (guard on) gave CE-SEC-005 41 OK, ERP-014 7 OK and ERP-015 10 OK; `run_isolation_suite.py` gave 33 OK.
  - With `789e7c61`: the live suite with `--reuse` on a stack built from head gave 33 OK.
- **Path table, appended row.** "Cleanup in-process, virtual-field options (DocField, Custom Field, Property Setter)": closed by S1 (cleanup by any name) and S4 (Redis client). Reachable with the guard on through the adapter's property setter. Tests as above.
- **Rule conflict (stop; not pushed).**
  - ADR-0099 (Proposed, the ADR of record for this PR) says at 3.1 "Upstream code is not patched, forked or monkey-patched", and at 3.2 that an override "uses a documented hook point, not an import-time replacement".
  - S1 to S4 are import-time replacements. No documented hook exists for sandbox attribute reads, rq callbacks or the module-level filter. Eldon's suggested route (`is_whitelisted` refusing the function) is not a hook either.
  - S2 also conflicts with the partner's 2026-12-07 decision quoted in ADR-0099: "RQ Worker and failed-registry fixes as the next SEC-021 slice".
  - S5 uses `override_doctype_class` and meets 3.2.
- **Still open, not fixed here (outside the owned paths).** The adapter's property setter accepts Python in a virtual field's `options`, and upstream runs it on every read with the full exec globals. Round 7 closes only the job effects. In-site writes, mail and outbound requests stay possible. Not changed: callers that pass `restrict_globals=False`.
- **Not checked.**
  - A sink firing inside the worker container's own process. The worker path is covered by the before_job ordering (`background_jobs.py:222` before `:225`, by reading) and by an in-process worker run.
  - A non-Administrator System Manager applying through the guard-on adapter end to end.
  - GitHub CI on the new head.
  - The SEC-004 `workflow_dispatch` (owed).
- **Size.** This round: 8 files, +591/−22 before this log. PR against main: 11 files, +2219/−26 before this log.
- **Models.** Fixer: Claude Opus 5.5 (effort xhigh). Coordinator: Claude Opus 5.5. Advisor: model not stated, 4 calls. The calls were: before the approach; a reconcile when the evidence conflicted; on the ADR-0099 rule conflict; before done.

## 2026-12-09: round 8, the founders' answer to the round-7 rule conflict, and the virtual-field `options` refusal
- **Decision.** On 2026-12-09 the partner answered all the open decision cards, verbatim: "yes approve and accept it all and continue". That accepts the recommended option of each card:
  - **D1:** amend ADR-0099 3.1 and 3.2 to allow a short, explicitly listed set of tested load-time replacements. Anything not listed stays forbidden.
  - **D2:** keep the failed-job registry trim in #575.
  - **D3:** inside #575, refuse in the guarded apply any change that sets or alters `options` on a virtual field.
- **D1 (`docs/decisions/ADR-0099-...md`, edited in place because it is Proposed; the Status stays Proposed).**
  - Added a dated amendment note naming the decision.
  - 3.1 and 3.2 now point to a new 3.7, which is the exact list:
    - **A, five import-time replacements:** A1 `filter_current_site_jobs`, A2 `truncate_failed_registry`, A3 `Callback` → `FunctionCallback`, A4 `safe_exec._validate_attribute_read` (a private upstream name), and A5 `jinja2 SandboxedEnvironment.is_safe_attribute` (process-wide, every Jinja sandbox).
    - **B, six documented hook entries:** the two `override_doctype_class` entries, `override_whitelisted_methods`, `before_request` `refuse_override_bypass`, `before_job`, and the Scheduled Job Type `validate`.
  - Each item names what it replaces, why, and its tests by name. Every cited test name was checked against the test files.
  - Also added:
    - a "not on the list" paragraph;
    - a known limit: the replacements take effect only after `rq_job_controller` is imported, so a bench console, `bench execute` or a migrate is not shown to be covered (UNVERIFIED);
    - a 3.4 line requiring a version-bump re-check to prove through behaviour that each replaced name is still read, because a renamed upstream name fails open silently.
  - Section 4 and the Consequences no longer list the failed-registry cap as the next slice (D2).
- **D2.** No code change: A2 (`sec_021_rq_sinks.py` `truncate_failed_registry`) is already in the branch.
- **D3, checked first.** The round-7 commits (`8136b1d7`, `789e7c61`) do not refuse it. Round 7 closed only the job effects, and its log listed the refusal as still open. The only existing check was the create-time `is_virtual == 1` refusal (`guarded_apply/safety_guardrails.py`).
- **D3, added.**
  - **Where the check runs.** `guarded_apply/property_setter_engine.py` has a new function, `_refuse_options_on_virtual_field`, called in `execute_property_setter_deployment` before the Link check. That function is the shared path for the adapter RPC (`apply_property_setter_change`), `apply_configuration_change` property intents and the Blueprint `field.set_property` `/options` path (`frappe_backend._apply_property_setter`).
  - **How it decides.** It refuses by the field's kind, never by the value. It reads `is_virtual` from the adapter, which checks property setters first, and, on a live or simulated runtime, from the effective metadata, which carries the field's own flag and any property setter on it.
  - **Failure and unknown fields.** A failed read refuses: it is never taken as "not virtual". A field found nowhere keeps today's behaviour, because there is nothing to evaluate.
  - **Refusal shape.** The existing `ZoneSafetyViolation` / `ZONE_SAFETY_VIOLATION` answer. It never echoes the submitted value and names no engine (ADR-0016).
  - **New helper.** `safety_guardrails.is_flag_set` reads a flag the way the runtime does: any non-zero value is on, and an unreadable value is on (fail closed). The create check now uses it for its five forbidden flags. Before, `is_virtual=2` passed the `== 1` test. That was not reachable as a virtual field, because `apply_native_custom_field` and `_to_frappe_field_def` never forward `is_virtual`, but it is now refused anyway. Values such as `"yes"` used to raise a `ValueError`; they are now a clean refusal.
  - `is_virtual` itself was already outside the property-setter allowlist. A test now pins that.
- **Other Property Setter writers, checked by reading.**
  - Rollback (`rollback_engine`) restores a captured baseline value or deletes the setter.
  - Quarantine writes `hidden` and `reqd` only.
  - Provisioning and `frappe_backend` write `permlevel` only.
  - Removing an `options` setter from a virtual field restores the upstream value, so it stays allowed.
- **Tests.**
  - New offline `CE/tests/test_sec_021_virtual_field_options.py`: 8 tests, 88 subtests, on the in-memory adapter and the simulated engine. They cover:
    1. create, for any non-zero flag;
    2. update through a property setter (a field made virtual by an `is_virtual` setter; `is_virtual` itself refused);
    3. update of an existing virtual field (Data and Link), including the standard Sales Order `last_scanned_warehouse` virtual Link field;
    4. control: a field that is not virtual (Select and Link) still applies;
    5. a failed metadata read refuses;
    6. the Blueprint `_apply_property_setter` path reaches the refusal;
    7. flag parsing.
  - **Red:** the round-7 behaviour, with the refusal and the old flag test patched back in, failed all 6 refusal tests (41 failing and 6 erroring subtests), and the not-virtual control (`test_4`) passed. **Green:** 8 passed.
  - **CI does not run the new module yet.** `tests.yml` names test files one by one, and adding it there is a coordinator action, because `.github/` is outside this item's paths.
  - **Guard on, edited, not run (needs the bench):** `test_ce_sec_005_live_http.py` `test_11` now asserts in-process that the guarded engine refuses the setter on `last_scanned_warehouse` and writes none. It then writes the setter directly, as before, so the round-7 sink checks still run.
  - **Full offline `change_engine/tests` with pytest:** 2036 passed, 111 skipped, 1 collection error. The error is in `test_bpl_068_real_bench.py`, which needs a real bench (`frappe.client`), so it does not come from this change.
  - `scripts/check_repo_hygiene.py`: OK (3225 files checked).
- **Not fixed or not checked.**
  - Property setters written before round 8 are not swept.
  - Direct Custom Field, DocField and Customize Form writes outside the guarded apply stay covered only by the round-7 sinks and the ERP-020 guard.
  - Not run at the new head: the real bench, the live suite, guard-on CI and the SEC-004 `workflow_dispatch` (all owed).
  - ADR-0099 3.7 now says #575 meets 3.3 for the part A items only once those runs pass at the round-8 head. It also gives the console, `bench execute` and migrate gap an open owner (founder decision).
- **Models.** Fixer: Claude Opus 5.5 (effort not set in the brief). Advisor: 2 calls, before the approach and before done. The model is not shown to the fixer; the advisor setting has been Opus since 2026-12-08 (UNVERIFIED in this session).

## 2026-12-09: round 10, Eldon's round-9 review (REQUEST CHANGES at `79956ed7`, four items)

Base: `e39838e9` (round 9: `test_11` ended the DB session that its refused read leaked; test only). Not committed or pushed here; the coordinator commits.

- **Item 1, sinks at start-up in every entry, not from hooks.** Engine entries found: dev web `infra/dev/docker/entrypoint.sh` `start` (gunicorn `frappe.app:application`); headless `docker-compose.headless.yml` (gunicorn `change_engine.wsgi:application`) and SEC-004 raw `isolation/docker-compose.isolation.yml` (gunicorn `raw_engine_wsgi:application`), both through the entrypoint's `exec "$@"`; the worker, the entrypoint's `worker`.
  - **Web.** The entrypoint exports `GUNICORN_CMD_ARGS=--config=python:change_engine.sec_021_rq_sinks`. Each gunicorn master (gunicorn 23.0.0) loads the sinks module as its config, so it installs before it forks a worker. The module defines no gunicorn setting name (checked against gunicorn's settings). `change_engine/wsgi.py` and `raw_engine_wsgi.py` were not edited: they are outside this round's paths, and the export covers them.
  - **Worker.** The entrypoint's `worker` runs `python -c '...run_bench_command()' frappe worker ...` from `sites/`. That is what `bench worker` execs (bench CLI `frappe_cmd`: `chdir sites`, then `-m frappe.utils.bench_helper frappe ...`), with the sinks imported first. Jobs run in forked processes, so this also closes the round-8 security review's M1.
  - **Fail closed.** Without the module, gunicorn stops at config load and the worker stops at import.
  - **Tests.**
    - Real bench `test_web_entries_install_the_sinks_before_any_request` replays PID 1's argv and environment in a fresh interpreter through gunicorn's loader, for the running entry and the hosted app. Control: without the export, the upstream sinks remain.
    - `test_worker_entry_installs_the_sinks_before_any_job`: a fresh burst worker started with the image entrypoint's own worker command takes a job that carries the upstream callback name and fails before the `before_job` hook (M1's input).
    - Docker `test_engine_entrypoint.py`: two new tests.
- **Item 2, roll back on the product path.** Upstream `frappe/app.py` calls the after-request hooks in `application`'s `finally` with `response=None` on the double-raise path, before the exception leaves. New `after_request` hook `rq_job_controller.end_unanswered_request` rolls back and closes the DB session when `response is None`.
  - The only other `after_request` hook on the pinned apps, `frappe.monitor.stop`, catches its own errors.
  - `Database.sql` reconnects, so the later `frappe.destroy` on an HTTP-error answer is unaffected.
  - `test_11` now fails if the read left any session for it to end; it keeps the lock-holder check.
  - No timeout was raised and upstream is not patched.
- **Item 3, ADR-0099 3.7.**
  - A status line says 3.3 is not met. No SEC-004 live dispatch exists at `79956ed7` or later (`gh run list`: the latest is `428dc0db`, 2026-12-08, before round 8).
  - Part A describes the start-up install; A2 explains why queued jobs use the new trim. B7 is added.
  - The Known limit is narrowed to processes not started through the entrypoint. **Owner: partner, under SEC-021**, with a proposed closure through an app `commands` module.
  - A round-10 bullet is added to the amendment block.
- **Item 4, lows.**
  - (a) The metadata `is_virtual` is read by truthiness, as the runtime reads it; the adapter value keeps the numeric read. `test_7` is new, and the `test_4` control seed changed from `"0"` to `0`.
  - (b) Positive controls added: real bench `test_virtual_field_options_cannot_run_a_cleanup_alias`, the guard-on `test_11` cleanup-alias case, and the live-suite `test_virtual_field_options_spare_the_prefix_twins_failed_job` alias cases. Each proves that the read ran the cleanup and deleted the actor's own failed job.
  - (c) The rollback restore of `options` runs the same virtual-field check, so a field that turned virtual holds the revert. `test_8` is new.
- **Runs (local, Docker, pinned images).**
  - **Full real-bench runner** (fresh build): ERP014 7 OK, ERP015 10 OK. CE-SEC-005 ran 52 tests.
    - 3 failures, all in the new web test: a test bug, where its argv kept gunicorn's script path.
    - After the fix, on the same stack: the web, worker and alias tests are OK.
  - **Full real-bench runner again at the final tree** (fresh build): exit 0. CE-SEC-005 52 OK, ERP014 7 OK, ERP015 10 OK.
  - **Paired negatives on that stack:**
    - The worker test without the wrapper fails (another site's failed jobs trimmed: M1).
    - `test_11` without the `after_request` hook fails ("left its DB session open"); with it, it passes.
  - **SEC-004 isolation suite:** 33 OK. Start-up replay in its raw WSGI container: the sinks are installed.
  - **Headless smoke:** 62 PASS.
  - **Offline:** 596 passed and 41 skipped across 18 related modules; `test_sec_021_virtual_field_options.py` 10 passed.
  - **Entrypoint Docker tests:** 8 OK; the INF-015 and build-context tests, 35 OK.
  - Hygiene and docs checks: OK.
  - **Not run:** CI and the SEC-004 `workflow_dispatch` at the pushed head (ADR 3.3).
- **Models.** Builder: Claude Opus 5.5. Advisor: the harness's stronger reviewer, 3 calls (the first timed out).

## 2026-12-10: round 11, Eldon's round-10 review (REQUEST CHANGES at `ba907e30`, items 11, 13, 16, 17 and open point 2)

Base: `11ebab93`, which is the PR head `ba907e30` plus one merge of main. That merge brings GOV-049 (`1e50ba99`), which moves the SEC-004 workflow, with every other CI job, from the self-hosted runner to hosted runners. Not committed or pushed here; the coordinator commits. Eldon asked for one commit with all five items, then one SEC-004 dispatch on that head.

- **Item 13, the Redis-client cases now show that the field was evaluated and refused.**
  - **Live suite** `test_virtual_field_options_spare_the_prefix_twins_failed_job`: the Redis-client case has its own loop, both ways.
    - It creates the ToDo before the field and asserts that the create answered 200.
    - It reads through `frappe.client.get` and asserts HTTP 500 with the final exception line `SyntaxError: Reading Job attributes is not allowed`. That is the sink's text (`sec_021_rq_sinks.py:88`). The twin's failed job must still exist.
    - It deletes the field before the ToDo, because deleting a ToDo stores its dict, which would evaluate the field again.
    - Why the order changed: created after the field, the create evaluates it while the engine builds its answer. The refusal then raises there and again in the engine's error handler. The insert is rolled back, and the answer is the server's bare 500 page, with no text to check. `frappe.client.get` builds the document's dict in its handler, so the refusal is raised once and comes back as the engine's JSON error.
    - The two cleanup-alias cases are unchanged, except that their positive control no longer has an `if`: after the split it applies to every case in that loop.
  - **Guard on,** `test_11`: the Redis-client read must answer 500. The same expression, evaluated in the test process as the read evaluates it (`frappe.safe_eval` with the full globals), must raise `SyntaxError` with the text `Reading Job attributes is not allowed`, and the twin's job must survive. The read keeps the plain `/api/resource` route, because B7 is tested on that double-raise path.
- **Item 11.** ADR-0099 3.7 now defines an "offline pin": a test that reads the source and does not run it, so it is not behavioural proof under 3.4. The pins are labelled:
  - A1: the two `SinkTests` tests;
  - B2: `test_scheduled_job_type_runs_only_hook_methods`;
  - B4: `test_bypass_refusal_is_the_plain_guard_response`;
  - B6: `JobAndScheduledJobHookTests`. Eldon did not list it, but every test in it reads the source;
  - B1: a note that `RqJobSiteScopeTests` mixes predicate tests with pins.
- **Item 16.** "Its two round-1 findings are its own to close (3.3)" is back at the end of the #575 open-items bullet in the Consequences.
- **Open point 2.** The 3.7 status paragraph names no run and no head. #575 meets 3.3 only when the real-bench CI job is green and a SEC-004 dispatch passes at its final head. The record is that run, linked on the PR, so the ADR does not change when the run passes. A round-11 bullet is added to the amendment block.
- **Item 17, corrections to earlier entries (they stay as written).**
  - Round 8 says "CI does not run the new module yet". That is out of date: `.github/workflows/tests.yml:315` at this head runs `test_sec_021_virtual_field_options.py`. It was line 309 at `ba907e30`, where Eldon read it.
  - **Round 7's second opinion** was the advisor tool, with 4 calls. The model that answered was not shown to the fixer, and no record names it. The partner's Claude Code settings named `opus` as the advisor model from 2026-12-08, before round 7. The round-7 result records reading that setting. Which model answered is UNVERIFIED.
  - **Round 10's second opinion** was also the advisor tool, with 3 calls (the first timed out). Again the model was not shown, the settings named `opus`, and which model answered is UNVERIFIED.
  - **Security reviews (RULES 42).** Rounds 7 and 8 were reviewed on Claude Fable 5.2 (PASS, posted on the PR on 2026-12-09). Round 10 (`ba907e30`) was reviewed on Claude Sonnet 5.5 (PASS).
- **Runs (local, Docker, pinned images, this tree).**
  - **SEC-004 isolation suite** (fresh stack, raw WSGI and worker through the entrypoint): 33 tests OK, including the changed live test, both ways.
  - **Answers on that stack, read by hand** (A's Administrator, one ToDo and one virtual field each):
    - The Redis-client field, read through `frappe.client.get`: 500, JSON, final line `SyntaxError: Reading Job attributes is not allowed`.
    - The same field through `/api/resource/ToDo/<name>`: 500, the server's bare HTML page.
    - Created after the field, the create answered the same bare 500, and no ToDo was left.
    - Negative control, options `1/0`: `frappe.client.get` answered 500 with final line `ZeroDivisionError: division by zero`, which the new check refuses.
    - Harmless options: 200 on both reads.
  - **Real-bench runner** (fresh build): CE-SEC-005 52 tests OK, including `test_11` with its new checks.
  - **Offline:** `test_sec_004_live_helpers.py` and `test_sec_021_virtual_field_options.py`: 55 passed. Both edited test files compile.
  - `scripts/check_repo_hygiene.py` OK. `scripts/check_docs.py`: 0 errors, and 1 warning in another session's log.
- **Not run here:** CI at the new head and the SEC-004 `workflow_dispatch`. This entry is written before that dispatch. Its result goes on the PR, not into this log, because a later commit would void the run.
- **Models.** Author of this round: Claude Opus 5.5 (effort 40). Advisor: the harness's advisor tool, 2 calls (before the approach and before done). Its model is not shown; the partner's settings name `opus` (UNVERIFIED). The RULES 42 security review of this round runs on Claude Sonnet 5.5.
