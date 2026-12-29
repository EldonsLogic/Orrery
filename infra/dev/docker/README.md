# Development Bench Environment (ERP-001)

Status: development
Owner: partner
Plan ID: ERP-001

## 1. Overview

This directory defines a local, synthetic-data-only Docker development bench for the ERP runtime and change engine. It is not a production deployment or the shared development host (INF-012).

The environment stands up:
1. **Engine**: a digest-pinned Frappe/ERPNext image with HRMS and the local `apps/engine/change_engine` app mounted in editable mode.
2. **Database**: MariaDB configured with `utf8mb4` and InnoDB.
3. **Cache and queue**: two Redis services. The licence review remains open (Q-15).

Compose project names scope containers and volumes. Database and Redis publish no host ports; the engine binds only to IPv4 loopback for local verification. It must not be exposed to customers or the internet (ADR-0016). The internal-only shape with no host port, and the engine's route guard, are in [HEADLESS.md](HEADLESS.md) (ERP-020).


### Redis authentication and network (INF-015)
Both Redis services require a password, and only engine services can reach them.
- **Where the password comes from.** `REDIS_PASSWORD` is minted fresh for every stack by the runner that starts it (`run_real_bench_ci.py`, `isolation/run_isolation_suite.py`, `smoke_headless_engine.py`) with `secrets.token_urlsafe(32)`. `run_real_bench_ci.py --reuse-project` instead takes the running stack's password from the environment, like `ENGINE_INTERNAL_TOKEN`, and stops without it. For a manual bench, generate it as in Step 1. No value is committed or put on a command line; Compose passes it to the containers by name from the environment.
- **What is redacted.** The runners never print the password themselves. Before printing captured child output they replace every password, secret and token value from their environment, and any `redis://:<password>@` credential, with `<REDACTED>`: `run_real_bench_ci.py` failure diagnostics (`compose logs`) and verifier output, `smoke_headless_engine.py` Compose, site-creation and sidecar errors, and `isolation/run_isolation_suite.py` provisioning errors. Not redacted: output the runners stream live (the `compose up --build` output and the CE-SEC-005 and SEC-004 test output) and the engine's own log files. The remaining engine-side risk: Frappe v15 `get_redis_conn` may log the full `redis_queue` URL, password included, on a Redis connection error (`frappe/utils/background_jobs.py`, version-15 branch, accessed 2026-11-21; UNVERIFIED against the pinned image). Treat bench logs as holding the dev bench's Redis password.
- **Where it lives.** In the Redis and engine containers' environment (like the database root password), in an owner-only `/tmp/redis.conf` inside each Redis container (`requirepass`, `protected-mode yes`; never on a command line), and in the bench's `sites/common_site_config.json` (mode 600) as `redis://:<password>@redis-cache:6379` for `redis_cache` and `redis://:<password>@redis-queue:6379` for `redis_queue` and `redis_socketio`.
- **Fail closed.** An empty, non-URL-safe or shorter than 32 characters password stops the Redis containers and the engine entrypoint, so no stack runs with open or weakly protected Redis. Each Redis start removes the old `/tmp/redis.conf` before writing a new one, so a stop and start works on hosts with `fs.protected_regular` set. Restarting a project with a new password recreates all its services together.
- **Network.** Redis is attached only to the internal `redis_internal` network, shared with the engine (and the isolation suite's worker). MariaDB, the gateway-facing `engine_internal` network and any other container cannot reach it, and Redis publishes no host port.
- **Checks.** `verify_dev_bench.py` proves each Redis answers an authenticated PING and refuses an unauthenticated one with `NOAUTH` (an exec error, DNS miss or empty reply fails the check). `smoke_headless_engine.py` proves a container on `engine_internal` cannot reach `redis-cache:6379` or `redis-queue:6379` (DNS miss or connection refused), while the same probe reaches the engine and the engine answers an authenticated PING. `tests/test_inf_015_redis_auth.py` and `tests/test_inf_015_redis_hardening.py` check every Compose stack, the start scripts and the runners offline. To use `redis-cli` by hand: `docker compose ... exec redis-cache sh -c 'REDISCLI_AUTH="$REDIS_PASSWORD" redis-cli ping'`.
- **Residual risk (INF-005).** Code running inside the engine or a worker holds the password and can still read every tenant's keys (key-prefix isolation only). The password sits in the Redis and engine containers' environment, readable through `docker inspect` and `/proc/*/environ` by anyone with Docker or container access. Both Redis services use one shared password on the built-in `default` user, which keeps full admin rights. Production Redis is INF-005's scope: a file-mounted secret and per-service ACL users without `@admin` and `@dangerous`.

### BPL-027 bench class in real-bench CI (BPL-046)
`run_real_bench_ci.py` layers `docker-compose.bpl027-test.yml` on its stack (read-only mounts of `services/blueprint` and `contracts`). As its last phase it installs the pins of `services/blueprint/requirements.txt` except pytest (`jsonschema` among them) into the bench environment, fetched from the package index with transitive dependencies not locked. It then provisions a fresh `bpl027-*.localhost` site and runs `TestBpl027FixtureRealAdapter` inside the engine container with `BPL027_BENCH_SITE` and `REQUIRE_BPL027_LIVE=1`. A failure, any skip, or fewer tests than `BPL027_MINIMUM_TESTS` fails the run. A `--reuse-project` stack must have been started with the same override, or this phase fails.

### Index sync on provisioned sites (BPL-046)
Every site the runner provisions gets the index sync of `scripts/provision_tenant_site.py` (BPL-046): Frappe's own `updatedb` on every table, sending only the `ADD INDEX` statements (the `creation` index of `sort_field = creation` tables, missing `search_index` indexes) and failing on any other DDL, so the engine's first schema sync of a table adds nothing the DDL gate has not approved.

### `CHANGE_ENGINE_ENV` stays unset (ERP-037)
- **Off by default.** The Compose file does not pass this switch to the engine, and it stays unset on every shared or dev bench (partner's decision, 2026-12-10). Unset counts as production.
- **What it does.** Set to `dev` or `test`, it lets the branded documents print Arabic text that no native speaker has reviewed (ADR-0033). While unset, a branded document that needs such text is refused. It also opens other development-only paths: the offline schema simulator, extra opening-import permissions and the adapter's non-production mode (which `development` also turns on).
- **Turning it on** is a founder decision.

---

## 2. Pinned Version Set

[engine-pins.json](engine-pins.json) is the one place the versions, commits and image digests are written (ERP-040). Compose takes the database and cache images and the engine's base image (build argument `ENGINE_BASE_IMAGE`) from it, the Dockerfile reads the HRMS tag and commit from it, and `verify_dev_bench.py` checks the running bench against it. The `FROM` line has no default: a build without the argument stops, and the first build step refuses a value that differs from the manifest. The licence gate resolves the `FROM` from the manifest too. A build without Compose passes the value itself:
```bash
docker build --build-arg "ENGINE_BASE_IMAGE=$(jq -er .services.engine.build.args.ENGINE_BASE_IMAGE infra/dev/docker/engine-pins.json)" infra/dev/docker
```

| Component | Pinned in the manifest as | What the verifier checks | Licence | Role |
|---|---|---|---|---|
| **Frappe Framework** | version, commit, source tree; inside the base image | version and source tree of that commit | MIT | Framework and document metadata |
| **ERPNext** | version, commit, source tree; inside the base image | version and source tree of that commit | GNU GPL v3.0 | Core trading and accounting modules |
| **Frappe HRMS** | version, commit (the build checks it too) | version and commit | GNU GPL v3.0 | HR skeleton |
| **Change Engine** | version; source is `apps/engine/change_engine/` | version | Founder contribution | DDL plan gate, audited apply, runtime policies |
| **Python, Node** | the versions the base image ships | exact version | PSF, MIT | Runtimes |
| **MariaDB** | image tag and digest | server series of the image tag | GNU GPL v2.0 | Relational persistence |
| **Redis** | image tag and digest | password required (not the version) | BSD-3-Clause source; counsel review pending | Cache and queue |

The base image ships Frappe and ERPNext without git data, so the verifier computes the git tree of each source directory in the container and compares it with the tree of the pinned commit. Files that the app's `.gitignore` excludes are not compared. Redis source licence: [upstream](https://github.com/redis/redis/blob/7.2.7/COPYING), accessed 2026-11-11. The pinned images were tested on `linux/amd64`; other architectures are UNVERIFIED.

---

## 3. Quickstart

### Prerequisites
- Docker Engine, Compose v2 and Buildx on a `linux/amd64` development machine. The local foundation (section 4) needs Docker Engine 25 or newer (`start_interval` in its health checks).
- A free loopback port, unique Compose project name, and synthetic-only credentials. Docker access grants control over the host; use a trusted local account.

### Step 1: Configure the local project
From the repository root, choose a project and enter unique local-only passwords without putting them in shell history:
```bash
export COMPOSE_PROJECT_NAME=platform-local
export SITE_NAME=synthetic.localhost
export ENGINE_PORT=18111
read -rsp 'Local database root password: ' DB_ROOT_PASSWORD
printf '\n'
read -rsp 'Local site administrator password: ' ADMIN_PASSWORD
printf '\n'
REDIS_PASSWORD="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
export DB_ROOT_PASSWORD ADMIN_PASSWORD REDIS_PASSWORD
```
Keep credentials in a local secret store outside the repository. Never use real customer or pilot data.

### Step 2: Build and Start Services
```bash
docker compose --env-file /dev/null -f infra/dev/docker/docker-compose.dev.yml up -d --build
```

### Step 3: Create a synthetic site
Wait for the engine to start, then run this once for the chosen site. It creates a database inside this Compose project's volume.
```bash
docker compose --env-file /dev/null -f infra/dev/docker/docker-compose.dev.yml exec -T engine sh -ec \
  'bench new-site "$SITE_NAME" --db-host "$DB_HOST" --mariadb-user-host-login-scope=% --db-root-password "$DB_ROOT_PASSWORD" --admin-password "$ADMIN_PASSWORD" --install-app erpnext --install-app hrms --install-app change_engine'
```
Dev bench only: the passwords come from the container's environment, so they are not typed on your command line, but the `bench new-site` process inside the container carries them as arguments, visible to anyone who can list processes in that container. Do not reuse this pattern for any shared or hosted environment.

---

### Step 4: Verify the running site
```bash
python3 infra/dev/docker/verify_dev_bench.py
```
The verifier checks the selected project's running engine, site database and installed apps, app versions, the HRMS commit, the Frappe and ERPNext sources, the Python and Node versions, the MariaDB series (all against `engine-pins.json`), both Redis services, and that the site answers `/api/method/ping` on `127.0.0.1:${ENGINE_PORT}` (default 8000; set `ENGINE_PORT` if you changed it). It does not prove tenant isolation, accounting correctness, or adapter conformance. The separate automated regression tests live in `infra/dev/docker/tests/`.

### Known limits of this spike
- HRMS is pinned to a commit, but its transitive Python dependencies are installed without a lock file or hashes, so a rebuild can pull newer versions of them.
- The dev Compose file alone runs no worker, scheduler or socketio service, so background and scheduled jobs never run there. The local foundation (section 4) runs the worker and scheduler; realtime updates run nowhere.

Stop only the selected project with `docker compose --env-file /dev/null -f infra/dev/docker/docker-compose.dev.yml stop`. Its synthetic volumes remain; removing volumes destroys their data.

---

## 4. Local foundation: one command (INF-019)

`foundation.py` runs the headless shape (`docker-compose.headless.yml`, the shape hosted environments must use) plus `docker-compose.local.yml`, which adds one background worker and one scheduler. Synthetic data only, no cloud. Staging (INF-004) is meant to reuse this shape.
```bash
python3 infra/dev/docker/foundation.py start    # first run: builds, creates secrets and the site foundation.localhost
                                                # run it again after a code change
python3 infra/dev/docker/foundation.py status   # one line per part, exit 0 only when all work
python3 infra/dev/docker/foundation.py stop     # stops the containers, keeps the data
python3 infra/dev/docker/foundation.py backup   # a checked copy of the site in a private folder
python3 infra/dev/docker/foundation.py restore --from <backup folder> --project <new project>
```
- **Project.** Compose project `seshna-foundation`; another name with `--project`. No service publishes a host port, so it runs beside other stacks. The worker and scheduler sit only on the internal `data` and `redis_internal` networks and get only the Redis password in their environment. They also mount the site files, which hold the site's own database password, as the engine does.
- **Secrets.** On first start, a file `~/.config/seshna-foundation/<project>.json` (or `$XDG_CONFIG_HOME`, or `SESHNA_FOUNDATION_SECRETS_DIR`) is created with mode 600 in a 700 folder. It must be outside the repository. The values are never printed or put on a command line; Compose and the containers get them by environment, and the site is created in-process from that environment. One value is outside this rule: while the engine creates a site, it passes that site's own generated database password to the database client as an argument inside the container for a moment (upstream behaviour; the open gap SEC2-031 in `docs/security/secrets-management.md`). If the data volumes exist but the file is gone, `start` stops: new secrets would not open the old database. If Docker does not answer, `start` says so and stops too.
- **After a code change.** Run `start` again, also when the stack is running: it stops the engine, worker and scheduler (a running job gets 60 seconds to finish), starts the engine on the current code, applies the database updates with the worker and scheduler still stopped, then starts the worker and, once it is healthy, the scheduler (both rewrite the shared site settings file when they start, so never together). If an update fails, `start` stops there and shows the error.
- **After a reboot.** Docker brings back the database, both Redis and the engine, not the worker and scheduler: they could run jobs on newer code before the database is updated. The engine itself does run the newer code then, and `status` says so. Run `start`. For the same reason a crashed worker or scheduler stays down until `start`; `status` shows it.
- **Interrupting `start`.** A site creation or database update that has begun goes on inside the engine after Ctrl-C. `start` and `stop` refuse to run until it ends (their message says how to stop one that never does), and only one of them runs at a time for a project.
- **Other checkouts.** Every checkout (each git worktree) uses the same project name and secret file by default but mounts its own code, so `start` from another worktree updates the same site's database with that branch's code. Use `--project` per worktree to keep them apart.
- **When a check fails.** A failed or timed-out check of the site, or a database error, can pass by itself: read the logs (`docker compose -p seshna-foundation logs engine mariadb`) and run `start` again. Start over only for a half-made (incomplete) site that you made yourself on the dev bench.
- **Starting over.** A half-made site is not repaired. Only for a project you made yourself on the dev bench, with synthetic data only: this removes the project's volumes, so every site in that project and all its data, and the next `start` makes a new site: `docker compose -p seshna-foundation down --volumes` (with `-p` naming your own project).
- **What `status` checks.** Database answers; each Redis answers an authenticated PING in its own container; the engine answers the ping through the route guard, its site exists with its apps and no patch of the current code is missing (other changes of the data model are not detected, but every `start` applies them); a test job is taken and finished by this stack's worker; the scheduler is enabled on the site and a scheduled job ran after the scheduler started (within 10 minutes). A part that needs a broken one says it cannot be checked, instead of failing on its own. A scheduler or worker that hangs without stopping is noticed late: the scheduler after up to 10 minutes.
- **Waiting.** `start` waits at most `--timeout` seconds (default 900) after the image build, then names the failing parts. A first start (image layers already built) took 7 minutes on the INF-019 run, most of it creating the site, and a later start about 100 seconds, database updates included. Creating the site has its own limit of 30 minutes, and the health wait starts again after it.
- **Limits.** Health checks and memory limits for the worker (1.5 GiB, idle 68 MiB, jobs fork from it) and the scheduler (512 MiB, idle 98 MiB). No command deletes a volume; removing the volumes destroys the synthetic data.

### Backup and restore (INF-019)

An operator command on the developer's machine, with no route and no customer path (ADR-0074 rule 5). Synthetic data only. Code: `foundation_recovery.py`.

- **Where a backup goes.** `~/.local/share/seshna-foundation/backups/<project>/<UTC time>/` (or `$XDG_DATA_HOME`, or the base in `SESHNA_FOUNDATION_BACKUP_DIR`), outside the repository (checked) and outside Docker. Folders 700, files 600. It is written under a hidden temporary name (`.<time>.part`) and renamed only when complete, so an interrupted or failed backup never looks finished; the temporary folder is removed after an error or Ctrl-C. **The folder is as sensitive as the secret file**: it holds the site's encryption key and all its data, unencrypted. Old backups are not deleted automatically.
- **What it holds.** `database.sql` (full dump), `public-files.tar`, `private-files.tar`, `site.json` (the site's `encryption_key` and nothing else; other site settings are named at backup and left out, and a restore refuses a backup that holds more, also one made before this rule) and `manifest.json`: format version, UTC time, site, app versions and commits, SHA-256 and size of every file, the hash of every site file, exact row count and `CHECKSUM TABLE` of every table, the next value of every sequence. No table is left out of the comparison. Table definitions, indexes and AUTO_INCREMENT counters are covered by the dump's hash only, not compared one by one. Views, triggers, routines and events are refused, because the comparison does not cover them (the site has none). The dump has no comments (they would name the old database); its fixed last line and the dump's exit code show it is complete.
- **While it runs.** The engine, worker and scheduler are stopped, so nothing writes to the site and the dump, the files and the manifest describe the same data. After the backup, also after an error, Ctrl-C, `kill` (SIGTERM) or a closed terminal (SIGHUP), the engine is started again, then the worker once the engine is healthy, then the scheduler if it was running. While they start, further signals are ignored and the Docker commands run in their own session, so a second Ctrl-C does not stop them halfway. If starting them fails, the command says so and that the stack may be stopped: run `start`. Interrupted at the very end, a backup may already be complete; a folder the command named is complete and valid. A hard kill (SIGKILL, or the machine losing power) cannot be handled: the engine, worker and scheduler stay stopped and a hidden `.part` folder stays; `start` brings the stack back, and the next backup removes such folders of its project and says so. Because they start again on the code mounted now and without a database update, `backup` refuses, before it stops anything, a project that is not running, one whose database updates (patches) of the current code are not applied, one that runs another checkout's code, and uncommitted change engine code (a restore could not prove which code made the backup). Other changes of the data model, without a patch, are not detected, as in `status`. A site with encrypted values but no `encryption_key` is refused (a new site makes its key at first use), and so is a table with a FLOAT column, named in the message: a dump prints FLOAT with fewer digits than it stores, so the comparison would refuse every copy.
- **Restore.** Only into a new project: one with data volumes or a secret file is refused, and no restore replaces a site in place. Drill: back up A, stop A, restore into B. In order: every check that needs no Docker (exactly the five file names, regular private files, no symbolic links, a known format, every hash and size, the archive entries, no app newer than the current code, and the change engine commit of the backup an ancestor of this checkout's HEAD without uncommitted changes); then new secrets for B; database, Redis and engine; an empty site with its own database name and password; the data loaded; the copy compared with the manifest (rows, checksums, sequences, site files); only then the Administrator password set to B's own `ADMIN_PASSWORD` (inside the engine, from its environment), the database updates, the worker and the scheduler, and the full health check.
- **When a restore fails or is interrupted.** Until the comparison has passed and the Administrator password is B's own, a failure exits non-zero and says the copy must not be used, and the worker and scheduler are never started. A marker next to the secret file (`<project>.restoring`) stays until then, and `start` and `backup` refuse that project while it exists (also after Ctrl-C; a load that has begun goes on inside the containers for a while, and `start` and `stop` see it). A failure after that point (database updates, health) is handled like a failed `start`. Remove such a copy: `docker compose -p <project> down --volumes`, then delete `<project>.json`, `<project>.restoring` and `<project>.lock` in the secret folder.
- **Large rows.** The database server, the dump and the load use one packet size, 1 GiB, the largest MariaDB accepts, so any row the engine can write fits. In the dump a binary value doubles (hex), so a binary value over about 512 MiB would not load; the restore then fails and refuses the copy.
- **Only your own backups.** The load runs no client commands from the dump (`--binary-mode`), but the hashes only prove that the files match their manifest, not who made them: restore only backups you made yourself.
- **Passwords.** No password goes on a command line: the dump, the load and the queries read the database root password from the database container's environment (`MYSQL_PWD`), and the restore creates the site's database user in-process. The upstream site `backup` and `restore` commands are not used.
- **Measured** (INF-019 run, a new site with one note, one public and one private file and one encrypted value: 854 tables, a 9 MB dump): backup 17 s (stop 1 s, dump, files and checksums side by side 2.3 s, engine and worker started again and healthy, scheduler started, 13 s); restore 177 s (image and engine 31 s, data and files loaded side by side 46 s, comparison 1.4 s, database updates 18 s, worker, scheduler and full health check 79 s, most of it waiting for the first scheduler tick). After a backup the scheduler's first tick is not waited for; `status` shows it a few minutes later.
- **Not covered here.** Per-tenant backups and point-in-time restore (DAT-004), drills on production (DAT-005), the journal re-anchor after a restore (SEC-040; no head anchor store is wired today), cloud storage, encryption of the backup folder, schedules.
