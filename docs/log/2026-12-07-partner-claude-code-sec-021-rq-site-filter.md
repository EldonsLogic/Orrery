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
