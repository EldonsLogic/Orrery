"""QA-024: erpnext and hrms imports under apps/engine are allowed only in tests/ and proofs/ (ADR-0080 point 2)."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "check_engine_app_imports.py"


def run_check(files, make_engine_dir=True):
    """Write {path relative to apps/engine: source} into a temp tree and run the check on it."""
    with tempfile.TemporaryDirectory() as temp:
        if make_engine_dir:
            (Path(temp) / "apps" / "engine").mkdir(parents=True)
        for rel, src in files.items():
            path = Path(temp) / "apps" / "engine" / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(src, encoding="utf-8")
        r = subprocess.run([sys.executable, str(SCRIPT), "--root", temp], capture_output=True, text=True)
        return r.returncode, r.stdout


class AllowedTests(unittest.TestCase):
    def test_frappe_and_plain_code_allowed(self):
        code, out = run_check({"app/pkg/m.py": "import frappe\nfrom frappe.utils import nowdate\nimport os\n"})
        self.assertEqual((code, out.strip()), (0, "OK"))

    def test_imports_allowed_in_tests_and_proofs(self):
        code, out = run_check({
            "app/pkg/tests/test_a.py": "import erpnext\nfrom hrms.payroll import x\n",
            "app/pkg/proofs/p.py": "import hrms\n",
            "app/tests/deep/test_b.py": "from erpnext.accounts import utils\n",
        })
        self.assertEqual((code, out.strip()), (0, "OK"))

    def test_string_and_comment_mentions_not_flagged(self):
        src = "x = 'import erpnext'\n# from hrms import y\nimport os  # import erpnext\n"
        code, out = run_check({"app/m.py": src})
        self.assertEqual((code, out.strip()), (0, "OK"))

    def test_relative_import_and_similar_names_allowed(self):
        src = "from . import erpnext_helpers\nfrom .hrms import thing\nimport erpnext_gulf\nimport hrmsx\n"
        code, out = run_check({"app/m.py": src})
        self.assertEqual((code, out.strip()), (0, "OK"))

    def test_constant_dynamic_import_of_frappe_allowed(self):
        src = "import importlib\nimportlib.import_module('frappe.permissions')\n"
        code, out = run_check({"app/m.py": src})
        self.assertEqual((code, out.strip()), (0, "OK"))

    def test_marker_exempts_unevaluable_loader(self):
        src = ("import importlib\n"
               "def load(n):\n"
               "    return importlib.import_module(n)  # engine-app-import-check: validated-loader allow-list above\n")
        code, out = run_check({"app/m.py": src})
        self.assertEqual((code, out.strip()), (0, "OK"))


class ForbiddenTests(unittest.TestCase):
    def test_plain_import_flagged_with_file_and_line(self):
        code, out = run_check({"app/pkg/m.py": "import os\nimport erpnext\n"})
        self.assertEqual(code, 1)
        self.assertIn("apps/engine/app/pkg/m.py:2: erpnext import outside tests/ and proofs/", out)

    def test_from_import_and_submodule_flagged(self):
        code, out = run_check({"m.py": "from hrms.payroll.doctype import salary_slip\nimport erpnext.stock.utils as u\n"})
        self.assertEqual(code, 1)
        self.assertIn("m.py:1: hrms import", out)
        self.assertIn("m.py:2: erpnext import", out)

    def test_import_inside_function_and_try_flagged(self):
        src = "def f():\n    try:\n        import hrms\n    except ImportError:\n        pass\n"
        code, out = run_check({"m.py": src})
        self.assertEqual(code, 1)
        self.assertIn("m.py:3: hrms import", out)

    def test_dynamic_imports_flagged(self):
        src = ("import importlib\n"
               "importlib.import_module('erpnext.utils')\n"
               "__import__('hrms')\n"
               "importlib.import_module(name='hrms.x')\n"
               "importlib.import_module('.utils', package='erpnext')\n"
               "importlib.import_module('er' + 'pnext')\n")
        code, out = run_check({"m.py": src})
        self.assertEqual(code, 1)
        for line, name in ((2, "erpnext"), (3, "hrms"), (4, "hrms"), (5, "erpnext"), (6, "erpnext")):
            self.assertIn(f"m.py:{line}: {name} import", out)

    def test_aliased_loader_import_followed(self):
        src = "from importlib import import_module as load\nload('erpnext')\nimport importlib as il\nil.import_module('hrms')\n"
        code, out = run_check({"m.py": src})
        self.assertEqual(code, 1)
        self.assertIn("m.py:2: erpnext import", out)
        self.assertIn("m.py:4: hrms import", out)

    def test_unevaluable_dynamic_target_fails_closed(self):
        src = "import importlib\ndef load(n):\n    return importlib.import_module(n)\n"
        code, out = run_check({"m.py": src})
        self.assertEqual(code, 1)
        self.assertIn("m.py:3: dynamic import target", out)

    def test_directory_named_like_exempt_only_counts_as_a_directory(self):
        # a file called tests.py is not in a tests/ folder
        code, out = run_check({"app/tests.py": "import erpnext\n", "app/my_tests/x.py": "import hrms\n"})
        self.assertEqual(code, 1)
        self.assertIn("app/tests.py:1: erpnext import", out)
        self.assertIn("app/my_tests/x.py:1: hrms import", out)

    def test_all_hits_listed(self):
        code, out = run_check({"a.py": "import erpnext\n", "b.py": "import hrms\n"})
        self.assertEqual(code, 1)
        self.assertEqual(len(out.strip().splitlines()), 2)


class LoaderBindingTests(unittest.TestCase):
    """Review findings on #539: a loader bound to another name, and a bare or malformed exemption marker."""

    def test_assigned_loader_followed(self):
        src = "import importlib\nload = importlib.import_module\nload('hrms')\n"
        code, out = run_check({"m.py": src})
        self.assertEqual(code, 1)
        self.assertIn("m.py:3: hrms import", out)

    def test_assigned_from_import_alias_and_chain_followed(self):
        src = ("from importlib import import_module\n"
               "a = b = import_module\n"
               "x: object = __import__\n"
               "b('erpnext')\nx('hrms')\n")
        code, out = run_check({"m.py": src})
        self.assertEqual(code, 1)
        self.assertIn("m.py:4: erpnext import", out)
        self.assertIn("m.py:5: hrms import", out)

    def test_tuple_and_walrus_binding_followed(self):
        src = ("import importlib\n"
               "f, g = importlib.import_module, print\n"
               "f('erpnext')\n"
               "if (h := importlib.import_module):\n"
               "    h('hrms')\n")
        code, out = run_check({"m.py": src})
        self.assertEqual(code, 1)
        self.assertIn("m.py:3: erpnext import", out)
        self.assertIn("m.py:5: hrms import", out)

    def test_rebinding_of_a_binding_followed(self):
        src = "import importlib\nload = importlib.import_module\nother = load\nother('hrms')\n"
        code, out = run_check({"m.py": src})
        self.assertEqual(code, 1)
        self.assertIn("m.py:4: hrms import", out)

    def test_unrelated_attribute_with_a_bound_name_is_not_a_loader_use(self):
        src = "import importlib, json\nload = importlib.import_module\nload('frappe')\ndata = json.load(open('x'))\n"
        code, out = run_check({"m.py": src})
        self.assertEqual((code, out.strip()), (0, "OK"))

    def test_getattr_loader_followed(self):
        src = "import importlib\ngetattr(importlib, 'import_module')('hrms')\n"
        code, out = run_check({"m.py": src})
        self.assertEqual(code, 1)
        self.assertIn("m.py:2: hrms import", out)

    def test_loader_passed_as_value_fails_closed(self):
        src = "import importlib\nmods = list(map(importlib.import_module, names))\n"
        code, out = run_check({"m.py": src})
        self.assertEqual(code, 1)
        self.assertIn("m.py:2: dynamic import", out)

    def test_loader_stored_in_container_fails_closed(self):
        src = "import importlib\nLOADERS = {'a': importlib.import_module}\n"
        code, out = run_check({"m.py": src})
        self.assertEqual(code, 1)
        self.assertIn("m.py:2: dynamic import", out)

    def test_loader_reference_with_valid_marker_allowed(self):
        src = ("import importlib\n"
               "LOADERS = {'a': importlib.import_module}  # engine-app-import-check: validated-loader keys fixed here\n")
        code, out = run_check({"m.py": src})
        self.assertEqual((code, out.strip()), (0, "OK"))

    def test_assigned_loader_with_frappe_target_allowed(self):
        src = "import importlib\nload = importlib.import_module\nload('frappe.permissions')\n"
        code, out = run_check({"m.py": src})
        self.assertEqual((code, out.strip()), (0, "OK"))

    def test_constant_forbidden_framework_loader_flagged(self):
        src = "import frappe\nfrappe.get_attr('erpnext.utils.thing')\nfrappe.get_module('hrms.payroll')\n"
        code, out = run_check({"m.py": src})
        self.assertEqual(code, 1)
        self.assertIn("m.py:2: erpnext import", out)
        self.assertIn("m.py:3: hrms import", out)

    def test_dynamic_framework_loader_not_covered(self):
        # documented limit: a configured dotted path is not seen by this check (whether it is validated is UNVERIFIED)
        src = "import frappe\nappend = frappe.get_attr(sink_path)\nfrappe.get_attr('frappe.utils.nowdate')\n"
        code, out = run_check({"m.py": src})
        self.assertEqual((code, out.strip()), (0, "OK"))


