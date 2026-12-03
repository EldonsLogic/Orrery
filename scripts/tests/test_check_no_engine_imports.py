"""QA-022: the engine-import check flags real imports only (ADR-0080 point 3)."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "check_no_engine_imports.py"


def run_check(files, top="services"):
    """Write {relative path: source} under a temp <top>/ tree and run the check on it."""
    with tempfile.TemporaryDirectory() as temp:
        for rel, src in files.items():
            path = Path(temp) / top / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(src, encoding="utf-8")
        r = subprocess.run([sys.executable, str(SCRIPT), "--root", temp], capture_output=True, text=True)
        return r.returncode, r.stdout


class NoEngineImportsTests(unittest.TestCase):
    def test_connectors_scanned_too(self):
        code, out = run_check({"pay/adapter.py": "import erpnext\n"}, top="connectors")
        self.assertEqual(code, 1)
        self.assertIn("connectors/pay/adapter.py:1: forbidden engine import erpnext (ADR-0080)", out)

    def test_other_trees_not_scanned(self):
        code, _ = run_check({"app/hooks.py": "import erpnext\n"}, top="apps")
        self.assertEqual(code, 0)

    def test_plain_import_flagged_with_file_and_line(self):
        code, out = run_check({"a/m.py": "import os\nimport frappe\n"})
        self.assertEqual(code, 1)
        self.assertIn("services/a/m.py:2: forbidden engine import frappe (ADR-0080)", out)

    def test_from_import_flagged(self):
        code, out = run_check({"m.py": "from erpnext.accounts import utils\n"})
        self.assertEqual(code, 1)
        self.assertIn("m.py:1: forbidden engine import erpnext (ADR-0080)", out)

    def test_hrms_and_submodule_flagged(self):
        code, out = run_check({"m.py": "import hrms.payroll\n"})
        self.assertEqual(code, 1)
        self.assertIn("forbidden engine import hrms", out)

    def test_dynamic_imports_flagged(self):
        src = "import importlib\nimportlib.import_module('frappe.utils')\n__import__('hrms')\n"
        code, out = run_check({"m.py": src})
        self.assertEqual(code, 1)
        self.assertIn("m.py:2: forbidden engine import frappe", out)
        self.assertIn("m.py:3: forbidden engine import hrms", out)

    def test_string_mention_not_flagged(self):
        code, out = run_check({"m.py": "x = 'import frappe'\ny = \"\"\"from erpnext import x\"\"\"\n"})
        self.assertEqual((code, out.strip()), (0, "OK"))

    def test_comment_not_flagged(self):
        code, _ = run_check({"m.py": "# import frappe\nimport os  # from hrms import x\n"})
        self.assertEqual(code, 0)

    def test_similar_names_not_flagged(self):
        code, _ = run_check({"m.py": "import frappe_client\nimport hrms_skeleton\nfrom myfrappe import x\n"})
        self.assertEqual(code, 0)

    def test_clean_tree(self):
        code, out = run_check({"m.py": "import json\n", "n/k.py": "from pathlib import Path\n"})
        self.assertEqual((code, out.strip()), (0, "OK"))

    # --- review fixes (PR #413): bindings, targets, dynamic fail-closed, bytes parsing ---
    def flagged(self, src, name="frappe", line=None):
        code, out = run_check({"m.py": src})
        self.assertEqual(code, 1, out)
        self.assertIn(f"forbidden engine import {name}", out)
        if line:
            self.assertIn(f"m.py:{line}: forbidden engine import {name}", out)

    def clean(self, src):
        code, out = run_check({"m.py": src})
        self.assertEqual((code, out.strip()), (0, "OK"), src)

    def test_importlib_alias_forms_flagged(self):
        self.flagged("import importlib as il\nil.import_module('frappe')\n", line=2)
        self.flagged("from importlib import import_module\nimport_module('frappe')\n", line=2)
        self.flagged("from importlib import import_module as im\nim('erpnext.x')\n", "erpnext", 2)
        self.flagged("import importlib\nimportlib.__import__('hrms')\n", "hrms", 2)
        self.flagged("from importlib import __import__ as q\nq('frappe')\n", line=2)

    def test_builtins_forms_flagged(self):
        self.flagged("import builtins\nbuiltins.__import__('frappe')\n", line=2)
        self.flagged("import builtins as b\nb.__import__('frappe')\n", line=2)
        self.flagged("from builtins import __import__ as x\nx('frappe')\n", line=2)
        self.flagged("__import__('frappe')\n", line=1)

    def test_unrelated_import_module_not_flagged(self):
        self.clean("registry.import_module('frappe')\n")
        self.clean("def import_module(x):\n    return x\nimport_module('frappe')\n")
        self.clean("class R:\n    def go(self):\n        return self.import_module('frappe')\n")
        self.clean("import importlib\nfoo.import_module('frappe')\n")

    def test_keyword_name_flagged(self):
        self.flagged("import importlib\nimportlib.import_module(name='frappe.utils')\n", line=2)
        self.flagged("__import__(name='frappe')\n", line=1)

    def test_relative_with_forbidden_package_flagged(self):
        self.flagged("import importlib\nimportlib.import_module('.x', package='frappe')\n", line=2)
        self.flagged("import importlib\nimportlib.import_module('.x', 'erpnext')\n", "erpnext", 2)
        self.clean("import importlib\nimportlib.import_module('.x', package='mypkg')\n")

    def test_constant_evaluation(self):
        self.flagged("import importlib\nN = 'frappe'\nimportlib.import_module(N)\n", line=3)
        self.flagged("import importlib\nimportlib.import_module('fr' + 'appe')\n", line=2)
        self.flagged("import importlib\nP = 'fra'\nimportlib.import_module(P + 'ppe')\n", line=3)
        self.flagged("import importlib\nimportlib.import_module(f'fr{\"app\"}e')\n", line=2)
        self.flagged("import importlib\ndef f():\n    n = 'hrms'\n    importlib.import_module(n)\n", "hrms", 4)
        self.flagged("import importlib\nN = 'frappe'\ndef f():\n    return importlib.import_module(N)\n", line=4)

    def test_safe_constant_clean(self):
        self.clean("import importlib\nimportlib.import_module('json')\nimportlib.import_module('a' + 'b')\n")

    def test_dynamic_target_fails_closed(self):
        code, out = run_check({"m.py": "import importlib\ndef f(n):\n    return importlib.import_module(n)\n"})
        self.assertEqual(code, 1)
        self.assertIn("m.py:3: dynamic import target cannot be checked (ADR-0080); add "
                      "'# engine-import-check: validated-loader <reason>' if this loader validates its input", out)
        for src in ("__import__(x)\n", "import importlib\nimportlib.import_module(name=a.b)\n",
                    "import importlib\nN = 'a'\nN = 'b'\nimportlib.import_module(N)\n",
                    "import importlib\nimportlib.import_module('.x', package=pkg)\n",
                    "import importlib\nimportlib.import_module(*args)\n"):
            code, out = run_check({"m.py": src})
            self.assertEqual(code, 1, src)
            self.assertIn("dynamic import target cannot be checked", out)

    def test_validated_loader_marker_exempts_dynamic_only(self):
        self.clean("import importlib\ndef f(n):\n"
                   "    return importlib.import_module(n)  # engine-import-check: validated-loader spec regex\n")
        self.flagged("import importlib\nimportlib.import_module('frappe')  # engine-import-check: validated-loader x\n",
                     line=2)
        # the marker inside a string does not count
        code, _ = run_check({"m.py": "import importlib\ns = '# engine-import-check: validated-loader x'\n"
                                     "importlib.import_module(s2)\n"})
        self.assertEqual(code, 1)

    def test_bom_and_coding_declaration_pass(self):
        with tempfile.TemporaryDirectory() as temp:
            d = Path(temp) / "services"
            d.mkdir()
            (d / "bom.py").write_bytes(b"\xef\xbb\xbfimport os\n")
            (d / "latin.py").write_bytes("# -*- coding: latin-1 -*-\nx = '\u00e9'\nimport os\n".encode("latin-1"))
            r = subprocess.run([sys.executable, str(SCRIPT), "--root", temp], capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout.strip()), (0, "OK"))

    def test_syntax_error_reports_its_line(self):
        code, out = run_check({"m.py": "import os\nx = 1\ndef (:\n"})
        self.assertEqual(code, 1)
        self.assertIn("services/m.py:3: cannot parse", out)

    def test_invalid_utf8_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            d = Path(temp) / "services"
            d.mkdir()
            (d / "bad.py").write_bytes(b"x = '\xff\xfe'\n")
            r = subprocess.run([sys.executable, str(SCRIPT), "--root", temp], capture_output=True, text=True)
            self.assertEqual(r.returncode, 1)
            self.assertIn("services/bad.py:", r.stdout)
            self.assertIn("cannot parse", r.stdout)

    def test_real_repo_passes(self):
        r = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout)


if __name__ == "__main__":
    unittest.main()
