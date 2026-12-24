"""INF-019: the local foundation overlay and its start/stop/status command, offline (Compose `config` only)."""

import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

DOCKER_DIR = Path(__file__).resolve().parents[1]
if str(DOCKER_DIR) not in sys.path:
    sys.path.insert(0, str(DOCKER_DIR))

import foundation  # noqa: E402

ADDED = ("worker", "scheduler")


def resolve(files):
    env = {**os.environ, "DB_ROOT_PASSWORD": "synthetic", "ADMIN_PASSWORD": "synthetic",
           "ENGINE_INTERNAL_TOKEN": "t" * 48, "REDIS_PASSWORD": "r" * 40}
    flags = [part for name in files for part in ("-f", str(DOCKER_DIR / name))]
    result = subprocess.run(["docker", "compose", "--project-name", "inf019contract", "--env-file", os.devnull,
                             *flags, "config", "--format", "json"], env=env, capture_output=True, text=True,
                            timeout=30, check=False)
    if result.returncode != 0:
        raise AssertionError(result.stderr)
    return json.loads(result.stdout)


class OverlayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.headless = resolve(("docker-compose.headless.yml",))
        cls.config = resolve(foundation.FILES)
        cls.services = cls.config["services"]

    def test_adds_only_worker_and_scheduler_and_no_realtime_service(self):
        self.assertEqual(set(self.services) - set(self.headless["services"]), set(ADDED))

    def test_no_published_port_and_only_internal_networks(self):
        for name, service in self.services.items():
            with self.subTest(service=name):
                self.assertFalse(service.get("ports"))
                self.assertFalse(service.get("expose"))
                self.assertNotEqual(service.get("network_mode"), "host")
        self.assertEqual(set(self.config["networks"]), {"data", "engine_internal", "redis_internal"})
        for name, network in self.config["networks"].items():
            with self.subTest(network=name):
                self.assertIs(network.get("internal"), True)
        for name in ADDED:
            with self.subTest(service=name):
                self.assertEqual(set(self.services[name]["networks"]), {"data", "redis_internal"})

    def test_headless_services_keep_every_protection(self):
        """Only the engine liveness check is added; nothing else in the headless services changes."""
        for name, service in self.headless["services"].items():
            with self.subTest(service=name):
                merged = dict(self.services[name])
                if name == "engine":
                    self.assertIn("/api/method/ping", " ".join(merged.pop("healthcheck")["test"]))
                self.assertEqual(merged, service)

    def test_same_image_build_pins_and_mounts_as_the_engine(self):
        engine = self.services["engine"]
        for name in ADDED:
            with self.subTest(service=name):
                self.assertEqual(self.services[name]["build"], engine["build"])
                self.assertEqual(self.services[name]["volumes"], engine["volumes"])
                self.assertEqual(self.services[name]["depends_on"], engine["depends_on"])

    def test_only_the_redis_password_and_no_other_credential(self):
        for name in ADDED:
            env = self.services[name]["environment"]
            with self.subTest(service=name):
                self.assertEqual(env["REDIS_PASSWORD"], "r" * 40)
                self.assertFalse({"DB_ROOT_PASSWORD", "ADMIN_PASSWORD", "ENGINE_INTERNAL_TOKEN"} & set(env))

    def test_health_restart_memory_and_commands(self):
        for name in ADDED:
            service = self.services[name]
            with self.subTest(service=name):
                self.assertTrue(service["healthcheck"]["test"])
                self.assertEqual(service["restart"], "unless-stopped")
                self.assertGreater(int(service["mem_limit"]), 0)
                self.assertIs(service["init"], True)
        self.assertEqual(self.services["worker"]["command"], ["worker"])
        self.assertIn("run_bench_command()' frappe schedule", self.services["scheduler"]["command"][-1])

    def test_overlay_file_holds_no_secret_value(self):
        text = (DOCKER_DIR / "docker-compose.local.yml").read_text(encoding="utf-8")
        for line in re.findall(r"(?:PASSWORD|TOKEN|SECRET)\w*\s*[:=].*", text):
            self.assertRegex(line, r"[:=]\s*\$\{[A-Z_]+:-\}\s*$")


class CommandTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name) / "secrets"
        patcher = mock.patch.dict(os.environ, {"SESHNA_FOUNDATION_SECRETS_DIR": str(self.dir)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_secret_file_is_private_and_created_once(self):
        first = foundation.load_secrets("proj", create=True)
        path = self.dir / "proj.json"
        self.assertEqual(stat.S_IMODE(self.dir.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(foundation.load_secrets("proj", create=True), first)
        self.assertGreaterEqual(len(first["REDIS_PASSWORD"]), 32)
        self.assertGreaterEqual(len(first["ENGINE_INTERNAL_TOKEN"]), 32)

    def test_open_permissions_and_missing_file_are_refused(self):
        with self.assertRaises(foundation.Failure):
            foundation.load_secrets("proj", create=False)
        foundation.load_secrets("proj", create=True)
        os.chmod(self.dir / "proj.json", 0o644)
        with self.assertRaisesRegex(foundation.Failure, "group or others"):
            foundation.load_secrets("proj", create=False)

    def test_secret_directory_inside_the_repo_is_refused(self):
        with mock.patch.dict(os.environ, {"SESHNA_FOUNDATION_SECRETS_DIR": str(DOCKER_DIR / "x")}):
            with self.assertRaisesRegex(foundation.Failure, "outside the repository"):
                foundation.secrets_path("proj")
        self.assertFalse((DOCKER_DIR / "x").exists())

    def test_existing_volumes_without_secrets_stop_start(self):
        with mock.patch.object(foundation, "has_volumes", return_value=True):
            with self.assertRaisesRegex(foundation.Failure, "volumes exist"):
                foundation.start("proj", 30)
        self.assertFalse((self.dir / "proj.json").exists())

    def test_no_secret_in_any_argv_or_output(self):
        calls = []
        secret = foundation.load_secrets("proj", create=True)

        def fake_run(argv, **kwargs):
            calls.append(argv)
            out = "redis://:" + secret["REDIS_PASSWORD"] + "@redis-queue " + secret["DB_ROOT_PASSWORD"]
            return subprocess.CompletedProcess(argv, 1, stdout=out, stderr=out)

        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(foundation.subprocess, "run", side_effect=fake_run), \
                mock.patch.object(foundation, "has_volumes", return_value=False), \
                redirect_stdout(out), redirect_stderr(err):
            self.assertNotEqual(foundation.main(["start", "--project", "proj", "--timeout", "1"]), 0)
            foundation.main(["status", "--project", "proj"])
        self.assertTrue(calls)
        for value in secret.values():
            for argv in calls:
                self.assertFalse([a for a in argv if value in a])
            self.assertNotIn(value, out.getvalue() + err.getvalue())

    def test_wait_gives_up_at_the_time_limit_with_a_plain_error(self):
        clock = iter(range(0, 10_000, 7))
        checks = []

        def failing(*_):  # ten seconds of fake time pass per check; far more checks means no time limit
            checks.append(1)
            if len(checks) > 50:
                raise AssertionError("still waiting after the time limit")
            return [("worker", False, "no job taken")]

        with mock.patch.object(foundation.time, "monotonic", side_effect=lambda: next(clock)), \
                mock.patch.object(foundation.time, "sleep"), mock.patch.object(foundation, "check_all", failing):
            with self.assertRaisesRegex(foundation.Failure, r"not healthy within 60 s.*worker: no job taken"):
                foundation.wait_healthy("proj", {}, 60)
        self.assertLess(len(checks), 20)

    def test_each_part_is_judged_on_its_own(self):
        """A broken part fails alone; the parts that need it say they cannot be checked."""
        rows = {name: {"State": "running", "ID": "abc123def456" if name == "worker" else "x"}
                for name in ("mariadb", "redis-cache", "redis-queue", "engine", "worker", "scheduler")}
        for broken in ("mariadb", "redis-cache", "redis-queue"):
            def fake_compose(project, env, *args, **kwargs):
                return subprocess.CompletedProcess(args, 1 if broken in args else 0, "", "")
            probe = {"site": "ok", "ping": True, "pending": 0, "job": "not run (ConnectionError)",
                     "scheduler_inactive": False}
            with mock.patch.object(foundation, "containers", return_value=rows), \
                    mock.patch.object(foundation, "compose", side_effect=fake_compose), \
                    mock.patch.object(foundation, "probe", return_value=probe):
                results = {part: (ok, detail) for part, ok, detail in foundation.check_all("proj", {})}
            failed = {"mariadb": "database"}.get(broken, broken)
            with self.subTest(broken=broken):
                self.assertEqual({p for p, (ok, _) in results.items() if not ok}, {failed, "worker", "scheduler"})
                for part in ("worker", "scheduler"):
                    self.assertIn(f"cannot be checked while {failed}", results[part][1])
        with mock.patch.object(foundation, "containers", return_value={**rows, "engine": {"State": "exited"}}), \
                mock.patch.object(foundation, "compose", return_value=subprocess.CompletedProcess([], 0, "", "")):
            results = {part: ok for part, ok, _ in foundation.check_all("proj", {})}
        self.assertEqual([p for p, ok in results.items() if not ok], ["engine", "worker", "scheduler"])

    def run_start(self, sites, migrate_exit=0):
        """`start` with a fake Compose; returns its exit code and the steps in order."""
        steps, sites = [], iter(sites)

        def fake_compose(project, env, *args, stdin=None, **kwargs):
            mode = args[-1] if stdin else ""
            steps.append(mode or " ".join(args))
            code, out = 0, ""
            if mode == "site":
                out = "PROBE " + json.dumps({"site": next(sites)})
            elif mode == "migrate":
                code = migrate_exit
            elif args[0] == "ps":
                out = json.dumps({"Service": "engine", "State": "running", "Health": "healthy"})
            return subprocess.CompletedProcess(args, code, out, "")

        with mock.patch.object(foundation, "compose", side_effect=fake_compose), \
                mock.patch.object(foundation, "has_volumes", return_value=False), \
                mock.patch.object(foundation, "wait_healthy", return_value=[]), \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return foundation.main(["start", "--project", "proj"]), steps

    def test_start_loads_the_current_code_and_updates_an_existing_site_first(self):
        code, steps = self.run_start(["ok", "ok"])
        self.assertEqual(code, 0)
        app_stop = steps.index("stop engine worker scheduler")
        engine_up = steps.index("up -d mariadb redis-cache redis-queue engine")
        workers_up = steps.index("up -d --no-deps worker scheduler")
        self.assertLess(app_stop, engine_up)
        self.assertLess(engine_up, steps.index("migrate"))
        self.assertLess(steps.index("migrate"), workers_up)
        self.assertNotIn("create", steps)

    def test_a_failed_update_stops_start_before_any_background_work(self):
        for sites, migrate_exit in ((["ok", "ok"], 1), (["ok", "broken (X)"], 0)):
            with self.subTest(sites=sites, migrate_exit=migrate_exit):
                code, steps = self.run_start(sites, migrate_exit)
                self.assertEqual(code, 2)
                self.assertNotIn("up -d --no-deps worker scheduler", steps)

    def test_a_new_site_is_created_and_not_updated(self):
        code, steps = self.run_start(["missing", "ok"])
        self.assertEqual(code, 0)
        self.assertIn("create", steps)
        self.assertNotIn("migrate", steps)

    def test_status_fails_while_a_database_update_is_missing(self):
        rows = {name: {"State": "running", "ID": "abc123def456"} for name in
                ("mariadb", "redis-cache", "redis-queue", "engine", "worker", "scheduler")}
        for pending, works in ((0, True), (2, False), (None, False)):
            probe = {"site": "ok", "ping": True, "pending": pending, "job": "finished", "job_result": "pong",
                     "job_worker": "abc123def456", "scheduler_inactive": False, "tick_age": 1}
            with mock.patch.object(foundation, "containers", return_value=rows), \
                    mock.patch.object(foundation, "uptime", return_value=100), \
                    mock.patch.object(foundation, "compose", return_value=subprocess.CompletedProcess([], 0, "", "")), \
                    mock.patch.object(foundation, "probe", return_value=probe):
                results = {part: (ok, detail) for part, ok, detail in foundation.check_all("proj", {})}
            with self.subTest(pending=pending):
                self.assertEqual({p for p, (ok, _) in results.items() if not ok}, set() if works else {"engine"})
                self.assertEqual("run start" in results["engine"][1], not works)

    def test_stop_keeps_the_data(self):
        foundation.load_secrets("proj", create=True)
        with mock.patch.object(foundation, "compose") as compose:
            compose.return_value = subprocess.CompletedProcess([], 0, "", "")
            foundation.main(["stop", "--project", "proj"])
        args = [a for a in compose.call_args.args if isinstance(a, str)]
        self.assertIn("stop", args)
        self.assertFalse({"down", "rm", "--volumes", "-v"} & set(args))
        self.assertNotRegex((DOCKER_DIR / "foundation.py").read_text(encoding="utf-8"), r"\"(down|prune)\"")


if __name__ == "__main__":
    unittest.main()
