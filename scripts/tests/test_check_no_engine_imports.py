"""QA-022: the engine-import check flags real imports only (ADR-0080 point 3)."""
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "check_no_engine_imports.py"

_SPEC = importlib.util.spec_from_file_location("check_no_engine_imports", SCRIPT)
CHECK = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(CHECK)
WSGI = "infra/dev/docker/isolation/raw_engine_wsgi.py"
LOADER = "infra/dev/docker/tests/test_erp_014_accounting_properties.py"
IMPORT_HEADER = "import importlib\nimport importlib.util\nimport builtins\n"


def pinned_source(rel):
    """Valid content for one real EXEMPT entry: exactly its pinned source lines (QA-033)."""
    return IMPORT_HEADER + "\n".join(pin[3] for pin in CHECK.EXEMPT[rel][0]) + "\n"


EXEMPT_FILES = {rel: pinned_source(rel) for rel in CHECK.EXEMPT}


def run_check(files, top="services"):
    """Write {relative path: source} under a temp <top>/ tree and run the check on it."""
    with tempfile.TemporaryDirectory() as temp:
        for rel, src in files.items():
            path = Path(temp) / top / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(src, encoding="utf-8")
        r = subprocess.run([sys.executable, str(SCRIPT), "--root", temp], capture_output=True, text=True)
        return r.returncode, r.stdout


