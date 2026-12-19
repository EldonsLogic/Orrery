"""Exercise HRMS source integrity during a real local image build."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


@unittest.skipUnless(
    os.environ.get("BENCH_BUILD_INTEGRATION") == "1",
    "set BENCH_BUILD_INTEGRATION=1 to run the networked image-build check",
)
class HRMSBuildPinTests(unittest.TestCase):
    """A build with a mismatched base image or source commit must stop."""

    def test_base_image_that_is_not_the_manifest_value_fails_the_build(self):
        """ERP-040: the same image under another spelling is still refused, by the first build step."""
        docker_dir = Path(__file__).resolve().parents[1]
        manifest = json.loads((docker_dir / "engine-pins.json").read_text(encoding="utf-8"))
        base = "docker.io/" + manifest["services"]["engine"]["build"]["args"]["ENGINE_BASE_IMAGE"]
        result = subprocess.run(
            ["docker", "buildx", "build", "--progress=plain", "--output=type=cacheonly",
             "--build-arg", f"ENGINE_BASE_IMAGE={base}", str(docker_dir)],
            capture_output=True, text=True, timeout=600, check=False,
        )
        self.assertNotEqual(result.returncode, 0, "a base image that is not the manifest value was accepted")
        self.assertIn("is not the digest pinned in engine-pins.json", result.stdout + result.stderr)

    def test_mismatched_hrms_commit_fails_the_build(self):
        """Reject a changed tag or incorrectly specified source commit."""
        docker_dir = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(prefix="bench-hrms-pin-") as context:
            for name in ("Dockerfile", ".dockerignore", "entrypoint.sh"):
                shutil.copy(docker_dir / name, context)
            manifest = json.loads((docker_dir / "engine-pins.json").read_text(encoding="utf-8"))
            manifest["x-pins"]["apps"]["hrms"]["commit"] = "0" * 40
            (Path(context) / "engine-pins.json").write_text(json.dumps(manifest), encoding="utf-8")
            result = subprocess.run(
                ["docker", "buildx", "build", "--progress=plain", "--output=type=cacheonly",
                 "--build-arg", "ENGINE_BASE_IMAGE=" + manifest["services"]["engine"]["build"]["args"]["ENGINE_BASE_IMAGE"],
                 context],
                capture_output=True,
                text=True,
                timeout=600,
                check=False,
            )
        self.assertNotEqual(result.returncode, 0, "a mismatched HRMS commit was accepted")
        self.assertIn(
            "HRMS commit mismatch", result.stdout + result.stderr,
            "the build failed for a reason other than source integrity",
        )


if __name__ == "__main__":
    unittest.main()
