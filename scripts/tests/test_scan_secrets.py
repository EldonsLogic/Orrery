"""INF-006: the secret scan sees compound names, JSON keys, bare values in config files, URL passwords and PR commits."""
import hashlib
import importlib.util
import io
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location("scan_secrets", ROOT / "scripts" / "scan_secrets.py")
SCAN = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(SCAN)

# Made up, and joined here so that this file does not trip the scan itself.
V = "Zx9k" + "Q2mV7pLw4Rt"
WORDS = "correct" + "horsebattery"


def labels(line, rel="services/x/app.py"):
    return [label for label, _ in SCAN.findings(rel, line)]


class Names(unittest.TestCase):
    def test_compound_names_and_json_keys_are_seen(self):
        for line in (f'JWT_SECRET = "{V}"', f"DB_PASSWORD='{V}'", f'client_secret: "{V}"', f'"password": "{V}"',
                     f'"dbPassword": "{V}",', f'SECRET_KEY = "{V}"', f'cfg["API_TOKEN"] = "{V}"', f'token := "{V}"',
                     f'"DB_PASSWORD" => "{V}"', f'aws.secret-access-key = "{V}"', f'PASSWORD_VALUE = b"{V}"'):
            with self.subTest(line=line.replace(V, "...")):
                self.assertTrue(labels(line))

    def test_the_rule_from_before_still_holds(self):
        for name in ("password", "passwd", "pwd", "secret", "api_key", "api-key", "token"):
            with self.subTest(name=name):
                self.assertEqual(labels(f'{name} = "{WORDS}"'), ["password assignment"])

    def test_words_and_code_are_not_secrets(self):
        for line in ("credentials: 'same-origin'", '"password": "Password"', 'ADMIN_PASSWORD="synthetic-root-pw"',
                     'token = load_token(path)', 'DB_PASSWORD="${DB_PASSWORD:?set it}"', 'DB_PASSWORD="$(cat file)"',
                     f'DB_PASSWORD="changeme-{V}"', 'max_tokens = "4096-per-call"', 'token_count = "12345678a"'):
            with self.subTest(line=line):
                self.assertEqual(labels(line), [])

    def test_a_placeholder_word_in_the_name_does_not_hide_the_value(self):
        self.assertTrue(labels(f'TEST_DB_PASSWORD = "{V}"'))


class Bare(unittest.TestCase):
    def test_bare_values_in_config_files_are_seen(self):
        for rel, line in ((".env.example", f"DB_PASSWORD={V}"), ("infra/a.yml", f"  password: {V}"),
                          ("infra/a.yaml", f"      - REDIS_PASSWORD={V}  # note"), ("x/run.sh", f"export API_KEY={V}"),
                          ("infra/Dockerfile", f"ENV TOKEN={V}"), ("a/b.ini", f"client_secret = {V}")):
            with self.subTest(rel=rel):
                self.assertTrue(labels(line, rel))

    def test_bare_values_in_code_and_references_are_not(self):
        self.assertEqual(labels(f"password={V}", "services/x/app.py"), [])
        for line in ("password: ${DB_PASSWORD}", "PASSWORD=$1", "token: ci_throwaway_not_a_secret",
                     "  secret: *anchor1x", "TOKEN=<your-token-1>"):
            with self.subTest(line=line):
                self.assertEqual(labels(line, "infra/a.yml"), [])


class Urls(unittest.TestCase):
    def test_a_password_inside_an_address_is_seen(self):
        self.assertTrue(labels(f"see postgres://app:{V}@db:5432/x"))
        for line in ("postgresql://user:changeme@localhost/x", "https://host:8443/a@b", "redis://:${PW}@redis:6379"):
            with self.subTest(line=line):
                self.assertEqual(labels(line), [])


class Providers(unittest.TestCase):
    def test_a_cloud_key_file_is_seen(self):
        self.assertTrue(labels('"private_key": "-----BEGIN ' + 'PRIVATE KEY-----\\nMIIE"', "a.json"))


class Allowed(unittest.TestCase):
    def test_an_allowed_value_is_bound_to_its_file_and_value(self):
        digest = hashlib.sha256(V.encode()).hexdigest()[:16]
        with mock.patch.object(SCAN, "ALLOWED", {("a/fixture.py", digest)}):
            self.assertEqual(labels(f'DB_PASSWORD = "{V}"', "a/fixture.py"), [])
            self.assertTrue(labels(f'DB_PASSWORD = "{V}x"', "a/fixture.py"))
            self.assertTrue(labels(f'DB_PASSWORD = "{V}"', "a/other.py"))

    def test_every_allowed_entry_is_still_needed(self):
        for rel, digest in SCAN.ALLOWED:
            with self.subTest(rel=rel, digest=digest), mock.patch.object(SCAN, "ALLOWED", set()):
                text = (ROOT / rel).read_text(encoding="utf-8")
                found = {SCAN.digest(v) for line in text.splitlines() for _, v in SCAN.findings(rel, line)}
                self.assertIn(digest, found)


class Tree(unittest.TestCase):
    def test_the_value_is_never_printed(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(SCAN, "ROOT", Path(tmp)):
            (Path(tmp) / "a.py").write_text(f'x = 1\nDB_PASSWORD = "{V}"\n', encoding="utf-8")
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(SCAN.main([]), 1)
        self.assertIn("a.py:2", out.getvalue())
        self.assertNotIn(V, out.getvalue())

    def test_the_example_settings_file_is_scanned_too(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(SCAN, "ROOT", Path(tmp)):
            (Path(tmp) / ".env.example").write_text(f"DB_PASSWORD={V}\n", encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(SCAN.main([]), 1)


class Commits(unittest.TestCase):
    def git(self, *args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@users.noreply.github.com", *args],
                              cwd=self.dir, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, name, text):
        path = Path(self.dir, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-qm", "c")
        return self.git("rev-parse", "HEAD")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.git("init", "-q")
        self.base = self.commit("a.py", "x = 1\n")

    def scan(self, base, head):
        out = io.StringIO()
        with mock.patch.object(SCAN, "ROOT", Path(self.dir)), redirect_stdout(out):
            code = SCAN.main(["--commits", base, head])
        return code, out.getvalue()

    def test_a_secret_added_and_removed_again_is_seen(self):
        leak = self.commit("a.py", f'DB_PASSWORD = "{V}"\n')
        head = self.commit("a.py", "x = 2\n")
        code, out = self.scan(self.base, head)
        self.assertEqual(code, 1)
        self.assertIn(f"{leak[:9]} a.py", out)
        self.assertNotIn(V, out)
        self.assertEqual(self.scan(leak, head)[0], 0)  # a removed line is not a new leak

    def test_a_file_cannot_hide_behind_a_faked_header(self):
        head = self.commit("a.py", f'++ b/docs/brand/x.py\nDB_PASSWORD = "{V}"\n')
        self.assertEqual(self.scan(self.base, head)[0], 1)

    def test_an_unknown_commit_fails(self):
        self.assertNotEqual(self.scan("0" * 40, "HEAD")[0], 0)

    def test_clean_commits_pass(self):
        self.assertEqual(self.scan(self.base, self.commit("b.py", "y = 1\n"))[0], 0)


if __name__ == "__main__":
    unittest.main()
