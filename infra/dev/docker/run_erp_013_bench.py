#!/usr/bin/env python3
"""ERP-013: stand up a pinned bench of its own and run the opening import's bench classes.

Used by the `erp-013-opening-import-bench` job of `.github/workflows/real-bench.yml` and by a developer with the same
command. It is the evidence for points 4 and 5 of the switch-on list in
`apps/engine/change_engine/change_engine/importer/README.md`: every class in ``MODULES`` runs on one fresh site of a
fresh stack with ``CE_SEC_005_REAL_BENCH=1``, so a missing bench fails; a run that skips any test or runs fewer than
``MINIMUM_TESTS`` fails too. The stack, its volumes and its network are removed at the end (``--keep-stack`` keeps
them for a person who wants to look), after a failure, a timeout or a SIGINT, SIGTERM or SIGHUP too: from the first
signal and while cleaning up, the runner ignores these three signals, and ``down`` runs in a session of its own, so a
second Ctrl-C at the terminal reaches neither; a print that fails on a closed terminal or pipe does not skip ``down``.
Still possible: SIGKILL of the runner, a ``down`` that fails or passes
``TEARDOWN_TIMEOUT``, or the loss of the machine or the Docker daemon; the runner then raises or dies and prints (when it
can) the command that removes the stack by hand. A hosted runner is discarded after the job either way.

A project name given by hand must start with ``PROJECT_PREFIX``, so ``down -v`` only ever removes a stack this runner
names; any other name is refused before anything is started or removed.

Its own file, not a phase of run_real_bench_ci.py: the opening import needs the discovery prevalidation package in the
engine (``docker-compose.erp013-test.yml`` mounts it read-only) and the classes take minutes on their own. Reused from
run_real_bench_ci.py (imported, not copied): the compose, readiness, provisioning, HTTP, judging and redaction helpers.
Its compose helpers layer one overlay, named by the module constant ``BPL027_COMPOSE_FILE``; this runner rebinds that
constant to its own overlay in this process (``use_own_overlay``), so every helper drives this stack and no other.
"""
from __future__ import annotations

import argparse
import contextlib
import re
import secrets
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path

DOCKER_DIR = Path(__file__).resolve().parent
if str(DOCKER_DIR) not in sys.path:
    sys.path.insert(0, str(DOCKER_DIR))

import run_real_bench_ci as rb  # noqa: E402

PROJECT_PREFIX = "erp013-bench-"
SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
OVERLAY = DOCKER_DIR / "docker-compose.erp013-test.yml"
DEFAULT_COMPOSE_FILE = DOCKER_DIR / "docker-compose.dev.yml"
# The mount point of the overlay's read-only copy of services/discovery/prevalidate (under the engine user's home); on
# PYTHONPATH of the test process only, expanded inside the container.
PLATFORM_REPO = "$HOME/frappe-bench/platform-repo"
MODULES = (
    "change_engine.tests.test_erp_013_live_bench",
    "change_engine.tests.test_erp_013_live_bench_two_connections",
    "change_engine.tests.test_erp_013_live_bench_switch_on",  # last: its store-layout case moves the state tables aside
)
MINIMUM_TESTS = 15 + 4 + 11  # test_01 to test_15; two connections; switch-on points (an infra test pins the count)
TEST_TIMEOUT = 1500
PHASES = (
    ("image pull and build", rb.IMAGE_TIMEOUT),
    ("startup", rb.STARTUP_TIMEOUT),
    ("engine readiness", rb.ENGINE_READY_TIMEOUT),
    ("provision erp-013 site", rb.PROVISION_TIMEOUT),
    ("http readiness", rb.HTTP_READY_TIMEOUT),
    ("erp-013 bench classes", TEST_TIMEOUT),
    ("diagnostics", rb.DIAGNOSTICS_TIMEOUT),
    ("teardown", rb.TEARDOWN_TIMEOUT),
)
TOTAL_PHASE_LIMIT_SECONDS = sum(seconds for _, seconds in PHASES)
EXPECTED_FAILURE_RE = re.compile(r"\bexpected failures=\d+|\.\.\. expected failure\b")


def use_own_overlay() -> None:
    """Point run_real_bench_ci's compose helpers at this runner's overlay (this process only)."""
    rb.BPL027_COMPOSE_FILE = OVERLAY


def check_project_name(name: str) -> None:
    """Refuse a project name this runner does not own (L2 of #1156): the prefix and a safe, non-empty rest."""
    if not (name.startswith(PROJECT_PREFIX) and len(name) > len(PROJECT_PREFIX) and rb.SAFE_PROJECT_RE.fullmatch(name)):
        raise ValueError(f"Compose project name not this runner's own (must be {PROJECT_PREFIX}<safe suffix>): {name!r}")


def terminate(signum, _frame):
    """Ignore further signals, then unwind through the cleanup in run() (exit 128 + signal)."""
    for sig in SIGNALS:
        signal.signal(sig, signal.SIG_IGN)
    raise SystemExit(128 + signum)


def install_signal_handlers() -> None:
    for sig in SIGNALS:
        signal.signal(sig, terminate)


