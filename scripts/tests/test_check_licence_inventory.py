"""QA-027: register rows, install commands and resolved inventory (ADR-0074 rule 7)."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "check_licence_inventory.py"
POLICY = ROOT / "scripts" / "licence_policy.json"


def run(files=None, resolved=None, register=None, policy_python=None):
    """Temp repo with the real policy (python table optionally replaced), files and register; run the scanner."""
    with tempfile.TemporaryDirectory() as temp:
        t = Path(temp)
        (t / "scripts").mkdir()
        pol = json.loads(POLICY.read_text(encoding="utf-8"))
        if policy_python is not None:
            pol["python"] = policy_python
        (t / "scripts" / "licence_policy.json").write_text(json.dumps(pol), encoding="utf-8")
        (t / "docs" / "legal").mkdir(parents=True)
        reg = register if register is not None else (ROOT / "docs" / "legal" / "licence-register.md").read_text(encoding="utf-8")
        (t / "docs" / "legal" / "licence-register.md").write_text(reg, encoding="utf-8")
        for rel, src in (files or {}).items():
            (t / rel).parent.mkdir(parents=True, exist_ok=True)
            (t / rel).write_text(src, encoding="utf-8")
        cmd = [sys.executable, str(SCRIPT), "--root", str(t)]
        if resolved is not None:
            (t / "resolved.json").write_text(json.dumps(resolved), encoding="utf-8")
            cmd += ["--resolved", str(t / "resolved.json")]
        r = subprocess.run(cmd, capture_output=True, text=True)
        return r.returncode, r.stdout


def dist(name, licence, version="1.0"):
    return {"name": name, "version": version, "licence": licence}


class RegisterRows(unittest.TestCase):
    def test_real_repo_passes(self):
        r = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_policy_package_without_register_row_fails(self):
        code, out = run(policy_python={"zzzpkg": {"licence": "MIT", "versions": []}})
        self.assertEqual(code, 1)
        self.assertIn("zzzpkg", out)
        self.assertIn("no row", out)

    def test_row_in_register_satisfies(self):
        reg = "| Component | x |\n|---|---|\n| **zzzpkg** | y |\n"
        code, out = run(policy_python={"zzzpkg": {"licence": "MIT", "versions": []}}, register=reg)
        self.assertEqual((code, out.strip()), (0, "OK"))

    def test_mention_in_prose_is_not_a_row(self):
        reg = "Some prose about zzzpkg here.\n"
        code, out = run(policy_python={"zzzpkg": {"licence": "MIT", "versions": []}}, register=reg)
        self.assertEqual(code, 1)


class InstallCommands(unittest.TestCase):
    def test_unknown_package_in_workflow_fails(self):
        code, out = run(files={".github/workflows/x.yml": "run: pip install evilpkg\n"})
        self.assertEqual(code, 1)
        self.assertIn("evilpkg", out)

    def test_known_pin_and_requirements_and_editable_pass(self):
        src = 'run: pip install -r a.txt "pytest==9.2.0" -e ./apps/x --no-deps\n'
        code, out = run(files={"ci/x.yml": src, "a.txt": "pytest==9.2.0\n"})
        self.assertEqual((code, out.strip()), (0, "OK"))

    def test_unrecorded_pin_fails(self):
        code, out = run(files={"ci/x.yml": 'run: pip install "pytest==1.0"\n'})
        self.assertEqual(code, 1)
        self.assertIn("not a recorded version", out)

    def test_dockerfile_wheel_url_and_continuation(self):
        url = "https://files.pythonhosted.org/packages/f2/flit_core-3.12.0-py3-none-any.whl#sha256=ab"
        code, out = run(files={"d/Dockerfile": f"RUN pip install --no-cache-dir --no-deps \\\n    '{url}'\n"})
        self.assertEqual((code, out.strip()), (0, "OK"))
        bad = url.replace("flit_core-3.12.0", "flit_core-9.9.9")
        code, out = run(files={"d/Dockerfile": f"RUN pip install '{bad}'\n"})
        self.assertEqual(code, 1)

    def test_direct_url_and_chained_command(self):
        code, out = run(files={"s.sh": "pip install git+https://x/y.git && echo ok\n"})
        self.assertEqual(code, 1)
        self.assertIn("unverifiable", out)

    def test_docs_are_not_scanned(self):
        code, out = run(files={"docs/x.yml": "pip install evilpkg\n"})
        self.assertEqual((code, out.strip()), (0, "OK"))


class ResolvedInventory(unittest.TestCase):
    def test_clean_inventory_passes_including_or_expression(self):
        inv = [dist("pytest", "MIT"), dist("packaging", "Apache-2.0 OR BSD-2-Clause"), dist("attrs", "MIT")]
        self.assertEqual(run(resolved=inv)[0], 0)

    def test_agpl_fails_even_as_or_alternative(self):
        code, out = run(resolved=[dist("badlib", "MIT OR AGPL-3.0-only")])
        self.assertEqual(code, 1)
        self.assertIn("blocked everywhere", out)

    def test_gpl_chosen_fails(self):
        code, out = run(resolved=[dist("gplib", "GPL-3.0-only")])
        self.assertEqual(code, 1)
        self.assertIn("never allowed", out)

    def test_unknown_licence_is_noassertion_and_fails(self):
        for lic in (None, "", "Some Custom Licence", "NOASSERTION"):
            code, out = run(resolved=[dist("mystery", lic)])
            self.assertEqual(code, 1, lic)
            self.assertIn("NOASSERTION", out)

    def test_policy_licence_fills_missing_metadata(self):
        code, out = run(resolved=[dist("Werkzeug", None)])
        self.assertEqual((code, out.strip()), (0, "OK"))

    def test_empty_inventory_fails(self):
        self.assertEqual(run(resolved=[])[0], 1)

    def test_collect_lists_this_environment(self):
        r = subprocess.run([sys.executable, str(SCRIPT), "--collect"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertTrue(json.loads(r.stdout))


if __name__ == "__main__":
    unittest.main()
