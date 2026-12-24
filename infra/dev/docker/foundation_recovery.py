"""INF-019 slice 2: back up the local site and prove that the copy restores. Run through foundation.py:

    python3 infra/dev/docker/foundation.py backup [--project P]
    python3 infra/dev/docker/foundation.py restore --from FOLDER --project NEW

A backup is a private folder outside the repository and outside Docker: the database dump, the public and private
files, the site settings the data needs (the encryption key, never the old database name or password) and
manifest.json (hash and size of every file, rows and checksum of every table, hash of every site file). While it
runs, the engine, worker and scheduler are stopped, so nothing writes to the site; they are started again after it,
also after an error or Ctrl-C. A restore goes only into a new project, checks every hash before it creates
anything, and compares the loaded copy with the manifest before any database update, worker or scheduler.
Synthetic data only; an operator command, no route (ADR-0074 rule 5).
"""

import concurrent.futures
import contextlib
import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess
import tarfile
import tempfile
import time

import foundation as f

FORMAT = 1
DATA = ("database.sql", "public-files.tar", "private-files.tar", "site.json")
NAMES = DATA + ("manifest.json",)
SITE_DIR = f"home/frappe/frappe-bench/sites/{f.SITE}"  # in the engine container; docker cp reads it from /
# Without comments (they name the old database) the footer line that restores the SQL mode marks a complete dump;
# a few lines follow it (11.4: character set, NOTE_VERBOSITY), so it is looked for near the end.
DUMP_END = b"/*!40101 SET SQL_MODE=@OLD_SQL_MODE */;\n"
# The largest packet MariaDB accepts, for the server (docker-compose.local.yml), the dump and the load: any row the
# engine can write fits it. In the dump a binary value doubles (hex), so one over about 512 MiB would not load.
PACKET = "1G"
# The root password stays in the database container's environment; argv carries only the database name.
SQL_SH = 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mariadb -uroot -N -B --default-character-set=utf8mb4 "$1"'
DUMP_SH = ('MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mariadb-dump -uroot --single-transaction --routines --events '
           f'--triggers --hex-blob --skip-comments --max-allowed-packet={PACKET} --default-character-set=utf8mb4 "$1"')
# No exec: the shell, named seshna-load or seshna-untar, stays alive so that busy() sees the step.
# --binary-mode and --sandbox: no client command from the file runs (a crafted "\\!" line would start a shell as
# root); each alone blocked it on the 11.4 client, both are kept.
LOAD_SH = ('MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mariadb -uroot --binary-mode --sandbox '
           f'--max-allowed-packet={PACKET} --default-character-set=utf8mb4 "$1"; exit $?')
UNTAR_SH = 'cd "sites/$SITE_NAME/$1" && tar -xf - --no-same-owner --no-same-permissions; exit $?'

# Runs in the engine (python - MODE); the backup's site settings arrive appended to this text on stdin, never argv.
RESTORE = r'''
import hashlib, json, os, secrets, sys
os.chdir("sites")
import change_engine.sec_021_rq_sinks  # noqa: F401  SEC-021: the sinks load before any engine code runs
mode, site, e = sys.argv[1], os.environ["SITE_NAME"], os.environ
out = {}
if mode == "restore-prepare":  # an empty site: its own database, user and password; the backup's settings
    import pymysql
    if os.path.exists(site):
        raise SystemExit("the site folder exists already")
    name, password = "_" + secrets.token_hex(8), secrets.token_urlsafe(24)
    con = pymysql.connect(host=e["DB_HOST"], port=int(e["DB_PORT"]), user="root", password=e["DB_ROOT_PASSWORD"])
    with con.cursor() as cur:
        cur.execute("CREATE DATABASE `%s` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci" % name)
        cur.execute("CREATE USER %s@'%%' IDENTIFIED BY %s", (name, password))
        cur.execute("GRANT ALL PRIVILEGES ON `%s`.* TO %%s@'%%%%'" % name, (name,))
    con.commit()
    for folder in ("public/files", "private/files", "private/backups", "locks", "logs"):
        os.makedirs(os.path.join(site, folder))
    config = {**SETTINGS, "db_name": name, "db_password": password}
    with os.fdopen(os.open(os.path.join(site, "site_config.json"), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as fh:
        json.dump(config, fh, indent=1)
    out["db"] = name
if mode == "restore-admin":  # the stored password came from the old site; the new project has its own
    import frappe
    from frappe.utils.password import update_password
    frappe.init(site=site)
    frappe.connect()
    update_password("Administrator", e["ADMIN_PASSWORD"])
    frappe.db.commit()
    out["admin"] = "set"
print("RESTORE " + json.dumps(out))
'''


