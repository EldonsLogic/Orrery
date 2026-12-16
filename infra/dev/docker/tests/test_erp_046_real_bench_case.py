"""ERP-046 slice 2: the real-bench component-level case and its wiring in the runner (offline).

The case itself needs the real bench (`run_real_bench_ci.py`, CI job real-bench-tests). Offline this file checks the
runner wiring, that the case script compiles, and that its expectations hold on the engine adapter built the way the
case builds it (no test hooks, so the binding refusal is on), with the Frappe pieces replaced by in-memory ones.
"""
from __future__ import annotations

import copy
import importlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

DOCKER_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DOCKER_DIR))
sys.path.insert(0, str(DOCKER_DIR.parents[2] / "apps" / "engine" / "change_engine"))

import run_real_bench_ci  # noqa: E402

from change_engine.adapter import contracts_support as cs  # noqa: E402
from change_engine.adapter.engine import ChangeEngineAdapter  # noqa: E402


def _stub_helpers() -> dict:
    """The names the case imports from the CE-SEC-005 bench module, with the engine adapter in memory.

    The real module imports offline (its Frappe imports are guarded); its own builders are used as they are, and only the
    names that need Frappe or the bench are replaced.
    """
    from change_engine.tests import test_ce_sec_005_real_bench as bench  # noqa: PLC0415

    def seal(art):
        sealed = copy.deepcopy(art)
        if sealed.get("inverse"):
            sealed["inverse"] = seal(sealed["inverse"])
        digest, art_id = cs.artifact_hashes(sealed)
        sealed["artifactId"] = art_id
        sealed["integrity"] = {"algorithm": "sha256-canonical-json-v1", "contentHash": digest, "signature": None}
        return sealed

    class Case(unittest.TestCase):
        _run_tag, _site, _sites_path = "abcd1234", "bench.localhost", "."

    return {
        "module": bench,
        "names": dict(
            ADAPTER_ID="change_engine", RealBenchTestCase=Case, _seal_artifact=seal,
            # the case's own call, minus the backend: the constructor's defaults (no test hooks) decide the refusal
            ChangeEngineAdapter=lambda environment, frappe_backend: ChangeEngineAdapter(environment=environment),
            FrappeRuntimeBackend=lambda **kw: None, FrappeSiteResolver=lambda **kw: None,
        ),
    }


def _load_case_module(tmp: str):
    """Write the case script to a temp dir and import it by its constant name, as the bench's python would run it."""
    Path(tmp, "erp046_case.py").write_text(run_real_bench_ci.ERP046_CASE_PY)
    sys.modules.pop("erp046_case", None)
    sys.path.insert(0, tmp)
    try:
        return importlib.import_module("erp046_case")
    finally:
        sys.path.remove(tmp)


class TestCaseExpectationsHoldOnTheAdapter(unittest.TestCase):
    def test_the_case_script_passes_against_the_engine_adapter_with_the_frappe_pieces_in_memory(self) -> None:
        stub = _stub_helpers()
        bench = stub["module"]
        with mock.patch.multiple(bench, create=True, **stub["names"]), \
             mock.patch.dict(sys.modules), tempfile.TemporaryDirectory() as tmp:
            case = _load_case_module(tmp)
            suite = unittest.defaultTestLoader.loadTestsFromTestCase(case.TestErp046ComponentLevelRefusal)
            out = io.StringIO()
            result = unittest.TextTestRunner(stream=out, verbosity=2).run(suite)
        self.assertTrue(result.wasSuccessful(), out.getvalue())
        self.assertEqual(result.testsRun, run_real_bench_ci.ERP046_MINIMUM_TESTS)
        self.assertEqual(result.skipped, [])


class TestRunnerWiring(unittest.TestCase):
    def test_the_minimum_is_the_number_of_cases_in_the_script(self) -> None:
        self.assertEqual(run_real_bench_ci.ERP046_CASE_PY.count("    def test_"), run_real_bench_ci.ERP046_MINIMUM_TESTS)

    def test_the_case_runs_in_the_engine_with_the_bench_flag_the_site_and_the_script(self) -> None:
        calls = []

        def fake_compose(project, compose_file, env, *args, **kwargs):
            calls.append((args, kwargs))
            return subprocess.CompletedProcess([], 0, stdout="", stderr="Ran 6 tests in 1.0s\n\nOK\n")

        with mock.patch.object(run_real_bench_ci, "_run_compose", side_effect=fake_compose), \
             mock.patch("sys.stdout", new_callable=io.StringIO):
            rc = run_real_bench_ci._run_erp046_case("p", Path("c.yml"), {}, "ce005-x.localhost")
        self.assertEqual(rc, 0)
        (args, kwargs), = calls
        self.assertIn("CE_SEC_005_REAL_BENCH=1", args)
        self.assertIn("CE_SEC_005_SITE=ce005-x.localhost", args)
        self.assertIn(run_real_bench_ci.ERP046_CASE_PY, args)
        self.assertEqual(kwargs["timeout"], run_real_bench_ci.ERP046_TEST_TIMEOUT)

    def test_a_vacuous_or_skipped_run_fails(self) -> None:
        for stderr in ("Ran 5 tests in 1s\n\nOK\n", "Ran 6 tests in 1s\n\nOK (skipped=1)\n", ""):
            with self.subTest(stderr=stderr), \
                 mock.patch.object(run_real_bench_ci, "_run_compose",
                                   return_value=subprocess.CompletedProcess([], 0, stdout="", stderr=stderr)), \
                 mock.patch("sys.stdout", new_callable=io.StringIO), mock.patch("sys.stderr", new_callable=io.StringIO):
                self.assertNotEqual(run_real_bench_ci._run_erp046_case("p", Path("c.yml"), {}, "s.localhost"), 0)

    def test_a_timeout_fails_the_case_and_does_not_stop_the_run(self) -> None:
        boom = subprocess.TimeoutExpired("docker", 1)
        with mock.patch.object(run_real_bench_ci, "_run_compose", side_effect=boom), \
             mock.patch("sys.stderr", new_callable=io.StringIO) as err, mock.patch("sys.stdout", new_callable=io.StringIO):
            self.assertEqual(run_real_bench_ci._run_erp046_case("p", Path("c.yml"), {}, "s.localhost"), 1)
        self.assertIn("timed out", err.getvalue())

    def test_a_failing_case_fails_the_run(self) -> None:
        with mock.patch.object(run_real_bench_ci, "_run_compose",
                               return_value=subprocess.CompletedProcess([], 1, stdout="", stderr="Ran 6 tests\nFAILED")), \
             mock.patch("sys.stderr", new_callable=io.StringIO), mock.patch("sys.stdout", new_callable=io.StringIO):
            self.assertEqual(run_real_bench_ci._run_erp046_case("p", Path("c.yml"), {}, "s.localhost"), 1)

    def test_the_case_has_its_own_phase_limit(self) -> None:
        self.assertEqual(dict(run_real_bench_ci.PHASES)["erp-046 component-level case"], run_real_bench_ci.ERP046_TEST_TIMEOUT)


if __name__ == "__main__":
    unittest.main()
