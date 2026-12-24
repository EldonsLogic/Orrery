"""INF-006: every dependency file is watched by Dependabot, and read by audit.yml unless it is a pyproject.toml
(open version ranges; the engine image scan reads what is installed). The lists went stale once."""
import re
import subprocess
import unittest
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
KINDS = (("pip", re.compile(r"requirements.*\.txt$|(?:^|/)pyproject\.toml$")), ("npm", re.compile(r"(?:^|/)pnpm-lock\.yaml$")))

# Other kinds that audit.yml does not read. When one is needed, extend the audit and KINDS first.
UNREAD = re.compile(r"(?:^|/)(?:[^/]*requirements[^/]*\.in|constraints[^/]*\.txt|Pipfile(?:\.lock)?|poetry\.lock|uv\.lock|pdm\.lock|setup\.(?:py|cfg)"
                    r"|package-lock\.json|npm-shrinkwrap\.json|yarn\.lock|bun\.lockb?|go\.mod|Cargo\.toml|Gemfile)$")


def folders(files, pattern):
    return {str(PurePosixPath("/", name).parent) for name in files if pattern.search(name)}


def tracked():
    return subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\0")


class DependencyFiles(unittest.TestCase):
    def test_no_dependency_file_of_a_kind_that_nothing_reads(self):
        self.assertEqual([name for name in tracked() if UNREAD.search(name)], [])

    def test_every_folder_with_a_dependency_file_is_watched(self):
        files = tracked()
        text = (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
        entries = re.findall(r"package-ecosystem: (\S+)\n\s+directory: (\S+)", text)
        self.assertEqual(len(entries), text.count("package-ecosystem:"))
        for kind, pattern in KINDS:
            with self.subTest(kind=kind):
                self.assertEqual({folder for ecosystem, folder in entries if ecosystem == kind}, folders(files, pattern))


if __name__ == "__main__":
    unittest.main()
