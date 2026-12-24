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
- `infra/dev/docker/docker-compose.local.yml`: new overlay on `docker-compose.headless.yml`. Adds `worker` (entrypoint `worker`, SEC-021 sinks) and `scheduler` (`frappe schedule` through `run_bench_command`, so the sinks load first), same headless image build and pins as the engine, networks `data` and `redis_internal` only, only the Redis password, `restart: unless-stopped` (later `"no"`, see the review), `init: true`, health checks, memory limits (worker 1.5 GiB, scheduler 512 MiB; idle 68 and 98 MiB measured). Adds a liveness health check (guarded ping) to the engine; nothing else in the headless services changes (a test compares them).
- `infra/dev/docker/foundation.py`: new command. Secrets in `~/.config/seshna-foundation/<project>.json` (0700 folder, 0600 file, created with O_EXCL, refused if inside the repo or open to group or others), never printed or on a command line; the site is created in-process from the container environment. Start order: database, Redis and engine; site created once (a half-made site is reported, not repaired); scheduler enabled; engine health; then worker and scheduler; then waits for every deep check with a time limit. `status` checks database, both Redis (from the engine), engine site and ping, a real test job taken and finished by this stack's worker, scheduler enabled with a scheduled job run since the scheduler started. `stop` uses `compose stop`; nothing deletes volumes.
- `infra/dev/docker/tests/test_inf_019_local_foundation.py`: 28 offline tests (overlay and command).
- `infra/dev/docker/tests/test_inf_015_redis_auth.py`, `test_erp_040_pin_manifest.py`: the new stack is registered in their stack lists.
- `infra/dev/docker/README.md`: section 4, and the "Known limits" line now says only the dev file lacks a worker and scheduler.

## Real run (this machine, image layers from cache)
- First `start` of project `seshna-foundation`: site created, containers healthy about 6 minutes in, then it stopped at the time limit (589 s wait) with the plain error naming worker and scheduler. Cause: the probe read RQ's `job.worker_name`, which RQ clears when a job ends. Fixed: the probe credits the worker whose finished-job count rose. `status` then: all six parts OK (3 s).
- First failure drills (worker stopped, then scheduler stopped): the worker line falsely failed after the worker restart ("not by this stack's worker"): a worker that registered after the snapshot was not credited. Fixed (count from zero).
- Review round: `status` judged Redis from the engine only and one failure hid the others. Now each Redis is checked in its own container, the probe always prints, and a part that needs a broken one says "cannot be checked while X does not work". Drills on our own stack, each after the stack recovered: redis-cache stopped (only redis-cache and scheduler fail), redis-queue stopped (redis-queue, worker, scheduler), scheduler stopped (scheduler only), mariadb stopped (database, engine ping, worker, scheduler), engine stopped (engine, worker, scheduler), worker stopped (worker, scheduler: tick cannot be confirmed; 48 s for the job wait). Recovery after each restart: 3 to 138 s.
- Persistence: a synthetic ToDo marker written, `stop` (2 s, volumes kept), `start`: all OK in 93 s, marker still there (count 1).
- First start from nothing after all fixes, project `seshna-foundation-first`, while `seshna-foundation` was running: all six OK, 419 s (7 min wall clock), so two projects run side by side.
- No published host port (only container ports); all three networks internal; no process of the running engine, worker or scheduler has a secret in its arguments (while a site is created one has: see the check by the orchestrator); worker idle 68 MiB, scheduler 98 MiB, engine 253 MiB, database 223 MiB.
- Both projects left stopped with their volumes (`seshna-foundation`, `seshna-foundation-first`).