def run_tree(files, fill=True):
    """Write {path relative to the root: source} under a temp root and run the check on it. With fill, any
    EXEMPT file the test does not give is added with valid content, so only the tested effect shows."""
    if fill:
        files = {**EXEMPT_FILES, **files}
    with tempfile.TemporaryDirectory() as temp:
        for rel, src in files.items():
            path = Path(temp) / rel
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
        with tempfile.TemporaryDirectory() as temp:
            for rel, src in (("apps/app/hooks.py", "import erpnext\n"), ("scripts/x.py", "import frappe\n"),
                             ("web/tool.py", "import hrms\n"), ("services/ok.py", "import os\n")):
                path = Path(temp) / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(src, encoding="utf-8")
            r = subprocess.run([sys.executable, str(SCRIPT), "--root", temp], capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout.strip()), (0, "OK"))

    # QA-033 (Q-736): evals/ and infra/ are scanned; scripts/ and web/ stay out.
    def test_evals_scanned(self):
        code, out = run_tree({"services/ok.py": "import os\n",
                              "evals/harness/x.py": "import os\nfrom erpnext.accounts import y\n"})
        self.assertEqual(code, 1)
        self.assertIn("evals/harness/x.py:2: forbidden engine import erpnext (ADR-0080)", out)

    def test_infra_scanned(self):
        code, out = run_tree({"services/ok.py": "import os\n",
                              "infra/invisibility/x.py": "import frappe\n",
                              "infra/dev/y.py": "import importlib\nimportlib.import_module(name)\n"})
        self.assertEqual(code, 1)
        self.assertIn("infra/invisibility/x.py:1: forbidden engine import frappe (ADR-0080)", out)
        self.assertIn("infra/dev/y.py:2: dynamic import target cannot be checked", out)

    def test_clean_evals_and_infra_pass(self):
        code, out = run_tree({"services/ok.py": "import os\n", "evals/gate/core.py": "import json\n",
                              "infra/invisibility/crawler.py": "import urllib.request\n# frappe\n"})
        self.assertEqual((code, out.strip()), (0, "OK"))

    def test_evals_or_infra_alone_fail_closed(self):
        # the missing-tree rule still needs services/ or connectors/; evals/ or infra/ alone is not enough
        for top in ("evals", "infra"):
            code, out = run_check({"m.py": "import os\n"}, top=top)
            self.assertEqual(code, 1, top)
            self.assertIn("neither services/ nor connectors/", out)

    def test_exemption_is_per_file_and_per_kind(self):
        base = {"services/ok.py": "import os\n"}
        self.assertEqual(run_tree(base)[0], 0)  # every pinned hit passes
        code, out = run_tree({**base, WSGI: pinned_source(WSGI) + "import erpnext\n"})
        self.assertEqual(code, 1)
        self.assertIn(f"{WSGI}:6: forbidden engine import erpnext", out)
        code, out = run_tree({**base, LOADER: pinned_source(LOADER) + "import frappe\n"})
        self.assertIn(f"{LOADER}:5: forbidden engine import frappe", out)
        code, out = run_tree({**base, "infra/dev/docker/isolation/other.py": "import frappe\n"})
        self.assertEqual(code, 1)
        self.assertIn("infra/dev/docker/isolation/other.py:1: forbidden engine import frappe", out)

    def test_second_hit_and_fewer_hits_in_exempt_file_fail(self):
        base = {"services/ok.py": "import os\n"}
        code, out = run_tree({**base, WSGI: pinned_source(WSGI) + "import frappe.core\n"})
        self.assertEqual(code, 1)
        self.assertIn(f"{WSGI}:6: forbidden engine import frappe", out)
        code, out = run_tree({**base, WSGI: IMPORT_HEADER + "import frappe\n"})
        self.assertEqual(code, 1)
        self.assertIn(f"{WSGI}: stale exemption", out)

    def test_stacked_hits_on_one_line_fail(self):
        # review items 11 and 14: identical hits never merge, so stacking beyond the pins is reported
        base = {"services/ok.py": "import os\n"}
        code, out = run_tree({**base, WSGI: pinned_source(WSGI).replace("import frappe\n", "import frappe; import frappe\n", 1)})
        self.assertEqual(code, 1)
        self.assertIn(f"{WSGI}:4: forbidden engine import frappe", out)
        code, out = run_tree({**base, WSGI: pinned_source(WSGI).replace("import frappe\n", "import frappe, frappe\n", 1)})
        self.assertEqual(code, 1)
        self.assertIn("forbidden engine import frappe", out)
        pin = CHECK.EXEMPT[LOADER][0][0][3]
        code, out = run_tree({**base, LOADER: IMPORT_HEADER + pin + "; " + pin.split("= ", 1)[1] + "\n"})
        self.assertEqual(code, 1)
        self.assertIn(f"{LOADER}:4: dynamic import target", out)

    def test_swapped_target_api_or_changed_hit_fails(self):
        # review items 6 and 14: a pin is an identity, not a count
        base = {"services/ok.py": "import os\n"}
        pin = CHECK.EXEMPT[LOADER][0][0][3]
        for swapped in (pin.replace("_SUITE", "other_path"), pin.replace("spec_from_file_location", "spec_from_loader"),
                        "spec = importlib.import_module(name)"):
            code, out = run_tree({**base, LOADER: IMPORT_HEADER + swapped + "\n"})
            self.assertEqual(code, 1, swapped)
            self.assertIn("stale exemption", out, swapped)
        code, out = run_tree({**base, WSGI: pinned_source(WSGI).replace("import frappe\n", "import erpnext\n", 1)})
        self.assertEqual(code, 1)
        self.assertIn("forbidden engine import erpnext", out)

    def test_pinned_hit_moved_to_another_line_is_the_same_hit(self):
        base = {"services/ok.py": "import os\n"}
        self.assertEqual(run_tree({**base, LOADER: "\n\n" + pinned_source(LOADER)})[0], 0)

    def test_missing_exempt_file_is_stale(self):
        # QA-033 review, Medium 2: a deleted or moved exempt file must not leave its entry live
        code, out = run_tree({"services/ok.py": "import os\n", "infra/other.py": "import os\n"}, fill=False)
        self.assertEqual(code, 1)
        self.assertIn("infra/dev/docker/isolation/raw_engine_wsgi.py: stale exemption (file missing)", out)

    def test_product_code_cannot_import_exempt_file(self):
        # QA-033 review, Medium 1 (Fable): an exempt file is not a re-export point for the engine
        wsgi = "infra/dev/docker/isolation/raw_engine_wsgi.py"
        pkg = "infra.dev.docker.isolation"
        full = {"services/ok.py": "import os\n"}
        self.assertEqual(run_tree(full)[0], 0)
        for src in (f"from {pkg}.raw_engine_wsgi import frappe\n", f"import {pkg}.raw_engine_wsgi as w\n",
                    f"from {pkg} import raw_engine_wsgi\n"):
            for top in ("services", "connectors"):
                code, out = run_tree({**full, f"{top}/a.py": src})
                self.assertEqual(code, 1, src)
                self.assertIn(f"{top}/a.py:1: imports exempt engine-bench file {pkg}.raw_engine_wsgi", out)

    def test_symlink_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "services").mkdir()
            (root / "services" / "ok.py").write_text("import os\n", encoding="utf-8")
            (root / "target.txt").write_text("import os\n", encoding="utf-8")
            (root / "services" / "link.py").symlink_to(root / "target.txt")
            r = subprocess.run([sys.executable, str(SCRIPT), "--root", temp], capture_output=True, text=True)
            self.assertEqual(r.returncode, 1)
            self.assertIn("services/link.py: symlink refused", r.stdout)

    def test_symlinked_directory_refused(self):
        # review items 7 and 16: a symlink to a directory (any name) hides its Python from the walk
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "services").mkdir()
            (root / "services" / "ok.py").write_text("import os\n", encoding="utf-8")
            (root / "elsewhere").mkdir()
            (root / "elsewhere" / "bad.py").write_text("import frappe\n", encoding="utf-8")
            (root / "services" / "linked").symlink_to(root / "elsewhere", target_is_directory=True)
            (root / "services" / "data.txt").symlink_to(root / "elsewhere" / "bad.py")
            r = subprocess.run([sys.executable, str(SCRIPT), "--root", temp], capture_output=True, text=True)
            self.assertEqual(r.returncode, 1, r.stdout)
            self.assertIn("services/linked: symlink refused", r.stdout)
            self.assertIn("services/data.txt: symlink refused", r.stdout)

    def test_symlinked_tree_root_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "services").mkdir()
            (root / "services" / "ok.py").write_text("import os\n", encoding="utf-8")
            (root / "real_evals").mkdir()
            (root / "real_evals" / "bad.py").write_text("import frappe\n", encoding="utf-8")
            (root / "evals").symlink_to(root / "real_evals", target_is_directory=True)
            r = subprocess.run([sys.executable, str(SCRIPT), "--root", temp], capture_output=True, text=True)
            self.assertEqual(r.returncode, 1, r.stdout)
            self.assertIn("evals: scanned tree root is a symlink", r.stdout)

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root reads everything")
    def test_unreadable_file_and_directory_fail_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "services" / "locked").mkdir(parents=True)
            (root / "services" / "locked" / "bad.py").write_text("import frappe\n", encoding="utf-8")
            (root / "services" / "secret.py").write_text("import frappe\n", encoding="utf-8")
            (root / "services" / "secret.py").chmod(0)
            (root / "services" / "locked").chmod(0)
            try:
                r = subprocess.run([sys.executable, str(SCRIPT), "--root", temp], capture_output=True, text=True)
            finally:
                (root / "services" / "locked").chmod(0o755)
                (root / "services" / "secret.py").chmod(0o644)
            self.assertEqual(r.returncode, 1, r.stdout)
            self.assertNotIn("Traceback", r.stderr)
            self.assertIn("services/secret.py: cannot read file", r.stdout)
            self.assertIn("services: cannot read directory", r.stdout)

    def test_exempt_file_reached_by_every_spelling(self):
        # review items 8 and 15: product code must not reach an exempt file by any spelling the check can read
        pkg = "infra.dev.docker.isolation"
        cases = {
            "bare stem after sys.path.insert": "import sys\nsys.path.insert(0, 'x')\nimport raw_engine_wsgi\n",
            "from bare package": "from isolation import raw_engine_wsgi\n",
            "relative import": "from ..infra.dev.docker.isolation import raw_engine_wsgi\n",
            "relative with module": "from ...infra.dev.docker.isolation.raw_engine_wsgi import application\n",
            "literal import_module": "import importlib\nimportlib.import_module('%s.raw_engine_wsgi')\n" % pkg,
            "literal import_module bare": "import importlib\nimportlib.import_module('raw_engine_wsgi')\n",
            "__import__": "__import__('%s.raw_engine_wsgi')\n" % pkg,
            "relative import_module with package": "import importlib\nimportlib.import_module('.raw_engine_wsgi', "
                                                   "package='isolation')\n",
            "run_module": "import runpy\nrunpy.run_module('%s.raw_engine_wsgi')\n" % pkg,
            "exec of an import": "exec('import raw_engine_wsgi')\n",
            "eval of __import__": "eval(\"__import__('raw_engine_wsgi')\")\n",
            "__import__ fromlist": "__import__('isolation', fromlist=['raw_engine_wsgi'])\n",
            "__import__ positional fromlist": "__import__('isolation', {}, {}, ['raw_engine_wsgi'])\n",
            "star import of the parent": "from %s import *\n" % pkg,
            "star import by bare parent": "from isolation import *\n",
            "resolve_name colon form": "import pkgutil\npkgutil.resolve_name('%s.raw_engine_wsgi:application')\n" % pkg,
            "resolve_name colon form bare": "import pkgutil\npkgutil.resolve_name('raw_engine_wsgi:application')\n",
            "__import__ variable fromlist": "fl = ['raw_engine_wsgi']\n__import__('isolation', fromlist=fl)\n",
            "__import__ positional variable fromlist": "fl = ['x']\n__import__('isolation', {}, {}, fl)\n",
        }
        for name, src in cases.items():
            code, out = run_tree({"services/ok.py": "import os\n", "services/deep/pkg/a.py": src})
            self.assertEqual(code, 1, name)
            self.assertIn("imports exempt engine-bench file", out, name)

    def test_compile_only_source_naming_exempt_file_passes(self):
        # #525 fix-check Low: compile alone runs nothing, so its constant source is not an exempt-file import;
        # exec and eval of the same source still are
        for src in ("compile('import raw_engine_wsgi', 'f', 'exec')\n",
                    "code = compile(\"__import__('raw_engine_wsgi')\", 'f', 'eval')\n"):
            code, out = run_tree({"services/ok.py": "import os\n", "services/a.py": src})
            self.assertEqual(code, 0, "%s: %s" % (src, out))
        for src in ("exec('import raw_engine_wsgi')\n", "eval(\"__import__('raw_engine_wsgi')\")\n"):
            code, out = run_tree({"services/ok.py": "import os\n", "services/a.py": src})
            self.assertEqual(code, 1, src)
            self.assertIn("imports exempt engine-bench file", out, src)
        code, out = run_tree({"services/ok.py": "import os\n",
                              "services/a.py": "exec(compile('import raw_engine_wsgi', 'f', 'exec'))\n"})
        self.assertEqual(code, 1, out)  # running the compiled code object fails closed as dynamic

    def test_colon_form_and_variable_fromlist_of_clean_targets_pass(self):
        src = "import pkgutil\npkgutil.resolve_name('os.path:join')\n__import__('os', fromlist=['path'])\n"
        code, out = run_tree({"services/ok.py": src})
        self.assertEqual(code, 0, out)

    def test_variable_none_and_empty_fromlist_of_clean_targets_pass(self):
        cases = {
            "variable fromlist os": "fl = ['path']\n__import__('os', fromlist=fl)\n",
            "variable fromlist json": "fl = ['decoder']\n__import__('json', fromlist=fl)\n",
            "positional variable fromlist": "fl = ['path']\n__import__('os', {}, {}, fl)\n",
            "None fromlist": "__import__('os', fromlist=None)\n",
            "empty list fromlist": "__import__('json', fromlist=[])\n",
            "empty tuple fromlist": "__import__('os', fromlist=())\n",
            "positional None": "__import__('os', {}, {}, None)\n",
            "colon form of clean target": "import pkgutil\npkgutil.resolve_name('os.path:join')\n",
            "colon form via variable-free json": "import pkgutil\npkgutil.resolve_name('json:dumps')\n",
        }
        for name, src in cases.items():
            code, out = run_tree({"services/ok.py": src})
            self.assertEqual(code, 0, "%s: %s" % (name, out))

    def test_colon_form_of_engine_is_reported(self):
        code, out = run_tree({"services/a.py": "import pkgutil\npkgutil.resolve_name('frappe.utils:now')\n"})
        self.assertEqual(code, 1)
        self.assertIn("frappe", out)

    def test_form_feed_cannot_shift_the_pinned_line(self):
        # advisor: str.splitlines splits on characters ast does not count, so a pin could be matched by other code
        base = {"services/ok.py": "import os\n"}
        pin = CHECK.EXEMPT[LOADER][0][0][3]
        src = "import importlib\nimport importlib.util\n# \x1c\n" + "importlib.import_module(m)\n" + pin + "\n"
        code, out = run_tree({**base, LOADER: src})
        self.assertEqual(code, 1)
        self.assertIn("dynamic import target", out)

    def test_fifo_and_deep_nesting_fail_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "services").mkdir()
            os.mkfifo(root / "services" / "pipe.py")
            (root / "services" / "deep.py").write_text("x = " + "+".join(["a"] * 6000) + "\n", encoding="utf-8")
            r = subprocess.run([sys.executable, str(SCRIPT), "--root", temp], capture_output=True, text=True,
                               timeout=60)
            self.assertEqual(r.returncode, 1, r.stdout)
            self.assertNotIn("Traceback", r.stderr)
            self.assertIn("services/pipe.py: not a regular file", r.stdout)
            self.assertIn("services/deep.py: too deeply nested", r.stdout)

    def test_unrelated_imports_are_not_exempt_hits(self):
        src = "import importlib\nimport os.path\nfrom collections import *\nimportlib.import_module('json')\n"
        self.assertEqual(run_tree({"services/ok.py": src})[0], 0)

    def test_stale_exemption_fails(self):
        wsgi = "infra/dev/docker/isolation/raw_engine_wsgi.py"
        code, out = run_tree({"services/ok.py": "import os\n", wsgi: "import os\n"})
        self.assertEqual(code, 1)
        self.assertIn(f"{wsgi}: stale exemption", out)

    def test_real_exemptions_are_documented_and_outside_product_trees(self):
        mod = CHECK
        self.assertEqual(set(mod.SCANNED), {"services", "connectors", "evals", "infra"})
        self.assertEqual(set(mod.PRODUCT), {"services", "connectors"})
        self.assertTrue(mod.EXEMPT)
        for rel, (pins, reason) in mod.EXEMPT.items():
            self.assertTrue((ROOT / rel).is_file(), rel)
            self.assertFalse(rel.startswith(("services/", "connectors/")), rel)
            self.assertTrue(rel.startswith(("evals/", "infra/")), rel)
            self.assertTrue(pins, rel)
            for kind, _name, api, text in pins:
                self.assertIn(kind, {"forbidden", "dynamic"}, rel)
                self.assertTrue(api and text, rel)
                self.assertIn(text, (ROOT / rel).read_text(encoding="utf-8"), rel)
            self.assertGreater(len(reason), 40, rel)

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
    # files listed in MARKER_SITES (#523 item 13): only there do marker comments count
    VALIDATED = "studio/engine.py"
    OWNED = "blueprint/tokens/brand_tools.py"

    def flagged(self, src, name="frappe", line=None, rel="m.py"):
        code, out = run_check({rel: src})
        self.assertEqual(code, 1, out)
        self.assertIn(f"forbidden engine import {name}", out)
        if line:
            self.assertIn(f"{rel}:{line}: forbidden engine import {name}", out)

    def dynamic(self, src, line, rel="m.py"):
        code, out = run_check({rel: src})
        self.assertEqual(code, 1, src)
        self.assertIn(f"{rel}:{line}: dynamic import target cannot be checked", out)

    def clean(self, src, rel="m.py"):
        code, out = run_check({rel: src})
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
                      "'# engine-import-check: validated-loader <reason>' (a function that calls refuse_engine_module) or "
                      "'# engine-import-check: repo-owned-loader <reason>' (file-path loader, repo-owned input)", out)
        for src in ("__import__(x)\n", "import importlib\nimportlib.import_module(name=a.b)\n",
                    "import importlib\nN = 'a'\nN = 'b'\nimportlib.import_module(N)\n",
                    "import importlib\nimportlib.import_module('.x', package=pkg)\n",
                    "import importlib\nimportlib.import_module(*args)\n"):
            code, out = run_check({"m.py": src})
            self.assertEqual(code, 1, src)
            self.assertIn("dynamic import target cannot be checked", out)

    def test_validated_loader_marker_exempts_dynamic_only(self):
        self.clean("import importlib\nfrom a import refuse_engine_module\ndef f(spec):\n    n, _ = refuse_engine_module(spec)\n"
                   "    return importlib.import_module(n)  # engine-import-check: validated-loader spec regex\n",
                   rel=self.VALIDATED)
        self.flagged("import importlib\nimportlib.import_module('frappe')  # engine-import-check: validated-loader reviewed fixed reason\n",
                     line=2, rel=self.VALIDATED)
        # the marker inside a string does not count
        code, _ = run_check({"m.py": "import importlib\ns = '# engine-import-check: validated-loader reviewed fixed reason'\n"
                                     "importlib.import_module(s2)\n"})
        self.assertEqual(code, 1)

    def test_validated_loader_needs_the_guard_in_the_same_function(self):
        mark = "  # engine-import-check: validated-loader reviewed fixed reason\n"
        # QA-032 review Medium 1: no guard call in the function, so the marker is refused
        v = self.VALIDATED
        self.dynamic("import importlib\ndef f(n):\n    return importlib.import_module(n)" + mark, line=3, rel=v)
        self.dynamic("import importlib\nimportlib.import_module(x)" + mark, line=2, rel=v)
        # a guard in another function does not count
        self.dynamic("import importlib\ndef g(n):\n    refuse_engine_module(n)\ndef f(n):\n"
                     "    return importlib.import_module(n)" + mark, line=5, rel=v)
        # multi-line call, guard present: fine; guard as an attribute call: fine
        self.clean("import importlib\ndef f(spec):\n    n, _ = h.refuse_engine_module(spec)\n    return importlib.import_module(\n"
                   "        n)" + mark, rel=v)

    def test_validated_loader_marker_only_for_import_calls(self):
        mark = "  # engine-import-check: validated-loader reviewed fixed reason\n"
        guard = "def f(s):\n    n, _ = refuse_engine_module(s)\n    "
        for call in ("exec(n)", "eval(n)", "importlib.util.spec_from_file_location('m', n)",
                     "importlib.machinery.SourceFileLoader('m', n)", "runpy.run_path(n)"):
            self.dynamic("import importlib\nimport importlib.util\nimport importlib.machinery\nimport runpy\n"
                         + guard + call + mark, line=7, rel=self.VALIDATED)

    def test_repo_owned_loader_marker_scope(self):
        mark = "  # engine-import-check: repo-owned-loader fixed path\n"
        o = self.OWNED
        self.clean("import importlib.util\nimportlib.util.spec_from_file_location('m', p)" + mark, rel=o)
        self.clean("eval(expr, {'__builtins__': {}})" + mark, rel=o)
        # never for a name-based import, exec, a literal engine name, or the other marker's job
        for call in ("importlib.import_module(n)", "__import__(n)", "exec(n)", "runpy.run_path(n)",
                     "importlib.machinery.SourceFileLoader('m', n)"):
            self.dynamic("import importlib\nimport runpy\nimport importlib.machinery\ndef f(n):\n    " + call + mark,
                         line=5, rel=o)
        self.flagged("import importlib\nimportlib.import_module('frappe')" + mark, line=2, rel=o)
        self.flagged("eval('import frappe')" + mark, line=1, rel=o)

    def test_marker_counts_only_at_a_listed_site(self):
        # #523 item 13: a marker in a file not listed in MARKER_SITES, or of the other kind, is ignored
        guarded = ("import importlib\ndef f(s):\n    n, _ = refuse_engine_module(s)\n"
                   "    return importlib.import_module(n)  # engine-import-check: validated-loader reviewed fixed reason\n")
        self.dynamic(guarded, line=4)
        self.dynamic(guarded, line=4, rel=self.OWNED)
        owned = "import importlib.util\nimportlib.util.spec_from_file_location('m', p)  # engine-import-check: repo-owned-loader reviewed fixed reason\n"
        self.dynamic(owned, line=2)
        self.dynamic(owned, line=2, rel=self.VALIDATED)
        self.clean(owned, rel="operate/runtime/untrusted.py")
        code, out = run_check({"m.py": guarded})
        self.assertIn("a marker counts only in a file listed in MARKER_SITES", out)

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

    # --- QA-032 (PR #397 review items 41, 42, 43, 44, 45): every demonstrated bypass is planted ---
    def test_alias_by_assignment_flagged(self):
        self.flagged("import importlib\nim = importlib.import_module\nim('frappe')\n", line=3)
        self.flagged("import importlib\nim = importlib.import_module\nalias = im\nalias('erpnext')\n", "erpnext", 4)
        self.flagged("from importlib import import_module\nim = import_module\nim('hrms')\n", "hrms", 3)
        self.flagged("im = __import__\nim('frappe')\n", line=2)
        self.flagged("import importlib\nm = importlib\nm.import_module('frappe')\n", line=3)
        self.flagged("import importlib\nim: object = importlib.import_module\nim('frappe')\n", line=3)
        self.flagged("import importlib\na, b = importlib.import_module, 1\na('frappe')\n", line=3)
        self.flagged("import importlib\n(im := importlib.import_module)('frappe')\n", line=2)
        code, out = run_check({"m.py": "import importlib\nim = importlib.import_module\ndef f(n):\n    return im(n)\n"})
        self.assertEqual(code, 1)
        self.assertIn("dynamic import target cannot be checked", out)

    def test_class_attribute_alias_flagged(self):
        self.flagged("import importlib\nclass C:\n    load = importlib.import_module\nC.load('frappe')\n", line=4)
        self.flagged("import importlib\nclass C:\n    load = importlib.import_module\n"
                     "    def go(self):\n        return self.load('frappe')\n", line=5)
        self.flagged("import importlib\nclass C:\n    def __init__(self):\n"
                     "        self.load = importlib.import_module\n    def go(self):\n"
                     "        return self.load('erpnext')\n", "erpnext", 6)
        self.flagged("import importlib\nO.load = importlib.import_module\nO.load('hrms')\n", "hrms", 3)

    def test_star_import_forms_flagged(self):
        self.flagged("from importlib import *\nimport_module('frappe')\n", line=2)
        self.flagged("from importlib import *\n__import__('erpnext')\n", "erpnext", 2)
        self.flagged("from builtins import *\n__import__('hrms')\n", "hrms", 2)
        self.flagged("from runpy import *\nrun_module('frappe')\n", line=2)
        self.flagged("from pkgutil import *\nresolve_name('frappe.utils:now')\n", line=2)
        self.flagged("from importlib.util import *\nfind_spec('frappe')\n", line=2)

    def test_getattr_on_import_modules_flagged(self):
        self.flagged("import importlib\ngetattr(importlib, 'import_module')('frappe')\n", line=2)
        self.flagged("import importlib\nf = getattr(importlib, 'import_module')\nf('erpnext')\n", "erpnext", 3)
        self.flagged("import builtins\ngetattr(builtins, '__import__')('frappe')\n", line=2)
        self.flagged("import builtins\ngetattr(builtins, '__imp' + 'ort__')('hrms')\n", "hrms", 2)
        for src in ("import importlib\ndef f(n):\n    return getattr(importlib, n)\n",
                    "import builtins\ndef f(n):\n    return getattr(builtins, n)\n",
                    "import importlib\ngetattr(importlib, *a)\n"):
            code, out = run_check({"m.py": src})
            self.assertEqual(code, 1, src)
            self.assertIn("dynamic import target cannot be checked", out)
        self.clean("import importlib\ngetattr(other, 'import_module')('frappe')\n")

    def test_builtins_subscript_flagged(self):
        self.flagged("__builtins__['__import__']('frappe')\n", line=1)
        self.flagged("import builtins\nbuiltins.__dict__['__import__']('erpnext')\n", "erpnext", 2)
        self.flagged("import builtins\nvars(builtins)['__import__']('hrms')\n", "hrms", 2)
        self.flagged("__builtins__.__dict__['__import__']('frappe')\n", line=1)
        code, out = run_check({"m.py": "def f(k):\n    return __builtins__[k]\n"})
        self.assertEqual(code, 1)
        self.assertIn("dynamic import target cannot be checked", out)

    # --- #523 line-by-line items 9 and 10: bypasses found at head 6f19f6d0 ---
    def test_getattr_with_default_flagged(self):
        self.flagged("import importlib\ngetattr(importlib, 'import_module', None)('frappe')\n", line=2)
        self.flagged("import builtins\nf = getattr(builtins, '__import__', None)\nf('erpnext')\n", "erpnext", 3)
        self.dynamic("import importlib\ndef f(n):\n    return getattr(importlib, n, None)\n", line=3)
        self.clean("import importlib\ngetattr(importlib, 'invalidate_caches', None)()\n")

    def test_module_dict_get_flagged(self):
        self.flagged("import builtins\nbuiltins.__dict__.get('__import__')('frappe')\n", line=2)
        self.flagged("import builtins\nvars(builtins).get('__import__', None)('erpnext')\n", "erpnext", 2)
        self.flagged("__builtins__.get('__import__')('hrms')\n", "hrms", 1)
        self.dynamic("def f(k):\n    return __builtins__.get(k)\n", line=2)
        self.clean("import builtins\nbuiltins.__dict__.get('len')\nd = {}\nd.get('__import__')\n")

    def test_other_reaches_into_import_modules_flagged(self):
        # #523 item 10 (independent review): sibling forms of getattr and namespace-dict reads
        self.dynamic("import builtins\nd = builtins.__dict__\nd['__import__']('frappe')\n", line=2)
        self.dynamic("import builtins\nf(vars(builtins))\n", line=2)
        self.flagged("import builtins\nbuiltins.__dict__.__getitem__('__import__')('frappe')\n", line=2)
        self.flagged("import builtins, importlib\nbuiltins.getattr(importlib, 'import_module')('frappe')\n", line=2)
        self.flagged("import importlib\ng = getattr\ng(importlib, 'import_module')('erpnext')\n", "erpnext", 3)
        self.flagged("import importlib\nimportlib.__getattribute__('import_module')('frappe')\n", line=2)
        self.flagged("import importlib\ngetattr(importlib, 'util').find_spec('hrms')\n", "hrms", 2)
        self.flagged("import importlib\nvars(importlib)['util'].find_spec('frappe')\n", line=2)
        self.dynamic("import importlib\ndef f(n):\n    return importlib.__getattribute__(n)\n", line=3)
        self.clean("import builtins\nx = builtins.__dict__['len']\ny = getattr(obj, 'a', None)\n")

    def test_other_namespace_dict_methods_fail_closed(self):
        # #523 advisor: methods other than a called .get or .__getitem__ on a module namespace dict
        for src in ("import builtins\nbuiltins.__dict__.copy()['__import__']('frappe')\n",
                    "import builtins\nvars(builtins).copy()['__import__']('frappe')\n",
                    "import importlib\nimportlib.__dict__.copy()['import_module']('frappe')\n",
                    "import builtins\nbuiltins.__dict__.setdefault('__import__')('frappe')\n",
                    "import builtins\nbuiltins.__dict__.pop('__import__')('frappe')\n",
                    "import builtins\nx = list(builtins.__dict__.values())\n",
                    "import builtins\nbuiltins.__dict__.get.__call__('__import__')('frappe')\n"):
            self.dynamic(src, line=2)
        self.dynamic("__builtins__.copy()['__import__']('frappe')\n", line=1)
        self.clean("import builtins\nbuiltins.__dict__.get('len')\n__builtins__.__dict__['len']\n")

    def test_getattr_import_alias_flagged(self):
        self.flagged("import importlib\nfrom builtins import getattr as ga\nga(importlib, 'import_module')('frappe')\n",
                     line=3)

    def test_scope_confusion_fails_closed(self):
        # #523 Other: class bodies, lambda parameters and global declarations never evaluate to a constant
        head = "import importlib\nn = 'os'\n"
        self.dynamic(head + "class C:\n    n = 'frappe'\n    m = importlib.import_module(n)\n", line=5)
        self.dynamic(head + "(lambda n: importlib.import_module(n))('frappe')\n", line=3)
        self.dynamic(head + "def setup():\n    global n\n    n = 'frappe'\ndef go():\n"
                     "    return importlib.import_module(n)\n", line=7)
        self.clean(head + "importlib.import_module(n)\n")

    def test_local_import_shadows_only_locally(self):
        self.flagged("def _unused():\n    from pandas import eval\neval(\"__import__('frappe')\")\n", line=3)
        self.clean("from re import compile\ncompile('x')\n")

    def test_absolute_vendored_copy_under_scanned_tree_flagged(self):
        self.flagged("import services.vendor.frappe\n", line=1)
        self.flagged("from services.vendor.erpnext import utils\n", "erpnext", 1)
        self.flagged("from connectors.vendor import hrms\n", "hrms", 1)
        self.flagged("import importlib\nimportlib.import_module('.utils', 'services.vendor.frappe')\n", line=2)
        self.clean("import services.frappe_client\nfrom services.x import frappe_y\n")

    def test_module_held_on_attribute_flagged(self):
        self.flagged("import importlib\nclass C:\n    def __init__(self):\n        self.il = importlib\n"
                     "    def go(self):\n        return self.il.import_module('frappe')\n", line=6)
        self.flagged("import importlib\nclass C:\n    il = importlib\nC.il.import_module('erpnext')\n", "erpnext", 4)
        self.flagged("import importlib.util\nO.u = importlib.util\nO.u.find_spec('hrms')\n", "hrms", 3)
        self.clean("import importlib\nclass C:\n    il = importlib\nC.il.invalidate_caches()\n")

    def test_exec_eval_compile_flagged(self):
        self.flagged("exec('import frappe')\n", line=1)
        self.flagged("exec('x = 1\\nfrom erpnext import y')\n", "erpnext", 1)
        self.flagged("eval(\"__import__('hrms')\")\n", "hrms", 1)
        self.flagged("compile('import frappe', 'x', 'exec')\n", line=1)
        self.flagged("import builtins\nbuiltins.exec('import frappe')\n", line=2)
        for src in ("exec(code)\n", "eval(expr)\n", "exec(compile(src, 'f', 'exec'))\n", "exec(b'import os')\n",
                    "exec('import (')\n", "exec(open('x').read())\n", "x = exec\nx(s)\n"):
            code, out = run_check({"m.py": src})
            self.assertEqual(code, 1, src)
            self.assertIn("dynamic import target cannot be checked", out)
        self.clean("compile('x = 1', 'f', 'exec')\n")
        self.clean("code = compile(src, 'f', 'exec')\n")  # Sam #523 Medium 4: alone it runs nothing (PLAN row says so)
        # #523 item 12: a constant exec or eval source is scanned without the outer aliases, so it fails closed
        for src in ("exec('x = 1')\n", "eval('1 + 2')\n", "eval('__import__')('frappe')\n",
                    "import importlib\neval('importlib').import_module('frappe')\n",
                    "from importlib import import_module as im\nexec(\"im('frappe')\")\n"):
            self.dynamic(src, line=src.count("\n"))
        self.clean("import re\nre.compile('x')\n")
        self.clean("from re import compile\ncompile('x')\n")

    def test_bytes_exec_source_honours_its_encoding_declaration(self):
        """Sam #523 review 4 Low 2: a constant bytes source is parsed as Python parses it, coding declaration included."""
        latin = "# -*- coding: latin-1 -*-\nx = '\u00e9'\nimport frappe\n".encode("latin-1")
        self.flagged(f"exec({latin!r})\n", line=1)
        self.flagged(f"compile({latin!r}, 'f', 'exec')\n", line=1)
        self.clean(f"compile({latin.replace(b'import frappe', b'y = 1')!r}, 'f', 'exec')\n")
        self.dynamic(f"exec({latin.replace(b'import frappe', b'y = 1')!r})\n", line=1)
        self.flagged("exec(b'import ' + b'frappe')\n", line=1)
        self.dynamic("exec(b'import ' + 'frappe')\n", line=1)  # bytes + str is not a source
        self.dynamic("exec(f'{b\"import frappe\"}')\n", line=1)  # formats the repr, not the source

    def test_runpy_and_pkgutil_flagged(self):
        self.flagged("import runpy\nrunpy.run_module('frappe')\n", line=2)
        self.flagged("import runpy as r\nr.run_module('erpnext.x', run_name='y')\n", "erpnext", 2)
        self.flagged("from runpy import run_module\nrun_module(mod_name='hrms')\n", "hrms", 2)
        self.flagged("import pkgutil\npkgutil.resolve_name('frappe.utils:now')\n", line=2)
        self.flagged("import pkgutil\npkgutil.resolve_name('erpnext')\n", "erpnext", 2)
        self.flagged("from pkgutil import resolve_name as rn\nrn('hrms:x')\n", "hrms", 2)
        for src in ("import runpy\ndef f(n):\n    runpy.run_module(n)\n",
                    "import runpy\nrunpy.run_path('/tmp/x.py')\n",
                    "import pkgutil\ndef f(n):\n    pkgutil.resolve_name(n)\n"):
            code, out = run_check({"m.py": src})
            self.assertEqual(code, 1, src)
            self.assertIn("dynamic import target cannot be checked", out)
        self.clean("import pkgutil\npkgutil.resolve_name('json:dumps')\nimport runpy\nrunpy.run_module('json')\n")

    def test_importlib_util_loaders_flagged(self):
        self.flagged("import importlib.util\nimportlib.util.find_spec('frappe')\n", line=2)
        self.flagged("import importlib.util as iu\niu.find_spec('erpnext.x')\n", "erpnext", 2)
        self.flagged("from importlib import util\nutil.find_spec('hrms')\n", "hrms", 2)
        self.flagged("from importlib.util import find_spec\nfind_spec('frappe')\n", line=2)
        self.flagged("import importlib.util\nimportlib.util.resolve_name('frappe', None)\n", line=2)
        for src in ("import importlib.util\nspec = importlib.util.spec_from_file_location('m', p)\n",
                    "import importlib.util\nimportlib.util.spec_from_loader('m', loader)\n",
                    "import importlib.util\ndef f(n):\n    return importlib.util.find_spec(n)\n",
                    "import importlib.machinery\nimportlib.machinery.SourceFileLoader('m', p).load_module()\n",
                    "from importlib.machinery import SourceFileLoader as S\nS('m', p)\n",
                    "import importlib\nimportlib.util.spec_from_loader('m', l)\n"):
            code, out = run_check({"m.py": src})
            self.assertEqual(code, 1, src)
            self.assertIn("dynamic import target cannot be checked", out)
        self.clean("import importlib.util\nimportlib.util.find_spec('json')\n")
        self.clean("import importlib.util\nimportlib.util.module_from_spec(s)\n")
        self.clean("import importlib.util\nimportlib.util.spec_from_file_location('m', p)  "
                   "# engine-import-check: repo-owned-loader repo-owned path\n", rel=self.OWNED)

    def test_marker_never_exempts_new_literal_forbidden_forms(self):
        for src in ("exec('import frappe')", "import runpy\nrunpy.run_module('frappe')",
                    "import importlib\nim = importlib.import_module\nim('frappe')",
                    "import pkgutil\npkgutil.resolve_name('frappe:x')"):
            for marker in ("validated-loader", "repo-owned-loader"):
                self.flagged(src + f"  # engine-import-check: {marker} x\n", line=src.count("\n") + 1)

    def test_relative_import_with_engine_segment_flagged(self):
        self.flagged("from .frappe import x\n", line=1)
        self.flagged("from ..erpnext.accounts import x\n", "erpnext", 1)
        self.flagged("from .a.hrms import x\n", "hrms", 1)
        self.flagged("from . import frappe\n", line=1)
        self.flagged("from .. import x, erpnext as e\n", "erpnext", 1)
        self.flagged("from . import frappe as f\n", line=1)
        self.flagged("import importlib\nimportlib.import_module('.frappe', 'pkg')\n", line=2)
        self.flagged("import importlib\nimportlib.import_module('..a.erpnext', package='p')\n", "erpnext", 2)
        self.clean("from .frappe_client import x\nfrom . import hrms_skeleton\nfrom .a import b\nfrom . import x as frappe_x\n")

    def test_pyi_and_pyw_scanned(self):
        for name in ("m.pyi", "m.pyw", "sub/m.PYI"):
            code, out = run_check({name: "import frappe\n"})
            self.assertEqual(code, 1, name)
            self.assertIn("forbidden engine import frappe", out)
        code, out = run_check({"m.txt": "import frappe\n"})
        self.assertEqual(code, 0)

    def test_missing_scanned_trees_fail_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            (Path(temp) / "other").mkdir()
            r = subprocess.run([sys.executable, str(SCRIPT), "--root", temp], capture_output=True, text=True)
            self.assertEqual(r.returncode, 1)
            self.assertIn("neither services/ nor connectors/", r.stdout)
            r = subprocess.run([sys.executable, str(SCRIPT), "--root", str(Path(temp) / "nope")],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 1)
        # one of the two present is fine
        code, out = run_check({"m.py": "import os\n"}, top="connectors")
        self.assertEqual((code, out.strip()), (0, "OK"))

    def test_docstring_lists_gaps_and_scope_decision(self):
        doc = SCRIPT.read_text(encoding="utf-8").split('"""')[1]
        for word in ("Not covered", "subprocess", "extensionless", "scripts/", "evals/", "web/", "infra/",
                     "scope decision", "webshop", "Q-736", "QA-033", "EXEMPT", "stale exemption"):
            self.assertIn(word, doc)

    # --- Sam's #523 round 3 review (b6a7a13c), items 1 to 7 and the Low on marker reasons ---
    V_MARK = "  # engine-import-check: validated-loader reviewed fixed reason\n"
    O_MARK = "  # engine-import-check: repo-owned-loader reviewed fixed reason\n"
    GUARDED = "import importlib\nimport importlib.util\ndef f(spec):\n    module, name = refuse_engine_module(spec)\n    "

    def test_item1_marker_never_exempts_unpacked_arguments(self):
        for call in ("importlib.import_module(*('frappe',))", "importlib.import_module(**{'name': 'frappe'})",
                     "importlib.import_module(module, *a)"):
            self.dynamic(self.GUARDED + call + self.V_MARK, line=5, rel=self.VALIDATED)
        for call in ("importlib.util.spec_from_file_location(*a)", "importlib.util.spec_from_file_location(**kw)"):
            self.dynamic("import importlib.util\n" + call + self.O_MARK, line=2, rel=self.OWNED)
        self.clean(self.GUARDED + "return importlib.import_module(module)" + self.V_MARK, rel=self.VALIDATED)

    def test_item2_literal_loader_path_with_an_engine_segment_is_forbidden(self):
        for path, seg in (("'/srv/frappe/app.py'", "frappe"), ("'a/ERPNext/b.py'", "erpnext"),
                          ("'foo/../frappe/x.py'", "frappe"), ("'hrms/x.py'", "hrms")):
            src = "import importlib.util\nimportlib.util.spec_from_file_location('m', " + path + ")"
            self.flagged(src + self.O_MARK, seg, line=2, rel=self.OWNED)
            self.flagged(src + "\n", seg, line=2)
        self.flagged("import importlib.util\nimportlib.util.spec_from_file_location('m', location='x/frappe/y.py')"
                     + self.O_MARK, line=2, rel=self.OWNED)
        self.clean("import importlib.util\nimportlib.util.spec_from_file_location('m', 'a/frappe_client/b.py')"
                   + self.O_MARK, rel=self.OWNED)

    def test_item3_guard_must_be_a_straight_line_assignment_before_the_import(self):
        v, imp = self.VALIDATED, "    return importlib.import_module(module)" + self.V_MARK
        head = "import importlib\ndef f(spec):\n"
        bad = {
            "guard after the import": "    importlib.import_module(module)" + self.V_MARK + "    module, name = refuse_engine_module(spec)\n",
            "guard on another variable": "    other, name = refuse_engine_module(spec)\n" + imp,
            "guard only in an uncalled nested def": "    def g():\n        return refuse_engine_module(spec)\n" + imp,
            "guard under if False": "    if False:\n        module, name = refuse_engine_module(spec)\n" + imp,
            "guard under a loop": "    for _ in ():\n        module, name = refuse_engine_module(spec)\n" + imp,
            "guard not bound": "    refuse_engine_module(spec)\n" + imp,
            "target rebound after the guard": "    module, name = refuse_engine_module(spec)\n    module = 'frappe_x'\n" + imp,
            "target rebound by augmented assignment": "    module, name = refuse_engine_module(spec)\n    module += 'x'\n" + imp,
            "target rebound by walrus": "    module, name = refuse_engine_module(spec)\n    (module := 'x')\n" + imp,
            "target rebound by a loop": "    module, name = refuse_engine_module(spec)\n    for module in ('a',):\n        pass\n" + imp,
            "guarded name is the factory name": "    module, name = refuse_engine_module(spec)\n    return importlib.import_module(name)" + self.V_MARK,
            "target rebound by a match capture": "    module, name = refuse_engine_module(spec)\n    match spec:\n        case module:\n            pass\n" + imp,
            "target rebound by a match mapping rest": "    module, name = refuse_engine_module(spec)\n    match spec:\n        case {**module}:\n            pass\n" + imp,
            "target rebound by a match star": "    module, name = refuse_engine_module(spec)\n    match spec:\n        case [*module]:\n            pass\n" + imp,
            "target rebound by an except name": "    module, name = refuse_engine_module(spec)\n    try:\n        pass\n    except Exception as module:\n        pass\n" + imp,
            "guard in a nested function only": "    def g():\n        module, name = refuse_engine_module(spec)\n        return module\n    module = g()\n" + imp,
        }
        for why, body in bad.items():
            code, out = run_check({v: head + body})
            self.assertEqual(code, 1, why)
            self.assertIn("dynamic import target cannot be checked", out, why)
        # the studio shape: the guard inside a try whose handlers all raise
        self.clean(head + "    try:\n        module, name = refuse_engine_module(spec)\n    except ValueError:\n"
                   "        raise RuntimeError('x') from None\n" + imp, rel=v)
        self.dynamic(head + "    try:\n        module, name = refuse_engine_module(spec)\n    except ValueError:\n"
                     "        pass\n" + imp, line=7, rel=v)

    def test_repo_owned_loader_path_with_an_engine_file_name_is_forbidden(self):
        # #527-round check (independent re-check of #523): `frappe.py` or `frappe.so` is the engine module's file
        for path, engine in (("/x/frappe.py", "frappe"), ("/x/erpnext.so", "erpnext"), ("a/hrms.pyc", "hrms")):
            self.flagged("import importlib.util\nimportlib.util.spec_from_file_location('m', %r)" % path
                         + self.O_MARK, name=engine, line=2, rel=self.OWNED)

    def test_item4_compile_alone_is_not_flagged_but_its_use_and_literals_are(self):
        # Sam #523 Medium 4: compile only builds a code object. exec, eval and loaders of it fail closed, and a
        # constant source with an engine import is forbidden. The PLAN QA-032 row now says exactly this.
        self.clean("code = compile(src, 'f', 'exec')\n")
        self.dynamic("code = compile(src, 'f', 'exec')\nexec(code)\n", line=2)
        self.dynamic("eval(compile(src, 'f', 'eval'))\n", line=1)
        self.flagged("compile('import frappe', 'f', 'exec')\n", line=1)
        self.clean("from re import compile\ncompile(p)\n")
        self.clean("import re\nre.compile(p)\n")

    def test_item6_a_getattr_import_never_turns_the_tracking_off(self):
        use = "getattr(importlib, 'import_module')('frappe')\n"
        for head in ("import importlib\nif False:\n    from x import getattr\n",
                     "import importlib\ntry:\n    from x import getattr\nexcept ImportError:\n    pass\n",
                     "import importlib\nfrom x import getattr\n"):
            self.flagged(head + use, line=head.count("\n") + 1)

    def test_item7_a_module_level_import_never_shadows_exec_eval_or_dunder_import(self):
        for name, call in (("__import__", "__import__('frappe')\n"), ("exec", "exec('import frappe')\n"),
                           ("eval", "eval(\"__import__('frappe')\")\n")):
            for head in (f"from x import {name}\n", f"if False:\n    from x import {name}\n",
                         f"try:\n    from x import {name}\nexcept ImportError:\n    pass\n"):
                self.flagged(head + call, line=head.count("\n") + 1)

    def test_advisor_shadow_alias_and_global_guard_bypasses(self):
        # `from re import compile as exec` is not a shadow of compile, and a later del brings the builtin back
        self.flagged("from re import compile as exec\ndel exec\nexec('import frappe')\n", line=3)
        self.dynamic("from re import compile as eval\ndel eval\neval(x)\n", line=3)
        # a global guarded name can be changed by another function between the guard and the import
        src = ("import importlib\ndef f(spec):\n    global mod\n    mod, n = refuse_engine_module(spec)\n    g()\n"
               "    return importlib.import_module(mod)" + self.V_MARK + "def g():\n    global mod\n    mod = 'frappe'\n")
        self.dynamic(src, line=6, rel=self.VALIDATED)

    def test_marker_needs_a_real_reason(self):
        guard = self.GUARDED
        for tail in ("", " ", " x", " ok", "    "):
            marker = "  # engine-import-check: validated-loader" + tail + "\n"
            self.dynamic(guard + "return importlib.import_module(module)" + marker, line=5, rel=self.VALIDATED)
        self.clean(guard + "return importlib.import_module(module)" + self.V_MARK, rel=self.VALIDATED)

    def test_docstring_names_the_new_gaps(self):
        doc = SCRIPT.read_text(encoding="utf-8").split('"""')[1]
        for word in ("non-constant path", "starred", "straight-line", "sys.modules", "shadow"):
            self.assertIn(word, doc)

    # --- lbl #523 delta: security-tooling review bypasses ---
    def test_a_literal_engine_name_or_path_under_the_repo_owned_marker_is_forbidden(self):
        head = "import importlib.util\nimport os\nfrom pathlib import Path\n"
        for call in ("importlib.util.spec_from_loader('frappe', ld)",
                     "importlib.util.spec_from_loader(name='erpnext.x', loader=ld)",
                     "importlib.util.spec_from_file_location('frappe', p)",
                     "importlib.util.spec_from_file_location('m', p, submodule_search_locations=['/srv/frappe'])",
                     "importlib.util.spec_from_file_location('m', Path('/srv/frappe/__init__.py'))",
                     "importlib.util.spec_from_file_location('m', os.path.join('/srv', 'frappe', 'x.py'))",
                     "importlib.util.spec_from_file_location('m', b'/srv/frappe/x.py')"):
            name = "erpnext" if "erpnext" in call else "frappe"
            self.flagged(head + call + self.O_MARK, name=name, line=4, rel=self.OWNED)
        self.clean(head + "importlib.util.spec_from_file_location('m', Path(root, 'tokens', 'x.py'))" + self.O_MARK,
                   rel=self.OWNED)

    def test_b_validated_marker_never_exempts_package_globals_fromlist_or_level(self):
        g = self.GUARDED
        for call in ("__import__(module, {'__package__': 'x'}, None, [], 1)",
                     "__import__(module, None, None, fl)",
                     "__import__(module, fromlist=['a'])",
                     "__import__(module, globals=g)",
                     "__import__(module, level=1)",
                     "__import__(module, None, None, None, lvl)",
                     "importlib.import_module(module, 'pkg')",
                     "importlib.import_module(module, package=p)"):
            self.dynamic(g + "return " + call + self.V_MARK, line=5, rel=self.VALIDATED)
        self.clean(g + "return __import__(module, level=0)" + self.V_MARK, rel=self.VALIDATED)
        # a literal engine package with a dynamic name is forbidden, marker or not
        self.flagged(g + "return importlib.import_module(module, 'frappe')" + self.V_MARK, line=5,
                     rel=self.VALIDATED)
        self.flagged("import importlib\nimportlib.import_module(x, package='frappe')\n", line=2)

    def test_d_marker_reason_must_be_in_the_same_comment(self):
        src = (self.GUARDED + "return importlib.import_module(  # engine-import-check: validated-loader\n"
               "        module)  # a long second comment that is not the reason\n")
        self.dynamic(src, line=5, rel=self.VALIDATED)

    def test_d_frame_locals_rebinding_drops_the_guard(self):
        for mid in ("    sys._getframe().f_locals['module'] = 'frappe'\n",
                    "    inspect.currentframe().f_locals['module'] = 'frappe'\n",
                    "    locals()['module'] = 'frappe'\n",
                    "    getattr(sys, '_getframe')(0)\n"):
            src = ("import importlib, sys, inspect\ndef f(spec):\n    module, name = refuse_engine_module(spec)\n"
                   + mid + "    return importlib.import_module(module)" + self.V_MARK)
            self.dynamic(src, line=5, rel=self.VALIDATED)

    def test_e_compile_shadow_is_not_flow_insensitive(self):
        self.flagged("if False:\n    from re import compile\ncompile('import frappe', 'f', 'exec')\n", line=3)
        self.flagged("from re import compile\ndel compile\ncompile('import frappe', 'f', 'exec')\n", line=3)
        self.flagged("from re import compile\ncompile('import frappe', 'f', 'exec')\n", line=2)
        self.flagged("from re import compile\ncompile('import frappe', 'f', mode='exec')\n", line=2)
        self.flagged("compile(b'import frappe', 'f', 'exec')\n", line=1)
        self.flagged("exec(b'import frappe')\n", line=1)
        self.clean("from re import compile\ncompile('import frappe')\ncompile(p, 0)\n")

    def test_f_more_pkgutil_and_importlib_abc_apis(self):
        self.flagged("import pkgutil\npkgutil.get_data('frappe', 'x.json')\n", line=2)
        self.dynamic("import pkgutil\npkgutil.get_data(p, 'x.json')\n", line=2)
        self.dynamic("import pkgutil\nfor m in pkgutil.walk_packages():\n    pass\n", line=2)
        self.dynamic("from pkgutil import walk_packages\nwalk_packages(paths)\n", line=2)
        self.dynamic("import importlib.abc\nimportlib.abc.FileLoader('m', p)\n", line=2)
        self.dynamic("from importlib.abc import SourceLoader\nSourceLoader()\n", line=2)
        self.dynamic("from importlib import abc\nabc.FileLoader('m', p)\n", line=2)

    def test_g_shadow_only_at_module_level_and_only_from_re_or_regex(self):
        self.flagged("def f():\n    from re import compile\n    compile('import frappe', 'f', 'exec')\n", line=3)
        self.flagged("from x import compile\ncompile('import frappe')\n", line=2)
        self.clean("from regex import compile\ncompile(p)\n")

    def test_g_guarded_name_must_not_be_reused(self):
        imp = "    return importlib.import_module(module)" + self.V_MARK
        head = "import importlib\ndef f(spec):\n    module, name = refuse_engine_module(spec)\n"
        for mid in ("    def module():\n        pass\n", "    class module:\n        pass\n",
                    "    g = lambda module: module\n", "    import os as module\n", "    from x import module\n"):
            self.dynamic(head + mid + imp, line=head.count("\n") + mid.count("\n") + 1, rel=self.VALIDATED)

    def test_g_guard_try_with_else_or_finally_and_tuple_targets(self):
        imp = "    return importlib.import_module(module)" + self.V_MARK
        head = "import importlib\ndef f(spec):\n"
        for tail in ("    else:\n        pass\n", "    finally:\n        pass\n"):
            body = ("    try:\n        module, name = refuse_engine_module(spec)\n    except ValueError:\n"
                    "        raise\n" + tail)
            self.dynamic(head + body + imp, line=head.count("\n") + body.count("\n") + 1, rel=self.VALIDATED)
        body = "    module, self.name = refuse_engine_module(spec)\n"
        self.dynamic(head + body + imp, line=4, rel=self.VALIDATED)

    def test_g_loader_path_normalisation(self):
        head = "import importlib.util\n"
        self.clean(head + "importlib.util.spec_from_file_location('m', 'frappe/../x.py')" + self.O_MARK,
                   rel=self.OWNED)
        self.flagged(head + "importlib.util.spec_from_file_location('m', 'a\\\\frappe\\\\b.py')" + self.O_MARK,
                     line=2, rel=self.OWNED)

    def test_docstring_names_the_review_gaps(self):
        doc = SCRIPT.read_text(encoding="utf-8").split('"""')[1]
        for word in ("methodcaller", "nullcontext", "mock.patch", "f_locals", "get_data", "importlib.abc",
                     "conditional", "returns it", "next(iter(", "get_importer"):
            self.assertIn(word, doc)


    # --- lbl #523 at 11f7df03: items 5, 6, 7, 8, 11, 13, 14, 16 ---
    def fails(self, src, rel="m.py"):
        code, out = run_check({rel: src})
        self.assertEqual(code, 1, src)

    def test_i5_iter_importers_checked(self):
        self.flagged("import pkgutil\nlist(pkgutil.iter_importers('frappe.x'))\n", line=2)
        self.flagged("import pkgutil\nlist(pkgutil.iter_importers(fullname='frappe'))\n", line=2)
        self.dynamic("import pkgutil\nlist(pkgutil.iter_importers(n))\n", line=2)
        self.flagged("from pkgutil import *\niter_importers('frappe')\n", line=2)
        self.clean("import pkgutil\nlist(pkgutil.iter_importers('os.path'))\n")

    def test_i6_i11_dead_helpers_removed(self):
        src = SCRIPT.read_text(encoding="utf-8")
        for name in ("module_level_imports", "module_text_hit"):
            self.assertNotIn(name, src)

    def test_i7_every_binding_of_a_name_is_judged(self):
        self.fails("import importlib\nf = importlib.import_module\nf('frappe')\nf = compile\n")
        self.fails("import importlib\nf = importlib.import_module\ndef g(n):\n    return f(n)\nf = compile\n")
        self.fails("import importlib\nf = importlib.import_module\ndef h():\n    f = compile\nf('frappe')\n")
        self.fails("import importlib\nm = importlib\nm.import_module('frappe')\nm = importlib.util\n")
        self.fails("import importlib\nm = importlib\nm = importlib.util\nm.import_module('frappe')\n")
        # one binding, however often it is repeated, stays resolved and clean
        self.clean("import importlib\nf = importlib.import_module\nf = importlib.import_module\nf('os')\n")

    def test_i8_attribute_alias_on_a_tracked_module(self):
        self.flagged("import importlib\nimportlib.im = importlib.import_module\nimportlib.im('frappe')\n", line=3)
        self.dynamic("import importlib\nimportlib.im = importlib.import_module\nimportlib.im(n)\n", line=3)

    def test_i13_match_walrus_and_star_bindings_are_not_constant(self):
        head = "import importlib\nn = 'os'\n"
        for mid in ("match 'frappe':\n    case n:\n        pass\n",
                    "match ['a', 'frappe']:\n    case ['a', *n]:\n        pass\n",
                    "match {'k': 1}:\n    case {'k': 1, **n}:\n        pass\n",
                    "(lambda: (n := 'frappe'))()\n",
                    "from x import *\n"):
            self.dynamic(head + mid + "importlib.import_module(n)\n", line=head.count("\n") + mid.count("\n") + 1)
        self.fails("import importlib\ndef f():\n    n = 'os'\n    match 'frappe':\n        case n:\n            pass\n"
                   "    importlib.import_module(n)\n")
        doc = SCRIPT.read_text(encoding="utf-8").split('"""')[1]
        self.assertIn("globals()['n']", doc)

    def test_i14_marker_needs_every_binding_of_the_callee_to_qualify(self):
        src = ("import importlib\nf = importlib.import_module\ndef g(n):\n    return f(n)" + self.O_MARK
               + "f = eval\n")
        self.dynamic(src, line=4, rel=self.OWNED)
        src = ("import importlib\nf = eval\ndef g(n):\n    return f(n)" + self.O_MARK
               + "f = importlib.import_module\n")
        self.dynamic(src, line=4, rel=self.OWNED)
        self.clean("f = eval\nf('1')" + self.O_MARK, rel=self.OWNED)

    def test_i16_engine_segment_in_any_absolute_import(self):
        self.flagged("import adapter.frappe\n", line=1)
        self.flagged("from vendor.frappe import x\n", line=1)
        self.flagged("from adapter import erpnext\n", name="erpnext", line=1)
        self.flagged("import importlib\nimportlib.import_module('adapter.hrms')\n", name="hrms", line=2)
        self.clean("import os.path\nfrom adapter.harness import make_harness\nimport frappe_like\n")

    def test_real_non_engine_loaders_use_the_repo_owned_marker(self):
        for rel in ("services/blueprint/tokens/brand_tools.py", "services/discovery/interview/catalog.py",
                    "services/operate/runtime/untrusted.py", "services/blueprint/tests/test_engine_mapping.py"):
            src = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("engine-import-check: repo-owned-loader", src, rel)
            self.assertNotIn("validated-loader", src, rel)

    def test_real_loaders_carry_the_marker_and_the_guard(self):
        for rel in ("services/blueprint/adapter/harness.py", "services/studio/engine.py"):
            src = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("refuse_engine_module(", src, rel)
            self.assertIn("engine-import-check: validated-loader", src, rel)

    def hit(self, src, line, rel="m.py"):
        """Any finding (forbidden or dynamic) on the given line."""
        code, out = run_check({rel: src})
        self.assertEqual(code, 1, src)
        self.assertRegex(out, rf"{rel}:{line}: (forbidden engine import|dynamic import target)", src)

    def test_conflict_propagates_through_alias_copies(self):
        # Sam fix-check of #523 at faded136, items 7 and 14: a copy of a conflicted name inherits the conflict
        self.hit("import importlib\nimport importlib.util\ndef a():\n    m = importlib\n"
                 "def b():\n    m = importlib.util\n    f = m.import_module\n    f('frappe')\n", line=8)
        self.hit("import importlib\nimport importlib.util\nm = importlib\nf = m.import_module\n"
                 "m = importlib.util\nf('frappe')\n", line=6)
        self.hit("import importlib as m\nfrom importlib import util as m\ng = m\ng.import_module('frappe')\n", line=4)
        self.hit("import importlib\nclass C: pass\nm = importlib\nm = importlib.util\nC.load = m.import_module\n"
                 "C.load('frappe')\n", line=6)
        # a copy of a name bound to import_module and to eval never gets the repo-owned-loader exemption
        mark = "  # engine-import-check: repo-owned-loader fixed path\n"
        self.dynamic("import importlib\nf = importlib.import_module\nf = eval\ng = f\ng(n)" + mark, line=5,
                     rel=self.OWNED)
        self.dynamic("import importlib\ng = f\nf = importlib.import_module\nf = eval\ng(n)" + mark, line=5,
                     rel=self.OWNED)
        self.clean("f = eval\ng = f\ng(expr, {'__builtins__': {}})" + mark, rel=self.OWNED)

    def test_rebound_attribute_read_by_constant_lookup(self):
        # Sam fix-check of #523 at faded136, item 8: getattr or a namespace subscript of a rebound attribute
        self.flagged("import importlib\nclass C: pass\nc = C()\nc.load = importlib.import_module\n"
                     "h = getattr(c, 'load')\nh('frappe')\n", line=6)
        self.flagged("import importlib\nclass C: pass\nc = C()\nc.load = importlib.import_module\n"
                     "getattr(c, 'load')('frappe')\n", line=5)
        self.flagged("import importlib\nimportlib.im = importlib.import_module\nh = getattr(importlib, 'im')\n"
                     "h('frappe')\n", line=4)
        self.flagged("import importlib\nimportlib.im = importlib.import_module\nh = vars(importlib)['im']\n"
                     "h('frappe')\n", line=4)
        self.flagged("import importlib\nimportlib.im = importlib.import_module\nh = importlib.__dict__['im']\n"
                     "h('frappe')\n", line=4)
        self.flagged("import importlib\nimportlib.im = importlib.import_module\nh = importlib.__dict__.get('im')\n"
                     "h('frappe')\n", line=4)
        self.flagged("import importlib\nclass C: pass\nc = C()\nc.load = importlib.import_module\n"
                     "h = c.__getattribute__('load')\nh('frappe')\n", line=6)
        self.flagged("import importlib\nclass C: pass\nc = C()\nc.load = importlib.import_module\n"
                     "h = vars(c)['load']\nh('frappe')\n", line=6)
        # a module held on an attribute and read back the same way
        self.flagged("import importlib\nclass C: pass\nc = C()\nc.il = importlib\n"
                     "getattr(c, 'il').import_module('frappe')\n", line=5)
        # a conflicted attribute read by getattr fails closed
        self.hit("import importlib\nclass C: pass\nc = C()\nc.load = importlib.import_module\nc.load = eval\n"
                 "getattr(c, 'load')(n)\n", line=6)
        self.clean("class C: pass\nc = C()\nc.load = print\ngetattr(c, 'load')('frappe')\n")
        # a non-constant lookup in a file that stores an import API on an attribute fails closed
        self.dynamic("import importlib\nclass C: pass\nc = C()\nc.load = importlib.import_module\n"
                     "getattr(c, n)('frappe')\n", line=5)
        self.clean("def f(obj, n):\n    return getattr(obj, n)\n")
        self.flagged("import importlib\nclass C: pass\nc = C()\nsetattr(c, 'load', importlib.import_module)\n"
                     "getattr(c, 'load')('frappe')\n", line=5)

    def test_conflict_and_lookup_closure_second_read(self):
        # second-model read of the #523 items 7, 8 fix: getattr-alias copies, long chains, setattr forms, pop
        self.hit("import importlib\ndef a():\n    f = getattr\ndef b():\n    f = importlib.import_module\n"
                 "g = f\ng('frappe')\n", line=7)
        self.hit("import importlib\ndef a():\n    m = getattr\ndef b():\n    m = importlib\n"
                 "g = m\ng.import_module('frappe')\n", line=7)
        mark = "  # engine-import-check: repo-owned-loader fixed path\n"
        self.dynamic("import importlib\ndef a():\n    f = getattr\ndef b():\n    f = importlib.import_module\n"
                     "f = eval\ng = f\ng(n)" + mark, line=8, rel=self.OWNED)
        chain = "import importlib\n" + "".join(f"def s{i}():\n    global a{i}\n    a{i} = a{i - 1}\n"
                                                for i in range(12, 0, -1))
        self.flagged(chain + "a0 = importlib.import_module\na12('frappe')\n", line=39)
        api = "importlib.import_module"
        for form in (f"builtins.setattr(c, 'load', {api})", f"c.__setattr__('load', {api})",
                     f"object.__setattr__(c, 'load', {api})", f"s = setattr\ns(c, 'load', {api})",
                     f"from builtins import setattr as s\ns(c, 'load', {api})"):
            src = f"import importlib\nimport builtins\nclass C: pass\nc = C()\n{form}\nc.load('frappe')\n"
            self.flagged(src, line=src.count("\n"))
        for read in ("vars(c).pop('load')", "c.__dict__.setdefault('load', None)"):
            self.flagged(f"import importlib\nclass C: pass\nc = C()\nc.load = {api}\nh = {read}\nh('frappe')\n",
                         line=6)

    def test_module_and_api_binding_is_a_conflict(self):
        # Sam fix-check of #523 at ca19f698 (items 7 and 14, still partly fixed): a name bound to a module in one place
        # and to a callable API in another is conflicted, and so is every alias copy of it; no marker exempts it
        mark = "  # engine-import-check: repo-owned-loader fixed path\n"
        o = self.OWNED
        self.dynamic("import importlib as f\nf = eval\nf(n)" + mark, line=3, rel=o)
        self.dynamic("from importlib import util as f\nf = eval\nf(n)" + mark, line=3, rel=o)
        self.dynamic("import importlib as f\nf = eval\ng = f\ng(n)" + mark, line=4, rel=o)
        self.dynamic("import importlib\ng = f\nf = importlib\nf = eval\nh = g\nh(n)" + mark, line=6, rel=o)
        self.dynamic("import importlib\nclass C: pass\nc = C()\nc.f = importlib\nc.f = eval\nc.f(n)" + mark,
                     line=6, rel=o)
        self.dynamic("import importlib\nimport importlib.util\nclass C: pass\nc = C()\nc.f = importlib\n"
                     "c.f = importlib.util.spec_from_file_location\nc.f(n, p)" + mark, line=7, rel=o)
        # a validated-loader call through a name that is also a module is never exempt, guard or not
        v = "  # engine-import-check: validated-loader reviewed fixed reason\n"
        self.dynamic("import importlib\nimport importlib as im\nim = importlib.import_module\ndef load(spec):\n"
                     "    module, name = refuse_engine_module(spec)\n    return im(module)" + v, line=6,
                     rel=self.VALIDATED)
        # one kind of binding per name stays clean
        self.clean("f = eval\ng = f\ng(n)" + mark, rel=o)
        self.clean("import importlib as m\nm2 = m\n")

    def test_builtin_name_rebound_to_another_api_is_conflicted(self):
        # Fable read of #523, item 6: a builtin name rebound anywhere (even in an uncalled function or by an attribute
        # write on any object) is conflicted; a call through it is dynamic and no marker exempts it
        o = self.OWNED
        mark = "  # engine-import-check: repo-owned-loader fixed path\n"
        self.dynamic("__import__('frappe')\n__import__ = compile\n", line=1)
        self.dynamic("def unused():\n    __import__ = compile\n__import__('frappe')\n", line=3)
        self.dynamic("cfg = object()\ncfg.eval = compile\neval(n)\n", line=3)
        self.dynamic("def unused():\n    exec = compile\nexec(src)\n", line=3)
        self.dynamic("def unused():\n    from builtins import compile as exec\nexec(src)\n", line=3)
        self.dynamic("class K:\n    __import__ = compile\n__import__(n)\n", line=3)
        self.dynamic("setattr(cfg, '__import__', compile)\n__import__(n)\n", line=2)
        self.dynamic("import importlib\ndef u():\n    exec = importlib.import_module\nexec('import frappe')\n", line=4)
        self.dynamic("g = __import__\n__import__ = compile\ng(n)\n", line=3)
        self.dynamic("__import__ = compile\ng = __import__\ng(n)\n", line=3)
        self.dynamic("cfg.eval = compile\ncfg.eval(n)\n", line=2)
        self.dynamic("eval = compile\neval(n)" + mark, line=2, rel=o)
        # controls: the re.compile shadow and plain copies stay clean
        self.clean("from re import compile\nr = compile('a+')\n")
        self.clean("f = eval\ng = f\ng(expr, {'__builtins__': {}})" + mark, rel=o)

    def test_setattr_of_a_tracked_api_under_a_computed_name_is_dynamic(self):
        # Fable read of #523, item 7: the constant-name rule must not be bypassed by a non-literal name
        self.dynamic("import importlib\nclass C: pass\nN = 'load'\nsetattr(C, N, importlib.import_module)\n"
                     "C.load('frappe')\n", line=4)
        self.dynamic("import importlib\nclass C: pass\nsetattr(C, name, importlib.import_module)\n", line=3)
        self.dynamic("import importlib\nclass C: pass\nC.__setattr__(name, importlib)\n", line=3)
        self.dynamic("import importlib\nimport builtins\nclass C: pass\n"
                     "builtins.setattr(C, name, importlib.import_module)\n", line=4)
        self.dynamic("import importlib\nclass C: pass\nsetattr(*[C, 'load', importlib.import_module])\n", line=3)
        self.dynamic("import importlib\nclass C: pass\nsetattr(C, 'load', value=importlib.import_module)\n", line=3)
        self.dynamic("import importlib\nclass C: pass\ns = setattr\ns(C, n, importlib.import_module)\n", line=4)
        self.dynamic("import importlib\nfrom builtins import setattr as s\nclass C: pass\n"
                     "s(C, n, importlib.import_module)\n", line=4)
        self.dynamic("import importlib\nclass C: pass\nobject.__setattr__(C, n, importlib.import_module)\n", line=3)
        # a variable name is never read, even one assigned once: the call is dynamic, not bound as 'load'
        # controls: ordinary setattr calls and a __setattr__ delegate stay clean
        self.clean("class C: pass\nsetattr(C, name, value)\nsetattr(C, 'x', 1)\n")
        self.clean("class C:\n    def __setattr__(self, name, value):\n        object.__setattr__(self, name, value)\n")
        self.clean("import importlib\nclass C: pass\nsetattr(C, 'load', importlib.import_module)\n")

    def test_docstring_names_fable_read_gaps(self):
        doc = SCRIPT.read_text(encoding="utf-8").split('"""')[1]
        for word in ("non-literal name", "rebound to any other API", "getattr(builtins, 'setattr')"):
            self.assertIn(word, doc)

    def test_alias_pass_limit_boundary(self):
        # 198 hops settle, 199 do not (the loop needs one more pass to see nothing changed)
        def chain(n):
            return "import importlib\n" + "".join(f"a{i} = a{i + 1}\n" for i in range(n)) \
                + f"a{n} = importlib.import_module\na0('frappe')\n"
        code, out = run_check({"m.py": chain(198)})
        self.assertIn("forbidden engine import frappe", out)
        code, out = run_check({"m.py": chain(199)})
        self.assertIn("alias resolution did not settle", out)

    def test_alias_pass_limit_fails_the_file(self):
        # Sam fix-check of #523 at ca19f698 (new Medium): a file whose alias pass does not settle within MAX_PASSES
        # is refused as a whole, even when the call it hides takes an inert name
        n = 260  # more aliases than MAX_PASSES (200); written backwards, so each pass resolves one more
        chain = "import importlib\n" + "".join(f"a{i} = a{i - 1}\n" for i in range(n, 0, -1))
        src = chain + "a0 = importlib.import_module\na%d('json')\n" % n
        code, out = run_check({"m.py": src})
        self.assertEqual(code, 1, out)
        self.assertIn("m.py:1: alias resolution did not settle", out)
        # a long chain that settles inside the limit is still judged call by call
        short = "import importlib\n" + "".join(f"a{i} = a{i - 1}\n" for i in range(50, 0, -1))
        self.clean(short + "a0 = importlib.import_module\na50('json')\n")
        self.flagged(short + "a0 = importlib.import_module\na50('frappe')\n", line=53)

    def test_unresolved_result_uses_six_fields_and_never_counts_clean(self):
        # QA-033 merge of #523: the base's 'unresolved' result in the branch's (line, end, col, kind, name, api) shape
        n = 260
        chain = "import importlib\n" + "".join(f"a{i} = a{i - 1}\n" for i in range(n, 0, -1))
        chain += "a0 = importlib.import_module\na%d('json')\n" % n
        self.assertEqual(CHECK.hits_in(CHECK.ast.parse(chain)), [(1, 1, 0, "unresolved", None, "unresolved")])
        # a constant compile source whose aliases never settle is not harmless: it is dynamic, like exec of it
        self.dynamic(f"compile({chain!r}, 'x', 'exec')\n", line=1)
        # an unresolved hit is never consumed by an EXEMPT pin
        rel = LOADER
        saved = CHECK.EXEMPT[rel]
        CHECK.EXEMPT[rel] = ([("unresolved", None, "unresolved", "import importlib")], saved[1])
        try:
            with tempfile.TemporaryDirectory() as temp:
                for r, src in {**EXEMPT_FILES, rel: chain, "services/ok.py": "import os\n"}.items():
                    path = Path(temp) / r
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(src, encoding="utf-8")
                out = io.StringIO()
                with mock.patch.object(sys, "argv", ["check", "--root", temp]), redirect_stdout(out):
                    code = CHECK.main()
        finally:
            CHECK.EXEMPT[rel] = saved
        self.assertEqual(code, 1, out.getvalue())
        self.assertIn(f"{rel}:1: alias resolution did not settle", out.getvalue())

    def test_real_repo_passes(self):
        r = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout)


