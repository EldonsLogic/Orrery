"""ERP-040: engine-pins.json is the one place the dev engine stack's pins are written."""

import json
import os
from pathlib import Path
import re
import subprocess
import unittest


DOCKER_DIR = Path(__file__).resolve().parents[1]
MANIFEST_FILE = DOCKER_DIR / "engine-pins.json"
MANIFEST = json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
PINS = MANIFEST["x-pins"]


def external_base_images(dockerfile_text):
    """Every FROM image that is not an earlier stage of the same Dockerfile."""
    stages, images = set(), []
    for image, stage in re.findall(r"(?im)^FROM\s+(\S+)(?:\s+AS\s+(\S+))?", dockerfile_text):
        if image not in stages:
            images.append(image)
        if stage:
            stages.add(stage)
    return images


def pin_values():
    """The strings that must not be written anywhere but the manifest."""
    values = [PINS["base_image"].split(":")[-1], *PINS["runtimes"].values()]
    for name, app in PINS["apps"].items():
        if name != "change_engine":  # our own app's version is too generic to search for
            values += [app[key] for key in ("version", "commit", "tree") if key in app]
    for service in MANIFEST["services"].values():
        tagged, digest = service["image"].split("@sha256:")
        values += [tagged, digest]
    return values


class PinManifestTests(unittest.TestCase):
    def test_every_pin_is_immutable(self):
        for image in [PINS["base_image"], *(s["image"] for s in MANIFEST["services"].values())]:
            with self.subTest(image=image):
                self.assertRegex(image, r"@sha256:[0-9a-f]{64}$")
        for name in ("frappe", "erpnext", "hrms"):
            with self.subTest(app=name):
                self.assertRegex(PINS["apps"][name]["commit"], r"^[0-9a-f]{40}$")
        for name in ("frappe", "erpnext"):
            with self.subTest(app=name):
                self.assertRegex(PINS["apps"][name]["tree"], r"^[0-9a-f]{40}$")

    def test_dockerfile_base_image_is_the_manifest_base_image(self):
        text = (DOCKER_DIR / "Dockerfile").read_text(encoding="utf-8")
        self.assertEqual(external_base_images(text), [PINS["base_image"]])

    def test_compose_stacks_resolve_the_manifest_images(self):
        env = {**os.environ, "DB_ROOT_PASSWORD": "synthetic", "ADMIN_PASSWORD": "synthetic",
               "ENGINE_INTERNAL_TOKEN": "t" * 48}
        expected = {
            "mariadb": MANIFEST["services"]["mariadb"]["image"],
            "redis-cache": MANIFEST["services"]["redis"]["image"],
            "redis-queue": MANIFEST["services"]["redis"]["image"],
        }
        for compose_file in ("docker-compose.dev.yml", "docker-compose.headless.yml"):
            with self.subTest(file=compose_file):
                result = subprocess.run(
                    ["docker", "compose", "--env-file", os.devnull, "-f",
                     str(DOCKER_DIR / compose_file), "config", "--format", "json"],
                    env=env, capture_output=True, text=True, timeout=30, check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                services = json.loads(result.stdout)["services"]
                self.assertEqual({n: s["image"] for n, s in services.items() if n != "engine"}, expected)

    def test_no_pin_value_is_written_outside_the_manifest(self):
        values = pin_values()
        for path in sorted(DOCKER_DIR.rglob("*")):
            if not path.is_file() or path == MANIFEST_FILE or "__pycache__" in path.parts or path.name == ".env":
                continue
            text = path.read_text(encoding="utf-8")
            if path.name == "Dockerfile":  # the one allowed copy, checked above
                text = text.replace(f"FROM {PINS['base_image']} ", "FROM base ")
            with self.subTest(file=str(path.relative_to(DOCKER_DIR))):
                self.assertEqual([value for value in values if value in text], [])


if __name__ == "__main__":
    unittest.main()
