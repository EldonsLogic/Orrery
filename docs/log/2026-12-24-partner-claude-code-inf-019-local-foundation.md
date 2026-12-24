# Session log: inf-019-local-foundation

Date: 2026-12-24
Author: partner
Tool and model: claude-code (Opus 5.5), builder sub-agent of the DevOps thread
Plan IDs: INF-019

## Summary
INF-019 slice 1: one command (`infra/dev/docker/foundation.py start|stop|status`) runs the headless engine shape with a background worker and a scheduler, and reports the health of each part. Proved by a real local run. Backup and restore are slice 2.

## Request
The partner approved the local foundation in the DevOps thread on 2026-12-24 (card: "the engine starts with one command, runs its background jobs, checks its own health, and makes backups we've proved we can restore"; "It needs one new line in the project plan"; answer, verbatim, "1. A"). The INF-019 row is added on that request (RULES 53).

## Files touched
- `docs/PLAN.md`: INF-019 row after INF-018 (doing, partner, G1, depends ERP-020).
- `infra/dev/docker/docker-compose.local.yml`: new overlay on `docker-compose.headless.yml`. Adds `worker` (entrypoint `worker`, SEC-021 sinks) and `scheduler` (`frappe schedule` through `run_bench_command`, so the sinks load first), same headless image build and pins as the engine, networks `data` and `redis_internal` only, only the Redis password, `restart: unless-stopped`, `init: true`, health checks, memory limits (worker 1.5 GiB, scheduler 512 MiB; idle 68 and 98 MiB measured). Adds a liveness health check (guarded ping) to the engine; nothing else in the headless services changes (a test compares them).
- `infra/dev/docker/foundation.py`: new command. Secrets in `~/.config/seshna-foundation/<project>.json` (0700 folder, 0600 file, created with O_EXCL, refused if inside the repo or open to group or others), never printed or on a command line; the site is created in-process from the container environment. Start order: database, Redis and engine; site created once (a half-made site is reported, not repaired); scheduler enabled; engine health; then worker and scheduler; then waits for every deep check with a time limit. `status` checks database, both Redis (from the engine), engine site and ping, a real test job taken and finished by this stack's worker, scheduler enabled with a scheduled job run since the scheduler started. `stop` uses `compose stop`; nothing deletes volumes.
- `infra/dev/docker/tests/test_inf_019_local_foundation.py`: 14 offline tests (overlay and command).
- `infra/dev/docker/tests/test_inf_015_redis_auth.py`, `test_erp_040_pin_manifest.py`: the new stack is registered in their stack lists.
- `infra/dev/docker/README.md`: section 4, and the "Known limits" line now says only the dev file lacks a worker and scheduler.

## Real run (this machine, project `seshna-foundation`, image built from cache)
- First `start`: site created, all containers healthy about 6 minutes in; the first try then timed out after the 589 s wait with the plain error naming worker and scheduler, because the probe read RQ's `job.worker_name`, which RQ clears when a job ends. Fixed: the probe now credits the worker whose finished-job count rose. `status` then: all six parts OK (3 s).
- Negative checks on our own stack: worker stopped gives "worker FAIL container not running" and "scheduler FAIL tick cannot be confirmed" (47 s, the job wait); scheduler stopped gives "scheduler FAIL container not running"; scheduler restarted gives "no tick since the scheduler started yet" until a new tick.
- A synthetic ToDo marker written, `stop` (2 s, volumes kept), `start` again: all OK in 93 s, marker still there (count 1).
- No published host port (only container ports); all three networks internal; no process in engine, worker or scheduler has a secret in its arguments.
- Left stopped with its volumes at the end.

## Checks
- `infra/dev/docker/tests`: all modules run side by side. Pass: test_inf_019 (14), test_inf_015_redis_auth (18), test_inf_015_redis_hardening (16), test_erp_020 (9), test_erp_040 (7) and the rest. Not mine and failing the same way without this change: test_erp_046 and one test of test_ce_sec_005 (host pydantic v1 lacks `field_validator`), test_sec_004 import error when run as `tests.<module>` (passes with `discover -s tests`).
- check_docs (0 errors, 1 warning), scan_secrets (0 hits), check_repo_hygiene OK, check_plan_independence OK.
- Each new check broken on purpose in a scratch copy: 16 mutations, all caught (publish a port, engine_internal on the worker, DB password on the worker, dev build target, literal Redis password, weakened headless service, missing memory limit, 0644 secret file, removed mode check, secret folder in the repo, secret on a command line, unredacted output, no time limit, stop deleting volumes, worker off the Redis network, a different base image).

## Not done or not checked
- Size: about 600 changed lines without the log, over the 400 guide; the slice is only worker, scheduler and status.
- Not pushed and no PR: the brief forbids it (RULES 51 asks for a push after each task; the orchestrator pushes).
- A cold image build was not timed (the image came from cache).

## Next step
INF-019 slice 2: backup and restore of the site with a timed, checked restore (new brief).