class Round3Fixes(unittest.TestCase):
    """#525 line-by-line (independent review): coding cookie desync, match-case captures, star-import rebinding."""

    def test_coding_cookie_does_not_desync_pins(self):
        src = '# coding: utf-7\nimport importlib, os; names = os.environ.get(+ACI-M+ACI-, +ACI-hrms+ACI-).split()+AAo-mods = +AFs-importlib.import_module(n) for n in names+AF0ACg-doc = """\nreal = unittest.defaultTestLoader.loadTestsFromTestCase(getattr(importlib.import_module(module), cls))\n"""\n'
        code, out = run_tree({"services/ok.py": "import os\n",
                              "infra/dev/docker/tests/test_erp_031_real_bench_valuation.py": src})
        self.assertEqual(code, 1, out)
        self.assertIn("stale exemption", out)

    def test_match_case_capture_is_never_constant(self):
        for src in ('import importlib\nT = "os"\nmatch "frappe":\n    case T:\n        pass\nimportlib.import_module(T)\n',
                    'import importlib\nT = "os"\nmatch x:\n    case [*T]:\n        pass\nimportlib.import_module(T)\n',
                    'import importlib\nT = "os"\nmatch x:\n    case {**T}:\n        pass\nimportlib.import_module(T)\n'):
            code, out = run_check({"m.py": src})
            self.assertEqual(code, 1, src)
            self.assertIn("m.py:6: dynamic import target cannot be checked", out)

    def test_star_import_makes_module_names_dynamic(self):
        code, out = run_check({"m.py": 'import importlib\nT = "os"\nfrom services.consts import *\n'
                                       'importlib.import_module(T)\n'})
        self.assertEqual(code, 1, out)
        self.assertIn("m.py:4: dynamic import target cannot be checked", out)
        code, out = run_check({"m.py": 'import importlib\nfrom x import *\ndef f():\n    T = "os"\n'
                                       '    return importlib.import_module(T)\n'})
        self.assertEqual((code, out.strip()), (0, "OK"))


