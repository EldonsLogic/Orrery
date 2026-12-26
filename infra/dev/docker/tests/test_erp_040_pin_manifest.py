"""ERP-040: engine-pins.json is the one place the dev engine stack's pins are written."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest


DOCKER_DIR = Path(__file__).resolve().parents[1]
MANIFEST_FILE = DOCKER_DIR / "engine-pins.json"
MANIFEST = json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
PINS = MANIFEST["x-pins"]
BASE_IMAGE = MANIFEST["services"]["engine"]["build"]["args"]["ENGINE_BASE_IMAGE"]
IMAGES = [service["image"] for service in MANIFEST["services"].values() if "image" in service]
WORKFLOWS = DOCKER_DIR.parents[2] / ".github" / "workflows"
# The one other image a workflow may build (WEB-062): this file, only from this workflow, with nothing but a tag.
DEMO_DOCKERFILE, DEMO_WORKFLOW = "services/studio/Dockerfile", "online-demo-image.yml"
DEMO_BUILD = re.compile(rf"docker build -f {re.escape(DEMO_DOCKERFILE)}(?: --tag [\w.:-]+)? \.")


def external_base_images(dockerfile_text):
    """Every FROM image that is not an earlier stage of the same Dockerfile."""
    stages, images = set(), []
    for image, stage in re.findall(r"(?im)^FROM\s+(\S+)(?:\s+AS\s+(\S+))?", dockerfile_text):
        if image not in stages:
            images.append(image)
        if stage:
            stages.add(stage)
    return images


def base_argument_has_no_default(dockerfile_text):
    """Before the first FROM only comments, blank lines and the exact ARG line, compared line by line as written.

    Not parsed: Docker reads a default from spellings (`ARG ENGINE_BASE_\\` + `IMAGE=x`) that a pattern misses."""
    if re.search(r"[^\t\n\x20-\x7e]|^[ \t]*#[ \t]*escape[ \t]*=", dockerfile_text, re.I | re.M):
        return False
    before = re.split(r"^FROM ", dockerfile_text, maxsplit=1, flags=re.M)[0].split("\n")
    return [line for line in before if line.strip() and not line.startswith("#")] == ["ARG ENGINE_BASE_IMAGE"]


def image_builds(workflow_text):
    """Every command of a workflow in which docker builds something, from the word docker to the end of its line, wherever in the line it stands.
    A command that goes on after a backslash is one line."""
    text = re.sub(r"\\[ \t]*\n", " ", re.sub(r"(?m)^[ \t]*#.*$", "", workflow_text))
    return [line.strip() for line in re.findall(r"\bdocker\b[^\n]*?(?<![\w-])(?:build|bake)(?![\w-])[^\n]*", text)]


def dockerfiles_named(line):
    return set(re.findall(r"\s(?:-f|--file)[ =]*(\S*)", line))


def pinned_bases_of_its_own(dockerfile_text):
    """Every image it takes anything from carries a sha256 digest, and none is the engine's: the bases, and what `COPY --from=` and a mount
    (`from=`) name, unless that is a stage of the file. Docker allows blanks before FROM and joins a line that ends with a backslash. The two
    first lines that change how Docker reads the file (`# syntax=`, `# escape=`) are refused."""
    if re.search(r"(?im)^[ \t]*#[ \t]*(?:syntax|escape)[ \t]*=", dockerfile_text):
        return False
    text = re.sub(r"(?m)^[ \t]+", "", re.sub(r"\\[ \t]*\n", "", re.sub(r"(?m)^[ \t]*#.*\n?", "", dockerfile_text)))
    stages = {name.lower() for name in re.findall(r"(?im)^FROM\s+\S+\s+AS\s+(\S+)", text)}
    images = external_base_images(text) + [name for name in re.findall(r"(?i)\bfrom=([^\s,]+)", text) if name.lower() not in stages]
    engine, digest = BASE_IMAGE.split(":")[0], BASE_IMAGE.split("@")[-1]
    return bool(images) and all(re.fullmatch(r"[\w./-]+:[\w.-]+@sha256:[0-9a-f]{64}", image) and engine not in image and digest not in image
                                for image in images)


def pin_values():
    """The strings that must not be written anywhere but the manifest."""
    values = [BASE_IMAGE.split(":")[-1], *PINS["runtimes"].values()]
    for name, app in PINS["apps"].items():
        if name != "change_engine":  # our own app's version is too generic to search for
            values += [app[key] for key in ("version", "commit", "tree") if key in app]
    for image in IMAGES:
        tagged, digest = image.split("@sha256:")
        values += [tagged, digest]
    return values


class PinManifestTests(unittest.TestCase):
    def test_every_pin_is_immutable(self):
        for image in [BASE_IMAGE, *IMAGES]:
            with self.subTest(image=image):
                self.assertRegex(image, r"@sha256:[0-9a-f]{64}$")
        for name in ("frappe", "erpnext", "hrms"):
            with self.subTest(app=name):
                self.assertRegex(PINS["apps"][name]["commit"], r"^[0-9a-f]{40}$")
        for name in ("frappe", "erpnext"):
            with self.subTest(app=name):
                self.assertRegex(PINS["apps"][name]["tree"], r"^[0-9a-f]{40}$")

    def test_dockerfile_base_image_is_the_required_build_argument(self):
        text = (DOCKER_DIR / "Dockerfile").read_bytes().decode("utf-8")
        self.assertEqual(external_base_images(text), ["${ENGINE_BASE_IMAGE}"])
        self.assertEqual(set(re.findall(r"(?im)^[ \t]*ARG\s+(.*)$", text)), {"ENGINE_BASE_IMAGE"})
        self.assertTrue(base_argument_has_no_default(text))
        for hidden in ("ARG ENGINE_BASE_\\\nIMAGE=evil", "  ARG ENGINE_BASE_\\\nIMAGE=evil",
                       "ARG A=1 \\\n\nENGINE_BASE_IMAGE=evil", "ARG A=1\fENGINE_BASE_IMAGE=evil",
                       "ARG A=1\vENGINE_BASE_IMAGE=evil", "# a\rARG ENGINE_BASE_IMAGE=evil",
                       "# escape=`\nARG A=1 `\nENGINE_BASE_IMAGE=evil"):
            with self.subTest(hidden=hidden):
                self.assertFalse(base_argument_has_no_default(f"{hidden}\n{text}"))

    def test_first_build_step_refuses_any_value_but_the_manifest_digest(self):
        """Runs the Dockerfile's own check, with the manifest path swapped, outside a build."""
        text = (DOCKER_DIR / "Dockerfile").read_text(encoding="utf-8")
        steps = [line for line in text.split("\nFROM ", 1)[1].splitlines()[1:] if line and not line.startswith("#")]
        self.assertEqual(steps[0], "ARG ENGINE_BASE_IMAGE")
        self.assertRegex(steps[1], r"^COPY --chown=1000:0 engine-pins\.json /\S+/engine-pins\.json$")
        copied = steps[1].split()[-1]
        self.assertEqual(steps[2].count(copied), 1)
        command = steps[2].removeprefix("RUN python ")
        self.assertNotEqual(command, steps[2])
        tag_only = "frappe/erpnext:v15"
        with tempfile.TemporaryDirectory() as temporary:
            manifest = Path(temporary) / "pins.json"
            command = f"'{sys.executable}' " + command.replace(copied, str(manifest))
            for pinned, given, accepted in (
                (BASE_IMAGE, BASE_IMAGE, True),
                (BASE_IMAGE, None, False),
                (BASE_IMAGE, "", False),
                (BASE_IMAGE, "docker.io/" + BASE_IMAGE, False),
                (BASE_IMAGE, BASE_IMAGE[:-1] + ("0" if BASE_IMAGE[-1] != "0" else "1"), False),
                (tag_only, tag_only, False),
                (None, BASE_IMAGE, False),
                (None, None, False),
            ):
                args = {} if pinned is None else {"ENGINE_BASE_IMAGE": pinned}
                manifest.write_text(json.dumps({"services": {"engine": {"build": {"args": args}}}}), encoding="utf-8")
                env = {k: v for k, v in os.environ.items() if k != "ENGINE_BASE_IMAGE"}
                if given is not None:
                    env["ENGINE_BASE_IMAGE"] = given
                with self.subTest(pinned=pinned, given=given):
                    result = subprocess.run(["sh", "-c", command], env=env, capture_output=True, text=True, check=False)
                    self.assertEqual(result.returncode == 0, accepted, result.stderr)

    def test_every_compose_build_passes_the_manifest_base_image(self):
        """An ENGINE_BASE_IMAGE in the caller's environment must not replace it either."""
        env = {**os.environ, "DB_ROOT_PASSWORD": "synthetic", "ADMIN_PASSWORD": "synthetic",
               "ENGINE_INTERNAL_TOKEN": "t" * 48, "ENGINE_BASE_IMAGE": "frappe/erpnext:latest"}
        dev = "docker-compose.dev.yml"
        for files, built in (((dev,), {"engine"}), (("docker-compose.headless.yml",), {"engine"}),
                             ((dev, "docker-compose.bpl027-test.yml"), {"engine"}),
                             ((dev, "isolation/docker-compose.isolation.yml"), {"engine", "worker"}),
                             (("docker-compose.headless.yml", "docker-compose.local.yml"),
                              {"engine", "worker", "scheduler"})):
            with self.subTest(files=files):
                flags = [part for name in files for part in ("-f", str(DOCKER_DIR / name))]
                result = subprocess.run(
                    ["docker", "compose", "--env-file", os.devnull, *flags, "config", "--format", "json"],
                    env=env, capture_output=True, text=True, timeout=30, check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                builds = {n: s["build"]["args"] for n, s in json.loads(result.stdout)["services"].items() if "build" in s}
                self.assertEqual(builds, dict.fromkeys(built, {"ENGINE_BASE_IMAGE": BASE_IMAGE}))

    def test_every_workflow_build_passes_the_manifest_base_image(self):
        read = ('base="$(jq -er .services.engine.build.args.ENGINE_BASE_IMAGE '
                'infra/dev/docker/engine-pins.json)"')
        built = set()
        for path in sorted(WORKFLOWS.glob("*.yml")):
            text = path.read_text(encoding="utf-8")
            with self.subTest(workflow=path.name):
                self.assertNotIn(BASE_IMAGE.split(":")[-1], text)
                self.assertNotRegex(text, r"uses:\s*['\"]?docker/(?:build-push|bake)-action")
                for line in image_builds(text):
                    if DEMO_DOCKERFILE in dockerfiles_named(line):
                        self.assertEqual(path.name, DEMO_WORKFLOW)
                        self.assertIsNotNone(DEMO_BUILD.fullmatch(line), line)
                        continue
                    self.assertLessEqual(dockerfiles_named(line), {"infra/dev/docker/Dockerfile"})
                    self.assertRegex(line, r"^docker (?:buildx )?build [^;&|]* infra/dev/docker$")  # this folder, and nothing after it
                    built.add(path.name)
                    self.assertIn('--build-arg "ENGINE_BASE_IMAGE=$base"', line)
                    self.assertIn(read, text)
        self.assertEqual(built, {"engine-image-licences.yml", "engine-image-vulnerabilities.yml"})

    def test_a_build_is_found_wherever_it_stands_in_a_workflow(self):
        for step in ("- run: docker build -f other/Dockerfile .", "  cd other && docker build .", "  docker  build .", "  docker image build .",
                     "  docker --context x build .", "  docker buildx build .", "  docker buildx bake", "  docker compose -f other.yml build",
                     "  docker-compose build", "  docker \\\n    build .", "  x=1; docker build . # a remark"):
            with self.subTest(step=step):
                self.assertEqual(len(image_builds(f"jobs:\n{step}\n")), 1)
        self.assertEqual(image_builds("  # docker build .\n  docker image inspect x --format build-1\n  docker run --rm demo:build-2\n"), [])

    def test_the_online_demos_image_stands_on_pinned_bases_of_its_own(self):
        text = (DOCKER_DIR.parents[2] / DEMO_DOCKERFILE).read_text(encoding="utf-8")
        self.assertTrue(pinned_bases_of_its_own(text))
        for bad in (f"FROM {BASE_IMAGE}", f"  FROM {BASE_IMAGE} AS x", f"FROM docker.io/{BASE_IMAGE}", f"FROM other/name:1@{BASE_IMAGE.split('@')[-1]}",
                    "FROM python:3.12-slim", "\tFROM python:3.12-slim", "FROM ${BASE}", "FROM python:3.12@sha256:12",
                    "COPY --from=nginx:latest /a /b", "COPY --from=other /a /b", f"COPY --from={BASE_IMAGE} /a /b", "FR\\\nOM python:3.12-slim",
                    "COPY --fr\\\nom=nginx:latest /a /b", "RUN --mount=type=bind,from=nginx:latest,target=/x true", "# syntax=other/frontend:1", "# escape=`"):
            with self.subTest(bad=bad):
                self.assertFalse(pinned_bases_of_its_own(f"{text}\n{bad}\n"))
        self.assertTrue(pinned_bases_of_its_own(f"{text}\nCOPY --from=screens /a /b\nCOPY --from=other/name:1@sha256:{'1' * 64} /a /b\n"))
        self.assertFalse(pinned_bases_of_its_own("# no base at all\n"))

    def test_the_online_demos_build_line_takes_no_other_file_or_argument(self):
        line = f"docker build -f {DEMO_DOCKERFILE}"
        for good in (f"{line} .", f"{line} --tag online-demo:check ."):
            self.assertIsNotNone(DEMO_BUILD.fullmatch(good), good)
        for bad in (f"{line} -f other/Dockerfile .", f"{line} --file=other/Dockerfile .", f"{line} . && docker build -f other/Dockerfile .",
                    f"{line} \\", f"{line} services", f"{line} --build-context python=docker-image://python:latest ."):
            with self.subTest(bad=bad):
                self.assertIn(DEMO_DOCKERFILE, dockerfiles_named(bad))
                self.assertIsNone(DEMO_BUILD.fullmatch(bad))
        for other in ("-f other/Dockerfile", "-fother/Dockerfile", "--file other/Dockerfile", "--file=other/Dockerfile"):
            with self.subTest(other=other):
                self.assertEqual(dockerfiles_named(f"docker build {other} ."), {"other/Dockerfile"})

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
            with self.subTest(file=str(path.relative_to(DOCKER_DIR))):
                self.assertEqual([value for value in values if value in text], [])


if __name__ == "__main__":
    unittest.main()
