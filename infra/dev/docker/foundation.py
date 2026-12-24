"""INF-019: start, stop, check, back up and restore the local foundation (headless engine, worker, scheduler).

    python3 infra/dev/docker/foundation.py start|stop|status|backup [--project seshna-foundation] [--timeout 900]
    python3 infra/dev/docker/foundation.py restore --from BACKUP_FOLDER --project NEW_PROJECT

Synthetic data only. `backup` and `restore` live in foundation_recovery.py (README.md, section 4).

`start` creates the local secrets on first run in a private file outside the repository (directory 0700, file
0600; never printed, never on a command line: Compose and the containers get them by environment), starts the
stack in a safe order, creates the synthetic site once (later starts load the current code and apply its database
updates) and waits until every part really works. `status` checks each part. `stop` stops the containers and keeps the volumes. No command deletes a volume. No host port is used,
so it runs beside other stacks.
"""

import argparse
import contextlib
import datetime
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time

DOCKER_DIR = Path(__file__).resolve().parent
REPO = DOCKER_DIR.parents[2]
FILES = ("docker-compose.headless.yml", "docker-compose.local.yml")
SITE = "foundation.localhost"
TICK_WINDOW = 600  # "All" scheduled jobs run every few minutes; a newer tick than this proves it is ticking
SECRETS = {"DB_ROOT_PASSWORD": 32, "ADMIN_PASSWORD": 32, "REDIS_PASSWORD": 32, "ENGINE_INTERNAL_TOKEN": 48}  # bytes
REDACT = set()
DETACHED = False  # True while a backup restarts the stack: its commands run in their own session (no terminal Ctrl-C)

# Runs inside the engine container (python - MODE). Secrets come from the container environment, never argv.
PROBE = r'''
import json, os, sys, time, urllib.request
os.chdir("sites")  # docker compose exec starts in the bench folder (image WORKDIR)
import change_engine.sec_021_rq_sinks as sinks  # SEC-021: the sinks load before any engine code runs
import frappe
mode, site, e = sys.argv[1], os.environ["SITE_NAME"], os.environ
apps = ["erpnext", "hrms", "change_engine"]
if mode == "create":
    sys.argv = ["bench_helper", "frappe", "new-site", site, "--db-host", e["DB_HOST"],
                "--mariadb-user-host-login-scope=%", "--db-root-password=" + e["DB_ROOT_PASSWORD"],
                "--admin-password=" + e["ADMIN_PASSWORD"]] + [a for app in apps for a in ("--install-app", app)]
    sinks.run_bench_command()
if mode == "migrate":
    sys.argv = ["bench_helper", "frappe", "--site", site, "migrate"]
    sinks.run_bench_command()
out = {}
if mode == "versions":  # the code the engine runs, for a backup's manifest
    import importlib
    out["apps"] = {a: importlib.import_module(a).__version__ for a in ["frappe"] + apps}
try:
    if not os.path.isdir(site):
        out["site"] = "missing"
    else:
        frappe.init(site=site)
        frappe.connect()
        installed = frappe.get_installed_apps()
        out["site"] = "ok" if set(apps) <= set(installed) else "incomplete (apps: %s)" % ",".join(installed)
except Exception as exc:
    out["site"] = "broken (%s)" % type(exc).__name__
if mode == "enable" and out["site"] == "ok":
    from frappe.utils.scheduler import enable_scheduler
    enable_scheduler()
    frappe.db.commit()
if mode == "status":
    try:  # the engine answers through the route guard, whatever the state of the site
        req = urllib.request.Request("http://127.0.0.1:8000/api/method/ping", headers={"Host": site})
        out["ping"] = json.load(urllib.request.urlopen(req, timeout=10)) == {"message": "pong"}
    except Exception as exc:
        out["ping"] = type(exc).__name__
if mode in ("status", "versions") and out["site"] == "ok":
    try:
        from frappe.modules.patch_handler import get_all_patches
        done = set(frappe.get_all("Patch Log", filters={"skipped": 0}, pluck="patch"))
        out["pending"] = len(set(get_all_patches()) - done)
    except Exception as exc:
        out["pending"] = type(exc).__name__
if mode == "status" and out["site"] == "ok":
    try:
        from frappe.utils.scheduler import is_scheduler_inactive
        out["scheduler_inactive"] = is_scheduler_inactive(verbose=False)
        last = frappe.db.sql("select max(last_execution) from `tabScheduled Job Type`")[0][0]
        out["tick_age"] = (frappe.utils.now_datetime() - last).total_seconds() if last else None  # site clock
    except Exception as exc:
        out["scheduler_inactive"] = type(exc).__name__
    try:
        from rq import Worker
        from frappe.utils.background_jobs import get_redis_conn
        def done():  # RQ clears job.worker_name at the end; the worker's finished-job count names who ran it
            return {w.name: (w.hostname, w.successful_job_count) for w in Worker.all(connection=get_redis_conn())}
        before = done()
        job = frappe.enqueue("frappe.ping", queue="short", timeout=60)
        for _ in range(45):
            if job.get_status(refresh=True) in ("finished", "failed"):
                break
            time.sleep(1)
        out["job"] = job.get_status(refresh=True)
        out["job_worker"] = ",".join(h for n, (h, c) in done().items() if c > before.get(n, (h, 0))[1])
        out["job_result"] = job.return_value() if out["job"] == "finished" else None
        if out["job"] != "finished":
            job.delete()  # repeated checks must not pile up jobs
    except Exception as exc:
        out["job"] = "not run (%s)" % type(exc).__name__
print("PROBE " + json.dumps(out))
'''


