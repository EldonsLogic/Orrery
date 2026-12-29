"""ERP-013: offline checks of the opening import's bench runner, its overlay and its job (no Docker needed)."""
from __future__ import annotations

import ast
import contextlib
import io
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

DOCKER_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = DOCKER_DIR.parents[2]
TESTS_DIR = REPO_ROOT / "apps" / "engine" / "change_engine" / "change_engine" / "tests"
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "real-bench.yml"
if str(DOCKER_DIR) not in sys.path:
    sys.path.insert(0, str(DOCKER_DIR))

import run_erp_013_bench as runner  # noqa: E402
import run_real_bench_ci as rb  # noqa: E402


def _job(name: str) -> str:
    """The text of one job of real-bench.yml (from its key to the next job key or the end)."""
    text = WORKFLOW.read_text(encoding="utf-8")
    start = text.index(f"\n  {name}:\n")
    following = re.search(r"\n  [a-z0-9-]+:\n", text[start + 1:])
    return text[start:start + 1 + following.start()] if following else text[start:]


class TestOverlayAndCompose(unittest.TestCase):
    def setUp(self):
        self.addCleanup(setattr, rb, "BPL027_COMPOSE_FILE", rb.BPL027_COMPOSE_FILE)

    def test_the_overlay_mounts_the_prevalidation_package_read_only_and_limits_memory(self):
        text = runner.OVERLAY.read_text(encoding="utf-8")
        target = runner.PLATFORM_REPO.replace("$HOME", ":/home/frappe")  # the engine image's user home
        self.assertIn(f"../../../services/discovery/prevalidate{target}/services/discovery/prevalidate:ro", text)
        for service in ("engine", "mariadb", "redis-cache", "redis-queue"):
            block = re.search(rf"\n  {service}:\n((?:    .*\n|      .*\n)+)", text)
            self.assertIsNotNone(block, service)
            self.assertRegex(block.group(1), r"mem_limit: \d+[mg]", service)

    def test_every_compose_call_drives_this_stack_with_its_own_overlay_and_never_the_bpl027_one(self):
        runner.use_own_overlay()
        cmd = rb._compose_cmd("erp013-bench-x", runner.DEFAULT_COMPOSE_FILE, "ps")
        self.assertEqual(cmd[cmd.index("-f") + 1:cmd.index("-f") + 4],
                         [str(runner.DEFAULT_COMPOSE_FILE), "-f", str(runner.OVERLAY)])
        self.assertNotIn("docker-compose.bpl027-test.yml", " ".join(cmd))


BPL027_OVERLAY = DOCKER_DIR / "docker-compose.bpl027-test.yml"
DOWN = ("down", "-v", "--remove-orphans")


