"""Offline contract and fail-closed tests for CE-SEC-005 real-bench CI."""
from __future__ import annotations

import ast
import io
import json
from contextlib import redirect_stderr, redirect_stdout
import os
from pathlib import Path
import re
import subprocess
import sys
import unittest
from unittest import mock


DOCKER_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = DOCKER_DIR.parents[2]
ENGINE_TEST_DIR = (
    REPO_ROOT
    / "apps"
    / "engine"
    / "change_engine"
    / "change_engine"
    / "tests"
)
ENGINE_TEST_FILES = (
    ENGINE_TEST_DIR / "test_ce_sec_005_real_bench.py",
    ENGINE_TEST_DIR / "test_ce_sec_005_live_http.py",
    ENGINE_TEST_DIR / "test_cmp_005_hijri_real_bench.py",
)
REAL_BENCH_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "real-bench.yml"

if str(DOCKER_DIR) not in sys.path:
    sys.path.insert(0, str(DOCKER_DIR))

import run_real_bench_ci  # noqa: E402


class TestCeSec005RealBenchCI(unittest.TestCase):
    def test_failure_diagnostics_redact_credentials(self) -> None:
        env = {
            "DB_ROOT_PASSWORD": "private-root-marker",
            "ADMIN_PASSWORD": "private-admin-marker",
            "ENGINE_INTERNAL_TOKEN": "private-internal-marker",
        }
        result = subprocess.CompletedProcess([], 0, stdout="failure " + " ".join(env.values()), stderr="")
        out = io.StringIO()
        with mock.patch.object(run_real_bench_ci, "_run_compose", return_value=result), redirect_stderr(out):
            run_real_bench_ci._failure_diagnostics("ce005", Path("compose.yml"), env)
        self.assertIn("failure", out.getvalue())
        for value in env.values():
            self.assertNotIn(value, out.getvalue())

    def test_integration_suite_has_zero_mocks(self) -> None:
        for test_file in ENGINE_TEST_FILES:
            with self.subTest(suite=test_file.stem):
                src = test_file.read_text(encoding="utf-8")
                tree = ast.parse(src, filename=str(test_file))
                imported_modules: set[str] = set()
                used_names: set[str] = set()
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            imported_modules.add(alias.name)
                    elif isinstance(node, ast.ImportFrom):
                        if node.module:
                            imported_modules.add(node.module)
                        for alias in node.names:
                            imported_modules.add(f"{node.module or ''}.{alias.name}")
                    elif isinstance(node, ast.Name):
                        used_names.add(node.id)
                    elif isinstance(node, ast.Attribute):
                        used_names.add(node.attr)

                self.assertFalse(any("mock" in mod.lower() for mod in imported_modules), imported_modules)
                self.assertNotIn("SimulatedFrappeRuntime", used_names)
                self.assertNotIn("MagicMock", used_names)

    def test_require_real_bench_fails_closed_without_frappe(self) -> None:
        env = {
            **os.environ,
            "CE_SEC_005_REAL_BENCH": "1",
            "PYTHONPATH": str(REPO_ROOT / "apps" / "engine" / "change_engine"),
        }
        for test_file in ENGINE_TEST_FILES:
            with self.subTest(suite=test_file.stem):
                res = subprocess.run(
                    [sys.executable, "-m", "unittest", f"change_engine.tests.{test_file.stem}"],
                    cwd=str(REPO_ROOT),
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=60,
                    check=False,
                )
                self.assertNotEqual(res.returncode, 0, "CE_SEC_005_REAL_BENCH=1 must fail closed without Frappe.")
                self.assertIn("CE_SEC_005_REAL_BENCH=1 requires real Frappe runtime", res.stderr)

    def test_offline_run_skips_cleanly_without_real_bench_flag(self) -> None:
        env = {
            k: v
            for k, v in os.environ.items()
            if k not in ("CE_SEC_005_REAL_BENCH", "CE_SEC_005_SITE")
        }
        env["PYTHONPATH"] = str(REPO_ROOT / "apps" / "engine" / "change_engine")
        for test_file in ENGINE_TEST_FILES:
            with self.subTest(suite=test_file.stem):
                res = subprocess.run(
                    [sys.executable, "-m", "unittest", f"change_engine.tests.{test_file.stem}"],
                    cwd=str(REPO_ROOT),
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=60,
                    check=False,
                )
                self.assertEqual(res.returncode, 0, res.stderr or res.stdout)
                self.assertIn("skipped=", res.stdout + res.stderr)

    def test_orchestrator_rejects_unsafe_project_and_site_names(self) -> None:
        with self.assertRaises(ValueError):
            run_real_bench_ci.run_real_bench_ci(project="Bad Project!")
        with self.assertRaises(ValueError):
            run_real_bench_ci.run_real_bench_ci(project="valid-proj", site_name="tenant.example.com")

    def test_orchestrator_invokes_build_verify_test_and_teardown(self) -> None:
        calls: list[tuple[str, tuple]] = []

        def fake_run_compose(project, compose_file, env, *args, **kwargs):
            calls.append(("compose", args))
            if run_real_bench_ci.BPL027_LIVE_CLASS in args or run_real_bench_ci.ERP046_CASE_PY in args:  # BPL-046, ERP-046: the class run needs a test count too
                return subprocess.CompletedProcess([], 0, stdout="", stderr="Ran 99 tests in 1.0s\n\nOK\n")
            if args[:2] == ("ps", "--status"):
                return subprocess.CompletedProcess([], 0, stdout="engine\nmariadb\nredis-cache\nredis-queue\n", stderr="")
            return subprocess.CompletedProcess([], 0, stdout="ok", stderr="")

        def fake_verify_run(cmd, **kwargs):
            calls.append(("verify", tuple(cmd)))
            # ERP-031: the live valuation layers are children here too and must report real test counts
            out = "Ran 99 tests in 1.0s\n\nOK\n" if "unittest" in cmd else "Verified"
            return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr=out if "unittest" in cmd else "")

        with mock.patch.object(run_real_bench_ci, "_run_compose", side_effect=fake_run_compose), \
             mock.patch.object(run_real_bench_ci, "_verify_http_ready"), \
             mock.patch.object(run_real_bench_ci.subprocess, "run", side_effect=fake_verify_run):
            rc = run_real_bench_ci.run_real_bench_ci(project="ce-sec-005-unit", engine_port=18999)

        self.assertEqual(rc, 0)
        compose_ops = [args for kind, args in calls if kind == "compose"]
        self.assertIn(("up", "-d", "--build"), compose_ops)
        # GOV-049: a cold image pull and build run first, under their own limit, not the startup one.
        up_at = compose_ops.index(("up", "-d", "--build"))
        self.assertLess(compose_ops.index(("pull", "--ignore-buildable")), up_at)
        self.assertLess(compose_ops.index(("build",)), up_at)
        modules = ("change_engine.tests.test_ce_sec_005_real_bench", "change_engine.tests.test_ce_sec_005_live_http")
        self.assertTrue(any(all(module in args for module in modules) for args in compose_ops))
        self.assertIn(("down", "-v", "--remove-orphans"), compose_ops)
        self.assertTrue(any(run_real_bench_ci.ERP046_CASE_PY in args for args in compose_ops))  # ERP-046: the case is called
        self.assertTrue(any(kind == "verify" for kind, _ in calls))

    def test_orchestrator_shares_a_fresh_internal_token_without_logging_it(self) -> None:
        engine_tokens = []
        test_tokens = []
        inherited_token = "inherited-credential-" * 2
        compose_commands = []
        run_subprocess = subprocess.run

        def fake_run_compose(project, compose_file, env, *args, **kwargs):
            compose_commands.append(args)
            if run_real_bench_ci.BPL027_LIVE_CLASS in args or run_real_bench_ci.ERP046_CASE_PY in args:  # BPL-046, ERP-046: the class run needs a test count too
                return subprocess.CompletedProcess([], 0, stdout="", stderr="Ran 99 tests in 1.0s\n\nOK\n")
            if args[0] == "up":
                # Resolve the actual Compose file to check the engine container environment.
                config = run_subprocess(
                    run_real_bench_ci._compose_cmd(project, compose_file, "config", "--format", "json"),
                    env=env, capture_output=True, text=True, timeout=30, check=False,
                )
                self.assertEqual(config.returncode, 0, "Bench Compose config must resolve")
                engine_env = json.loads(config.stdout)["services"]["engine"]["environment"]
                engine_tokens.append(engine_env.get("ENGINE_INTERNAL_TOKEN"))
            elif "change_engine.tests.test_ce_sec_005_live_http" in args:
                self.assertIn(("-e", "ENGINE_INTERNAL_TOKEN"), zip(args, args[1:]))
                test_tokens.append(env.get("ENGINE_INTERNAL_TOKEN"))
            return subprocess.CompletedProcess([], 0, stdout="engine\nmariadb\nredis-cache\nredis-queue\n", stderr="")

        output = io.StringIO()
        verified = subprocess.CompletedProcess([], 0, stdout="Ran 99 tests in 1.0s\n\nOK\n",
                                           stderr="Ran 99 tests in 1.0s\n\nOK\n")  # live layers need a run count on stderr (ERP-031)
        with (
            mock.patch.dict(os.environ, {"ENGINE_INTERNAL_TOKEN": inherited_token}),
            mock.patch.object(run_real_bench_ci, "_run_compose", side_effect=fake_run_compose),
            mock.patch.object(run_real_bench_ci, "_verify_http_ready"),
            mock.patch.object(run_real_bench_ci.subprocess, "run", return_value=verified),
            redirect_stdout(output),
            redirect_stderr(output),
        ):
            for _ in range(2):
                self.assertEqual(run_real_bench_ci.run_real_bench_ci(engine_port=18999), 0)

        self.assertEqual(len(engine_tokens), 2)
        self.assertTrue(engine_tokens == test_tokens, "Engine and test credentials must match")
        self.assertTrue(engine_tokens[0] != engine_tokens[1], "Each new stack needs a distinct credential")
        for token in engine_tokens:
            self.assertTrue(re.fullmatch(r"[A-Za-z0-9_-]{32,256}", token or ""), "Invalid engine token shape")
            self.assertTrue(token != inherited_token, "Fresh stacks must generate their own credential")
            self.assertFalse(token in output.getvalue(), "Runner output contains the internal credential")
            self.assertFalse(any(token in arg for args in compose_commands for arg in args), "Compose argv contains the credential")

    def test_provision_failure_keeps_synthetic_credentials_private(self) -> None:
        """Compose must inherit credentials by name, and failures must omit child output."""
        env = {"DB_ROOT_PASSWORD": "db-marker-005", "ADMIN_PASSWORD": "admin-marker-005"}
        failed = subprocess.CompletedProcess([], 1, stdout=env["ADMIN_PASSWORD"], stderr=env["DB_ROOT_PASSWORD"])
        with mock.patch.object(run_real_bench_ci, "_run_compose", return_value=failed) as compose:
            with self.assertRaises(RuntimeError) as error:
                run_real_bench_ci._provision_site("ce005", Path("compose.yml"), env, "t-ce005.localhost", "t_ce005")
        for secret in env.values():
            self.assertNotIn(secret, str(error.exception))
            self.assertFalse(any(secret in str(arg) for arg in compose.call_args.args[3:]))
        self.assertTrue(any("set-config tenant_id" in str(arg) for arg in compose.call_args.args[3:]))
        self.assertIn("t_ce005", compose.call_args.args[3:])

    @staticmethod
    def _full_run(**kwargs) -> tuple[int, list[tuple[str, str]]]:
        """Run the orchestrator on fakes; return (exit code, [(site, tenant id)] of every site it provisions)."""
        provisioned: list[tuple[str, str]] = []

        def fake_compose(project, compose_file, env, *args, **kw):
            if run_real_bench_ci.BPL027_LIVE_CLASS in args or run_real_bench_ci.ERP046_CASE_PY in args:
                return subprocess.CompletedProcess([], 0, stdout="", stderr="Ran 99 tests in 1.0s\n\nOK\n")
            if args[:2] == ("ps", "--status"):
                return subprocess.CompletedProcess([], 0, stdout="engine\nmariadb\nredis-cache\nredis-queue\n", stderr="")
            return subprocess.CompletedProcess([], 0, stdout="ok", stderr="")

        def fake_run(cmd, **kw):
            out = "Ran 99 tests in 1.0s\n\nOK\n" if "unittest" in cmd else "Verified"
            return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr=out if "unittest" in cmd else "")

        with mock.patch.object(run_real_bench_ci, "_run_compose", side_effect=fake_compose), \
             mock.patch.object(run_real_bench_ci, "_verify_http_ready"), \
             mock.patch.object(run_real_bench_ci, "_install_bpl027_dependencies"), \
             mock.patch.object(run_real_bench_ci, "_provision_site",
                               side_effect=lambda _p, _c, _e, site, tid: provisioned.append((site, tid))), \
             mock.patch.object(run_real_bench_ci.subprocess, "run", side_effect=fake_run), \
             redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            rc = run_real_bench_ci.run_real_bench_ci(project="ce-sec-005-unit", engine_port=18999, **kwargs)
        return rc, provisioned

    def test_every_site_the_run_makes_is_the_adr_0099_label_of_an_id_chosen_first(self) -> None:
        """ERP-039, ADR-0099 1.2: `t_ce005_<run>` gives `t-ce005-<run>.localhost`; the same for each other layer's site."""
        rc, provisioned = self._full_run()
        self.assertEqual(rc, 0)
        self.assertEqual(len(provisioned), 4)
        self.assertEqual([tid.split("_")[1] for _, tid in provisioned], ["ce005", "erp014", "erp015", "bpl027"])
        self.assertEqual(len({tid.split("_", 2)[2] for _, tid in provisioned}), 1, "one run id")
        for site, tenant_id in provisioned:
            self.assertTrue(run_real_bench_ci._TENANT_ID_RULE.is_valid_tenant_id(tenant_id), tenant_id)
            self.assertEqual(site, tenant_id.replace("_", "-") + ".localhost")
        self.assertRegex(provisioned[0][0], r"^t-ce005-[0-9a-f]{8}\.localhost$")

    def test_a_given_tenant_id_and_its_label_site_are_used_as_given(self) -> None:
        rc, provisioned = self._full_run(tenant_id="t_ce005_fixed", site_name="t-ce005-fixed.localhost")
        self.assertEqual(rc, 0)
        self.assertEqual(provisioned[0], ("t-ce005-fixed.localhost", "t_ce005_fixed"))

    def test_a_bad_tenant_id_or_a_site_that_is_not_its_label_is_refused_before_any_stack_work(self) -> None:
        """ERP-039: the id is checked by the one rule and the site only against that id; nothing is parsed back."""
        too_long = "t_" + "a" * 62  # 64 characters: its label would pass 63 octets
        bad_ids = ("a", "t_ab", "T_abc", "t_my_frappe", "t_x_", "t_a-b-c", too_long, "")
        for tenant_id in bad_ids:
            with self.subTest(tenant_id=tenant_id), mock.patch.object(run_real_bench_ci, "_run_compose") as compose:
                with self.assertRaisesRegex(ValueError, "Unusable tenant id"):
                    run_real_bench_ci.run_real_bench_ci(project="valid-proj", tenant_id=tenant_id)
                compose.assert_not_called()
        mismatched = (
            ("t_ce005_abc", "ce005-abc.localhost"),          # the old form of the same name
            ("t_ce005_abc", "t-ce005-abd.localhost"),        # another tenant's label
            ("t_ce005_abc", "t-ce005-abc.example.com"),      # not a bench site name
            (None, "t-ce005-aaaaaaaa.localhost"),            # --site alone cannot choose the id
        )
        for tenant_id, site in mismatched:
            with self.subTest(site=site), mock.patch.object(run_real_bench_ci, "_run_compose") as compose:
                with self.assertRaises(ValueError):
                    run_real_bench_ci.run_real_bench_ci(project="valid-proj", tenant_id=tenant_id, site_name=site)
                compose.assert_not_called()

    def test_provisioning_refuses_a_site_that_is_not_the_label_of_its_id(self) -> None:
        with mock.patch.object(run_real_bench_ci, "_run_compose") as compose:
            for site, tenant_id in (("ce005-abc.localhost", "t_ce005_abc"), ("t-ce005-abc.localhost", "t_ce005_abd")):
                with self.subTest(site=site), self.assertRaisesRegex(ValueError, "label form"):
                    run_real_bench_ci._provision_site("p", Path("c.yml"), {}, site, tenant_id)
            compose.assert_not_called()

    def test_the_label_is_at_most_63_octets_and_never_ends_in_a_dash(self) -> None:
        longest = "t_" + "a" * 61
        label = run_real_bench_ci._site_for_tenant_id(longest).removesuffix(".localhost")
        self.assertEqual(len(label), 63)
        for tenant_id in (longest, "t_ce005_abc", "t_a1b", "t_0_0"):
            label = run_real_bench_ci._site_for_tenant_id(tenant_id).removesuffix(".localhost")
            self.assertLessEqual(len(label), 63)
            self.assertFalse(label.endswith("-"), tenant_id)

    def test_nothing_maps_a_site_back_to_a_tenant_id(self) -> None:
        """Q-311 (offline pin on the source): the old parse-back is gone and the runner never splits a site name."""
        self.assertFalse(hasattr(run_real_bench_ci, "_tenant_id_for_site"))
        self.assertNotIn('split(".", 1)', Path(run_real_bench_ci.__file__).read_text(encoding="utf-8"))

    def test_drop_failure_is_reported(self) -> None:
        """A reused stack must expose site cleanup failures."""
        failed = subprocess.CompletedProcess([], 1, stdout="", stderr="")
        with mock.patch.object(run_real_bench_ci, "_run_compose", return_value=failed):
            with self.assertRaisesRegex(RuntimeError, "dropping"):
                run_real_bench_ci._drop_site("ce005", Path("compose.yml"), {"DB_ROOT_PASSWORD": "marker"}, "ce005.localhost")

    def test_workflow_follows_gov_049_and_runs_real_bench_ci(self) -> None:
        self.assertTrue(REAL_BENCH_WORKFLOW.is_file(), "Missing .github/workflows/real-bench.yml")
        text = REAL_BENCH_WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("pull_request:", text)
        self.assertIn("apps/engine/**", text)
        self.assertIn("infra/dev/docker/**", text)
        self.assertIn("workflow_dispatch:", text)
        self.assertIn("cancel-in-progress: true", text)
        self.assertIn("contents: read", text)
        self.assertIn("python3 infra/dev/docker/run_real_bench_ci.py", text)


if __name__ == "__main__":
    unittest.main()
