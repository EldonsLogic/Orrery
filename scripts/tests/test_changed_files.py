"""INF-006: a moved file counts at its old path too, in every check that lists what a pull request changed."""
import contextlib
import io
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import check_lanes  # noqa: E402


class ChangedFiles(unittest.TestCase):
    def test_moving_a_file_out_of_the_other_lane_is_an_edit_there(self):
        with tempfile.TemporaryDirectory() as temp:
            def git(*args):
                return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=temp,
                                      text=True, capture_output=True, check=True).stdout.strip()
            old, new = Path(temp, "web/app/x.ts"), Path(temp, "infra/x.ts")
            old.parent.mkdir(parents=True)
            new.parent.mkdir()
            old.write_text("export const x = 1;\n" * 20)
            git("init", "-q")
            git("config", "diff.renames", "true")  # git's default, whatever this machine is set to
            git("add", "-A")
            git("commit", "-q", "-m", "one")
            base = git("rev-parse", "HEAD")
            git("mv", str(old), str(new))
            git("commit", "-q", "-m", "two")
            out = io.StringIO()
            with mock.patch.object(check_lanes, "ROOT", Path(temp)), contextlib.redirect_stdout(out), \
                    mock.patch.object(sys, "argv", ["check_lanes.py", "--base", base, "--actor", "partner"]):
                self.assertEqual(check_lanes.main(), 1, out.getvalue())
            self.assertIn("web/app/x.ts", out.getvalue())

    def test_no_check_lists_changed_files_with_moves_hidden(self):
        """The lists of added files (--diff-filter=A) stay as they are: there a renamed log must not count as a new one."""
        files = [*(ROOT / ".github/workflows").glob("*.yml"), ROOT / "scripts/check_lanes.py", ROOT / "scripts/check_pr_trail.py"]
        lists = [(path.name, line.strip()) for path in files for line in path.read_text(encoding="utf-8").splitlines()
                 if re.search(r"""git(\("| )diff\b.*--(name-only|name-status|raw|numstat|stat|summary)\b""", line) and "--diff-filter=A" not in line]
        self.assertGreaterEqual(len(lists), 7)
        self.assertEqual([item for item in lists if "--no-renames" not in item[1]], [])


if __name__ == "__main__":
    unittest.main()