class TestTheRun(unittest.TestCase):
    def setUp(self):
        self.addCleanup(setattr, rb, "BPL027_COMPOSE_FILE", rb.BPL027_COMPOSE_FILE)
        rb.BPL027_COMPOSE_FILE = BPL027_OVERLAY  # as a fresh process starts: run() itself must point it at its own

    def test_minimum_is_the_number_of_bench_tests_in_the_modules_and_the_layout_module_runs_last(self):
        count = 0
        for module in runner.MODULES:
            tree = ast.parse((TESTS_DIR / f"{module.rsplit('.', 1)[1]}.py").read_text(encoding="utf-8"))
            count += sum(isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
                         for cls in tree.body if isinstance(cls, ast.ClassDef) for node in cls.body)
        self.assertEqual(runner.MINIMUM_TESTS, count)
        self.assertTrue(runner.MODULES[-1].endswith("test_erp_013_live_bench_switch_on"))

    def _run(self, stdout: str, stderr: str, *, down_code: int = 0, project: str = "erp013-bench-test"):
        """run() with every compose call faked: `calls` holds the compose arguments, then DOWN for the teardown."""
        calls, self.overlays, self.teardowns, self.envs = [], [], [], []

        def compose(project_, compose_file, env, *args, **kwargs):
            calls.append(args)
            self.overlays.append(rb.BPL027_COMPOSE_FILE)
            self.envs.append(env)
            if args[:1] == ("exec",):
                return subprocess.CompletedProcess([], 0, stdout=stdout.format(**env), stderr=stderr)
            return subprocess.CompletedProcess([], 0, stdout="", stderr="")

        def teardown(cmd, **kwargs):
            calls.append(tuple(cmd[-3:]))
            self.teardowns.append((cmd, kwargs, {sig: signal.getsignal(sig) for sig in runner.SIGNALS}))
            return subprocess.CompletedProcess(cmd, down_code, stdout="", stderr="")

        def diagnostics(*args):
            calls.append(("diagnostics",))

        self.printed = io.StringIO()
        with mock.patch.object(rb, "_run_compose", side_effect=compose), \
                mock.patch.object(runner.subprocess, "run", side_effect=teardown), \
                mock.patch.object(rb, "_wait_for_engine_ready"), mock.patch.object(rb, "_provision_site") as site, \
                mock.patch.object(rb, "_verify_http_ready"), \
                mock.patch.object(rb, "_failure_diagnostics", side_effect=diagnostics), \
                contextlib.redirect_stdout(self.printed), contextlib.redirect_stderr(self.printed):
            code = runner.run(project=project)
        return code, calls, site

    def test_a_full_run_passes_the_flags_and_is_judged_then_the_stack_is_removed(self):
        code, calls, site = self._run("", f"Ran {runner.MINIMUM_TESTS} tests in 1.0s\n\nOK\n")
        self.assertEqual(code, 0)
        run = next(args for args in calls if args[:1] == ("exec",))
        self.assertIn("CE_SEC_005_REAL_BENCH=1", run)
        self.assertIn(f'export PYTHONPATH="{runner.PLATFORM_REPO}"; exec env/bin/python -m unittest -v "$@"', run)
        tenant_id = site.call_args.args[4]
        self.assertIn(f"CE_SEC_005_TENANT_ID={tenant_id}", run)
        self.assertIn(f"CE_SEC_005_SITE={site.call_args.args[3]}", run)
        self.assertEqual(run[-len(runner.MODULES):], runner.MODULES)
        self.assertEqual(run[:2], ("exec", "-T"), "no terminal: a run in CI has none")
        self.assertEqual(self.overlays, [runner.OVERLAY] * len(self.overlays), "every compose call on its own overlay")
        self.assertNotIn(("diagnostics",), calls, "no diagnostics after a pass")
        self.assertEqual(calls[-1], DOWN)
        cmd, kwargs, _ = self.teardowns[0]
        self.assertEqual(cmd[cmd.index("--project-name") + 1], "erp013-bench-test")
        self.assertEqual(cmd[cmd.index("-f") + 3], str(runner.OVERLAY))
        self.assertTrue(kwargs.get("start_new_session"), "down in a session of its own: a terminal's Ctrl-C misses it")
        self.assertEqual(kwargs.get("timeout"), rb.TEARDOWN_TIMEOUT)

    def test_a_skip_a_short_run_or_an_expected_failure_fails_and_diagnostics_come_before_the_teardown(self):
        for stderr in (f"Ran {runner.MINIMUM_TESTS} tests in 1.0s\n\nOK (skipped=1)\n",
                       f"Ran {runner.MINIMUM_TESTS - 1} tests in 1.0s\n\nOK\n",
                       (f"test_x ... expected failure\n\nRan {runner.MINIMUM_TESTS} tests in 1.0s\n\n"
                        "OK (expected failures=1)\n")):
            with self.subTest(stderr=stderr):
                code, calls, _ = self._run("", stderr)
                self.assertEqual(code, 1)
                self.assertEqual(calls[-2:], [("diagnostics",), DOWN])

    def test_a_project_name_not_the_runners_own_is_refused_before_anything_is_started_or_removed(self):
        for name in ("platform-local", "erp013-bench-", "erp013-bench-A", "x-erp013-bench-a", "erp013-bench-a/b",
                     "ce-sec-005-abc", ""):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    self._run("", "", project=name)
                self.assertEqual(self.overlays, [])
                self.assertEqual(self.teardowns, [], "nothing removed")
        with mock.patch.object(rb, "_run_compose") as compose, mock.patch.object(runner.subprocess, "run") as down, \
                self.assertRaises(ValueError):
            runner.main(["--compose-project", "platform-local"])
        compose.assert_not_called()
        down.assert_not_called()

    def test_a_failed_or_timed_out_teardown_raises_and_names_the_command_by_hand(self):
        with self.assertRaisesRegex(RuntimeError, "erp013-bench-test down -v --remove-orphans"):
            self._run("", f"Ran {runner.MINIMUM_TESTS} tests in 1.0s\n\nOK\n", down_code=1)
        env = rb._compose_env(db_root_password="p", admin_password="a", internal_token="t", redis_password="r",
                              site_name="s", engine_port=1)
        with mock.patch.object(runner.subprocess, "run", side_effect=subprocess.TimeoutExpired(["docker"], 1)), \
                contextlib.redirect_stdout(io.StringIO()), \
                self.assertRaisesRegex(RuntimeError, "remove the stack with: docker compose --project-name erp013-bench-t"):
            runner._teardown("erp013-bench-t", runner.DEFAULT_COMPOSE_FILE, env)

    def test_the_stacks_secrets_in_the_childs_output_are_never_printed(self):
        leak = "root {DB_ROOT_PASSWORD} admin {ADMIN_PASSWORD} token {ENGINE_INTERNAL_TOKEN} redis {REDIS_PASSWORD}\n"
        for stderr in (f"Ran {runner.MINIMUM_TESTS} tests in 1.0s\n\nOK\n", "Ran 1 test in 1.0s\n\nFAILED\n"):
            with self.subTest(stderr=stderr):
                self._run(leak, stderr)
                env, printed = self.envs[-1], self.printed.getvalue()
                self.assertIn("root <REDACTED> admin <REDACTED>", printed)
                for key in ("DB_ROOT_PASSWORD", "ADMIN_PASSWORD", "ENGINE_INTERNAL_TOKEN", "REDIS_PASSWORD"):
                    self.assertNotIn(env[key], printed, key)


