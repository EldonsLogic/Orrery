# Cross-tenant isolation harness (SEC-004)

Status: development
Owner: partner
Plan ID: SEC-004

Throwaway bench for the cross-tenant isolation suite
([live_sec_004_bench_attacks.py](../../../../apps/engine/change_engine/change_engine/tests/live_sec_004_bench_attacks.py)).
Synthetic data only. Not for shared or hosted environments.

## Run
From the repository root, on a `linux/amd64` machine with Docker Compose v2:
```bash
python3 infra/dev/docker/isolation/run_isolation_suite.py            # up, provision, test, down -v
python3 infra/dev/docker/isolation/run_isolation_suite.py --keep     # leave the stack up
python3 infra/dev/docker/isolation/run_isolation_suite.py --reuse <context.json>  # re-run tests only
```
Defaults: Compose project `sec004-isolation` (the name must be `sec004` or start with `sec004-`; the runner refuses anything else, `prod-sec004` included, so it never touches the dev, ERP-001 or ERP-002 stacks) and engine port `127.0.0.1:18404`. Teardown runs `docker compose down -v` for that project only.

CI runs this harness via [.github/workflows/sec-004-live-isolation.yml](../../../../.github/workflows/sec-004-live-isolation.yml) on a weekly schedule and on manual `workflow_dispatch` with `CI_REQUIRE_LIVE_SEC004=1` (fail closed if `SEC004_CONTEXT` is missing).

## What it sets up
- The ERP-001 dev bench plus a background `worker` service ([docker-compose.isolation.yml](docker-compose.isolation.yml)); the base bench runs none, and job-context isolation needs a real worker.
- Three sites created with the ERP-003 script ([provision_tenant.sh](../provision_tenant.sh)), each with its own random admin and database passwords in 0600 files under a private temp directory:
  - A (tenant id `t_sec004_tenant_a`, site `t-sec004-tenant-a.localhost`, SA) and B (`t_sec004_tenant_b`, site `t-sec004-tenant-b.localhost`, AE) with the default app set; the ids follow the one tenant id rule (ERP-039);
  - a prefix twin (tenant id `t_sec004_tenant_t`) on the explicit site `t-sec004-tenant-a.localhost.sa` (erpnext and change_engine, no hrms: change_engine refuses to install without erpnext, ERP-030), the `acme.com` vs `acme.com.sa` case, to catch prefix-matching site filters.

- The engine serves HTTP through [raw_engine_wsgi.py](raw_engine_wsgi.py), which drops the ERP-020 `before_request` hook (`change_engine.api.route_guard.enforce_internal_only`). That hook is installed on every site that has change_engine and answers 404 to everything outside its internal allowlist (login, session cookies, `/api/resource/ToDo`, files, backups and the job API included), so with it on the suite could neither log in nor tell a real denial from the blanket 404. The module is mounted only by this compose file, refuses to start outside a `sec004` project (same rule, [sec004_project.py](sec004_project.py)), and touches no production image, hook or allowlist. The suite therefore certifies the engine's own isolation without the guard.
- The same run also checks the guard on (SEC-021, class `GuardOnIsolation`). A second gunicorn in the engine container serves the same three sites with the headless stack's command (`change_engine.wsgi`, [docker-compose.headless.yml](../docker-compose.headless.yml)) on `127.0.0.1:18405` (`--guarded-port`, default `--port` + 1), with a per-run `ENGINE_INTERNAL_TOKEN`. Every background worker route must answer the guard's plain 404 there. The same requests go to the unguarded port as a control, so the check fails if the guard is off.

Full provisioning takes tens of minutes (two full ERPNext + HRMS installs and one with ERPNext only). The suite itself takes a few minutes.

## Reading the result
`expected failure` lines are confirmed open leaks tracked in `docs/PLAN.md` (`SEC-021`, `INF-015`) and `docs/risks.md` (`R-032`, `R-033`). An `unexpected success` fails loudly and means a leak is gone: remove the `expectedFailure` marker. Any plain failure is a new isolation regression.
