"""QA-043: inventory extraction from a built engine image, wired into the QA-028 licence gate.

A fake `docker` on PATH stands in for the daemon. Its `run` executes the real in-image probe code with this
Python against a fixture filesystem, so no Docker or image is needed."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HELPER = ROOT / "scripts" / "engine_image_inventory.py"
GATE = ROOT / "scripts" / "check_engine_image_licences.py"
WORKFLOW = ROOT / ".github" / "workflows" / "engine-image-licences.yml"
BASE = "frappe/erpnext@sha256:abc"
PINNED_BASE = "frappe/erpnext@sha256:" + "b" * 64

REGISTER = """# Register

## 1. Components

| Component | Upstream / source | Pinned version | Licence |
|---|---|---|---|
| **Frappe Framework** | [github.com/frappe/frappe](https://github.com/frappe/frappe) | 15 | MIT |
| **ERPNext** | [github.com/frappe/erpnext](https://github.com/frappe/erpnext) | 15 | GNU GPL v3.0 |
| **requests** | HTTP | 2.0 | Apache-2.0 |
| **pytz** | Time zones | 1.0 | MIT |

## 2. Forbidden components

| App | Licence | SPDX | Source (licence file) |
|---|---|---|---|
| **Frappe CRM** | GNU Affero GPL v3.0 | AGPL-3.0 | [github.com/frappe/crm](https://github.com/frappe/crm) |
"""

FAKE_DOCKER = """#!{python}
import json, os, subprocess, sys
state = json.load(open(os.environ["FAKE_DOCKER_STATE"]))
args = sys.argv[1:]
if args[:2] == ["image", "inspect"]:
    ref = args[-1]
    if ref not in state["images"]:
        sys.exit("Error: No such image: " + ref)
    print(json.dumps(state["images"][ref]))
elif args[0] == "pull":
    ref = args[-1]
    if ref not in state["pullable"]:
        sys.exit("Error: pull denied")
    state["images"][ref] = state["pullable"][ref]
    json.dump(state, open(os.environ["FAKE_DOCKER_STATE"], "w"))
elif args[0] == "run":
    if state.get("run_fails"):
        sys.exit("Error: cannot start container")
    assert args[args.index("--network") + 1] == "none"
    scripts = args[args.index("-v") + 1].split(":")[0]
    code = args[args.index("-c") + 1]
    swap = {{"/": state["root"], "/scan": scripts, ".": state["root"] + "/bench"}}
    rest = [swap[a] for a in args[args.index("-c") + 2:]]
    sys.exit(subprocess.run([sys.executable, "-I", "-S", "-B", "-c", code, *rest]).returncode)
else:
    sys.exit("unexpected docker command")
"""


def package(root, folder, name, version, licence):
    info = root / folder / f"{name}-{version}.dist-info"
    info.mkdir(parents=True)
    (info / "METADATA").write_text(
        f"Metadata-Version: 2.4\nName: {name}\nVersion: {version}\nLicense-Expression: {licence}\n", encoding="utf-8")


class Fixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.image = self.temp / "image"
        for app in ("frappe", "erpnext"):
            (self.image / "bench" / "apps" / app).mkdir(parents=True)
        (self.image / "bench" / "sites").mkdir()
        (self.image / "bench" / "sites" / "apps.txt").write_text("frappe\nerpnext", encoding="utf-8")
        # Two separate Python environments, like the bench virtualenv and the system Python.
        package(self.image, "bench/env/lib/python3.11/site-packages", "requests", "2.0", "Apache-2.0")
        package(self.image, "usr/local/lib/python3.11/site-packages", "pytz", "1.0", "MIT")
        self.state = {"root": str(self.image), "images": {"engine:t": ["sha:1", "sha:2"], BASE: ["sha:1"]},
                      "pullable": {}}
        self.dockerfile = self.temp / "Dockerfile"
        self.dockerfile.write_text(f"FROM {BASE} AS bench\nFROM bench AS development\n", encoding="utf-8")
        self.out = self.temp / "out"
        fake = self.temp / "bin" / "docker"
        fake.parent.mkdir()
        fake.write_text(FAKE_DOCKER.format(python=sys.executable), encoding="utf-8")
        fake.chmod(0o755)

    def extract(self):
        state = self.temp / "state.json"
        state.write_text(json.dumps(self.state), encoding="utf-8")
        env = dict(os.environ, FAKE_DOCKER_STATE=str(state),
                   PATH=f"{self.temp / 'bin'}{os.pathsep}{os.environ['PATH']}")
        return subprocess.run([sys.executable, str(HELPER), "--image", "engine:t", "--dockerfile",
                               str(self.dockerfile), "--out", str(self.out)], capture_output=True, text=True, env=env)

    def gate(self):
        repo = self.temp / "repo"
        for folder in ("docs/legal", "scripts", "infra"):
            (repo / folder).mkdir(parents=True, exist_ok=True)
        (repo / "docs/legal/licence-register.md").write_text(REGISTER, encoding="utf-8")
        (repo / "scripts/licence_policy.json").write_text(
            (ROOT / "scripts/licence_policy.json").read_text(encoding="utf-8"), encoding="utf-8")
        r = subprocess.run([sys.executable, str(GATE), "--root", str(repo), "--apps", str(self.out / "apps.txt"),
                            "--pip", str(self.out / "pip.json"), "--layers", str(self.out / "layers.txt")],
                           capture_output=True, text=True)
        return r.returncode, r.stdout


class ExtractionTests(Fixture):
    def test_writes_three_inventories_that_pass_the_gate(self):
        r = self.extract()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual((self.out / "apps.txt").read_text().split(), ["erpnext", "frappe"])
        self.assertEqual((self.out / "layers.txt").read_text().split(), [BASE])
        self.assertEqual(sorted(p["name"] for p in json.loads((self.out / "pip.json").read_text())),
                         ["pytz", "requests"])
        self.assertEqual(self.gate(), (0, "OK\n"))

    def test_blocklisted_package_in_the_image_fails_the_gate(self):
        package(self.image, "opt/tool/lib/python3.11/site-packages", "pytz", "9.9", "AGPL-3.0-only")
        self.assertEqual(self.extract().returncode, 0)
        code, out = self.gate()
        self.assertEqual(code, 1)
        self.assertIn("pip pytz==9.9 (AGPL-3.0-only): AGPL-3.0 is blocklisted", out)

    def test_package_without_register_row_fails_the_gate(self):
        package(self.image, "usr/lib/python3/dist-packages", "stranger", "1.0", "MIT")
        self.assertEqual(self.extract().returncode, 0)
        code, out = self.gate()
        self.assertEqual(code, 1)
        self.assertIn("pip stranger==1.0 (MIT): has no licence-register row", out)

    def test_app_folder_missing_from_apps_txt_is_still_listed_and_fails(self):
        (self.image / "bench" / "apps" / "crm").mkdir()
        self.assertEqual(self.extract().returncode, 0)
        code, out = self.gate()
        self.assertEqual(code, 1)
        self.assertIn("app crm is a forbidden component", out)

    def test_base_image_is_pulled_when_not_stored_locally(self):
        self.state["pullable"] = {BASE: self.state["images"].pop(BASE)}
        self.assertEqual(self.extract().returncode, 0)

    def test_variable_base_is_read_from_the_manifest_beside_the_dockerfile(self):
        self.dockerfile.write_text("ARG ENGINE_BASE_IMAGE\nFROM ${ENGINE_BASE_IMAGE} AS bench\n", encoding="utf-8")
        self.state["images"][PINNED_BASE] = ["sha:1"]
        pins = {"services": {"engine": {"build": {"args": {"ENGINE_BASE_IMAGE": PINNED_BASE}}}}}
        (self.temp / "engine-pins.json").write_text(json.dumps(pins), encoding="utf-8")
        r = self.extract()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual((self.out / "layers.txt").read_text().split(), [PINNED_BASE])


class FailClosedTests(Fixture):
    def assert_fails(self, text):
        self.out.mkdir(exist_ok=True)
        (self.out / "pip.json").write_text("stale", encoding="utf-8")
        r = self.extract()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn(text, r.stdout)
        self.assertEqual(list(self.out.iterdir()), [])

    def test_container_that_cannot_start(self):
        self.state["run_fails"] = True
        self.assert_fails("cannot start container")

    def test_no_apps(self):
        (self.image / "bench" / "sites" / "apps.txt").unlink()
        for app in (self.image / "bench" / "apps").iterdir():
            app.rmdir()
        self.assert_fails("no app found")

    def test_no_python_packages(self):
        for info in self.image.rglob("METADATA"):
            info.unlink()
            info.parent.rmdir()
        self.assert_fails("no Python package found")

    def test_image_not_built_on_the_dockerfile_base(self):
        self.state["images"][BASE] = ["sha:other"]
        self.assert_fails("is not built on any FROM image")

    def test_base_image_unavailable(self):
        del self.state["images"][BASE]
        self.assert_fails("pull denied")

    def test_variable_base_without_a_manifest_beside_the_dockerfile(self):
        self.dockerfile.write_text("ARG ENGINE_BASE_IMAGE\nFROM ${ENGINE_BASE_IMAGE}\n", encoding="utf-8")
        self.assert_fails("cannot be read literally")

    def test_default_hidden_by_a_lone_carriage_return(self):
        self.dockerfile.write_bytes(f"FROM {BASE}\nARG A=1\rARG B=2\n".encode())
        self.assert_fails("cannot be read literally")

    def test_variable_base_image(self):
        self.dockerfile.write_text("FROM ${BASE}\n", encoding="utf-8")
        self.assert_fails("cannot be read literally")


class WorkflowTests(unittest.TestCase):
    def test_workflow_passes_all_three_inventories_and_cannot_ignore_a_failure(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        for flag in ('--apps "$out/apps.txt"', '--pip "$out/pip.json"', '--layers "$out/layers.txt"'):
            self.assertIn(flag, text)
        self.assertNotIn("continue-on-error", text)
        self.assertIn('exit "$status"', text)
        self.assertIn("runs-on: ubuntu-latest", text)


if __name__ == "__main__":
    unittest.main()