# Hash of every site file, as the manifest lists them. Needs no engine code; runs on the volume or in the engine.
HASH = r'''
import hashlib, json, os, sys
site, files = sys.argv[1], {}
for top in ("public/files", "private/files"):
    for root, dirs, names in os.walk(os.path.join(site, top)):
        for n in names + [d for d in dirs if os.path.islink(os.path.join(root, d))]:
            path = os.path.join(root, n)
            if os.path.islink(path) or not os.path.isfile(path):
                files[os.path.relpath(path, site)] = "not a regular file"
                continue
            with open(path, "rb") as fh:
                files[os.path.relpath(path, site)] = {"sha256": hashlib.file_digest(fh, "sha256").hexdigest(),
                                                      "size": os.path.getsize(path)}
print("HASHES " + json.dumps(files))
'''
KEEP = ("encryption_key",)  # the only site setting the data needs; others are named and left out


class Clock:
    """Prints the time of each step and the total."""

    def __init__(self, what):
        self.what, self.began = what, time.monotonic()

    def step(self, name, work, *args):
        began = time.monotonic()
        result = work(*args)
        f.say(f"  {time.monotonic() - began:7.1f} s  {name}")
        return result

    def total(self):
        f.say(f"  {time.monotonic() - self.began:7.1f} s  {self.what} in total")


def private_dir(path):
    for level in reversed([path, *path.parents]):  # every folder this command creates is 0700, not only the last
        if not level.exists():
            level.mkdir(mode=0o700)
    f.private(path)
    return path


def backups_dir(project):
    base = os.environ.get("SESHNA_FOUNDATION_BACKUP_DIR") or os.path.join(
        os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "seshna-foundation", "backups")
    base = Path(base).resolve()
    if base == f.REPO or f.REPO in base.parents:
        raise f.Failure("The backup directory must be outside the repository.")
    return base / project


def new_file(path):
    return os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb")


def pipe(argv, env, out=None, source=None, timeout=1800):
    """Stream a command's output into a new private file, or a file into its input; nothing large in memory."""
    with (new_file(out) if out else open(os.devnull, "wb")) as sink, \
            (open(source, "rb") if source else open(os.devnull, "rb")) as feed, tempfile.TemporaryFile() as errors:
        try:  # errors go to a private unnamed file; only their tail is read
            result = subprocess.run(argv, env=env, stdin=feed, stdout=sink, stderr=errors, timeout=timeout,
                                    check=False)
        except subprocess.TimeoutExpired as exc:
            raise f.Failure(f"{' '.join(argv[:6])} ... did not finish within {timeout} s.") from exc
        if result.returncode != 0:
            errors.seek(max(0, errors.seek(0, os.SEEK_END) - 3000))
            raise f.Failure(f"{argv[-3:]} failed:\n{f.redact(errors.read().decode(errors='replace'))[-1500:]}")


def hash_files(project, env, volume=None, image=None):
    """The site files' hashes: from the site volume (read-only, no network) while the engine is stopped, or from
    the running engine of a restore."""
    argv = (["docker", "run", "--rm", "--network", "none", "-v", f"{volume}:/sites:ro", "--entrypoint", "python3",
             image, "-c", HASH, f"/sites/{f.SITE}"] if volume else
            f.compose_argv(project, "exec", "-T", "engine", "env/bin/python", "-c", HASH, f"sites/{f.SITE}"))
    result = f.must(f.run(argv, env=env, timeout=900), "Hashing the site files")
    return json.loads([line for line in result.stdout.splitlines() if line.startswith("HASHES ")][-1][7:])


