"""INF-019: start, stop and check the local foundation (headless engine, worker, scheduler). Synthetic data only.

    python3 infra/dev/docker/foundation.py start|stop|status [--project seshna-foundation] [--timeout 900]

`start` creates the local secrets on first run in a private file outside the repository (directory 0700, file
0600; never printed, never on a command line: Compose and the containers get them by environment), starts the
stack in a safe order, creates the synthetic site once and waits until every part really works. `status` checks
each part. `stop` stops the containers and keeps the volumes. No command deletes a volume. No host port is used,
so it runs beside other stacks.
"""

import argparse
import datetime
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
REDACT = set()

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
out = {}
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
if mode == "status" and out["site"] == "ok":
    import redis
    from frappe.utils.scheduler import is_scheduler_inactive
    out["redis"] = {}
    for key in ("redis_cache", "redis_queue"):
        try:
            out["redis"][key] = redis.Redis.from_url(frappe.conf[key], socket_timeout=5).ping()
        except Exception as exc:
            out["redis"][key] = type(exc).__name__
    try:
        req = urllib.request.Request("http://127.0.0.1:8000/api/method/ping", headers={"Host": site})
        out["ping"] = json.load(urllib.request.urlopen(req, timeout=10)) == {"message": "pong"}
    except Exception as exc:
        out["ping"] = type(exc).__name__
    out["scheduler_inactive"] = is_scheduler_inactive(verbose=False)
    last = frappe.db.sql("select max(last_execution) from `tabScheduled Job Type`")[0][0]
    out["tick_age"] = (frappe.utils.now_datetime() - last).total_seconds() if last else None  # site clock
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


def load_secrets(project, create):
    path = secrets_path(project)
    if not path.exists():
        if not create:
            raise Failure(f"Project {project} has no secret file; run start first.")
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(path.parent, 0o700)
        values = {name: secrets.token_urlsafe(size) for name, size in (
            ("DB_ROOT_PASSWORD", 32), ("ADMIN_PASSWORD", 32), ("REDIS_PASSWORD", 32), ("ENGINE_INTERNAL_TOKEN", 48))}
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as handle:
            json.dump(values, handle)
    for item in (path.parent, path):
        info = item.stat()
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise Failure(f"{item} must be yours and closed to group or others (chmod 700 folder, 600 file).")
    values = json.loads(path.read_text(encoding="utf-8"))
    REDACT.update(values.values())
    return values


def stack_env(values):
    env = {k: v for k, v in os.environ.items() if k != "ENGINE_INTERNAL_TOKEN_PREVIOUS"}
    return {**env, **values, "SITE_NAME": SITE}