class TestSignals(unittest.TestCase):
    def setUp(self):
        for sig in runner.SIGNALS:
            self.addCleanup(signal.signal, sig, signal.getsignal(sig))

    def test_the_first_signal_ignores_the_next_ones_and_exits_128_plus_the_signal(self):
        runner.install_signal_handlers()
        self.assertEqual({signal.getsignal(sig) for sig in runner.SIGNALS}, {runner.terminate})
        with self.assertRaises(SystemExit) as exit_:
            runner.terminate(signal.SIGTERM, None)
        self.assertEqual(exit_.exception.code, 128 + signal.SIGTERM)
        self.assertEqual({signal.getsignal(sig) for sig in runner.SIGNALS}, {signal.SIG_IGN})

    def test_cleanup_runs_with_the_signals_ignored_and_the_handlers_are_put_back(self):
        runner.install_signal_handlers()
        run = TestTheRun("test_a_full_run_passes_the_flags_and_is_judged_then_the_stack_is_removed")
        run.setUp()
        try:
            run._run("", f"Ran {runner.MINIMUM_TESTS} tests in 1.0s\n\nOK\n")
        finally:
            run.doCleanups()
        self.assertEqual(set(run.teardowns[0][2].values()), {signal.SIG_IGN})
        self.assertEqual({signal.getsignal(sig) for sig in runner.SIGNALS}, {runner.terminate})

    def test_a_second_ctrl_c_during_the_teardown_does_not_stop_it(self):
        """The real script with a fake `docker` on PATH: SIGTERM while it pulls, then SIGINT and SIGTERM to its whole
        process group while `down` runs (as a terminal's Ctrl-C does). `down` must finish; the exit is 128 + 15."""
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "docker.log"
            fake = Path(tmp) / "docker"
            fake.write_text(FAKE_DOCKER.format(python=sys.executable, log=str(log)), encoding="utf-8")
            fake.chmod(0o755)
            env = {**os.environ, "PATH": f"{tmp}{os.pathsep}{os.environ.get('PATH', '')}"}
            proc = subprocess.Popen([sys.executable, str(DOCKER_DIR / "run_erp_013_bench.py"), "--no-build"],
                                    env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    start_new_session=True)
            try:
                self._wait_for(log, "pull started")
                os.kill(proc.pid, signal.SIGTERM)
                self._wait_for(log, "down started")
                os.killpg(proc.pid, signal.SIGINT)
                os.killpg(proc.pid, signal.SIGTERM)
                code = proc.wait(timeout=30)
            finally:
                if proc.poll() is None:
                    os.killpg(proc.pid, signal.SIGKILL)
            text = log.read_text(encoding="utf-8")
        self.assertIn("down finished", text)
        self.assertNotIn("down interrupted", text)
        self.assertEqual(code, 128 + signal.SIGTERM)

    def test_a_closed_terminal_or_pipe_does_not_skip_the_teardown(self):
        """SIGHUP after the reader of the runner's output is gone (a closed terminal, a dead `tee`): its prints fail,
        `down` must still run to the end. The exit code is not asserted (Python may exit 120 when its last flush
        fails)."""
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "docker.log"
            fake = Path(tmp) / "docker"
            fake.write_text(FAKE_DOCKER.format(python=sys.executable, log=str(log)), encoding="utf-8")
            fake.chmod(0o755)
            env = {**os.environ, "PATH": f"{tmp}{os.pathsep}{os.environ.get('PATH', '')}", "PYTHONUNBUFFERED": "1"}
            proc = subprocess.Popen([sys.executable, str(DOCKER_DIR / "run_erp_013_bench.py"), "--no-build"],
                                    env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
            try:
                self._wait_for(log, "pull started")
                proc.stdout.close()
                os.kill(proc.pid, signal.SIGHUP)
                proc.wait(timeout=30)
            finally:
                if proc.poll() is None:
                    os.killpg(proc.pid, signal.SIGKILL)
            text = log.read_text(encoding="utf-8")
        self.assertIn("down finished", text)

    @staticmethod
    def _wait_for(log: Path, line: str, limit: float = 20.0) -> None:
        end = time.monotonic() + limit
        while time.monotonic() < end:
            if log.exists() and line in log.read_text(encoding="utf-8"):
                return
            time.sleep(0.05)
        raise AssertionError(f"the fake docker never logged {line!r}")


FAKE_DOCKER = """#!{python}
import signal, sys, time
def note(text):
    with open({log!r}, "a", encoding="utf-8") as handle:
        handle.write(text + "\\n")
args = sys.argv[1:]
if "pull" in args:
    note("pull started")
    time.sleep(30)
elif "down" in args:
    def stopped(signum, frame):
        note("down interrupted")
        sys.exit(130)
    signal.signal(signal.SIGINT, stopped)
    signal.signal(signal.SIGTERM, stopped)
    note("down started")
    time.sleep(2)
    note("down finished")
"""


class TestWorkflowJob(unittest.TestCase):
    def test_the_job_runs_the_runner_with_the_files_rules(self):
        job = _job("erp-013-opening-import-bench")
        first = _job("real-bench-tests")
        self.assertIn("python3 infra/dev/docker/run_erp_013_bench.py", job)
        self.assertIn("runs-on: ubuntu-latest", job)
        self.assertIn("persist-credentials: false", job)
        for action in re.findall(r"uses: (\S+)", job):
            self.assertRegex(action, r"@[0-9a-f]{40}$", "actions pinned by commit")
            self.assertIn(action, first, "the same pins as the job above")
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn('"services/discovery/prevalidate/**"', text)
        self.assertLess(text.index("real-bench-tests:"), text.index("erp-013-opening-import-bench:"),
                        "the first job's limit stays the first one in the file (ERP-031's budget test reads it)")

    def test_the_job_limit_covers_every_phase_plus_headroom(self):
        minutes = int(re.search(r"timeout-minutes:\s*(\d+)", _job("erp-013-opening-import-bench")).group(1))
        self.assertGreaterEqual(minutes * 60, runner.TOTAL_PHASE_LIMIT_SECONDS + 300)


if __name__ == "__main__":
    unittest.main()