def exec_argv(project, service, script, *args):
    return f.compose_argv(project, "exec", "-T", service, "sh", "-c", script, *args)


def query(project, env, db, text):
    result = f.must(f.compose(project, env, "exec", "-T", "mariadb", "sh", "-c", SQL_SH, "seshna-sql", db,
                              stdin=text, timeout=900), "A database query")
    return [line.split("\t") for line in result.stdout.splitlines() if line]


def table_facts(project, env, db):
    """Exact rows and CHECKSUM TABLE of every table, the next value of every sequence. Anything else is refused."""
    kinds = dict(query(project, env, db, "SELECT TABLE_NAME, TABLE_TYPE FROM information_schema.TABLES "
                                         "WHERE TABLE_SCHEMA = DATABASE();"))
    others = query(project, env, db, "SELECT 'routine', ROUTINE_NAME FROM information_schema.ROUTINES WHERE "
                   "ROUTINE_SCHEMA = DATABASE() UNION ALL SELECT 'trigger', TRIGGER_NAME FROM information_schema."
                   "TRIGGERS WHERE TRIGGER_SCHEMA = DATABASE() UNION ALL SELECT 'event', EVENT_NAME FROM "
                   "information_schema.EVENTS WHERE EVENT_SCHEMA = DATABASE();")
    others += [[kind, name] for name, kind in kinds.items() if kind not in ("BASE TABLE", "SEQUENCE")]
    if others:
        raise f.Failure(f"The database holds objects the comparison does not cover: {others[:5]}")
    name = sorted(kinds)

    def q(n):
        return "`" + n.replace("`", "``") + "`"

    def lit(n):
        return "'" + n.replace("\\", "\\\\").replace("'", "''") + "'"

    tables = [n for n in name if kinds[n] == "BASE TABLE"]
    text = "".join(f"SELECT 'rows', {lit(n)}, COUNT(*) FROM {q(n)};" for n in tables)
    text += "".join(f"SELECT 'next', {lit(n)}, next_not_cached_value FROM {q(n)};" for n in name if n not in tables)
    text += f"CHECKSUM TABLE {', '.join(q(n) for n in tables)} EXTENDED;" if tables else ""
    facts = {n: {} for n in name}
    for row in query(project, env, db, text):
        if row[0] in ("rows", "next"):
            facts[row[1]][row[0]] = int(row[2])
        else:  # db.table  checksum
            facts[row[0].split(".", 1)[1]]["checksum"] = row[1]
    return facts


def read_site_config(engine_id, env):
    """The site's settings, read from the (stopped) engine container; kept in memory only."""
    try:
        result = subprocess.run(["docker", "cp", f"{engine_id}:{SITE_DIR}/site_config.json", "-"], env=env,
                                capture_output=True, timeout=120, check=True)
        return json.loads(tarfile.open(fileobj=io.BytesIO(result.stdout)).extractfile("site_config.json").read())
    except (subprocess.SubprocessError, OSError, ValueError, tarfile.TarError, AttributeError) as exc:
        raise f.Failure(f"The site settings could not be read ({type(exc).__name__}).") from None


def tar_files(path, prefix):
    """{site path: hash and size} of a files archive; only folders and regular files under files/ pass."""
    found = {}
    try:
        with tarfile.open(path, "r:") as archive:
            for member in archive:
                parts = member.name.split("/")
                if parts[0] != "files" or ".." in parts or "" in parts[1:] or not (member.isdir() or member.isfile()):
                    raise f.Failure(f"{path.name} holds an entry that is not allowed: {member.name!r}")
                if member.isfile():
                    digest = hashlib.file_digest(archive.extractfile(member), "sha256").hexdigest()
                    found[f"{prefix}/{member.name}"] = {"sha256": digest, "size": member.size}
    except tarfile.TarError as exc:
        raise f.Failure(f"{path.name} is not a complete tar archive ({exc}).") from None
    return found