## Check by the orchestrator (Claude Opus 5.6, DevOps thread), after a rebase on main
- `start` on the stored site with newer code: all six parts OK, 95 s, but the patch `cmp_046_uae_invoice_facts` of main was missing on the site and nothing said so. Fixed, tests first: `start` now stops the engine, worker and scheduler, starts the engine on the current code and runs `migrate` before the worker and scheduler start; a failed update stops there; `status` fails the engine line while a patch is missing.
- Real run after the fix, same stack still running: `status` named the missing update (exit 1), `start` applied it, all six OK in 100 s.
- Four deliberate breaks of the new steps in scratch copies: all caught.
- The README said no secret value reaches a command line. True for the four values of the secret file; the engine passes the new site's own database password to the database client as an argument while it creates the site (read in its source, not observed). Now stated in the README (SEC2-031).

## Review round 1 at 52fb04829 (Claude Sonnet 5.5, a different model of the same vendor): changes needed, 2 High, 3 Medium, 4 Low, all fixed
- High: seven of eleven breaks of the `status` logic passed the tests. Now one test changes one fact at a time of a working stack (15 cases), the probe is compiled, and the file owner check is tested.
- High: after a reboot Docker started the worker and scheduler on newer code before the database update. They now have `restart: "no"`; only `start` brings them up. A real reboot was not tried (other work runs on this machine); the policy was read back from Docker.
- Medium: two `start` commands, or a `stop` during a database update, could break the update. Now one at a time for a project (file lock), and both refuse while a site creation or update runs in the engine, also after Ctrl-C.
- Medium: an error text was cut first and cleaned after, so a cut secret could show. Now cleaned first.
- Medium: no way back from a half-made site. The README gives the command; it was run in the drill below.
- Low: safer first write of the secret file, plain errors for a broken file, no `chmod` on a folder it did not create, README and log sentences that said too much, the late notice of a hung scheduler.
- Drill on a throwaway project (`seshna-foundation-check`, removed after it): first start cut off while the site was being created; `start` and `stop` at once refused; the creation went on by itself for about 4 minutes and the next `start` brought all six parts up (101 s); of two starts at once the second was refused; wiped with the README command (no container or volume left); a clean first start then took 408 s. The drill showed one wrong message (creation "failed" while it still ran): fixed, test added.
- 18 deliberate breaks of the checks named here: all caught, one after a missing case was added.

## Review round 2 at 2bfd3d2bb (Claude Sonnet 5.5): approve, 4 Low
It repeated the interruption drill during a real database update on `seshna-foundation`: both commands refused, the update went on, later starts worked. Done after it (text and one test, no change of behaviour): the message says how to stop a step that never ends, the README says that the engine itself runs the newer code after a reboot, the pattern that recognises a running step has its own test. Kept: `stop` for a project that never existed leaves an empty lock file.

## Checks
- `infra/dev/docker/tests`, all modules side by side: test_inf_019 (15, later 28), test_inf_015_redis_auth (18), test_inf_015_redis_hardening (16), test_erp_020 (9), test_erp_040 (7) and the rest pass. Three fail identically on a clean copy of origin/main (checked): test_erp_046 and one test of test_ce_sec_005 (host pydantic v1 has no `field_validator`) and test_sec_004 (import error when run as `tests.<module>`; it passes with `discover -s tests`).
- check_docs (0 errors), scan_secrets (0 hits), check_repo_hygiene OK, check_plan_independence OK.
- Each new check broken on purpose in a scratch copy: 18 mutations, all caught (publish a port, engine_internal on the worker, DB password on the worker, dev build target, literal Redis password, weakened headless service, missing memory limit, 0644 secret file, removed mode check, secret folder in the repo, secret on a command line, unredacted output, no time limit, stop deleting volumes, worker off the Redis network, a different base image, per-part verdict removed, Redis not checked in its own container).

## Not done or not checked
- Size: about 650 changed lines without the log, over the 400 guide; the slice is only worker, scheduler and status.
- Not pushed and no PR: the brief forbids it (RULES 51 asks for a push after each task; the orchestrator pushes).
- A cold image build was not timed (layers came from cache).
- With the database down the site line can still read "ok" (installed apps come from the cache); the engine line fails on its ping anyway.

## Next step
INF-019 slice 2: backup and restore of the site with a timed, checked restore (new brief).