class NestedExecContext(unittest.TestCase):
    """QA-033 re-review (Sam, 4 and 5): nested exec analysis keeps the caller's package and the call's line."""

    def exempt_hits(self, src, rel):
        import ast
        return CHECK.exempt_import(ast.parse(src), rel)

    def test_relative_star_import_in_exec_keeps_caller_package(self):
        # services/isolation/x.py runs "from .raw_engine_wsgi import *": the parent package is infra-side, so use a
        # file whose package makes the relative import reach the EXEMPT wsgi module
        rel = "infra/dev/docker/isolation/other.py"
        direct = self.exempt_hits("from . import *\n", rel)
        nested = self.exempt_hits("exec('from . import *')\n", rel)
        self.assertTrue(direct)
        self.assertEqual([m for _l, m in nested], [m for _l, m in direct])

    def test_exec_with_a_globals_argument_is_refused(self):
        # review of #525 at a62a8ad5, Low 2: exec's globals can set the package a relative import resolves against;
        # the #523 base refuses every exec, and this pins it so a later relaxation of the exec rule fails here
        for src in ("exec('from . import *', {'__package__': 'infra.dev.docker.isolation'})\n",
                    "import os\nexec('from . import *', vars(os))\n",
                    "exec('from . import *', {}, {'__package__': 'infra.dev.docker.isolation'})\n"):
            code, out = run_check({"services/y.py": src})
            self.assertEqual(code, 1, src)
            self.assertIn(f"services/y.py:{src.count(chr(10))}: dynamic import target cannot be checked", out)

    def test_nested_dynamic_target_reports_enclosing_call_line(self):
        import ast
        src = "x = 1\ny = 2\nz = 3\nw = 4\nexec('import os\\nimport importlib\\nimportlib.import_module(\"raw_engine_wsgi\")')\n"
        found = CHECK.exempt_import(ast.parse(src), "services/a.py")
        self.assertTrue(found)
        self.assertEqual({line for line, _m in found}, {5})