def file_facts(path):
    with open(path, "rb") as fh:
        return {"sha256": hashlib.file_digest(fh, "sha256").hexdigest(), "size": path.stat().st_size}


def current_versions():
    """The app versions of the current code, and the commit of the change engine's last change."""
    pins = json.loads((f.DOCKER_DIR / "engine-pins.json").read_text(encoding="utf-8"))["x-pins"]["apps"]
    init = (f.REPO / "apps/engine/change_engine/change_engine/__init__.py").read_text(encoding="utf-8")
    apps = {name: {"version": pin["version"], "commit": pin.get("commit")} for name, pin in pins.items()}
    apps["change_engine"]["version"] = re.search(r'__version__ = "([^"]+)"', init).group(1)
    git = ["git", "-C", str(f.REPO)]
    commit = f.run([*git, "log", "-1", "--format=%H", "--", "apps/engine/change_engine"]).stdout.strip()
    dirty = f.run([*git, "status", "--porcelain", "--", "apps/engine/change_engine"]).stdout.strip()
    apps["change_engine"].update(commit=commit or None, uncommitted=bool(dirty))
    return apps


def number(version):
    return tuple(int(part) for part in version.split("."))


def refuse_newer_apps(saved):
    current = current_versions()
    for app, entry in saved.items():
        now = current.get(app)
        try:
            newer = now is None or number(entry["version"]) > number(now["version"])
        except (ValueError, AttributeError, KeyError, TypeError):
            newer = True
        if newer:
            raise f.Failure(f"The backup was made with {app} {entry.get('version')}, newer than (or unknown to) the "
                            "current code. Restore it with the code that made it.")
    engine = saved.get("change_engine", {})
    if engine.get("uncommitted") or not engine.get("commit") or f.run(
            ["git", "-C", str(f.REPO), "merge-base", "--is-ancestor", engine["commit"], "HEAD"]).returncode != 0:
        raise f.Failure("The backup was made with change engine code this checkout does not contain (uncommitted "
                        "changes, or a commit that is not an ancestor of HEAD). Restore it with the code that made it.")


