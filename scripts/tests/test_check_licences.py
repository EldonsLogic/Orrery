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

REGISTER = (
    "## 1. x\n\n### 1d. Licence exceptions (QA-031)\n\n"
    "| Register key | Packages | Licence |\n|---|---|---|\n"
    "| sharp-libvips | `@img/sharp-libvips-*` | `LGPL-3.0-or-later` |\n\n"
    "## 2. Forbidden\n\n| Component | x |\n|---|---|\n| sharp-libvips | nope |\n"
)
LOCK = "lockfileVersion: '9.0'\n\nimporters:\n  .: {}\n\npackages:\n\n{pkgs}\nsnapshots:\n\n{snaps}"


def lock(*entries):
    """Build a pnpm-style lockfile from (key, extra_lines) pairs."""
    pk = "".join(f"  {k}:\n    resolution: {{integrity: x}}\n" + "".join(f"    {e}\n" for e in extra) + "\n" for k, extra in entries)
    sn = "".join(f"  {k}: {{}}\n\n" for k, _ in entries)
    return LOCK.replace("{pkgs}", pk).replace("{snaps}", sn)


def run(files=None, npm=None, lockfile=None, register=REGISTER, policy=None):
    """Build a temp repo with the real policy (or an edited copy), files, npm output and lockfile, then run."""
    with tempfile.TemporaryDirectory() as temp:
        t = Path(temp)
        (t / "scripts").mkdir()
        pol = json.loads(POLICY.read_text(encoding="utf-8"))
        pol.update(policy or {})
        (t / "scripts" / "licence_policy.json").write_text(json.dumps(pol), encoding="utf-8")
        (t / "docs" / "legal").mkdir(parents=True)
        (t / "docs" / "legal" / "licence-register.md").write_text(register, encoding="utf-8")
        for rel, src in (files or {}).items():
            (t / rel).parent.mkdir(parents=True, exist_ok=True)
            (t / rel).write_text(src, encoding="utf-8")
        cmd = [sys.executable, str(SCRIPT), "--root", temp]
        if npm is not None:
            (t / "npm.json").write_text(npm if isinstance(npm, str) else json.dumps(npm), encoding="utf-8")
            cmd += ["--npm", str(t / "npm.json")]
        if lockfile is not None:
            (t / "pnpm-lock.yaml").write_text(lockfile, encoding="utf-8")
            cmd += ["--lockfile", str(t / "pnpm-lock.yaml")]
        r = subprocess.run(cmd, capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr


def pkg(name, version="1.0.0"):
    return {"name": name, "versions": [version]}


def npm_run(licence, name="x", **kw):
    return run(npm={licence: [pkg(name)]}, lockfile=lock((f"{name}@1.0.0", [])), **kw)


class SpdxTests(unittest.TestCase):
    def test_allowed_licences_pass(self):
        code, out = run(npm={"MIT": [pkg("a")], "Apache-2.0": [pkg("b")], "(MIT OR GPL-3.0)": [pkg("c")]},
                        lockfile=lock(("a@1.0.0", []), ("b@1.0.0", []), ("c@1.0.0", [])))
        self.assertEqual(code, 0, out)

    def test_unknown_licence_fails_with_package(self):
        code, out = run(npm={"WTFPL": [pkg("odd", "2.0.0")]}, lockfile=lock(("odd@2.0.0", [])))
        self.assertEqual(code, 1)
        self.assertIn("npm odd@2.0.0 (WTFPL): WTFPL is not on the allow-list", out)

    def test_never_allowed_as_chosen_licence(self):
        for lic in ("GPL-3.0-or-later", "MIT AND GPL-3.0", "GPL-3.0 OR GPL-2.0"):
            code, out = npm_run(lic)
            self.assertEqual(code, 1, lic)
            self.assertIn("never allowed", out)

    def test_gpl_as_unchosen_alternative_passes(self):
        self.assertEqual(npm_run("MIT OR GPL-3.0-or-later")[0], 0)
        self.assertEqual(npm_run("(MIT OR GPL-3.0) AND Apache-2.0")[0], 0)

    def test_blocked_anywhere_even_as_or_alternative(self):
        for lic in ("AGPL-3.0-only", "MIT OR AGPL-3.0-only", "BUSL-1.1 OR MIT", "MIT OR SSPL-1.0",
                    "MIT OR Elastic-2.0", "PolyForm-Noncommercial-1.0.0 OR MIT", "Commons-Clause OR MIT",
                    "(MIT WITH AGPL-3.0-only) AND Apache-2.0", "(MIT OR Apache-2.0) AND AGPL-3.0"):
            code, out = npm_run(lic)
            self.assertEqual(code, 1, lic)
            self.assertIn("blocked", out, lic)

    def test_old_agpl_ids_blocked_even_with_exception(self):
        for lic in ("AGPL-1.0-only", "AGPL-1.0-or-later"):
            exc = {"package": "x", "licence": lic, "register": "sharp-libvips"}
            code, out = npm_run(lic, policy={"exceptions": [exc]})
            self.assertEqual(code, 1, lic)
            self.assertIn("blocked", out)

    def test_unreviewed_ids_fail_even_inside_or(self):
        for lic in ("MIT OR NOASSERTION", "NotAnSPDXId OR MIT", "Unknown", "MIT OR Made-Up-1.0"):
            code, out = npm_run(lic)
            self.assertEqual(code, 1, lic)
            self.assertIn("not on the allow-list", out)

    def test_with_operand_must_be_reviewed(self):
        self.assertEqual(npm_run("MIT WITH LLVM-exception")[0], 0)
        for lic in ("MIT WITH OR", "MIT WITH MADE-UP", "MIT WITH", "MIT WITH (", "MIT WITH AND Apache-2.0"):
            code, out = npm_run(lic)
            self.assertEqual(code, 1, lic)
            self.assertNotIn("Traceback", out, lic)
            self.assertRegex(out, "malformed|unreviewed", lic)

    def test_malformed_expression_fails_closed(self):
        code, out = npm_run("(MIT OR")
        self.assertEqual(code, 1)
        self.assertIn("malformed", out)

    def test_missing_licence_fails(self):
        code, out = npm_run("")
        self.assertEqual(code, 1)
        self.assertIn("no licence declared", out)

    def test_ofl_only_for_font_packages(self):
        self.assertEqual(npm_run("OFL-1.1", "@fontsource/cairo")[0], 0)
        self.assertEqual(npm_run("OFL-1.1", "not-a-font")[0], 1)


class RegisterTests(unittest.TestCase):
    LIBVIPS = "@img/sharp-libvips-linux-x64"

    def test_lgpl_needs_exception_with_1d_row(self):
        self.assertEqual(npm_run("LGPL-3.0-or-later", self.LIBVIPS)[0], 0)
        code, out = npm_run("LGPL-3.0-or-later", self.LIBVIPS, register="")
        self.assertEqual(code, 1)
        self.assertIn("no matching row in the licence register", out)
        self.assertEqual(npm_run("LGPL-3.0-or-later", "other-lib")[0], 1)

    def test_key_only_in_other_section_fails(self):
        reg = "### 1d. x\n\n| Key | P |\n|---|---|\n| other | `a` `MIT` |\n\n## 2. Forbidden\n\n| sharp-libvips | `@img/sharp-libvips-*` `LGPL-3.0-or-later` |\n"
        self.assertEqual(npm_run("LGPL-3.0-or-later", self.LIBVIPS, register=reg)[0], 1)
        self.assertEqual(npm_run("LGPL-3.0-or-later", self.LIBVIPS, register="| sharp-libvips |\n")[0], 1)

    def test_row_must_name_package_and_licence_in_backticks(self):
        for row in ("| sharp-libvips | `@img/sharp-libvips-*` | `MIT` |",
                    "| sharp-libvips | `other-pkg` | `LGPL-3.0-or-later` |",
                    "| sharp-libvips | @img/sharp-libvips-* | LGPL-3.0-or-later |"):
            reg = f"### 1d. x\n\n| Key | P | L |\n|---|---|---|\n{row}\n"
            self.assertEqual(npm_run("LGPL-3.0-or-later", self.LIBVIPS, register=reg)[0], 1, row)

    def test_duplicate_1d_key_fails(self):
        row = "| sharp-libvips | `@img/sharp-libvips-*` | `LGPL-3.0-or-later` |"
        reg = f"### 1d. x\n\n| Key | P | L |\n|---|---|---|\n{row}\n{row}\n"
        code, out = npm_run("MIT", register=reg)
        self.assertEqual(code, 1)
        self.assertIn("duplicate", out)


class NpmCompletenessTests(unittest.TestCase):
    def test_unreported_lockfile_package_fails(self):
        code, out = run(npm={"MIT": [pkg("a")]}, lockfile=lock(("a@1.0.0", []), ("hidden@2.0.0", [])))
        self.assertEqual(code, 1)
        self.assertIn("hidden@2.0.0", out)
        self.assertIn("missing from the licence report", out)

    def test_scoped_quoted_and_peer_keys_parse(self):
        lk = lock(("'@scope/name@1.2.3'", []), ("'react-dom@19.0.0(react@19.0.0)'", []), ("plain@0.1.0", []))
        npm = {"MIT": [pkg("@scope/name", "1.2.3"), pkg("react-dom", "19.0.0"), pkg("plain", "0.1.0")]}
        self.assertEqual(run(npm=npm, lockfile=lk)[0], 0)
        code, out = run(npm={"MIT": [pkg("plain", "0.1.0")]}, lockfile=lk)
        self.assertEqual(code, 1)
        self.assertIn("@scope/name@1.2.3", out)

    def test_platform_package_needs_restriction_and_policy_entry(self):
        base = {"MIT": [pkg("a")]}
        ok = lock(("a@1.0.0", []), ("lightningcss-linux-arm64-gnu@1.33.0", ["os: [linux]", "cpu: [arm64]"]))
        self.assertEqual(run(npm=base, lockfile=ok)[0], 0)
        unrestricted = lock(("a@1.0.0", []), ("lightningcss-linux-arm64-gnu@1.33.0", []))
        self.assertEqual(run(npm=base, lockfile=unrestricted)[0], 1)
        unknown = lock(("a@1.0.0", []), ("evil-native-x64@1.0.0", ["os: [linux]", "cpu: [x64]"]))
        self.assertEqual(run(npm=base, lockfile=unknown)[0], 1)

    def test_platform_package_licence_is_checked(self):
        pol = {"platformPackages": [{"package": "evil-native-*", "licence": "AGPL-3.0-only"}]}
        lk = lock(("a@1.0.0", []), ("evil-native-x64@1.0.0", ["os: [linux]"]))
        code, out = run(npm={"MIT": [pkg("a")]}, lockfile=lk, policy=pol)
        self.assertEqual(code, 1)
        self.assertIn("blocked", out)

    def test_optional_snapshot_counts_as_platform_restricted(self):
        lk = lock(("a@1.0.0", []), ("lightningcss-wasm@1.33.0", []))
        lk = lk.replace("  lightningcss-wasm@1.33.0: {}", "  lightningcss-wasm@1.33.0:\n    optional: true")
        self.assertEqual(run(npm={"MIT": [pkg("a")]}, lockfile=lk)[0], 0)

    def test_empty_report_fails(self):
        code, out = run(npm={}, lockfile=lock(("a@1.0.0", [])))
        self.assertEqual(code, 1)
        self.assertIn("empty", out)

    def test_null_version_does_not_raise(self):
        code, out = run(npm={"AGPL-3.0-only": [{"name": "local", "versions": [None]}]}, lockfile=lock(("local@1.0.0", [])))
        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", out)
        self.assertIn("blocked", out)

    def test_bad_or_missing_lockfile_fails_closed(self):
        npm = {"MIT": [pkg("a")]}
        for bad in ("", "not yaml at all\n", "lockfileVersion: '9.0'\n"):
            code, out = run(npm=npm, lockfile=bad)
            self.assertEqual(code, 1, bad)
            self.assertIn("lockfile", out)
        code, out = run(npm=npm)
        self.assertEqual(code, 1)
        self.assertIn("--lockfile", out)

    def test_invalid_npm_json_fails(self):
        self.assertEqual(run(npm="{broken", lockfile=lock(("a@1.0.0", [])))[0], 1)


class PythonTests(unittest.TestCase):
    def test_dependency_must_be_listed(self):
        code, out = run(files={"services/x/requirements.txt": "jsonschema==4.26.0\nleftpad==1.0\n"})
        self.assertEqual(code, 1)
        self.assertIn("services/x/requirements.txt:2: Python dependency leftpad has no licence", out)

    def test_exact_pin_must_be_recorded(self):
        self.assertEqual(run(files={"r/requirements.txt": "jsonschema==4.26.0\npytest>=9\n"})[0], 0)
        code, out = run(files={"r/requirements.txt": "jsonschema==999.0\n"})
        self.assertEqual(code, 1)
        self.assertIn("999.0", out)
        self.assertEqual(run(files={"r/requirements.txt": "pydantic==2.0.0\n"})[0], 1)

    def test_includes_followed_relative_to_file(self):
        files = {"s/requirements.txt": "-r extras.in\n-c ../c/cons.txt\n", "s/extras.in": "leftpad\n",
                 "c/cons.txt": "jsonschema==4.26.0\n"}
        code, out = run(files=files)
        self.assertEqual(code, 1)
        self.assertIn("s/extras.in:1", out)
        self.assertEqual(run(files={"s/requirements.txt": "-r missing.in\n"})[0], 1)

    def test_unsupported_forms_rejected(self):
        for line in ("--index-url https://x/simple", "-e .", "./dist/x-1.0-py3-none-any.whl",
                     "jsonschema @ https://evil/j.whl", "git+https://github.com/a/b.git", "x.tar.gz", "/abs/path"):
            code, out = run(files={"r/requirements.txt": line + "\n"})
            self.assertEqual(code, 1, line)
            self.assertIn("unsupported requirement form", out, line)

    def test_hashes_of_an_exact_pin_are_read_and_the_pin_is_still_checked(self):
        good, other = "a" * 64, "0123456789abcdef" * 4
        pinned = f"jsonschema==4.26.0 \\\n    --hash=sha256:{good} \\\n    --hash=sha256:{other}\n"
        self.assertEqual(run(files={"r/requirements.txt": pinned}), run(files={"r/requirements.txt": "jsonschema==4.26.0\n"}))
        self.assertEqual(run(files={"r/requirements.txt": pinned})[0], 0)
        self.assertIn("is not a recorded version", run(files={"r/requirements.txt": pinned.replace("4.26.0", "9.9.9")})[1])
        self.assertIn("has no licence", run(files={"r/requirements.txt": pinned.replace("jsonschema", "leftpad")})[1])

    def test_a_refused_or_unknown_licence_is_as_red_with_hashes_as_without(self):
        for licence, why in (("AGPL-3.0-only", "blocked everywhere"), ("GPL-3.0-or-later", "never allowed"), ("MIT AND AGPL-3.0-only", "blocked everywhere"),
                             ("WTFPL", "not on the allow-list"), ("UNKNOWN", "not on the allow-list"), ("", "no licence declared")):
            policy = {"python": {"copied": {"licence": licence, "versions": ["1.0"]}}}
            code, out = run(files={"r/requirements.txt": "copied==1.0 --hash=sha256:" + "a" * 64 + "\n"}, policy=policy)
            self.assertEqual(code, 1, licence)
            self.assertRegex(out, "Python dependency copied .*" + why)
            self.assertEqual((code, out), run(files={"r/requirements.txt": "copied==1.0\n"}, policy=policy))

    def test_a_hash_that_pip_would_refuse_or_that_hides_another_option_is_rejected(self):
        h = "--hash=sha256:" + "a" * 64
        for line in (f"jsonschema>=4 {h}", f"jsonschema {h}", "jsonschema==4.26.0 --hash=sha256:abc",
                     "jsonschema==4.26.0 --hash=md5:" + "a" * 32, f"jsonschema==4.26.0 {h} --index-url https://x/simple",
                     f"jsonschema==4.26.0 --no-binary x {h}", f"jsonschema @ https://evil/j.whl {h}", h):
            code, out = run(files={"r/requirements.txt": line + "\n"})
            self.assertEqual(code, 1, line)
            self.assertIn("unsupported requirement form", out, line)

    def test_an_exception_holds_for_every_spelling_of_the_same_python_name(self):
        exc = {"package": "left_pad", "licence": "PSF-2.0", "register": "left-pad", "why": "x"}
        policy = {"exceptions": [exc], "python": {"left-pad": {"licence": "PSF-2.0", "versions": ["1.0"]}}}
        row = "## 1. x\n\n### 1d. Licence exceptions (QA-031)\n\n| Component | Package | Licence |\n|---|---|---|\n| left-pad | `left_pad` | `PSF-2.0` |\n"
        for name in ("left_pad", "left-pad", "Left.Pad"):
            code, out = run(files={"r/requirements.txt": f"{name}==1.0\n"}, policy=policy, register=row)
            self.assertEqual(code, 0, out)
        self.assertEqual(run(files={"r/requirements.txt": "left-pad==1.0\n"}, policy=policy, register="## 1. x\n")[0], 1)
        self.assertEqual(run(files={"r/requirements.txt": "left-pad==1.0\n"}, policy={**policy, "exceptions": []}, register=row)[0], 1)

    def test_pyproject_forms_and_malformed(self):
        toml = '[project]\nname = "a"\ndependencies = ["jsonschema @ https://evil/j.whl"]\n'
        self.assertIn("unsupported requirement form", run(files={"a/pyproject.toml": toml})[1])
        code, out = run(files={"a/pyproject.toml": "[project\nbroken"})
        self.assertEqual(code, 1)
        self.assertIn("pyproject.toml", out)

    def test_dependency_groups_and_extras_read(self):
        toml = '[project]\nname = "a"\n[dependency-groups]\ndev = ["mystery>=1"]\n'
        self.assertIn("mystery", run(files={"apps/a/pyproject.toml": toml})[1])
        toml = '[build-system]\nrequires = ["flit_core>=3"]\n[project]\nname = "a"\ndynamic = ["version"]\n' \
               'dependencies = ["pydantic>=2"]\n[project.optional-dependencies]\nx = ["mystery>=1"]\n'
        code, out = run(files={"apps/a/pyproject.toml": toml})
        self.assertEqual(code, 1)
        self.assertIn("mystery", out)
        self.assertNotIn("version", out)

    def test_python_lockfiles_fail_closed(self):
        for name in ("uv.lock", "poetry.lock", "Pipfile.lock", "pylock.toml", "pylock.dev.toml"):
            code, out = run(files={f"apps/a/{name}": "x"})
            self.assertEqual(code, 1, name)
            self.assertIn("lockfile not supported yet", out)

    def test_dot_folders_skipped(self):
        code, out = run(files={".claude/worktrees/w/requirements.txt": "leftpad\n", ".venv/uv.lock": "x"})
        self.assertEqual(code, 0, out)


class RepoTests(unittest.TestCase):
    def test_repo_passes_python_only(self):
        r = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout)


if __name__ == "__main__":
    unittest.main()