@contextlib.contextmanager
def signals_ignored():
    """Ignore SIGINT, SIGTERM and SIGHUP for the cleanup, then put the previous handlers back."""
    previous = {sig: signal.signal(sig, signal.SIG_IGN) for sig in SIGNALS}
    try:
        yield
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def _teardown(project: str, compose_file: Path, env: dict[str, str]) -> None:
    """`down -v --remove-orphans` on this project, in a session of its own so a terminal's Ctrl-C does not reach it."""
    with contextlib.suppress(OSError):  # a closed terminal or pipe (SIGHUP, a dead `tee`) must not stop the teardown
        print(f"Tearing down ephemeral bench stack {project}...")
    cmd = rb._compose_cmd(project, compose_file, "down", "-v", "--remove-orphans")
    by_hand = f"docker compose --project-name {project} down -v --remove-orphans"
    try:
        cleanup = subprocess.run(cmd, cwd=str(compose_file.parent), env=env, capture_output=True, text=True,
                                 timeout=rb.TEARDOWN_TIMEOUT, check=False, start_new_session=True)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"Compose teardown passed {rb.TEARDOWN_TIMEOUT} s; remove the stack with: {by_hand}") from None
    if cleanup.returncode:
        with contextlib.suppress(OSError):
            print(rb.redact((cleanup.stdout or "") + (cleanup.stderr or ""), env)[-4000:], file=sys.stderr)
        raise RuntimeError(f"Compose teardown failed (exit {cleanup.returncode}); remove the stack with: {by_hand}")


def _run_classes(project: str, compose_file: Path, env: dict[str, str], site: str, tenant_id: str):
    """Run the ERP-013 bench classes inside the engine container, from the bench root as the CE-SEC-005 run does."""
    print(f"Running the ERP-013 bench classes against {site}...")
    return rb._run_compose(
        project, compose_file, env, "exec", "-T",
        "-e", "CE_SEC_005_REAL_BENCH=1",
        "-e", f"CE_SEC_005_SITE={site}",
        "-e", f"CE_SEC_005_TENANT_ID={tenant_id}",  # ERP-039: the id the site was provisioned with
        "-e", "ENGINE_PORT=8000",
        "-e", "PYTHONUNBUFFERED=1",
        "engine", "sh", "-ec", f'export PYTHONPATH="{PLATFORM_REPO}"; exec env/bin/python -m unittest -v "$@"',
        "erp_013_bench", *MODULES,
        timeout=TEST_TIMEOUT,
    )


def run(*, project: str | None = None, compose_file: Path = DEFAULT_COMPOSE_FILE, build: bool = True,
        keep_stack: bool = False) -> int:
    run_id = uuid.uuid4().hex[:8]
    project_name = f"{PROJECT_PREFIX}{run_id}" if project is None else project
    check_project_name(project_name)  # before anything is started or removed
    use_own_overlay()
    tenant_id = f"t_erp013_{run_id}"
    site = rb._site_for_tenant_id(tenant_id)  # ERP-039: the id first, the site is its label
    port = rb._pick_free_port()
    env = rb._compose_env(
        db_root_password=secrets.token_urlsafe(24), admin_password=secrets.token_urlsafe(24),
        internal_token=secrets.token_urlsafe(32), redis_password=secrets.token_urlsafe(32),
        site_name=site, engine_port=port,
    )
    succeeded = False
    started = time.monotonic()
    try:
        print(f"Pulling and building the pinned images ({project_name}, limit {rb.IMAGE_TIMEOUT} s)...")
        deadline = time.monotonic() + rb.IMAGE_TIMEOUT
        for step in [("pull", "--ignore-buildable")] + ([("build",)] if build else []):
            remaining = max(1, int(deadline - time.monotonic()))
            prepared = rb._run_compose(project_name, compose_file, env, *step, timeout=remaining, stream=True)
            if prepared.returncode != 0:
                print(f"Failed preparing images ({step[0]}) for {project_name}.", file=sys.stderr)
                return prepared.returncode
        print(f"Starting the pinned bench stack ({project_name}, 127.0.0.1:{port})...")
        up = rb._run_compose(project_name, compose_file, env, "up", "-d", timeout=rb.STARTUP_TIMEOUT, stream=True)
        if up.returncode != 0:
            print(f"Failed starting Compose stack {project_name}.", file=sys.stderr)
            return up.returncode
        rb._wait_for_engine_ready(project_name, compose_file, env)
        print(f"Provisioning synthetic site {site} (erpnext, hrms, change_engine)...")
        rb._provision_site(project_name, compose_file, env, site, tenant_id)
        rb._verify_http_ready(site, port)
        res = _run_classes(project_name, compose_file, env, site, tenant_id)
        code = rb._judge_live_run("ERP-013 bench classes", res, env, MINIMUM_TESTS)
        if code == 0 and EXPECTED_FAILURE_RE.search(res.stderr or ""):  # unittest exits 0 on an expected failure
            print("ERP-013 bench classes reported an expected failure: that proves nothing here.", file=sys.stderr)
            code = 1
        succeeded = code == 0
        print(f"ERP-013 bench run took {time.monotonic() - started:.0f} s in all.")
        return code
    finally:
        with signals_ignored():
            try:
                if not succeeded:
                    rb._failure_diagnostics(project_name, compose_file, env)
            finally:  # a print to a closed terminal or pipe must not skip the teardown
                if not keep_stack:
                    _teardown(project_name, compose_file, env)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run the ERP-013 opening import bench classes on a pinned bench of their own.")
    ap.add_argument("--compose-project", default=None,
                    help=f"Compose project name; must start with {PROJECT_PREFIX} (default {PROJECT_PREFIX}<run>).")
    ap.add_argument("--no-build", action="store_true", help="Skip docker compose build and reuse the existing image.")
    ap.add_argument("--keep-stack", action="store_true", help="Keep containers and volumes after exit.")
    args = ap.parse_args(argv)
    return run(project=args.compose_project, build=not args.no_build, keep_stack=args.keep_stack)


if __name__ == "__main__":
    install_signal_handlers()
    sys.exit(main())