def backup(project, timeout):
    f.refuse_unverified_copy(project)
    env = f.stack_env(f.load_secrets(project, create=False))
    f.refuse_if_busy(project, env)
    rows = f.containers(project, env)
    if not all(rows.get(name, {}).get("State") == "running" for name in ("mariadb", "engine")):
        raise f.Failure(f"Project {project} is not running: run start first.")
    data = f.probe(project, env, "versions")
    if "apps" not in data or data["site"] != "ok":
        raise f.Failure(f"The site of project {project} does not work ({data.get('site')}): run start first.")
    # Afterwards the engine, worker and scheduler start again on the code mounted now, without a database update.
    if data.get("pending") != 0:
        raise f.Failure(f"Database updates of the current code are not applied ({data.get('pending')}): run start first.")
    found = json.loads(f.run(["docker", "inspect", "-f", "{{json .}}", rows["engine"]["ID"]]).stdout or "{}")
    mounts, image = found.get("Mounts") or [], (found.get("Config") or {}).get("Image")  # its tag: a rebuilt image's
    # old id can be gone while the container runs; the hashing needs only Python
    source = [m.get("Source") for m in mounts if m.get("Destination", "").endswith("/apps/change_engine")]
    volume = [m.get("Name") for m in mounts if m.get("Destination", "").endswith("/sites")]
    if source != [str((f.REPO / "apps/engine/change_engine").resolve())]:
        raise f.Failure(f"Project {project} runs the code of another checkout ({source}): run start from this one, "
                        "or back it up from that checkout.")
    current = current_versions()
    if current["change_engine"]["uncommitted"]:
        raise f.Failure("The change engine has uncommitted changes; a restore could not prove which code made the "
                        "backup. Commit them first.")
    engine_id = rows["engine"]["ID"]
    config = read_site_config(engine_id, env)
    settings = {k: config[k] for k in KEEP if k in config}
    other = sorted(k for k in config if k not in KEEP and not k.startswith("db_"))
    if other:
        f.say(f"Site settings not kept (only {', '.join(KEEP)} is): {', '.join(other)}")
    floats = query(project, env, config["db_name"], "SELECT TABLE_NAME, COLUMN_NAME FROM information_schema.COLUMNS "
                   "WHERE TABLE_SCHEMA = DATABASE() AND DATA_TYPE = 'float';")
    if floats:  # a dump prints FLOAT with fewer digits than it stores, so the restore comparison would fail
        raise f.Failure(f"FLOAT columns lose digits in a dump: {', '.join('.'.join(c) for c in floats[:5])}.")
    encrypted = query(project, env, config["db_name"], "SELECT COUNT(*) FROM `__Auth` WHERE encrypted = 1;")
    if not settings.get("encryption_key") and encrypted != [["0"]]:  # the site makes its key at first use
        raise f.Failure("The site holds encrypted values but no encryption_key: they could not be read after a "
                        "restore.")
    apps = {app: {**current.get(app, {}), "version": version} for app, version in data["apps"].items()}
    was = [name for name in ("worker", "scheduler") if rows.get(name, {}).get("State") == "running"]
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    base = private_dir(backups_dir(project))
    for left in sorted(base.iterdir()):  # from a hard kill; this command holds the project's lock
        if re.fullmatch(r"\.\d{8}T\d{6}Z\.part", left.name) and left.is_dir() and not left.is_symlink():
            shutil.rmtree(left)
            f.say(f"Removed the unfinished folder {left.name} of an earlier backup.")
    final, part = base / stamp, base / f".{stamp}.part"
    if final.exists():
        raise f.Failure(f"{final} exists already; wait a second and try again.")
    clock = Clock("backup")
    part.mkdir(mode=0o700)
    done, first = False, None
    old = {sig: signal.signal(sig, interrupt) for sig in (signal.SIGTERM, signal.SIGHUP)}  # as Ctrl-C
    try:
        clock.step("engine, worker and scheduler stopped (nothing writes to the site)", lambda: f.must(f.compose(
            project, env, "stop", "engine", "worker", "scheduler", timeout=300), "Stopping the engine"))
        jobs = {"database.sql": lambda: pipe(exec_argv(project, "mariadb", DUMP_SH, "seshna-dump",
                                                       config["db_name"]), env, out=part / "database.sql"),
                "tables": lambda: table_facts(project, env, config["db_name"]),
                "live": lambda: hash_files(project, env, volume=(volume or [None])[0], image=image)}
        for top in ("public", "private"):
            jobs[f"{top}-files.tar"] = (lambda top=top: pipe(
                ["docker", "cp", f"{engine_id}:{SITE_DIR}/{top}/files", "-"], env, out=part / f"{top}-files.tar"))
        results = clock.step("database dump, files and table checksums (side by side)", side_by_side, jobs)
        with open(part / "database.sql", "rb") as dump:
            dump.seek(max(0, (part / "database.sql").stat().st_size - 1000))
            if DUMP_END not in dump.read():
                raise f.Failure("The database dump did not finish (its last line is missing).")
        archived = {**tar_files(part / "public-files.tar", "public"), **tar_files(part / "private-files.tar", "private")}
        if archived != results["live"]:
            raise f.Failure(f"The files archives differ from the site files: {differences(results['live'], archived)}")
        with new_file(part / "site.json") as handle:
            handle.write(json.dumps(settings, indent=1).encode())
        manifest = {"format": FORMAT, "created": stamp, "site": f.SITE, "project": project, "apps": apps,
                    "files": {name: file_facts(part / name) for name in DATA},
                    "site_files": results["live"],
                    "tables": results["tables"]}
        with new_file(part / "manifest.json") as handle:
            handle.write(json.dumps(manifest, indent=1, sort_keys=True).encode())
        part.rename(final)  # only a complete backup carries a finished-looking name
        done = True
        f.say(f"Backup of {project}: {final}\n  {len(manifest['tables'])} tables, {len(manifest['site_files'])} "
              "site files, every hash in manifest.json.")
    except BaseException as exc:
        first = exc
        raise
    finally:
        try:
            with uninterruptible():
                if not done:
                    shutil.rmtree(part, ignore_errors=True)
                clock.step(f"engine{''.join(', ' + n for n in was)} started again", restart, project, env, was, timeout)
        except Exception as exc:
            before = "interrupted" if isinstance(first, KeyboardInterrupt) else first
            raise f.Failure(f"Starting the stack again failed: {exc}\nThe engine, worker or scheduler may be stopped: "
                            f"run start.{f' The backup itself had failed before: {before}' if first else ''}") from None
        finally:  # after uninterruptible(), which puts back the handlers it found
            for sig, handler in old.items():
                signal.signal(sig, handler)
        clock.total()