class Failure(Exception):
    pass


def redact(text):
    for value in REDACT:
        text = text.replace(value, "<REDACTED>")
    return re.sub(r"redis://:[^@\s]*@", "redis://:<REDACTED>@", text)


def say(text, err=False):
    print(redact(text), file=sys.stderr if err else sys.stdout, flush=True)


def secrets_path(project):
    base = os.environ.get("SESHNA_FOUNDATION_SECRETS_DIR") or os.path.join(
        os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "seshna-foundation")
    base = Path(base).resolve()
    if base == REPO or REPO in base.parents:
        raise Failure("The secret directory must be outside the repository.")
    return base / f"{project}.json"


def private(path):
    info = path.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise Failure(f"{path} must be yours and closed to group or others (chmod 700 folder, 600 file).")


@contextlib.contextmanager
def only_one(project):
    """One command at a time for a project: two at once could stop the engine during a database update."""
    path = secrets_path(project).with_suffix(".lock")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    private(path.parent)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600), "w") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Failure(f"Another command for project {project} is already running.") from None
        yield


def load_secrets(project, create):
    path = secrets_path(project)
    if not path.exists():
        if not create:
            raise Failure(f"Project {project} has no secret file; run start first.")
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        private(path.parent)
        fresh = {name: secrets.token_urlsafe(size) for name, size in SECRETS.items()}
        part = path.with_suffix(".part")  # renamed when complete, so an interrupted first start leaves no broken file
        part.unlink(missing_ok=True)
        with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as handle:
            json.dump(fresh, handle)
        part.replace(path)
    private(path.parent)
    private(path)
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
        values = {name: stored[name] for name in SECRETS}
    except (ValueError, KeyError, TypeError):
        values = {}
    if not values or not all(isinstance(value, str) and value for value in values.values()):
        raise Failure(f"{path} cannot be read as the secrets of project {project}. Restore it, or start over "
                      "(README.md, section 4).")
    REDACT.update(values.values())
    return values


def stack_env(values):
    env = {k: v for k, v in os.environ.items() if k != "ENGINE_INTERNAL_TOKEN_PREVIOUS"}
    return {**env, **values, "SITE_NAME": SITE}


def run(argv, env=None, timeout=120, stdin=None):
    try:
        return subprocess.run(argv, env=env, input=stdin, capture_output=True, text=True, timeout=timeout, check=False,
                              start_new_session=DETACHED)
    except FileNotFoundError as exc:
        raise Failure(f"The {argv[0]} command was not found. Install Docker Engine with Compose v2.") from exc
    except subprocess.TimeoutExpired as exc:
        raise Failure(f"{' '.join(argv[:6])} ... did not finish within {timeout} s.") from exc


def compose_argv(project, *args):
    flags = [part for name in FILES for part in ("-f", str(DOCKER_DIR / name))]
    return ["docker", "compose", "--project-name", project, "--env-file", os.devnull, *flags, *args]


def compose(project, env, *args, timeout=120, stdin=None):
    return run(compose_argv(project, *args), env=env, timeout=timeout, stdin=stdin)


def tail(result):
    return redact(result.stdout + result.stderr)[-1500:]  # redact first: a cut secret would no longer be recognised


