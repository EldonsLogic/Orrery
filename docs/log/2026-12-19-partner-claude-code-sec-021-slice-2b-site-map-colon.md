# Session log: sec-021-slice-2b-site-map-colon

Date: 2026-12-19
Author: partner
Tool and model: claude-code (Model: Claude Opus 5.5)
Plan IDs: SEC-021

## Summary
SEC-021 slice 2b. The backend's site resolver now refuses a site name containing `:`, and the live three-site isolation run now also checks the RQ Worker routes with the headless guard on. The live run itself has not been run on this change; it is owed in CI.

## Files touched
`CE/` is `apps/engine/change_engine/change_engine/`.
- `CE/adapter/frappe_backend.py`: `FrappeSiteResolver` refuses a `site_map` value, or a `default_domain`, that contains `:` (ADR-0099 2.3). It checks the raw value and raises the existing `invalid_request` at construction, so no site is resolved. `default_domain` is included because `resolve()` builds site names from it.
- `CE/tests/test_ce_sec_011_non_ddl_lock_discipline.py`: the refusal tests, in the existing resolver class.
- `infra/dev/docker/isolation/docker-compose.isolation.yml`: the engine container of the throwaway bench runs a second gunicorn on 8001, with the headless stack's own command (`change_engine.wsgi`). The unguarded server on 8000 is as before.
- `infra/dev/docker/isolation/run_isolation_suite.py`: mints a gateway token for each run, publishes the guarded port on loopback (`--guarded-port`, default `--port` + 1), waits for it, and writes both to the owner-only context file.
- `CE/tests/live_sec_004_bench_attacks.py`: new class `GuardOnIsolation`.
- `CE/tests/test_sec_021_rq_worker_scope.py`, `infra/dev/docker/tests/test_sec_004_live_isolation.py`: offline tests of the above.
- `infra/dev/docker/isolation/README.md`.

## What the guard-on check does
- Sites A, B and T, each with a valid session of its own, with and without the gateway token: every RQ Worker list, count and by-id route must answer exactly the guard's plain 404. The by-id routes name a real worker, read on the operator side.
- The same worker requests go to the unguarded server first and must not get that answer. This is the control that the check can tell the two apart.
- Every RQ Job list, count, by-id and cleanup route of the guard-off tests must also answer the plain 404 on all three sites. These are not sent to the unguarded server, because some delete or stop jobs; offline, the check fails when the guard is off.
- Two System Health Report reads are also sent with the guard on, because that report still shows bench-wide pending job counts.
- An allowed route answers 200 on all three sites with the site's own API token, is refused with another site's token, and is refused without the gateway token. Login is refused. A server that answers 404 to everything therefore fails.
- A context without a separate guarded server raises in `setUpClass`; it does not skip.
- The WSGI guard answers before the engine runs, so this run does not test the second layer, the `before_request` hook, on its own. That layer is tested offline by `GuardOnTests`, and served for the RQ Job routes by `test_10` in `test_ce_sec_005_live_http.py`.

## Tests and results
- tests.yml "Change engine deploy-path durability" step: 387 passed. This includes both changed engine test files that CI runs offline.
- `test_erp_009_record_events.py`: 113 passed. `test_sec_004_cross_tenant_isolation.py`, `test_sec_004_live_helpers.py` and `test_erp_012_frappe_adapter.py`: 57 passed.
- `infra/dev/docker/tests` (unittest discover): OK.
- `scripts/check_no_engine_imports.py`: clean. Its tests: 126 OK. The first run was red: the new infra test imported an engine-bench file. It now runs the runner's command line with no `docker` on `PATH`.
- One throwaway container from an engine image already on the machine, not built for this and not checked against the current pin, ran the overlay's exact command without a database. Both servers started. On 8001 the worker route and the probe got the plain 404; 8000 answered with the engine's own page. The container was removed. This shows the command starts; it is not isolation evidence.
- **Not run: the live three-site suite.** It needs a new stack, which this task did not allow. It must be dispatched in CI (`sec-004-live-isolation.yml`) on the final head.

## Mutation checks (in scratch copies)
- No `:` check on `site_map`: 9 subtests fail. No `:` check on `default_domain`: 3 fail.
- WSGI guard letting everything through: `test_live_checks_pass_with_the_guard_on_and_fail_with_it_off` fails. That test also runs the live checks against a server with no guard, and all four fail.

## Where ADR-0099 2.3 puts the `:` refusal
| Place | State |
|---|---|
| Resolver `site_map` | done here |
| Provisioning `--site-name` | already refused: `validate_site_name` refused `acme:`, `acme::x.localhost` and `a.localhost:8000` when called |
| Custom-domain mapping | no code for it found on main `adef4ba46`; PLT-022 has the refusal in its acceptance text |
| Admission check (3.6) | waits on PLT-003 and ADR-0103 (Proposed) |

## Still open under SEC-021
- The live run above.
- `frappe.utils.doctor.any_job_pending` matches a bare site prefix. At the pin (frappe commit 60bcacf2d515f87b31365c9c236740c1d9d938bb, source archive searched 2026-12-19) its only callers are the `ready-for-migration` bench command and an upstream test. An upstream report is drafted outside the repo; filing it is a founder action (ADR-0099 3.5).
- System Health Report `queue_status` shows bench-wide pending counts (`system_health_report.py` at the same commit: `q.count` per queue). Fixing it needs a new override, and ADR-0099 3.7 forbids one that is not on its list without an amendment: founder decision.
- ADR-0099 3.7 "Known limit": processes not started through the image entrypoint. It needs an amendment or a written acceptance.
- PLT-024, PLT-003 and PLT-022. R-032 stays open and was not edited.

## Advisor calls
- Call 1, before any code: confirmed the three-site run as the right place, said to decide on `default_domain` explicitly, and asked for controls that fail when the guard is off.
- Call 2, before done. It asked whether anything besides the guard reads the gateway token, which the unguarded server and the bench commands in that container now also have: only `route_guard.py` and `wsgi.py` do (grep), and the unguarded server runs neither. It also found the RQ Job routes missing from the three-site guarded check (added), and asked for the lane check and for who sets `default_domain` (no product code: the one construction outside tests uses the default).

## Decisions
- None. ADR-0099 2.3 is applied as written.

## Next step
SEC-021: dispatch the live run on the final head, then the RULES 42 security review by a different model and Eldon's line-by-line review (Tier 3, tenancy).