def interrupt(signum, frame):
    raise KeyboardInterrupt


@contextlib.contextmanager
def uninterruptible():
    """While the stack starts again: no signal stops Python, and its commands run in their own session, because a
    terminal sends Ctrl-C to the whole process group and docker compose installs its own handler."""
    sigs = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
    old = {sig: signal.signal(sig, signal.SIG_IGN) for sig in sigs}
    f.DETACHED = True
    try:
        yield
    finally:
        f.DETACHED = False
        for sig, handler in old.items():
            signal.signal(sig, handler)


def restart(project, env, was, timeout):
    f.must(f.compose(project, env, "up", "-d", "--no-deps", "engine", timeout=600), "Starting the engine again")
    f.start_background(project, env, time.monotonic() + timeout, was)


def side_by_side(jobs):
    with concurrent.futures.ThreadPoolExecutor(len(jobs)) as pool:
        futures = {name: pool.submit(job) for name, job in jobs.items()}
        return {name: future.result() for name, future in futures.items()}


def verify_backup(folder):
    """Every check that needs no Docker: fixed names, regular private files, format, hashes, archive entries."""
    folder = Path(folder)
    info = os.lstat(folder) if os.path.lexists(folder) else None
    if info is None or not stat.S_ISDIR(info.st_mode):
        raise f.Failure(f"{folder} is not a backup folder (a symbolic link or no folder at all).")
    f.private(folder)
    found = set(os.listdir(folder))
    if found != set(NAMES):
        raise f.Failure(f"{folder} must hold exactly {', '.join(NAMES)}; missing: {sorted(set(NAMES) - found)}, "
                        f"extra: {sorted(found - set(NAMES))}.")
    for name in NAMES:
        if not stat.S_ISREG(os.lstat(folder / name).st_mode):
            raise f.Failure(f"{name} is not a regular file (a symbolic link?).")
        f.private(folder / name)
    try:
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        if manifest.get("format") != FORMAT:
            raise f.Failure(f"Unknown backup format {manifest.get('format')!r}; this code reads format {FORMAT}.")
        expected = {name: manifest["files"][name] for name in DATA}
        tables, site_files, apps = manifest["tables"], manifest["site_files"], manifest["apps"]
        if not all(isinstance(e, dict) and isinstance(e["version"], str) for e in apps.values()):
            raise TypeError
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise f.Failure(f"manifest.json cannot be read ({type(exc).__name__}).") from None
    for name in DATA:
        if file_facts(folder / name) != expected[name]:
            raise f.Failure(f"{name} differs from manifest.json (changed or cut short): this backup must not be used.")
    try:
        settings = json.loads((folder / "site.json").read_text(encoding="utf-8"))
    except ValueError:
        raise f.Failure("site.json cannot be read.") from None
    if not isinstance(settings, dict) or set(settings) - set(KEEP):
        found = sorted(set(settings) - set(KEEP)) if isinstance(settings, dict) else type(settings).__name__
        raise f.Failure(f"site.json may hold only {', '.join(KEEP)} (no database name, password or other "
                        f"settings): {found}")  # names or a type, never a value
    if {**tar_files(folder / "public-files.tar", "public"), **tar_files(folder / "private-files.tar",
                                                                        "private")} != site_files:
        raise f.Failure("The files archives differ from manifest.json: this backup must not be used.")
    if not tables:
        raise f.Failure("manifest.json lists no tables.")
    return manifest, apps, settings


