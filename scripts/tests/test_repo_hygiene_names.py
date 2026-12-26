"""INF-006: a file name git writes in quotes is invisible to every check that lists files line by line."""
import contextlib
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_repo_hygiene  # noqa: E402


class FileNames(unittest.TestCase):
    def check(self, name):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp, name)
            path.parent.mkdir(parents=True)
            path.write_text("x\n")
            subprocess.run(["git", "init", "-q"], cwd=temp, check=True)
            subprocess.run(["git", "add", "-A"], cwd=temp, check=True)
            out = io.StringIO()
            with mock.patch.object(check_repo_hygiene, "ROOT", temp), contextlib.redirect_stdout(out):
                return check_repo_hygiene.main(), out.getvalue()

    def test_names_git_would_quote_are_refused(self):
        for name in ("web/app/é.ts", "web/app/فاتورة.ts", 'web/app/a"b.ts', "web/app/a\\b.ts", "web/app/a\tb.ts", "web/app/a\nb.ts"):
            with self.subTest(name):
                code, out = self.check(name)
                self.assertEqual(code, 1, out)
                self.assertIn("plain ASCII", out)

    def test_ordinary_names_pass(self):
        for name in ("web/app/[id]/page.tsx", "web/app/(chat)/a b.ts", "web/app/it's-$5.ts"):
            with self.subTest(name):
                code, out = self.check(name)
                self.assertEqual(code, 0, out)


if __name__ == "__main__":
    unittest.main()
