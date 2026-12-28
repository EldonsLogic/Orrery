"""ERP-013: offline checks of the opening import's bench runner, its overlay and its job (no Docker needed)."""
from __future__ import annotations

import ast
import re
import subprocess
import sys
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


class TestTheRun(unittest.TestCase):
    def setUp(self):
        self.addCleanup(setattr, rb, "BPL027_COMPOSE_FILE", rb.BPL027_COMPOSE_FILE)

    def test_minimum_is_the_number_of_bench_tests_in_the_modules_and_the_layout_module_runs_last(self):
        count = 0
        for module in runner.MODULES:
            tree = ast.parse((TESTS_DIR / f"{module.rsplit('.', 1)[1]}.py").read_text(encoding="utf-8"))
            count += sum(isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
                         for cls in tree.body if isinstance(cls, ast.ClassDef) for node in cls.body)
        self.assertEqual(runner.MINIMUM_TESTS, count)
        self.assertTrue(runner.MODULES[-1].endswith("test_erp_013_live_bench_switch_on"))

    def _run(self, stdout: str, stderr: str):
        calls = []

        def compose(project, compose_file, env, *args, **kwargs):
            calls.append(args)
            if args[:1] == ("exec",):
                return subprocess.CompletedProcess([], 0, stdout=stdout, stderr=stderr)
            return subprocess.CompletedProcess([], 0, stdout="", stderr="")

        with mock.patch.object(rb, "_run_compose", side_effect=compose), \
                mock.patch.object(rb, "_wait_for_engine_ready"), mock.patch.object(rb, "_provision_site") as site, \
                mock.patch.object(rb, "_verify_http_ready"), mock.patch.object(rb, "_failure_diagnostics"):
            code = runner.run(project="erp013-bench-test")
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
        self.assertEqual(calls[-1], ("down", "-v", "--remove-orphans"))

    def test_a_skip_or_a_short_run_fails(self):
        for stderr in (f"Ran {runner.MINIMUM_TESTS} tests in 1.0s\n\nOK (skipped=1)\n",
                       f"Ran {runner.MINIMUM_TESTS - 1} tests in 1.0s\n\nOK\n"):
            with self.subTest(stderr=stderr):
                code, calls, _ = self._run("", stderr)
                self.assertEqual(code, 1)
                self.assertEqual(calls[-1], ("down", "-v", "--remove-orphans"))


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