def must(result, what):
    if result.returncode != 0:
        raise Failure(f"{what} failed:\n{tail(result)}")
    return result


def has_volumes(project):
    result = run(["docker", "volume", "ls", "-q", "--filter", f"label=com.docker.compose.project={project}"])
    if result.returncode != 0:  # fail closed: unknown counts as "may hold data"
        raise Failure(f"Docker does not answer, so the data volumes of {project} cannot be checked:\n{tail(result)}")
    return bool(result.stdout.strip())


def probe(project, env, mode, timeout=180):
    try:
        result = compose(project, env, "exec", "-T", "engine", "env/bin/python", "-", mode, stdin=PROBE,
                         timeout=timeout)
    except Failure:
        return {"site": f"probe timed out after {timeout} s"}
    for line in reversed(result.stdout.splitlines()):
        if line.startswith("PROBE "):
            return json.loads(line[6:])
    return {"site": f"probe failed (exit {result.returncode})"}


def containers(project, env):
    result = compose(project, env, "ps", "--all", "--format", "json")
    try:
        text = result.stdout.strip()
        rows = json.loads(text) if text.startswith("[") else [json.loads(x) for x in text.splitlines() if x.strip()]
        return {row["Service"]: row for row in rows}
    except (ValueError, KeyError, TypeError):
        return {}


def restore_marker(project):
    """Present while a restore into the project has not passed its comparison: that copy must not be used."""
    return secrets_path(project).with_suffix(".restoring")


# Steps that change the site and outlive an interrupted command (docker exec goes on without its client).
# The brackets keep grep from matching its own argument. The shells named seshna-* stay alive around their step.
BUSY = {"engine": "create|migrate|restore-prepare|restore-admin|seshna-unta[r]", "mariadb": "seshna-loa[d]"}


def busy(project, env):
    """Whether a site creation, database update or restore step still runs in a container."""
    return any(compose(project, env, "exec", "-T", service, "sh", "-c",
                       f"grep -qszxE '{names}' /proc/[0-9]*/cmdline").returncode == 0
               for service, names in BUSY.items())


def refuse_if_busy(project, env):
    if busy(project, env):
        raise Failure("A site creation, database update or restore step is still running. "
                      "Stopping it now could damage the site: wait a few minutes and try again. If it never ends, "
                      f"stop it by hand: docker stop {project}-engine-1 {project}-mariadb-1")


def uptime(container_id):
    started = run(["docker", "inspect", "-f", "{{.State.StartedAt}}", container_id]).stdout.strip()[:19]
    try:
        begin = datetime.datetime.fromisoformat(started).replace(tzinfo=datetime.timezone.utc)
    except ValueError:
        return 0
    return (datetime.datetime.now(datetime.timezone.utc) - begin).total_seconds()


