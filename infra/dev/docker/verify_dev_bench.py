#!/usr/bin/env python3
"""Verify an explicitly selected, running local synthetic engine site.

Set COMPOSE_PROJECT_NAME and SITE_NAME to the project and .localhost site
created for the bench. This command only inspects existing services; it never
starts, recreates, or provisions them. Expected versions and commits come
from engine-pins.json (ERP-040); any mismatch fails.
"""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import urllib.error
import urllib.request


DOCKER_DIR = Path(__file__).resolve().parent
COMPOSE_FILE = DOCKER_DIR / "docker-compose.dev.yml"
MANIFEST = json.loads((DOCKER_DIR / "engine-pins.json").read_text(encoding="utf-8"))
APP_PINS = MANIFEST["x-pins"]["apps"]
RUNTIME_PINS = MANIFEST["x-pins"]["runtimes"]
EXPECTED_VERSIONS = {app: pin["version"] for app, pin in APP_PINS.items()}
EXPECTED_HRMS_COMMIT = APP_PINS["hrms"]["commit"]
# The image tag names the series: "mariadb:<series>@sha256:..." gives "<series>.".
EXPECTED_MARIADB_SERIES = MANIFEST["services"]["mariadb"]["image"].split("@")[0].split(":")[1] + "."
# The base image ships frappe and erpnext without .git, so their commit is proved by content:
# the git tree of the source in the container must be the tree of the pinned commit.
# Files the app's .gitignore excludes (bytecode, node_modules, built assets) are not compared.
SOURCE_TREE_SCRIPT = (
    'set -e; scratch=$(mktemp -d); trap \'rm -rf "$scratch"\' EXIT; git init -q --bare "$scratch"; '
    'git --git-dir="$scratch" --work-tree="apps/$1" add -A .; git --git-dir="$scratch" write-tree'
)
RUNTIME_COMMANDS = {
    "python": ("env/bin/python", "-c", "import platform; print(platform.python_version())"),
    "node": ("node", "--version"),
}