def run(argv, env=None, timeout=120, stdin=None):
    try:
        return subprocess.run(argv, env=env, input=stdin, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise Failure(f"{' '.join(argv[:6])} ... did not finish within {timeout} s.") from exc


def compose(project, env, *args, timeout=120, stdin=None):
    flags = [part for name in FILES for part in ("-f", str(DOCKER_DIR / name))]
    return run(["docker", "compose", "--project-name", project, "--env-file", os.devnull, *flags, *args],
               env=env, timeout=timeout, stdin=stdin)


def must(result, what):
    if result.returncode != 0:
        raise Failure(f"{what} failed:\n{(result.stdout + result.stderr)[-1500:]}")
    return result


def has_volumes(project):
    result = run(["docker", "volume", "ls", "-q", "--filter", f"label=com.docker.compose.project={project}"])
    return result.returncode != 0 or bool(result.stdout.strip())


def probe(project, env, mode, timeout=180):
    result = compose(project, env, "exec", "-T", "engine", "env/bin/python", "-", mode, stdin=PROBE, timeout=timeout)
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


def uptime(container_id):
    started = run(["docker", "inspect", "-f", "{{.State.StartedAt}}", container_id]).stdout.strip()[:19]
    try:
        begin = datetime.datetime.fromisoformat(started).replace(tzinfo=datetime.timezone.utc)
    except ValueError:
        return 0
    return (datetime.datetime.now(datetime.timezone.utc) - begin).total_seconds()


def check_all(project, env):
    """One line per part: (part, works, plain detail)."""
    rows = containers(project, env)
    running = {name: row.get("State") == "running" for name, row in rows.items()}
    db = running.get("mariadb") and compose(project, env, "exec", "-T", "mariadb", "healthcheck.sh", "--connect",
                                            "--innodb_initialized").returncode == 0
    data = probe(project, env, "status") if running.get("engine") else {"site": "engine not running"}
    results = [("database", bool(db), "answers" if db else "not answering")]
    for part, key in (("redis-cache", "redis_cache"), ("redis-queue", "redis_queue")):
        reply = data.get("redis", {}).get(key)
        results.append((part, reply is True, "authenticated PING answered" if reply is True else f"no answer ({reply})"))
    results.append(("engine", data.get("ping") is True and data["site"] == "ok",
                    f"site {data['site']}, ping {'answered' if data.get('ping') is True else data.get('ping')}"))
    worker_id = rows.get("worker", {}).get("ID", "")[:12]
    job_ok = (running.get("worker", False) and data.get("job") == "finished" and data.get("job_result") == "pong"
              and bool(worker_id) and worker_id in data.get("job_worker", ""))
    detail = {"finished": "test job taken and finished", "started": "test job taken but still running (busy)",
              "queued": "test job not taken by any worker"}.get(data.get("job"), f"test job {data.get('job')}")
    if data.get("job") == "finished" and not job_ok:
        detail = "test job finished, but not by this stack's worker"
    results.append(("worker", bool(job_ok), detail if running.get("worker") else "container not running"))
    age, inactive = data.get("tick_age"), data.get("scheduler_inactive")
    if not running.get("scheduler"):
        results.append(("scheduler", False, "container not running"))
    elif inactive is not False:
        results.append(("scheduler", False, f"not enabled on the site ({inactive})"))
    elif not job_ok:
        results.append(("scheduler", False, "enabled; tick cannot be confirmed while the worker does not work"))
    else:
        fresh = age is not None and age < min(TICK_WINDOW, uptime(rows["scheduler"]["ID"]))
        results.append(("scheduler", fresh, f"enabled, last scheduled job ran {age if age is None else int(age)} s "
                        "ago" + ("" if fresh else " (no tick since the scheduler started yet)")))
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


def start(project, timeout):
    if not secrets_path(project).exists() and has_volumes(project):
        raise Failure(f"Data volumes exist for project {project} but its secret file is missing. New secrets would "
                      "not open the stored database: restore the file or use another --project.")
    env = stack_env(load_secrets(project, create=True))
    began = time.monotonic()
    must(compose(project, env, "build", timeout=3600), "Building the engine image")
    must(compose(project, env, "up", "-d", "mariadb", "redis-cache", "redis-queue", "engine", timeout=600),
         "Starting the database, Redis and the engine")
    deadline = time.monotonic() + timeout
    wait_for("the engine to install its app", lambda: compose(
        project, env, "exec", "-T", "engine", "env/bin/python", "-c", "import change_engine").returncode == 0, deadline)
    site = probe(project, env, "site")["site"]
    if site == "missing":
        say(f"Creating the synthetic site {SITE} (first start only, several minutes)...")
        result = compose(project, env, "exec", "-T", "engine", "env/bin/python", "-", "create", stdin=PROBE,
                         timeout=1800)
        site = probe(project, env, "site")["site"]
        if result.returncode != 0 or site != "ok":
            raise Failure(f"Creating the site failed ({site}):\n{(result.stdout + result.stderr)[-1500:]}")
    elif site != "ok":
        raise Failure(f"The site {SITE} is {site}. It is not repaired automatically; inspect it or use another "
                      "--project.")
    probe(project, env, "enable")
    wait_for("the engine health check", lambda: containers(project, env).get("engine", {}).get("Health") == "healthy",
             deadline)
    must(compose(project, env, "up", "-d", "--no-deps", "worker", "scheduler", timeout=600),
         "Starting the worker and the scheduler")
    results = wait_healthy(project, env, max(60, int(deadline - time.monotonic())))
    report(results)
    say(f"Started project {project} in {int(time.monotonic() - began)} s.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("start", "stop", "status"))
    parser.add_argument("--project", default="seshna-foundation")
    parser.add_argument("--timeout", type=int, default=900, help="seconds to wait for health after the image build")
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", args.project):
        parser.error("project: lowercase letters, digits, - and _ only")
    try:
        if args.command == "start":
            start(args.project, args.timeout)
        elif args.command == "stop":
            env = stack_env(load_secrets(args.project, create=False))
            must(compose(args.project, env, "stop", timeout=300), "Stopping")
            say(f"Stopped project {args.project}; its data volumes are kept.")
        else:
            results = check_all(args.project, stack_env(load_secrets(args.project, create=False)))
            report(results)
            return 0 if all(ok for _, ok, _ in results) else 1
    except Failure as exc:
        say(f"ERROR: {exc}", err=True)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