def check_all(project, env):
    """One line per part: (part, works, plain detail). A part that depends on a broken one says so."""
    rows = containers(project, env)
    running = {name: row.get("State") == "running" for name, row in rows.items()}

    def answers(service, *command):
        return bool(running.get(service)) and compose(project, env, "exec", "-T", service, *command).returncode == 0

    up = {"database": answers("mariadb", "healthcheck.sh", "--connect", "--innodb_initialized")}
    for name in ("redis-cache", "redis-queue"):  # in its own container, with the password from its environment
        up[name] = answers(name, "sh", "-c", 'REDISCLI_AUTH="$REDIS_PASSWORD" redis-cli ping | grep -qx PONG')
    results = [("database", up["database"], "answers" if up["database"] else "not answering")]
    results += [(name, up[name], "authenticated PING answered" if up[name] else "not answering")
                for name in ("redis-cache", "redis-queue")]
    data = probe(project, env, "status") if running.get("engine") else {"site": "not checked (engine not running)"}
    ping, pending = data.get("ping") is True, data.get("pending")
    behind = "" if data["site"] != "ok" or pending == 0 else f", database updates not applied: {pending} (run start)"
    results.append(("engine", ping and data["site"] == "ok" and not behind,
                    f"ping {'answered' if ping else data.get('ping', 'not checked')}, site {data['site']}{behind}"))
    down = [name for name in ("database", "redis-cache", "redis-queue") if not up[name]]
    if not running.get("engine") or data["site"] != "ok":
        down.append("engine")
    blocked = f"cannot be checked while {', '.join(down)} does not work" if down else ""
    worker_id = rows.get("worker", {}).get("ID", "")[:12]
    job_ok = (running.get("worker", False) and data.get("job") == "finished" and data.get("job_result") == "pong"
              and bool(worker_id) and worker_id in data.get("job_worker", ""))
    detail = {"finished": "test job taken and finished", "started": "test job taken but still running (busy)",
              "queued": "test job not taken by any worker"}.get(data.get("job"), f"test job {data.get('job')}")
    if data.get("job") == "finished" and not job_ok:
        detail = "test job finished, but not by this stack's worker"
    if not running.get("worker"):
        detail = "container not running"
    elif blocked and not job_ok:
        detail = blocked
    results.append(("worker", bool(job_ok), detail))
    age, inactive = data.get("tick_age"), data.get("scheduler_inactive")
    if not running.get("scheduler"):
        results.append(("scheduler", False, "container not running"))
    elif blocked:
        results.append(("scheduler", False, blocked))
    elif inactive is not False:
        results.append(("scheduler", False, f"not enabled on the site ({inactive})"))
    elif not job_ok:
        results.append(("scheduler", False, "enabled; tick cannot be confirmed while the worker does not work"))
    else:
        since_start = uptime(rows["scheduler"]["ID"])
        fresh = age is not None and age < min(TICK_WINDOW, since_start)
        why = "" if fresh else (" (no tick since the scheduler started yet)" if age is None or age >= since_start
                                else f" (no tick for over {TICK_WINDOW} s)")
        results.append(("scheduler", fresh, f"enabled, last scheduled job ran {age if age is None else int(age)} s "
                        "ago" + why))
    return results


def wait_for(what, check, deadline, step=5):
    while not check():
        if time.monotonic() >= deadline:
            raise Failure(f"Gave up waiting for {what}.")
        time.sleep(step)


def wait_healthy(project, env, timeout):
    deadline = time.monotonic() + timeout
    while True:
        results = check_all(project, env)
        if all(ok for _, ok, _ in results):
            return results
        if time.monotonic() >= deadline:
            failing = "; ".join(f"{part}: {detail}" for part, ok, detail in results if not ok)
            raise Failure(f"The stack was not healthy within {timeout} s. Still failing: {failing}. "
                          f"Logs: docker compose --project-name {project} logs <part>")
        time.sleep(10)


def report(results):
    for part, ok, detail in results:
        say(f"{part:<12} {'OK' if ok else 'FAIL':<5} {detail}")


def refuse_unverified_copy(project):
    if restore_marker(project).exists():
        raise Failure(f"Project {project} holds a restore that did not finish or did not pass its comparison: do not "
                      "use it. Remove it (README.md, section 4, Backup and restore).")


def engine_up(project, env, timeout):
    """Build, stop the processes that run code, start database, Redis and engine on the current code."""
    must(compose(project, env, "build", timeout=3600), "Building the engine image")
    # A running process keeps the code it loaded, and no job may run while the database is updated.
    must(compose(project, env, "stop", "engine", "worker", "scheduler", timeout=300), "Stopping the old processes")
    must(compose(project, env, "up", "-d", "mariadb", "redis-cache", "redis-queue", "engine", timeout=600),
         "Starting the database, Redis and the engine")
    deadline = time.monotonic() + timeout
    wait_for("the engine to install its app", lambda: compose(
        project, env, "exec", "-T", "engine", "env/bin/python", "-c", "import change_engine").returncode == 0, deadline)


def migrate(project, env):
    result = compose(project, env, "exec", "-T", "engine", "env/bin/python", "-", "migrate", stdin=PROBE, timeout=1800)
    site = probe(project, env, "site")["site"]
    if result.returncode != 0 or site != "ok":
        refuse_if_busy(project, env)
        raise Failure(f"Applying the database updates failed ({site}); the worker and the scheduler stay "
                      f"stopped:\n{tail(result)}")


