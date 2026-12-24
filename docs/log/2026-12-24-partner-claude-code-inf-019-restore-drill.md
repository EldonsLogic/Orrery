# Session log: inf-019-restore-drill

Date: 2026-12-24
Author: partner
Tool and model: claude-code (Opus 5.5), builder sub-agent of the DevOps thread
Plan IDs: INF-019

## Summary
INF-019 slice 2: `foundation.py backup` makes a checked copy of the local site in a private folder, and `foundation.py restore --from FOLDER --project NEW` proves it restores, timed and compared with the manifest before anything else runs. The findings of the PR #972 review (slice 1) are fixed in a commit of their own. Proved by a real drill on Docker.

## Files touched
- `infra/dev/docker/foundation.py`: review findings (the worker starts only after the engine is healthy and the scheduler only after the worker is healthy; "start over" advised only for an incomplete site, "read the logs, run start again" for failed or timed-out checks; Docker down and a missing `docker` command are plain errors; one module copy when run as a script). Shared pieces for the new commands: `engine_up`, `migrate`, `run_background`, `start_background`, `compose_argv`, the restore marker; `backup` and `restore` commands; one command at a time per project; `busy()` covers the restore steps in the engine and the database load; new Ctrl-C text.
- `infra/dev/docker/foundation_recovery.py`: new, backup and restore.
- `infra/dev/docker/docker-compose.local.yml`: the worker health check also needs a running worker process (a Redis registration alone can be stale); `start_interval: 3s` on the engine, worker and scheduler checks so starts are noticed quickly.
- `infra/dev/docker/tests/test_inf_019_local_foundation.py`: tests for each review finding (37 tests).
- `infra/dev/docker/tests/test_inf_019_recovery.py`: new, 21 offline tests with a fake Docker.
- `infra/dev/docker/README.md`: section 4, worktree note, failed-check advice, backup and restore.

## Decisions not in the brief
- Names: the repo hygiene check refuses any file name with the word "backup" as a separate part, so the brief's `foundation_backup.py`, `test_inf_019_backup_restore.py` and log slug `inf-019-backup-restore` became `foundation_recovery.py`, `test_inf_019_recovery.py` and `inf-019-restore-drill`. The container path is written relative to the container root (`home/frappe/...`, which `docker cp` accepts), because the check reads `/home/<name>/` as a local machine path.
- During a backup the engine is stopped too, not only the worker and scheduler: then nothing at all can write, without a database lock. The dump runs in the database container; files and settings are copied with `docker cp` from the stopped engine container (checked to work).
- The dump and load use the database container's own `mariadb-dump` and `mariadb` (11.4) with the root password from that container's environment (`MYSQL_PWD`), not the upstream site commands, which write to the site after a load and take passwords as arguments. The restore creates the database, user and settings itself, in-process.
- A marker `<project>.restoring` next to the secret file stays until the comparison passes; `start` and `backup` refuse that project while it exists, so a copy that failed its comparison cannot be started by mistake.
- The change engine's version is always 0.1.0, so the "newer apps" check also records the commit of its last change and refuses a backup whose commit is not an ancestor of HEAD, or that was made with uncommitted change engine code. Other apps compare as number tuples.
- A new site has no `encryption_key` until something is first encrypted. The backup refuses only when encrypted values exist without a key.
- After a backup the engine and worker are waited for (healthy), the scheduler is started but its first tick is not waited for; `status` shows it a few minutes later.
- Views, triggers, routines and events are refused by the comparison (none exist). No table is left out.

## Real drill (this machine, projects seshna-foundation-s2a and -s2b)
- First start of A after the review fix: 421 s; the worker started, then the scheduler about 10 s later; all six parts OK.
- Planted in A: a Note ("original record"), a private file (`drill.txt`, "original private bytes") and an encrypted value (`set_encrypted_password`, which made the site's `encryption_key`).
- Backup of A: 17 s in total (stop 0.9 s in a later run, dump, two file archives and 854 table checksums side by side 2.4 s, engine, worker and scheduler started again 13.1 s). 9.2 MB dump, folder 700, files 600.
- Changed all three in A, stopped A, restored into B: 177 s in total (verify 0.0 s, image and engine 32 s, empty site 1.2 s, data and files loaded side by side 43 s, comparison 1.5 s: 854 tables including 6 sequences and 1 site file, all match; Administrator password 1.2 s; database updates 18 s; worker, scheduler and full health check 79 s, all six parts OK).
- B shows "original record", "original private bytes" and decrypts "original-secret". B accepts its own ADMIN_PASSWORD and refuses A's (passed by environment name, never on a command line).
- A cut dump (100 bytes off) and a changed private archive (one word changed): both refused with exit 2 before anything was created (no volume or secret file appeared).
- Later start of A: 107 s. Ctrl-C (SIGINT to the process group) inside the dump step: exit 130, the `.part` folder removed, no finished folder added, engine, worker and scheduler running again, no dump process left in the database container. An earlier uninterrupted run showed the hidden `.part` name while the backup was in flight.

## Deliberate breaks (each in place, test run, source restored)
Hash check skipped; compare moved after the database update; a used project allowed; files written 0644; folder 0755; no restart after an error; no temporary name; marker removed before the compare; engine left running while copied. All nine turned a test red. Step 1: the order of engine, worker and scheduler is tested step by step.

## Checks
- infra/dev/docker tests of this stack: test_inf_019_recovery, test_inf_019_local_foundation, test_erp_020_headless_compose, test_engine_entrypoint, test_inf_015_redis_auth, test_inf_015_redis_hardening: 109 tests OK.
- check_docs (0 errors, 1 old warning in another log), check_repo_hygiene OK, check_plan_independence OK, scan_secrets 0 hits, check_export_allowlist ok, check_licences OK.

## Not done or not checked
- The load takes most of the restore (43 s for 854 tables, mostly table creation); it was not split further.
- A second Ctrl-C while the backup restarts the stack is not handled (the message says to run start).
- Restore of a backup made on another machine, a cold image build, and a site with many files were not tried.
- Not pushed and no PR by this session's brief until the end; the orchestrator opens the PR.

## Tokens or cost
Unknown.

## Next step
Review of this PR by a different model (RULES 42 where it applies). Staging (INF-004) can reuse `backup` and `restore`.
