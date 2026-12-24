"""INF-006: Dependabot has an entry for every folder that holds a dependency file. The lists went stale once."""
import re
import subprocess
import unittest
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
KINDS = (("pip", re.compile(r"(?:^|/)(?:requirements[^/]*\.txt|pyproject\.toml)$")), ("npm", re.compile(r"(?:^|/)pnpm-lock\.yaml$")))


def folders(files, pattern):
    return {str(PurePosixPath("/", name).parent) for name in files if pattern.search(name)}


class Dependabot(unittest.TestCase):
    def test_every_folder_with_a_dependency_file_is_watched(self):
        files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
        text = (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
        entries = re.findall(r"package-ecosystem: (\S+)\n\s+directory: (\S+)", text)
        self.assertEqual(len(entries), text.count("package-ecosystem:"))
        for kind, pattern in KINDS:
            with self.subTest(kind=kind):
                self.assertEqual({folder for ecosystem, folder in entries if ecosystem == kind}, folders(files, pattern))


if __name__ == "__main__":
    unittest.main()