def start(project, timeout):
    refuse_unverified_copy(project)
    if not secrets_path(project).exists() and has_volumes(project):
        raise Failure(f"Data volumes exist for project {project} but its secret file is missing. New secrets would "
                      "not open the stored database: restore the file or use another --project.")
    env = stack_env(load_secrets(project, create=True))
    refuse_if_busy(project, env)
    began = time.monotonic()
    engine_up(project, env, timeout)
    site = probe(project, env, "site")["site"]
    if site == "missing":
        say(f"Creating the synthetic site {SITE} (first start only, several minutes)...")
        result = compose(project, env, "exec", "-T", "engine", "env/bin/python", "-", "create", stdin=PROBE,
                         timeout=1800)
        site = probe(project, env, "site")["site"]
        if result.returncode != 0 or site != "ok":
            refuse_if_busy(project, env)
            raise Failure(f"Creating the site failed ({site}):\n{tail(result)}")
    elif site == "ok":
        migrate(project, env)
    elif site.startswith("incomplete"):
        raise Failure(f"The site {SITE} is {site}. A half-made site is not repaired automatically: start over "
                      "(README.md, section 4) or use another --project.")
    else:  # a failed check can pass by itself; starting over would delete the data
        raise Failure(f"The site {SITE} could not be checked: {site}. Read the logs (docker compose --project-name "
                      f"{project} logs engine mariadb), then run start again.")
    run_background(project, env, timeout)
    say(f"Started project {project} in {int(time.monotonic() - began)} s.")


def run_background(project, env, timeout):
    """After the database is current: enable the scheduler, start worker and scheduler, wait until all works."""
    probe(project, env, "enable")
    deadline = time.monotonic() + timeout  # a site creation or load before this has its own limit
    start_background(project, env, deadline)
    report(wait_healthy(project, env, max(60, int(deadline - time.monotonic()))))


def healthy(project, env, service):
    return containers(project, env).get(service, {}).get("Health") == "healthy"


def start_background(project, env, deadline, services=("worker", "scheduler")):
    """Each container runs the entrypoint on the shared sites volume (it rewrites common_site_config.json):
    one at a time, the next only once the last is healthy. The worker check needs its process to run, which
    happens only after the entrypoint has finished."""
    wait_for("the engine health check", lambda: healthy(project, env, "engine"), deadline)
    for service in ("worker", "scheduler"):
        if service in services:
            must(compose(project, env, "up", "-d", "--no-deps", service, timeout=600), f"Starting the {service}")
            if service == "worker":
                wait_for("the worker health check", lambda: healthy(project, env, "worker"), deadline)


def stop(project):
    env = stack_env(load_secrets(project, create=False))
    refuse_if_busy(project, env)
    must(compose(project, env, "stop", timeout=300), "Stopping")
    say(f"Stopped project {project}; its data volumes are kept.")


INTERRUPTED = {
    "start": "Interrupted. A site creation or database update already running in the engine goes on: wait a few "
             "minutes, then run start again.",
    "backup": "Interrupted. The backup removes its unfinished folder and starts again what it stopped; it says so if "
              "that fails (then run start). Interrupted at the very end, the backup may be complete: a folder it named "
              "above is complete and valid. After a hard kill (SIGKILL) nothing is cleaned: run start.",
    "restore": "Interrupted. A load already running in a container goes on for a while. The restored copy must not be "
               "used: remove it (README.md, section 4, Backup and restore).",
}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("start", "stop", "status", "backup", "restore"))
    parser.add_argument("--project", default="seshna-foundation")
    parser.add_argument("--from", dest="source", help="restore: the backup folder")
    parser.add_argument("--timeout", type=int, default=900, help="seconds to wait for health, after the image build and again after the site is ready")
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", args.project):
        parser.error("project: lowercase letters, digits, - and _ only")
    if (args.command == "restore") != bool(args.source):
        parser.error("--from is required by restore and used by nothing else")
    try:
        if args.command == "status":
            results = check_all(args.project, stack_env(load_secrets(args.project, create=False)))
            report(results)
            return 0 if all(ok for _, ok, _ in results) else 1
        with only_one(args.project):
            if args.command in ("backup", "restore"):
                import foundation_recovery  # sibling module; imported here so start, stop and status never need it

                if args.command == "backup":
                    foundation_recovery.backup(args.project, args.timeout)
                else:
                    foundation_recovery.restore(args.source, args.project, args.timeout)
            else:
                start(args.project, args.timeout) if args.command == "start" else stop(args.project)
    except Failure as exc:
        say(f"ERROR: {exc}", err=True)
        return 2
    except KeyboardInterrupt:
        say(INTERRUPTED.get(args.command, INTERRUPTED["start"]), err=True)
        return 130
    return 0


if __name__ == "__main__":
    import foundation  # one copy of the module: foundation_recovery imports it, and REDACT must be shared

    sys.exit(foundation.main())
