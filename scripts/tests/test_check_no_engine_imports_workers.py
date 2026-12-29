"""GOV-102: the engine-import check gives the same findings in the same order with one worker or several, a worker
that raises or dies fails the check, and the pre-commit config runs each hook once per commit and once per push (the private-key check also reads the
commit message) and runs the three whole-repo checks even when a commit only deletes files or only adds a symlink."""
import contextlib
import importlib.util
import io
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "check_no_engine_imports.py"
CONFIG = ROOT / ".pre-commit-config.yaml"

_SPEC = importlib.util.spec_from_file_location("check_no_engine_imports", SCRIPT)
CHECK = importlib.util.module_from_spec(_SPEC)  # loaded by path, as the other test file does: not in sys.modules
_SPEC.loader.exec_module(CHECK)

BAD = {  # path -> source: findings of every kind that main() prints from a single file
    "services/a/bad_import.py": "import frappe\n",
    "services/b/deep/bad_from.py": "x = 1\nfrom erpnext.accounts import y\n",
    "services/c/dynamic.py": "import importlib\nimportlib.import_module(name)\n",
    "services/d/broken.py": "def f(:\n",
    "connectors/pay/adapter.py": "import hrms\n",
    "evals/harness/x.py": "import os\nimport frappe.utils\n",
    "infra/tools/y.py": "from frappe import db\n",
    "services/e/reaches_exempt.py": "import infra.dev.docker.isolation.raw_engine_wsgi\n",
    "connectors/aa/first.py": "import frappe\n",  # GOV-102 L1: sorts first of all scanned files
    "services/zz/last.py": "import frappe\n",  # GOV-102 L1: sorts last of all scanned files
}
PINNED = {  # the EXEMPT files with exactly their pinned lines, so only the planted findings show
    rel: "import importlib\nimport importlib.util\nimport builtins\n" + "\n".join(p[3] for p in CHECK.EXEMPT[rel][0]) + "\n"
    for rel in CHECK.EXEMPT}
FILLER = 80  # clean files, enough that several workers really start (MIN_FILES_PER_WORKER each)


def write_tree(temp, extra=None):
    files = {**PINNED, **BAD, **(extra or {})}
    for i in range(FILLER):
        files[f"services/ok{i % 5}/mod{i}.py"] = "import os\n\n\ndef f():\n    return os.getcwd()\n"
    for rel, src in files.items():
        path = Path(temp) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(src, encoding="utf-8")
    link = Path(temp) / "services/a/link.py"
    link.symlink_to(Path(temp) / "services/ok0/mod0.py")  # a symlink is refused


def run_script(temp, *args):
    r = subprocess.run([sys.executable, str(SCRIPT), "--root", temp, *args], capture_output=True, text=True)
    return r.returncode, r.stdout


def run_main(temp, jobs):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = CHECK.main(["--root", temp, "--jobs", str(jobs)])
    return code, out.getvalue(), err.getvalue()


class WorkerCountTests(unittest.TestCase):
    def test_pool_only_when_it_pays(self):
        self.assertEqual(CHECK.worker_count(1, 5000), 1)
        self.assertEqual(CHECK.worker_count(8, 5), 1)  # a few files stay in this process
        self.assertEqual(CHECK.worker_count(8, 0), 1)
        self.assertEqual(CHECK.worker_count(4, 1000), 4)
        self.assertLessEqual(CHECK.worker_count(None, 10 ** 6), CHECK.MAX_WORKERS)
        self.assertGreaterEqual(CHECK.worker_count(None, 10 ** 6), 1)

    def test_no_pool_without_fork(self):
        with mock.patch.object(CHECK.multiprocessing, "get_all_start_methods", return_value=["spawn"]):
            self.assertEqual(CHECK.worker_count(8, 1000), 1)

    def test_jobs_below_one_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            write_tree(temp)
            r = subprocess.run([sys.executable, str(SCRIPT), "--root", temp, "--jobs", "0"],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 2)