class PackageArgumentBypasses(unittest.TestCase):
    """#525 re-check: a relative target resolved against a package given in another argument (find_spec's package,
    __import__'s globals with level) loads the engine package although the name itself is clean."""

    def test_find_spec_package_is_checked(self):
        for src in ("import importlib.util\nimportlib.util.find_spec('.utils', 'frappe')\n",
                    "import importlib.util\nimportlib.util.find_spec('.utils', package='erpnext')\n"):
            code, out = run_check({"m.py": src})
            self.assertEqual(code, 1, src)
            self.assertIn("m.py:2: forbidden engine import", out)
        code, out = run_check({"m.py": "import importlib.util\nimportlib.util.find_spec('.x', p)\n"})
        self.assertIn("m.py:2: dynamic import target cannot be checked", out)

    def test_find_spec_ignores_package_for_a_readable_absolute_name(self):
        """#525 Sam Low: an unused package argument next to an absolute name is safe, a relative or unreadable
        name is still judged by it."""
        for src in ("import importlib.util\nimportlib.util.find_spec('json', package='frappe')\n",
                    "import importlib.util\nimportlib.util.find_spec('json', 'erpnext')\n"):
            code, out = run_check({"m.py": src})
            self.assertEqual(code, 0, out)
        for src in ("import importlib.util\nimportlib.util.find_spec(n, package='frappe')\n",
                    "import importlib.util\nimportlib.util.find_spec('.x', package='frappe')\n",
                    "import importlib.util\nimportlib.util.find_spec(package='frappe')\n"):
            code, out = run_check({"m.py": src})
            self.assertEqual(code, 1, src)

    def test_dunder_import_with_a_level_fails_closed(self):
        for src in ("__import__('utils', {'__package__': 'frappe'}, None, [], 1)\n",
                    "__import__('', {'__package__': 'frappe'}, None, ['utils'], 1)\n",
                    "__import__('utils', globals={'__package__': 'frappe'}, level=1)\n",
                    "import importlib\nimportlib.__import__('utils', {'__package__': 'hrms'}, None, [], 1)\n",
                    "__import__('utils', g, None, [], lvl)\n"):
            code, out = run_check({"m.py": src})
            self.assertEqual(code, 1, src)
            self.assertIn(f"m.py:{src.count(chr(10))}: ", out)
        for src in ("__import__('os')\n", "__import__('os', globals(), None, [], 0)\n",
                    "__import__('os', level=0)\n"):
            code, out = run_check({"m.py": src})
            self.assertEqual((code, out.strip()), (0, "OK"), src)