def compose(project, *args):
    """Run a read-only Compose inspection without exposing credentials."""
    environment = os.environ.copy()
    # These values satisfy Compose interpolation only; exec and ps never
    # recreate services or replace the running containers' credentials.
    environment.setdefault("DB_ROOT_PASSWORD", "verification-only")
    environment.setdefault("ADMIN_PASSWORD", "verification-only")
    try:
        return subprocess.run(
            [
                "docker", "compose", "--project-name", project, "--env-file",
                os.devnull, "-f", str(COMPOSE_FILE), *args,
            ],
            cwd=str(DOCKER_DIR),
            env=environment,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def http_ready(site):
    """Return True when the engine answers a ping for the site on its host port."""
    port = os.environ.get("ENGINE_PORT", "8000")
    if not port.isdigit():
        return False
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/api/method/ping", headers={"Host": site})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status == 200 and b"pong" in response.read()
    except (OSError, urllib.error.URLError, ValueError):
        return False


def redis_requires_auth(project):
    """INF-015: each Redis answers with its password and refuses unauthenticated clients."""
    for service in ("redis-cache", "redis-queue"):
        # The password stays inside the container: the shell expands it there, never on our argv.
        authed = compose(project, "exec", "-T", service, "sh", "-c",
                         'REDISCLI_AUTH="$REDIS_PASSWORD" redis-cli ping')
        if authed is None or authed.returncode != 0 or authed.stdout.strip() != "PONG":
            print(f"{service} is not responding to an authenticated client.", file=sys.stderr)
            return False
        # Only Redis's own NOAUTH refusal counts: an exec error, DNS miss or empty reply proves nothing.
        anonymous = compose(project, "exec", "-T", service, "redis-cli", "ping")
        if anonymous is None or not anonymous.stdout.strip().startswith("NOAUTH"):
            print(f"{service} did not refuse an unauthenticated client with NOAUTH.", file=sys.stderr)
            return False
    return True


def engine_output(project, *command):
    """Return a command's output from the engine container, or "" when it fails."""
    result = compose(project, "exec", "-T", "engine", *command)
    return result.stdout.strip() if result and result.returncode == 0 else ""


def sources_and_runtimes_match(project):
    """ERP-040: the frappe and erpnext sources and the Python and Node runtimes match the pins."""
    for app in ("frappe", "erpnext"):
        if engine_output(project, "sh", "-c", SOURCE_TREE_SCRIPT, "sh", app) != APP_PINS[app]["tree"]:
            print(f"The {app} source does not match the pinned commit {APP_PINS[app]['commit']}.",
                  file=sys.stderr)
            return False
    for runtime, command in RUNTIME_COMMANDS.items():
        actual = engine_output(project, *command).removeprefix("v")
        if actual != RUNTIME_PINS[runtime]:
            print(f"{runtime} version {actual or 'unknown'!r} does not match expected {RUNTIME_PINS[runtime]}.",
                  file=sys.stderr)
            return False
    return True


def main():
    """Check service availability, the real site's apps, and pinned versions."""
    project = os.environ.get("COMPOSE_PROJECT_NAME", "")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", project):
        print("Set COMPOSE_PROJECT_NAME to the local bench project.", file=sys.stderr)
        return 1
    running = compose(project, "ps", "--status", "running", "--services")
    if running is None or running.returncode != 0 or "engine" not in running.stdout.splitlines():
        print("No running engine for the selected Compose project.", file=sys.stderr)
        return 1

    site = os.environ.get("SITE_NAME", "")
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]*\.localhost", site):
        print("Set SITE_NAME to the synthetic .localhost site.", file=sys.stderr)
        return 1
    listed = compose(project, "exec", "-T", "engine", "bench", "--site", site,
                     "list-apps", "--format", "json")
    try:
        installed = json.loads(listed.stdout).get(site, []) if listed and listed.returncode == 0 else []
    except (TypeError, ValueError, AttributeError):
        installed = []
    if not set(EXPECTED_VERSIONS).issubset(installed):
        print("Site is not ready or does not contain the expected apps.", file=sys.stderr)
        return 1

    versions = compose(
        project, "exec", "-T", "engine", "python", "-c",
        "import json, frappe, erpnext, hrms, change_engine; "
        "print(json.dumps({m.__name__: m.__version__ "
        "for m in (frappe, erpnext, hrms, change_engine)}))",
    )
    try:
        actual_versions = json.loads(versions.stdout) if versions and versions.returncode == 0 else {}
    except (TypeError, ValueError):
        actual_versions = {}
    if actual_versions != EXPECTED_VERSIONS:
        print("Installed app versions do not match the pinned set.", file=sys.stderr)
        return 1

    revision = compose(project, "exec", "-T", "engine", "git", "-C",
                       "apps/hrms", "rev-parse", "HEAD")
    if revision is None or revision.returncode != 0 or revision.stdout.strip() != EXPECTED_HRMS_COMMIT:
        print("The HRMS source commit does not match the pinned set.", file=sys.stderr)
        return 1

    if not sources_and_runtimes_match(project):
        return 1

    db_version = compose(
        project, "exec", "-T", "engine", "env/bin/python", "-c",
        "import os, sys, frappe; os.chdir('sites'); "
        "frappe.init(site=sys.argv[1], sites_path='.'); frappe.connect(); "
        "print(frappe.db.sql('SELECT VERSION()')[0][0]); frappe.destroy()",
        site,
    )
    actual_db_version = db_version.stdout.strip().splitlines()[-1] if (
        db_version and db_version.returncode == 0 and db_version.stdout.strip()
    ) else ""
    if not actual_db_version.startswith(EXPECTED_MARIADB_SERIES):
        print(
            f"MariaDB version {actual_db_version or 'unknown'!r} does not match expected {EXPECTED_MARIADB_SERIES}x.",
            file=sys.stderr,
        )
        return 1

    if not redis_requires_auth(project):
        return 1
    if not http_ready(site):
        print("HTTP endpoint is not ready on 127.0.0.1 (set ENGINE_PORT to the host port).",
              file=sys.stderr)
        return 1
    print(
        f"Verified synthetic site {site} on project {project}: "
        f"apps, versions, app sources, Python, Node, MariaDB {actual_db_version}, "
        "authenticated Redis and HTTP."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
