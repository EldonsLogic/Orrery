"""Exercise the live bench verifier against absent projects and sites."""

import io
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import unittest
from unittest import mock
from uuid import uuid4


DOCKER_DIR = Path(__file__).resolve().parents[1]
if str(DOCKER_DIR) not in sys.path:
    sys.path.insert(0, str(DOCKER_DIR))

import verify_dev_bench  # noqa: E402


SITE = "probe.localhost"


def matching_bench():
    """What a bench that matches every pin in the manifest reports, per check."""
    pins = verify_dev_bench.MANIFEST["x-pins"]
    return {
        "ps": "engine\nmariadb\n",
        "list-apps": json.dumps({SITE: list(pins["apps"])}),
        "versions": json.dumps({name: app["version"] for name, app in pins["apps"].items()}),
        "hrms-commit": pins["apps"]["hrms"]["commit"],
        "frappe-tree": pins["apps"]["frappe"]["tree"],
        "erpnext-tree": pins["apps"]["erpnext"]["tree"],
        "python": pins["runtimes"]["python"],
        "node": "v" + pins["runtimes"]["node"],
        "mariadb": verify_dev_bench.EXPECTED_MARIADB_SERIES + "1-MariaDB",
    }


def check_name(args):
    """Name the check a Compose call belongs to, from its arguments."""
    joined = " ".join(args)
    if args[0] == "ps":
        return "ps"
    if "list-apps" in args:
        return "list-apps"
    if "redis-cli" in joined:
        return "redis-auth" if "REDISCLI_AUTH" in joined else "redis-anonymous"
    if "write-tree" in joined:
        return args[-1] + "-tree"
    if "rev-parse" in args:
        return "hrms-commit"
    if "SELECT VERSION()" in joined:
        return "mariadb"
    if "python_version" in joined:
        return "python"
    if args[-2:] == ("node", "--version"):
        return "node"
    if "__version__" in joined:
        return "versions"
    raise AssertionError(f"unexpected Compose call: {args}")


class VerifierPinTests(unittest.TestCase):
    """ERP-040: the verifier passes a bench that matches the manifest and fails any mismatch."""

    def verify(self, **replies):
        bench = {**matching_bench(), "redis-auth": "PONG", "redis-anonymous": "NOAUTH Authentication required.",
                 **{name.replace("_", "-"): reply for name, reply in replies.items()}}

        def fake_compose(project, *args):
            reply = bench[check_name(args)]
            if reply is None:  # the command itself failed
                return subprocess.CompletedProcess([], 1, stdout="", stderr="")
            return subprocess.CompletedProcess([], 0, stdout=reply + "\n", stderr="")

        err = io.StringIO()
        with mock.patch.dict(os.environ, {"COMPOSE_PROJECT_NAME": "probe-proj", "SITE_NAME": SITE}), \
             mock.patch.object(verify_dev_bench, "compose", side_effect=fake_compose), \
             mock.patch.object(verify_dev_bench, "http_ready", return_value=True), \
             mock.patch("sys.stdout", io.StringIO()), mock.patch("sys.stderr", err):
            code = verify_dev_bench.main()
        return code, err.getvalue()

    def test_a_bench_matching_every_pin_passes(self):
        self.assertEqual(self.verify(), (0, ""))

    def test_each_mismatch_fails_with_its_own_message(self):
        other_commit = "0" * 40
        versions = json.loads(matching_bench()["versions"])
        cases = {
            "app version": ({"versions": json.dumps({**versions, "erpnext": "0.0.0"})}, "app versions"),
            "hrms commit": ({"hrms_commit": other_commit}, "HRMS source commit"),
            "frappe commit": ({"frappe_tree": other_commit}, "The frappe source"),
            "erpnext commit": ({"erpnext_tree": other_commit}, "The erpnext source"),
            "python": ({"python": "0.0.0"}, "python version '0.0.0'"),
            "node": ({"node": "v0.0.0"}, "node version '0.0.0'"),
            "mariadb": ({"mariadb": "10.6.28-MariaDB-ubu2004"}, "MariaDB version '10.6.28-MariaDB-ubu2004'"),
        }
        for name, (replies, message) in cases.items():
            with self.subTest(mismatch=name):
                code, err = self.verify(**replies)
                self.assertEqual(code, 1)
                self.assertIn(message, err)

    def test_a_check_that_cannot_run_fails(self):
        for check in ("hrms_commit", "frappe_tree", "erpnext_tree", "python", "node", "mariadb"):
            with self.subTest(check=check):
                self.assertEqual(self.verify(**{check: None})[0], 1)


class TestBenchLiveVerifier(unittest.TestCase):
    """Check the verifier's exit status through its normal CLI entry point."""

    def test_missing_project_cannot_pass_verification(self):
        """A local image alone cannot prove this project's synthetic site is live."""
        project = f"erp001-missing-{uuid4().hex}"
        env = {
            **os.environ,
            "COMPOSE_PROJECT_NAME": project,
            "SITE_NAME": f"{project}.localhost",
            "ADMIN_PASSWORD": secrets.token_urlsafe(24),
            "DB_ROOT_PASSWORD": secrets.token_urlsafe(24),
        }
        result = subprocess.run(
            [sys.executable, str(DOCKER_DIR / "verify_dev_bench.py")],
            cwd=DOCKER_DIR,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0, "Verifier passed an absent bench")
        self.assertTrue(
            "No running engine" in result.stdout + result.stderr,
            "Verifier failed without diagnosing the absent engine",
        )

    @unittest.skipUnless(os.environ.get("BENCH_LIVE_PROJECT"), "Requires a live bench project")
    def test_missing_site_in_live_project_cannot_pass_verification(self):
        """A running engine must report when the requested site is unavailable."""
        result = subprocess.run(
            [sys.executable, str(DOCKER_DIR / "verify_dev_bench.py")],
            cwd=DOCKER_DIR,
            env={
                **os.environ,
                "COMPOSE_PROJECT_NAME": os.environ["BENCH_LIVE_PROJECT"],
                "SITE_NAME": f"missing-{uuid4().hex}.localhost",
                "ADMIN_PASSWORD": secrets.token_urlsafe(24),
                "DB_ROOT_PASSWORD": secrets.token_urlsafe(24),
            },
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0, "Verifier passed an absent site")
        self.assertTrue(
            "Site is not ready" in result.stdout + result.stderr,
            "Verifier failed without diagnosing the absent site",
        )

    @unittest.skipUnless(os.environ.get("BENCH_LIVE_PROJECT"), "Requires a live bench project")
    def test_site_with_unreachable_http_port_cannot_pass_verification(self):
        """A provisioned site must also respond through its configured host port."""
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            free_port = probe.getsockname()[1]
        result = subprocess.run(
            [sys.executable, str(DOCKER_DIR / "verify_dev_bench.py")],
            cwd=DOCKER_DIR,
            env={
                **os.environ,
                "COMPOSE_PROJECT_NAME": os.environ["BENCH_LIVE_PROJECT"],
                "SITE_NAME": os.environ.get("BENCH_LIVE_SITE", "erp001.localhost"),
                "ENGINE_PORT": str(free_port),
                "ADMIN_PASSWORD": secrets.token_urlsafe(24),
                "DB_ROOT_PASSWORD": secrets.token_urlsafe(24),
            },
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0, "Verifier passed an unreachable HTTP endpoint")
        self.assertTrue(
            "HTTP endpoint is not ready" in result.stdout + result.stderr,
            "Verifier failed without diagnosing the unreachable HTTP endpoint",
        )


if __name__ == "__main__":
    unittest.main()