def differences(expected, actual):
    missing, extra = sorted(set(expected) - set(actual)), sorted(set(actual) - set(expected))
    changed = sorted(n for n in set(expected) & set(actual) if expected[n] != actual[n])
    return [f"{kind}: {names[:5]}{' ...' if len(names) > 5 else ''}"
            for kind, names in (("missing", missing), ("extra", extra), ("different", changed)) if names]


def engine_program(project, env, mode, settings=None):
    code = RESTORE if settings is None else RESTORE.replace("\nmode, site", f"\nSETTINGS = json.loads({json.dumps(settings)!r})\nmode, site", 1)
    result = f.must(f.compose(project, env, "exec", "-T", "engine", "env/bin/python", "-", mode, stdin=code,
                              timeout=900), f"The engine step {mode}")
    return json.loads([line for line in result.stdout.splitlines() if line.startswith("RESTORE ")][-1][8:])


def restore(source, project, timeout):
    clock = Clock("restore")
    folder = Path(source).absolute()
    manifest, apps, settings = clock.step("backup verified: names, hashes, archive entries", verify_backup, folder)
    refuse_newer_apps(apps)
    marker = f.restore_marker(project)
    if f.secrets_path(project).exists() or marker.exists() or f.has_volumes(project):
        raise f.Failure(f"Project {project} is in use (it has data volumes or a secret file). A restore goes only "
                        "into a new project: choose another --project.")
    with new_file(marker) as handle:  # removed only once the copy is checked and has its own password
        handle.write(str(folder).encode())
    try:
        unverified(clock, folder, manifest, settings, project, timeout)
    except f.Failure as exc:
        raise f.Failure(f"{exc}\nThe restore did not finish: this copy must not be used, and its worker and scheduler "
                        "were not started. Remove it (README.md, section 4, Backup and restore).") from None
    marker.unlink()
    env = f.stack_env(f.load_secrets(project, create=False))
    clock.step("database updates applied", f.migrate, project, env)
    clock.step("worker and scheduler started, every part healthy", f.run_background, project, env, timeout)
    clock.total()
    f.say(f"Restored {folder.name} into project {project}.")


def unverified(clock, folder, manifest, settings, project, timeout):
    """The steps while the marker exists: a failure or Ctrl-C here leaves a copy that must not be used."""
    env = f.stack_env(f.load_secrets(project, create=True))
    clock.step("database, Redis and engine started (image built)", f.engine_up, project, env, timeout)
    site = f.probe(project, env, "site")["site"]
    if site != "missing":
        raise f.Failure(f"The new project already has a site ({site}); nothing was loaded.")
    db = clock.step("empty site created (own database and password, the backup's settings)",
                    engine_program, project, env, "restore-prepare", settings)["db"]
    clock.step("database and files loaded (side by side)", side_by_side, {
        "db": lambda: pipe(exec_argv(project, "mariadb", LOAD_SH, "seshna-load", db), env,
                           source=folder / "database.sql"),
        **{top: (lambda top=top: pipe(exec_argv(project, "engine", UNTAR_SH, "seshna-untar", top), env,
                                      source=folder / f"{top}-files.tar")) for top in ("public", "private")}})
    found = clock.step("copy compared with the manifest (side by side)", side_by_side, {
        "tables": lambda: table_facts(project, env, db),
        "files": lambda: hash_files(project, env)})
    problems = [f"tables {d}" for d in differences(manifest["tables"], found["tables"])]
    problems += [f"files {d}" for d in differences(manifest["site_files"], found["files"])]
    if problems:
        raise f.Failure(f"The restored copy does NOT match the backup ({'; '.join(problems)}).")
    f.say(f"  compared {len(found['tables'])} tables and {len(found['files'])} site files: all match")
    clock.step("Administrator password set to this project's own", engine_program, project, env, "restore-admin")
