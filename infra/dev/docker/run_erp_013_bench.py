#!/usr/bin/env python3
"""ERP-013: stand up a pinned bench of its own and run the opening import's bench classes.

Used by the `erp-013-opening-import-bench` job of `.github/workflows/real-bench.yml` and by a developer with the same
command. It is the evidence for points 4 and 5 of the switch-on list in
`apps/engine/change_engine/change_engine/importer/README.md`: every class in ``MODULES`` runs on one fresh site of a
fresh stack with ``CE_SEC_005_REAL_BENCH=1``, so a missing bench fails; a run that skips any test or runs fewer than
``MINIMUM_TESTS`` fails too. The stack, its volumes and its network are removed at the end (``--keep-stack`` keeps
them for a person who wants to look).

Its own file, not a phase of run_real_bench_ci.py: the opening import needs the discovery prevalidation package in the
engine (``docker-compose.erp013-test.yml`` mounts it read-only) and the classes take minutes on their own. Reused from
run_real_bench_ci.py (imported, not copied): the compose, readiness, provisioning, HTTP, judging and redaction helpers.
Its compose helpers layer one overlay, named by the module constant ``BPL027_COMPOSE_FILE``; this runner rebinds that
constant to its own overlay in this process (``use_own_overlay``), so every helper drives this stack and no other.
"""
from __future__ import annotations

import argparse
import secrets
import signal
import sys
import time
import uuid
from pathlib import Path

DOCKER_DIR = Path(__file__).resolve().parent
if str(DOCKER_DIR) not in sys.path:
    sys.path.insert(0, str(DOCKER_DIR))

import run_real_bench_ci as rb  # noqa: E402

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
MINIMUM_TESTS = 15 + 4 + 7  # test_01 to test_15; two connections; switch-on points (an infra test pins the count)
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


def use_own_overlay() -> None:
    """Point run_real_bench_ci's compose helpers at this runner's overlay (this process only)."""
    rb.BPL027_COMPOSE_FILE = OVERLAY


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
    use_own_overlay()
    run_id = uuid.uuid4().hex[:8]
    project_name = project or f"erp013-bench-{run_id}"
    if not rb.SAFE_PROJECT_RE.fullmatch(project_name):
        raise ValueError(f"Unsafe Compose project name: {project_name}")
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
        succeeded = code == 0
        print(f"ERP-013 bench run took {time.monotonic() - started:.0f} s in all.")
        return code
    finally:
        if not succeeded:
            rb._failure_diagnostics(project_name, compose_file, env)
        if not keep_stack:
            print(f"Tearing down ephemeral bench stack {project_name}...")
            cleanup = rb._run_compose(project_name, compose_file, env, "down", "-v", "--remove-orphans",
                                      timeout=rb.TEARDOWN_TIMEOUT)
            if cleanup.returncode:
                raise RuntimeError(f"Compose teardown failed (exit {cleanup.returncode}).")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run the ERP-013 opening import bench classes on a pinned bench of their own.")
    ap.add_argument("--compose-project", default=None, help="Compose project name (default erp013-bench-<run>).")
    ap.add_argument("--no-build", action="store_true", help="Skip docker compose build and reuse the existing image.")
    ap.add_argument("--keep-stack", action="store_true", help="Keep containers and volumes after exit.")
    args = ap.parse_args(argv)
    return run(project=args.compose_project, build=not args.no_build, keep_stack=args.keep_stack)


if __name__ == "__main__":
    def terminate(signum, _frame):
        """Unwind through the same cleanup path as a local interruption."""
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, terminate)
    signal.signal(signal.SIGINT, terminate)
    sys.exit(main())
