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
                if name == "mariadb":  # one packet size for the server, the dump and the load (any row restores)
                    self.assertEqual(merged["command"], service["command"] + ["--max-allowed-packet=1G"])
                    merged["command"] = service["command"]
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
                self.assertEqual(service["restart"], "no")  # after a reboot only `start` may bring them back
                self.assertGreater(int(service["mem_limit"]), 0)
                self.assertIs(service["init"], True)
        self.assertEqual(self.services["worker"]["command"], ["worker"])
        # A stale registration of a killed worker in Redis must not count: the worker process must run too.
        self.assertIn("frappe\\0worker", " ".join(self.services["worker"]["healthcheck"]["test"]))
        for name in ("engine", "worker", "scheduler"):
            with self.subTest(service=name):
                self.assertTrue(self.services[name]["healthcheck"].get("start_interval"))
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

    def test_a_file_of_another_user_or_a_broken_file_is_refused(self):
        foundation.load_secrets("proj", create=True)
        with mock.patch.object(foundation.os, "getuid", return_value=os.getuid() + 1):
            with self.assertRaisesRegex(foundation.Failure, "must be yours"):
                foundation.load_secrets("proj", create=False)
        for text in ("", "[]", '{"DB_ROOT_PASSWORD": ""}'):
            (self.dir / "proj.json").write_text(text, encoding="utf-8")
            with self.subTest(text=text), self.assertRaisesRegex(foundation.Failure, "cannot be read"):
                foundation.load_secrets("proj", create=True)

    def test_an_existing_folder_keeps_its_mode(self):
        self.dir.mkdir(mode=0o755)
        with self.assertRaisesRegex(foundation.Failure, "group or others"):
            foundation.load_secrets("proj", create=True)
        self.assertEqual(stat.S_IMODE(self.dir.stat().st_mode), 0o755)
        self.assertEqual(list(self.dir.iterdir()), [])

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

    def test_a_cut_error_text_shows_no_part_of_a_secret(self):
        secret = foundation.load_secrets("proj", create=True)["DB_ROOT_PASSWORD"]
        for shown in range(1, len(secret)):
            result = subprocess.CompletedProcess([], 1, stdout="", stderr=secret + "x" * (1500 - shown))
            with self.assertRaises(foundation.Failure) as caught:
                foundation.must(result, "It")
            self.assertNotIn(secret[-shown:] + "x", str(caught.exception))

    def test_only_one_start_or_stop_at_a_time(self):
        foundation.load_secrets("proj", create=True)
        err = io.StringIO()
        with foundation.only_one("proj"), mock.patch.object(foundation, "compose") as compose, redirect_stderr(err):
            for command in ("start", "stop"):
                self.assertEqual(foundation.main([command, "--project", "proj"]), 2)
            compose.assert_not_called()
        self.assertEqual(err.getvalue().count("already running"), 2)
        with foundation.only_one("proj"):
            pass

    def test_nothing_is_stopped_while_an_earlier_database_step_still_runs(self):
        foundation.load_secrets("proj", create=True)
        for command in ("start", "stop"):
            with self.subTest(command=command), mock.patch.object(foundation, "busy", return_value=True), \
                    mock.patch.object(foundation, "compose") as compose, redirect_stderr(io.StringIO()) as err:
                self.assertEqual(foundation.main([command, "--project", "proj"]), 2)
                compose.assert_not_called()
                self.assertIn("still running", err.getvalue())

    def test_a_running_database_step_is_recognised_by_its_arguments(self):
        with mock.patch.object(foundation, "compose") as compose:
            compose.return_value = subprocess.CompletedProcess([], 1, "", "")
            foundation.busy("proj", {})
        scripts = {call.args[4]: call.args[-1] for call in compose.call_args_list}
        self.assertEqual(set(scripts), {"engine", "mariadb"})
        files = Path(self.tmp.name) / "proc"
        files.mkdir()
        cases = {"engine": ((("env/bin/python", "-", "create"), True), (("env/bin/python", "-", "migrate"), True),
                            (("env/bin/python", "-", "restore-prepare"), True),
                            (("env/bin/python", "-", "restore-admin"), True),
                            (("sh", "-c", "tar -xf -", "seshna-untar", "public"), True),
                            (("env/bin/python", "-", "status"), False), (("env/bin/python", "-", "restore-files"), False),
                            (("gunicorn", "--migrate-later", "recreate"), False)),
                 "mariadb": ((("sh", "-c", "mariadb", "seshna-load", "_db"), True),
                             (("sh", "-c", "mariadb-dump", "seshna-dump", "_db"), False))}
        for service, script in scripts.items():
            script = script.replace("/proc/[0-9]*/cmdline", f"{files}/*")
            own = ("grep", "-qszxE", foundation.BUSY[service], "/proc/1/cmdline")  # grep must not find itself
            for argv, found in cases[service] + ((("sh", "-c", script), False), (own, False)):
                (files / "1").write_bytes("\0".join(argv).encode() + b"\0")
                with self.subTest(service=service, argv=argv[:4]):
                    self.assertEqual(subprocess.run(["sh", "-c", script], check=False).returncode == 0, found)

    def test_an_interrupted_start_ends_with_a_plain_message(self):
        with mock.patch.object(foundation, "start", side_effect=KeyboardInterrupt), \
                redirect_stderr(io.StringIO()) as err:
            self.assertEqual(foundation.main(["start", "--project", "proj"]), 130)
        self.assertIn("run start again", err.getvalue())

    def test_the_program_sent_into_the_engine_compiles(self):
        compile(foundation.PROBE, "probe", "exec")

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

    def run_start(self, sites, migrate_exit=0, create_exit=0, busy_after=False):
        """`start` with a fake Compose; returns its exit code and the steps in order."""
        foundation.load_secrets("proj", create=True)
        steps, sites = [], iter(sites)

        def fake_compose(project, env, *args, stdin=None, **kwargs):
            mode = args[-1] if stdin else ""
            if "grep" in args[-1]:  # busy()
                running = busy_after and {"create", "migrate"} & set(steps)
                return subprocess.CompletedProcess(args, 0 if running else 1, "", "")
            steps.append(mode or " ".join(args))
            code, out = 0, ""
            if mode == "site":
                out = "PROBE " + json.dumps({"site": next(sites)})
            elif mode == "migrate":
                code = migrate_exit
            elif mode == "create":
                code = create_exit
            elif args[0] == "ps":
                rows = [{"Service": "engine", "State": "running", "Health": "healthy"}]
                rows += [{"Service": name, "State": "running", "Health": "healthy"} for name in ("worker", "scheduler")
                         if f"up -d --no-deps {name}" in steps]
                out = "\n".join(json.dumps(row) for row in rows)
            return subprocess.CompletedProcess(args, code, out, "")

        with mock.patch.object(foundation, "compose", side_effect=fake_compose), \
                mock.patch.object(foundation, "has_volumes", return_value=False), \
                mock.patch.object(foundation, "wait_healthy", return_value=[]), \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as self.err:
            return foundation.main(["start", "--project", "proj"]), steps

    def test_start_loads_the_current_code_and_updates_an_existing_site_first(self):
        code, steps = self.run_start(["ok", "ok"])
        self.assertEqual(code, 0)
        app_stop = steps.index("stop engine worker scheduler")
        engine_up = steps.index("up -d mariadb redis-cache redis-queue engine")
        workers_up = steps.index("up -d --no-deps worker")
        self.assertLess(app_stop, engine_up)
        self.assertLess(engine_up, steps.index("migrate"))
        self.assertLess(steps.index("migrate"), steps.index("enable"))  # the scheduler is enabled on the site
        self.assertLess(steps.index("enable"), workers_up)
        self.assertLess(workers_up, steps.index("up -d --no-deps scheduler"))
        self.assertNotIn("create", steps)

    def test_a_failed_update_stops_start_before_any_background_work(self):
        for sites, migrate_exit in ((["ok", "ok"], 1), (["ok", "broken (X)"], 0)):
            with self.subTest(sites=sites, migrate_exit=migrate_exit):
                code, steps = self.run_start(sites, migrate_exit)
                self.assertEqual(code, 2)
                self.assertFalse([step for step in steps if step.startswith("up -d --no-deps")])

    def test_a_step_that_goes_on_after_its_client_ended_is_not_called_failed(self):
        for sites, exits in ((["missing", "incomplete"], {"create_exit": 130}), (["ok", "ok"], {"migrate_exit": 130})):
            for busy_after, words in ((True, "still running"), (False, "failed (")):
                with self.subTest(exits=exits, busy_after=busy_after):
                    self.assertEqual(self.run_start(sites, busy_after=busy_after, **exits)[0], 2)
                    self.assertIn(words, self.err.getvalue())

    def test_a_new_site_is_created_and_not_updated(self):
        code, steps = self.run_start(["missing", "ok"])
        self.assertEqual(code, 0)
        self.assertIn("create", steps)
        self.assertNotIn("migrate", steps)

    def test_status_says_ok_only_when_every_fact_is_right(self):
        """Each case changes one fact of a working stack: the named parts fail, no other."""
        names = ("mariadb", "redis-cache", "redis-queue", "engine", "worker", "scheduler")
        good = {"site": "ok", "ping": True, "pending": 0, "job": "finished", "job_result": "pong",
                "job_worker": "abc123def456", "scheduler_inactive": False, "tick_age": 30}
        both = {"worker", "scheduler"}
        cases = (
            ({}, set(), ""),
            ({"pending": 2}, {"engine"}, "run start"),
            ({"pending": None}, {"engine"}, "run start"),
            ({"ping": "URLError"}, {"engine"}, "ping URLError"),
            ({"site": "broken (X)", "job": None, "job_worker": ""}, {"engine"} | both, "site broken"),
            ({"job": "queued", "job_result": None}, both, "not taken by any worker"),
            ({"job_result": "other"}, both, "not by this stack's worker"),
            ({"job_worker": "fff999fff999"}, both, "not by this stack's worker"),
            ({"job_worker": ""}, both, "not by this stack's worker"),
            ({"scheduler_inactive": True}, {"scheduler"}, "not enabled"),
            ({"scheduler_inactive": "KeyError"}, {"scheduler"}, "not enabled"),
            ({"tick_age": None}, {"scheduler"}, "no tick since the scheduler started"),
            ({"tick_age": 5000}, {"scheduler"}, "no tick since the scheduler started"),
            ({"tick_age": 200, "up": 100}, {"scheduler"}, "no tick since the scheduler started"),
            ({"tick_age": 700}, {"scheduler"}, "no tick for over 600 s"),
        )
        for change, failed, words in cases:
            rows = {name: {"State": "running", "ID": "abc123def456"} for name in names}
            with self.subTest(change=change), mock.patch.object(foundation, "containers", return_value=rows), \
                    mock.patch.object(foundation, "uptime", return_value=change.get("up", 1000)), \
                    mock.patch.object(foundation, "compose",
                                      return_value=subprocess.CompletedProcess([], 0, "", "")), \
                    mock.patch.object(foundation, "probe", return_value={**good, **change}):
                results = foundation.check_all("proj", {})
                self.assertEqual({part for part, ok, _ in results if not ok}, failed)
                self.assertIn(words, " ".join(detail for _, _, detail in results))

    def test_worker_waits_for_a_healthy_engine_and_scheduler_for_a_healthy_worker(self):
        """Both run the entrypoint on the shared sites volume: one at a time, each after the last is healthy."""
        steps, health = [], {"engine": iter(["starting", "starting", "healthy"]),
                             "worker": iter(["starting", "unhealthy", "healthy"])}

        def fake_containers(project, env):
            steps.append("ps")
            rows = {"engine": {"Health": next(health["engine"], "healthy")}}
            if "up worker" in steps:
                rows["worker"] = {"Health": next(health["worker"], "healthy")}
            return rows

        def fake_compose(project, env, *args, **kwargs):
            steps.append("up " + args[-1])
            return subprocess.CompletedProcess(args, 0, "", "")

        with mock.patch.object(foundation, "containers", side_effect=fake_containers), \
                mock.patch.object(foundation, "compose", side_effect=fake_compose), \
                mock.patch.object(foundation.time, "sleep"):
            foundation.start_background("proj", {}, foundation.time.monotonic() + 60)
        self.assertEqual(steps, ["ps"] * 3 + ["up worker"] + ["ps"] * 3 + ["up scheduler"])

    def test_has_volumes_fails_closed_when_docker_does_not_answer(self):
        with mock.patch.object(foundation, "run", return_value=subprocess.CompletedProcess([], 1, "", "no daemon")):
            with self.assertRaisesRegex(foundation.Failure, "Docker does not answer"):
                foundation.has_volumes("proj")
        with mock.patch.object(foundation, "run", return_value=subprocess.CompletedProcess([], 0, "v1\n", "")):
            self.assertTrue(foundation.has_volumes("proj"))
        with mock.patch.object(foundation, "run", return_value=subprocess.CompletedProcess([], 0, "\n", "")):
            self.assertFalse(foundation.has_volumes("proj"))

    def test_docker_down_on_a_first_start_is_named_as_such(self):
        with mock.patch.object(foundation, "run", return_value=subprocess.CompletedProcess([], 1, "", "no daemon")), \
                redirect_stderr(io.StringIO()) as err:
            self.assertEqual(foundation.main(["start", "--project", "proj"]), 2)
        self.assertIn("Docker does not answer", err.getvalue())
        self.assertNotIn("secret file is missing", err.getvalue())
        self.assertFalse((self.dir / "proj.json").exists())

    def test_a_missing_docker_command_is_a_plain_error(self):
        with mock.patch.object(foundation.subprocess, "run", side_effect=FileNotFoundError("docker")):
            with self.assertRaisesRegex(foundation.Failure, "docker command"):
                foundation.run(["docker", "ps"])

    def test_start_over_is_advised_only_for_an_incomplete_site(self):
        for site, words, never in (("incomplete (apps: frappe)", "start over", None),
                                   ("broken (OperationalError)", "run start again", "start over"),
                                   ("probe timed out after 180 s", "run start again", "start over"),
                                   ("probe failed (exit 1)", "run start again", "start over")):
            with self.subTest(site=site):
                self.assertEqual(self.run_start([site])[0], 2)
                self.assertIn(words, self.err.getvalue())
                if never:
                    self.assertNotIn(never, self.err.getvalue())

    def test_redis_urls_are_redacted_even_with_an_unknown_password(self):
        self.assertEqual(foundation.redact("x redis://:dummy-test-Value@redis-queue:6379 y"),
                         "x redis://:<REDACTED>@redis-queue:6379 y")

    def test_compose_ignores_any_env_file_and_uses_the_fixed_site(self):
        with mock.patch.object(foundation, "run") as run:
            foundation.compose("proj", {}, "ps")
        argv = run.call_args.args[0]
        self.assertEqual(argv[argv.index("--env-file") + 1], os.devnull)
        self.assertEqual(argv[argv.index("--project-name") + 1], "proj")
        with mock.patch.dict(os.environ, {"SITE_NAME": "other.localhost", "ENGINE_INTERNAL_TOKEN_PREVIOUS": "old"}):
            env = foundation.stack_env({"REDIS_PASSWORD": "r"})
        self.assertEqual(env["SITE_NAME"], "foundation.localhost")
        self.assertNotIn("ENGINE_INTERNAL_TOKEN_PREVIOUS", env)

    def test_a_job_counts_only_when_this_stack_has_a_worker_id(self):
        rows = {name: {"State": "running", "ID": "x"} for name in ("mariadb", "redis-cache", "redis-queue", "engine",
                                                                  "scheduler")}
        rows["worker"] = {"State": "running", "ID": ""}
        data = {"site": "ok", "ping": True, "pending": 0, "job": "finished", "job_result": "pong", "job_worker": "",
                "scheduler_inactive": False, "tick_age": 30}
        with mock.patch.object(foundation, "containers", return_value=rows), \
                mock.patch.object(foundation, "uptime", return_value=1000), \
                mock.patch.object(foundation, "compose", return_value=subprocess.CompletedProcess([], 0, "", "")), \
                mock.patch.object(foundation, "probe", return_value=data):
            results = {part: ok for part, ok, _ in foundation.check_all("proj", {})}
        self.assertFalse(results["worker"])

    def test_project_names_are_checked(self):
        for name in ("Upper", "-lead", "a/b", "a b", "x" * 64, ""):
            with self.subTest(name=name), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                foundation.main(["status", "--project", name])

    def test_stop_keeps_the_data(self):
        foundation.load_secrets("proj", create=True)
        with mock.patch.object(foundation, "compose") as compose, mock.patch.object(foundation, "busy", return_value=False):
            compose.return_value = subprocess.CompletedProcess([], 0, "", "")
            self.assertEqual(foundation.main(["stop", "--project", "proj"]), 0)
        args = [a for a in compose.call_args.args if isinstance(a, str)]
        self.assertIn("stop", args)
        self.assertFalse({"down", "rm", "--volumes", "-v"} & set(args))
        self.assertNotRegex((DOCKER_DIR / "foundation.py").read_text(encoding="utf-8"), r"\"(down|prune)\"")


if __name__ == "__main__":
    unittest.main()