class MarkerTests(unittest.TestCase):
    LOADER = "import importlib\ndef load(n):\n    return importlib.import_module(n){comment}\n"

    def check(self, comment):
        return run_check({"m.py": self.LOADER.format(comment=comment)})

    def test_bare_marker_not_accepted(self):
        code, out = self.check("  # engine-app-import-check: validated-loader")
        self.assertEqual(code, 1)
        self.assertIn("m.py:3: dynamic import", out)

    def test_marker_with_blank_reason_not_accepted(self):
        code, out = self.check("  # engine-app-import-check: validated-loader    ")
        self.assertEqual(code, 1)

    def test_marker_inside_unrelated_text_not_accepted(self):
        code, out = self.check("  # todo: add engine-app-import-check: validated-loader reason later")
        self.assertEqual(code, 1)

    def test_malformed_marker_not_accepted(self):
        for comment in ("  # engine-app-import-check validated-loader reason",
                        "  # engine-app-import-check: validated-loaderreason",
                        "  # engine-app-import-check: validated reason"):
            with self.subTest(comment=comment):
                code, out = self.check(comment)
                self.assertEqual(code, 1)

    def test_marker_with_reason_accepted_with_or_without_space_after_hash(self):
        for comment in ("  # engine-app-import-check: validated-loader allow-list above",
                        "  #engine-app-import-check:  validated-loader   allow-list above"):
            with self.subTest(comment=comment):
                code, out = self.check(comment)
                self.assertEqual((code, out.strip()), (0, "OK"))

    def test_marker_does_not_exempt_a_literal_forbidden_target(self):
        src = "import importlib\nimportlib.import_module('hrms')  # engine-app-import-check: validated-loader because\n"
        code, out = run_check({"m.py": src})
        self.assertEqual(code, 1)
        self.assertIn("m.py:2: hrms import", out)


class FailClosedTests(unittest.TestCase):
    def test_missing_folder_fails(self):
        code, out = run_check({}, make_engine_dir=False)
        self.assertEqual(code, 1)
        self.assertIn("apps/engine/ is missing", out)

    def test_unparseable_file_fails(self):
        code, out = run_check({"broken.py": "def (:\n"})
        self.assertEqual(code, 1)
        self.assertIn("broken.py:1: cannot parse", out)

    def test_non_utf8_file_fails(self):
        with tempfile.TemporaryDirectory() as temp:
            d = Path(temp) / "apps" / "engine"
            d.mkdir(parents=True)
            (d / "bad.py").write_bytes(b"x = '\xff\xfe'\n")
            r = subprocess.run([sys.executable, str(SCRIPT), "--root", temp], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("cannot parse", r.stdout)

    def test_empty_engine_folder_is_ok(self):
        code, out = run_check({})
        self.assertEqual((code, out.strip()), (0, "OK"))


class RepoTests(unittest.TestCase):
    def test_current_repo_is_clean(self):
        r = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True, cwd=ROOT)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "OK"), r.stdout)


if __name__ == "__main__":
    unittest.main()