class MachineryFinderAndFromlist(unittest.TestCase):
    """Independent review of #525: a machinery finder's find_spec takes a module name like importlib.util.find_spec,
    and a constant __import__ fromlist can name a vendored engine copy under a scanned package."""

    def test_machinery_find_spec_is_a_name_api(self):
        for src in ("import importlib.machinery\nimportlib.machinery.PathFinder.find_spec('frappe')\n",
                    "from importlib.machinery import PathFinder\nPathFinder.find_spec(fullname='erpnext.x')\n",
                    "from importlib.machinery import PathFinder as P\npf = P\npf.find_spec('hrms', None)\n",
                    "from importlib.machinery import BuiltinImporter\nBuiltinImporter.find_spec('frappe')\n"):
            code, out = run_check({"m.py": src})
            self.assertEqual(code, 1, src)
            self.assertIn(f"m.py:{src.count(chr(10))}: forbidden engine import", out)
        src = "from importlib.machinery import FileFinder\nFileFinder(p).find_spec('frappe')\n"
        code, out = run_check({"m.py": src})
        self.assertIn("m.py:2: forbidden engine import", out)
        code, out = run_check({"m.py": "from importlib.machinery import PathFinder\nPathFinder.find_spec(n)\n"})
        self.assertIn("m.py:2: dynamic import target cannot be checked", out)
        code, out = run_check({"m.py": "from importlib.machinery import PathFinder\nPathFinder.find_spec('json')\n"})
        self.assertEqual((code, out.strip()), (0, "OK"))

    def test_constant_fromlist_naming_a_vendored_copy_is_forbidden(self):
        for src in ("__import__('services', None, None, ['frappe'], 0)\n",
                    "__import__('services.vendor', fromlist=('erpnext',))\n",
                    "import importlib\nimportlib.__import__('connectors', fromlist=['hrms'])\n"):
            code, out = run_check({"m.py": src})
            self.assertEqual(code, 1, src)
            self.assertIn(f"m.py:{src.count(chr(10))}: forbidden engine import", out)
        for src in ("__import__('json', fromlist=['decoder'])\n", "__import__('os', None, None, ['path'], 0)\n"):
            code, out = run_check({"m.py": src})
            self.assertEqual((code, out.strip()), (0, "OK"), src)


if __name__ == "__main__":
    unittest.main()
