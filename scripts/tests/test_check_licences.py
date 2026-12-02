"""QA-031: the licence allow-list check (ADR-0076 item 9, Proposed)."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "check_licences.py"
POLICY = ROOT / "scripts" / "licence_policy.json"


def run(files=None, npm=None, register="| Register key | x |\n|---|---|\n| sharp-libvips | ... |\n"):
    """Build a temp repo with the real policy, optional files and npm output, then run the check."""
    with tempfile.TemporaryDirectory() as temp:
        t = Path(temp)
        (t / "scripts").mkdir()
        shutil.copy(POLICY, t / "scripts" / "licence_policy.json")
        (t / "docs" / "legal").mkdir(parents=True)
        (t / "docs" / "legal" / "licence-register.md").write_text(register, encoding="utf-8")
        for rel, src in (files or {}).items():
            (t / rel).parent.mkdir(parents=True, exist_ok=True)
            (t / rel).write_text(src, encoding="utf-8")
        cmd = [sys.executable, str(SCRIPT), "--root", temp]
        if npm is not None:
            (t / "npm.json").write_text(json.dumps(npm), encoding="utf-8")
            cmd += ["--npm", str(t / "npm.json")]
        r = subprocess.run(cmd, capture_output=True, text=True)
        return r.returncode, r.stdout


def pkg(name, version="1.0.0"):
    return {"name": name, "versions": [version]}


class LicenceCheckTests(unittest.TestCase):
    def test_allowed_npm_licences_pass(self):
        code, out = run(npm={"MIT": [pkg("a")], "Apache-2.0": [pkg("b")], "(MIT OR GPL-3.0)": [pkg("c")]})
        self.assertEqual(code, 0, out)

    def test_unknown_licence_fails_with_package(self):
        code, out = run(npm={"WTFPL": [pkg("odd", "2.0.0")]})
        self.assertEqual(code, 1)
        self.assertIn("npm odd@2.0.0 (WTFPL): WTFPL is not on the allow-list", out)

    def test_agpl_and_busl_never_allowed(self):
        for lic in ("AGPL-3.0-only", "BUSL-1.1", "SSPL-1.0", "GPL-3.0-or-later"):
            code, out = run(npm={lic: [pkg("x")]})
            self.assertEqual(code, 1, lic)
            self.assertIn("is never allowed", out)

    def test_and_expression_needs_every_part(self):
        code, out = run(npm={"MIT AND AGPL-3.0": [pkg("mixed")]})
        self.assertEqual(code, 1)

    def test_nested_expression_cannot_hide_a_forbidden_licence(self):
        code, out = run(npm={"(MIT OR Apache-2.0) AND GPL-3.0": [pkg("sneaky")]})
        self.assertEqual(code, 1)
        self.assertIn("never allowed", out)
        self.assertEqual(run(npm={"(MIT OR GPL-3.0) AND Apache-2.0": [pkg("fine")]})[0], 0)

    def test_malformed_expression_fails_closed(self):
        code, out = run(npm={"(MIT OR": [pkg("broken")]})
        self.assertEqual(code, 1)
        self.assertIn("malformed", out)

    def test_register_key_must_be_a_table_row(self):
        npm = {"LGPL-3.0-or-later": [pkg("@img/sharp-libvips-linux-x64")]}
        self.assertEqual(run(npm=npm, register="We once discussed sharp-libvips in prose.\n")[0], 1)

    def test_dependency_groups_read(self):
        toml = '[project]\nname = "a"\n[dependency-groups]\ndev = ["mystery>=1"]\n'
        code, out = run(files={"apps/a/pyproject.toml": toml})
        self.assertEqual(code, 1)
        self.assertIn("mystery", out)

    def test_ofl_only_for_font_packages(self):
        self.assertEqual(run(npm={"OFL-1.1": [pkg("@fontsource/cairo")]})[0], 0)
        self.assertEqual(run(npm={"OFL-1.1": [pkg("not-a-font")]})[0], 1)

    def test_lgpl_needs_exception_with_register_row(self):
        npm = {"LGPL-3.0-or-later": [pkg("@img/sharp-libvips-linux-x64")]}
        self.assertEqual(run(npm=npm)[0], 0)
        code, out = run(npm=npm, register="")
        self.assertEqual(code, 1)
        self.assertIn("no matching row in the licence register", out)
        self.assertEqual(run(npm={"LGPL-3.0-or-later": [pkg("other-lib")]})[0], 1)

    def test_missing_licence_fails(self):
        code, out = run(npm={"": [pkg("blank")]})
        self.assertEqual(code, 1)
        self.assertIn("no licence declared", out)

    def test_python_dependency_must_be_listed(self):
        code, out = run(files={"services/x/requirements.txt": "jsonschema==4.26.0\nleftpad==1.0\n"})
        self.assertEqual(code, 1)
        self.assertIn("services/x/requirements.txt:2: Python dependency leftpad has no licence", out)

    def test_pyproject_dependencies_and_extras_read(self):
        toml = '[build-system]\nrequires = ["flit_core>=3"]\n[project]\nname = "a"\ndynamic = ["version"]\n' \
               'dependencies = ["pydantic>=2"]\n[project.optional-dependencies]\nx = ["mystery>=1"]\n'
        code, out = run(files={"apps/a/pyproject.toml": toml})
        self.assertEqual(code, 1)
        self.assertIn("mystery", out)
        self.assertNotIn("version", out)

    def test_dot_folders_skipped(self):
        code, out = run(files={".claude/worktrees/w/requirements.txt": "leftpad\n"})
        self.assertEqual(code, 0, out)

    def test_repo_passes(self):
        r = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout)


if __name__ == "__main__":
    unittest.main()