class SameFindingsTests(unittest.TestCase):
    def test_same_output_and_order_for_any_number_of_workers(self):
        with tempfile.TemporaryDirectory() as temp:
            write_tree(temp)
            self.assertGreaterEqual(CHECK.worker_count(8, FILLER + len(BAD) + len(PINNED)), 4)  # the pool is used
            one = run_script(temp, "--jobs", "1")
            self.assertEqual(one[0], 1)
            for jobs in ("2", "4", "8"):
                self.assertEqual(run_script(temp, "--jobs", jobs), one, jobs)
            self.assertEqual(run_script(temp), one)  # the default (cores up to the cap)
            lines = one[1].splitlines()
            self.assertIn("services/a/bad_import.py:1: forbidden engine import frappe (ADR-0080)", lines)
            self.assertIn("services/b/deep/bad_from.py:2: forbidden engine import erpnext (ADR-0080)", lines)
            self.assertIn("connectors/pay/adapter.py:1: forbidden engine import hrms (ADR-0080)", lines)
            self.assertIn("evals/harness/x.py:2: forbidden engine import frappe (ADR-0080)", lines)
            self.assertIn("infra/tools/y.py:1: forbidden engine import frappe (ADR-0080)", lines)
            self.assertIn("connectors/aa/first.py:1: forbidden engine import frappe (ADR-0080)", lines)  # first file
            self.assertIn("services/zz/last.py:1: forbidden engine import frappe (ADR-0080)", lines)  # last file
            self.assertIn("services/a/link.py: symlink refused; fail closed (ADR-0080, QA-033)", lines)
            self.assertTrue(any(x.startswith("services/c/dynamic.py:2: dynamic import target") for x in lines))
            self.assertTrue(any(x.startswith("services/d/broken.py:1: cannot parse") for x in lines))
            self.assertTrue(any("services/e/reaches_exempt.py:1: imports exempt engine-bench file" in x for x in lines))
            files = [x.split(":")[0] for x in lines]
            self.assertEqual(files, sorted(files, key=lambda f: [p for p in sorted(set(files))].index(f)))
            self.assertEqual(len(set(files)), 11)

    def test_every_file_is_scanned_exactly_once_whatever_the_chunking(self):
        # GOV-102 L1: every file is bad, so a pool that drops a first, last or middle file or chunk shows as a missing line
        with tempfile.TemporaryDirectory() as temp:
            rels = [f"services/m{i // 10}/f{i:03d}.py" for i in range(100)]
            for rel in rels:
                path = Path(temp) / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("import frappe\n", encoding="utf-8")
            expected = "".join(f"{rel}:1: forbidden engine import frappe (ADR-0080)\n" for rel in sorted(rels))
            for jobs in ("1", "2", "3", "4", "7", "8"):
                self.assertEqual(run_script(temp, "--jobs", jobs), (1, expected), jobs)

    def test_clean_tree_prints_ok_with_workers(self):
        with tempfile.TemporaryDirectory() as temp:
            write_tree(temp)
            for rel in list(BAD):
                (Path(temp) / rel).unlink()
            (Path(temp) / "services/a/link.py").unlink()
            for jobs in ("1", "6"):
                self.assertEqual(run_script(temp, "--jobs", jobs), (0, "OK\n"))

    def test_module_loaded_by_path_runs_the_pool_and_leaves_sys_modules_clean(self):
        with tempfile.TemporaryDirectory() as temp:
            write_tree(temp)
            self.assertNotIn(CHECK.__name__, sys.modules)
            self.assertEqual(run_main(temp, 4)[:2], run_main(temp, 1)[:2])
            self.assertNotIn(CHECK.__name__, sys.modules)

    def test_one_file_and_one_core_need_no_pool(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "services/only.py"
            path.parent.mkdir()
            path.write_text("import frappe\n")
            with mock.patch.object(CHECK, "ProcessPoolExecutor", side_effect=AssertionError("no pool")):
                self.assertEqual(run_main(temp, 8)[:2], (1, "services/only.py:1: forbidden engine import frappe (ADR-0080)\n"))


def _raise_in_worker(root, rel):
    if rel == "services/ok3/mod33.py":
        raise RuntimeError("boom")
    return REAL_SCAN_FILE(root, rel)


def _die_in_worker(root, rel):
    if rel == "services/ok3/mod33.py":
        os._exit(7)
    return REAL_SCAN_FILE(root, rel)


def _exit_zero_in_worker(root, rel):
    if rel == "services/ok3/mod33.py":
        raise SystemExit(0)  # a worker that asks to stop "successfully" must not make the whole check pass
    return REAL_SCAN_FILE(root, rel)


def _kill_in_worker(root, rel):
    if rel == "services/ok3/mod33.py":
        os.kill(os.getpid(), signal.SIGKILL)
    return REAL_SCAN_FILE(root, rel)


REAL_SCAN_FILE = CHECK.scan_file


class WorkerFailureTests(unittest.TestCase):
    def failing(self, replacement, jobs):
        with tempfile.TemporaryDirectory() as temp:
            write_tree(temp)
            for rel in list(BAD):  # a clean tree: only the failing worker can make the check fail
                (Path(temp) / rel).unlink()
            (Path(temp) / "services/a/link.py").unlink()
            self.assertEqual(run_main(temp, jobs)[:2], (0, "OK\n"))
            with mock.patch.object(CHECK, "scan_file", replacement):
                return run_main(temp, jobs)

    def test_worker_that_raises_fails_the_check(self):
        code, out, _err = self.failing(_raise_in_worker, 4)
        self.assertEqual(code, 1)
        self.assertNotIn("OK", out)
        self.assertIn("a scan worker failed (RuntimeError: boom)", out)

    def test_worker_that_exits_fails_the_check(self):
        code, out, _err = self.failing(_die_in_worker, 4)
        self.assertEqual(code, 1)
        self.assertNotIn("OK", out)
        self.assertIn("a scan worker failed (BrokenProcessPool", out)

    def test_worker_that_exits_with_status_zero_fails_the_check(self):
        for jobs in (4, 1):
            code, out, _err = self.failing(_exit_zero_in_worker, jobs)
            self.assertEqual(code, 1, jobs)
            self.assertNotIn("OK", out)
            self.assertIn("a scan worker failed (SystemExit: 0)", out)

    def test_worker_that_is_killed_fails_the_check(self):
        code, out, _err = self.failing(_kill_in_worker, 4)
        self.assertEqual(code, 1)
        self.assertNotIn("OK", out)
        self.assertIn("a scan worker failed (BrokenProcessPool", out)

    def test_failure_in_the_serial_path_fails_the_check(self):
        code, out, _err = self.failing(_raise_in_worker, 1)
        self.assertEqual(code, 1)
        self.assertIn("a scan worker failed (RuntimeError: boom)", out)


def parse_config():
    """(default_stages, {hook id: its own stages or None}, repo of each hook) read from the YAML text: the repo has no
    YAML library in CI."""
    text = CONFIG.read_text(encoding="utf-8")
    default = re.search(r"^default_stages: \[(.*)\]$", text, re.M)
    hooks, repo, current = {}, None, None
    for line in text.splitlines():
        m = re.match(r"  - repo: (\S+)", line)
        if m:
            repo = m.group(1)
        m = re.match(r"      - id: (\S+)", line)
        if m:
            current = m.group(1)
            hooks[current] = {"repo": repo, "stages": None, "always_run": False}
        if current and re.match(r"        always_run: true\s*$", line):
            hooks[current]["always_run"] = True
        m = re.match(r"        stages: \[(.*)\]", line)
        if m and current:
            hooks[current]["stages"] = [s.strip() for s in m.group(1).split(",")]
    return ([s.strip() for s in default.group(1).split(",")] if default else None), hooks


class ConfigStagesTests(unittest.TestCase):
    def test_default_stages_are_commit_merge_and_push(self):
        default, _hooks = parse_config()
        self.assertEqual(default, ["pre-commit", "pre-merge-commit", "pre-push"])
        self.assertIn("default_install_hook_types: [pre-commit, pre-merge-commit, commit-msg, pre-push]",
                      CONFIG.read_text(encoding="utf-8"))

    def test_every_local_hook_runs_at_commit_merge_and_push_and_only_the_message_check_at_commit_msg(self):
        default, hooks = parse_config()
        local = {k: v for k, v in hooks.items() if v["repo"] == "local"}
        self.assertEqual(set(local), {"scan-secrets", "repo-hygiene", "no-engine-imports", "engine-image-licences",
                                      "engine-app-imports", "commit-message-plan-id", "pre-push-guard"})
        effective = {k: v["stages"] or default for k, v in local.items()}
        for hook, stages in effective.items():
            if hook == "commit-message-plan-id":
                self.assertEqual(stages, ["commit-msg"])
            elif hook == "pre-push-guard":
                self.assertEqual(stages, ["pre-push"])
            else:
                self.assertEqual(stages, ["pre-commit", "pre-merge-commit", "pre-push"], hook)
            self.assertEqual("commit-msg" in stages, hook == "commit-message-plan-id", hook)

    def test_remote_hooks_without_stages_follow_the_default(self):
        _default, hooks = parse_config()
        for hook in ("check-yaml", "check-json", "no-commit-to-branch"):
            self.assertIsNone(hooks[hook]["stages"], hook)  # their own manifest stages (if any) are v5.0.0's

    def test_private_key_check_also_reads_the_commit_message(self):
        # GOV-102 L2: the CI secret scan reads diffs only, so a key pasted into a message is caught here, at commit-msg
        _default, hooks = parse_config()
        self.assertEqual(hooks["detect-private-key"]["stages"],
                         ["pre-commit", "pre-merge-commit", "pre-push", "commit-msg"])

    def test_whole_repo_checks_run_whatever_the_staged_files_are(self):
        # GOV-102 round 2: pre-commit skips a hook with no matching staged file ("no files to check"); a deleted file is not
        # listed and a symlink is not of type file, so without always_run a delete-only or symlink-only commit or clean
        # merge ran none of them (the commit-message step used to be what caught those).
        _default, hooks = parse_config()
        for hook in ("scan-secrets", "repo-hygiene", "no-engine-imports"):
            self.assertTrue(hooks[hook]["always_run"], hook)

    def test_hooks_with_a_files_filter_keep_it(self):
        # engine-image-licences and engine-app-imports never ran at the old commit-message step either (the message file
        # does not match their filter), so they stay filtered; always_run would only slow every commit.
        _default, hooks = parse_config()
        for hook in ("engine-image-licences", "engine-app-imports"):
            self.assertFalse(hooks[hook]["always_run"], hook)


@unittest.skipUnless(shutil.which("pre-commit") and shutil.which("git"), "pre-commit or git is not installed")
class HooksReallyRunTests(unittest.TestCase):
    """Real pre-commit on a throwaway repo with the real config's local hooks, each entry replaced by a script that logs."""

    def _repo(self, tmp):
        text = CONFIG.read_text(encoding="utf-8")
        local = text[text.index("  - repo: local"):]
        head = text[:text.index("repos:") + len("repos:")]
        (tmp / "scripts").mkdir()
        log = tmp / "log.txt"
        for name in ("scan_secrets", "check_repo_hygiene", "check_no_engine_imports", "check_engine_image_licences",
                     "check_engine_app_imports", "check_commit_msg", "check_pre_push"):
            (tmp / "scripts" / f"{name}.py").write_text(
                f"open({str(log)!r}, 'a').write({name!r} + chr(10))\n", encoding="utf-8")
        (tmp / ".pre-commit-config.yaml").write_text(head + "\n" + local, encoding="utf-8")
        for args in (["init", "-q", "-b", "work"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"]):
            subprocess.run(["git", *args], cwd=tmp, check=True)
        (tmp / "gone.py").write_text("x\n", encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=tmp, check=True)
        subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "commit", "-qm", "base"], cwd=tmp, check=True)
        return log

    def _ran(self, tmp, log, stage):
        log.write_text("", encoding="utf-8")
        subprocess.run(["pre-commit", "run", "--hook-stage", stage], cwd=tmp, check=False,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return sorted(set(log.read_text(encoding="utf-8").split()))

    def test_delete_only_and_symlink_only_changes_run_the_three_checks(self):
        three = ["check_no_engine_imports", "check_repo_hygiene", "scan_secrets"]
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            log = self._repo(tmp)
            subprocess.run(["git", "rm", "-q", "gone.py"], cwd=tmp, check=True)
            for stage in ("pre-commit", "pre-merge-commit"):
                self.assertEqual(self._ran(tmp, log, stage), three, f"deletion only, {stage}")
            subprocess.run(["git", "reset", "-q", "--hard"], cwd=tmp, check=True)
            os.symlink("gone.py", tmp / "link.py")
            subprocess.run(["git", "add", "link.py"], cwd=tmp, check=True)
            for stage in ("pre-commit", "pre-merge-commit"):
                self.assertEqual(self._ran(tmp, log, stage), three, f"symlink only, {stage}")


if __name__ == "__main__":
    unittest.main()
