"""INF-006: the secret scan sees compound names, JSON keys, bare values in config files, URL passwords and PR commits."""
import hashlib
import importlib.util
import io
import subprocess
import tempfile
import time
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
                     f'"DB_PASSWORD" => "{V}"', f'aws.secret-access-key = "{V}"', f'PASSWORD_VALUE = b"{V}"',
                     f'DB_PASS = "{V}"', f'"pass": "{V}"', f'credentials = "{V}"',
                     f'SECRET_KEY_BASE = "{V}"', f'DB_PASSWORD_PROD = "{V}"', f'DB_PASSWORD_2 = "{V}"',
                     f'DB_PASSWORD: str = "{V}"', f'token: Optional[str] = "{V}"', f'const apiToken: string = "{V}"'):
            with self.subTest(line=line.replace(V, "...")):
                self.assertTrue(labels(line))

    def test_the_rule_from_before_still_holds(self):
        for name in ("password", "passwd", "pwd", "secret", "api_key", "api-key", "token"):
            with self.subTest(name=name):
                self.assertEqual(labels(f'{name} = "{WORDS}"'), ["password assignment"])

    def test_words_and_code_are_not_secrets(self):
        for line in ("credentials: 'same-origin'", '"password": "Password"', 'ADMIN_PASSWORD="synthetic-root-pw"',
                     'token = load_token(path)', 'DB_PASSWORD="${DB_PASSWORD:?set it}"', 'DB_PASSWORD="$(cat file)"',
                     f'DB_PASSWORD="changeme-{V}"', 'max_tokens = "4096-per-call"', 'token_count = "12345678a"',
                     'bypass = "x86compatible"', 'f(kind="a", token=token2value)', '"?token={token1value}"'):
            with self.subTest(line=line):
                self.assertEqual(labels(line), [])

    def test_a_placeholder_word_in_the_name_does_not_hide_the_value(self):
        self.assertTrue(labels(f'TEST_DB_PASSWORD = "{V}"'))


    def test_a_default_value_is_seen(self):
        for line in (f'os.getenv("DB_PASSWORD", "{V}")', f'os.environ.get("API_KEY", "{V}")',
                     f"os.environ.setdefault('DB_PASSWORD', '{V}')", f"password: ${{DB_PASSWORD:-{V}}}",
                     f"${{DB_PASSWORD={V}}}", f'process.env.JWT_SECRET ?? "{V}"', f"process.env.JWT_SECRET || '{V}'"):
            with self.subTest(line=line.replace(V, "...")):
                self.assertTrue(labels(line, "a.yml"))
        for line in ('os.getenv("DB_PASSWORD", "changeme-1a")', "${DB_PASSWORD:-}", "${DB_PASSWORD:?set it 1a}",
                     'process.env.JWT_SECRET ?? ""', 'os.getenv("REGION", "me-central2")'):
            with self.subTest(line=line):
                self.assertEqual(labels(line, "a.yml"), [])

    def test_a_value_inside_a_longer_text_is_seen(self):
        for line in (f'url = "https://h/x?token={V}"', f'q = "api_key={V}&x=1"', f'dsn = "Server=x;Password={V};Port=1"',
                     f"curl https://h/x?token={V} -H y", f"see https://h/x?token={V}", f"fetch(`https://h/x?token={V}`)",
                     f"(https://h/x?api_key={V})", f"<https://h/x?a=1&token={V}>"):
            with self.subTest(line=line.replace(V, "...")):
                self.assertTrue(labels(line))

    def test_a_sign_inside_the_value_does_not_cut_it(self):
        for sign in "),>]}`?:/@#!":
            for at in (1, 4, 7, 14):
                value = V[:at] + sign + V[at:]
                for line in (f'dsn = "Server=x;Password={value};Port=1"', f"see https://h/x?token={value} there"):
                    with self.subTest(sign=sign, at=at):
                        self.assertIn(value, [v for _, v in SCAN.findings("a.py", line)])

    def test_a_long_line_is_read_to_its_end_and_in_time(self):
        self.assertTrue(labels(" " * 25_000 + f'password = "{V}"'))
        self.assertTrue(labels("x" * 25_000 + f' DB_PASSWORD = "{V}"'))
        for line in ("password=" + "a" * 100_000, f"?token={V}" * 10_000 + "(", "-eyJaaaaaaaaaaaa" * 20_000):
            with self.subTest(line=line[:16]):  # each took from 14 seconds to minutes before its pattern was bounded
                start = time.monotonic()
                labels(line, "a.yml")
                self.assertLess(time.monotonic() - start, 5)


class Bare(unittest.TestCase):
    def test_bare_values_in_config_files_are_seen(self):
        for rel, line in ((".env.example", f"DB_PASSWORD={V}"), ("infra/a.yml", f"  password: {V}"),
                          ("infra/a.yaml", f"      - REDIS_PASSWORD={V}  # note"), ("x/run.sh", f"export API_KEY={V}"),
                          ("infra/Dockerfile", f"ENV TOKEN={V}"), ("a/b.ini", f"client_secret = {V}"),
                          ("docs/a.md", f"DB_PASSWORD={V}"), (".npmrc", f"//registry.example.com/:_authToken={V}"),
                          ("infra/a.yml", f"  password: {V}\r")):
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

    def test_each_provider_format_is_seen(self):
        body = "aB3" * 14
        for label, value in (("AWS access key", "AKIA" + "ABCDEFGH23456789"), ("GitHub token", "ghp_" + body),
                             ("GitHub token", "github_pat_" + body + body), ("Slack token", "xoxb-" + body),
                             ("Anthropic key", "sk-ant-" + body), ("OpenAI-style key", "sk-proj-" + body),
                             ("Google API key", "AIza" + body[:35]), ("Stripe live key", "sk_live_" + body),
                             ("signed token", f"eyJ{body}.eyJ{body}.{body}")):
            with self.subTest(label=label):
                self.assertIn(label, labels(f"see {value} here"))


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
        self.assertNotIn("new branch", out.getvalue())
        self.assertNotIn(V, out.getvalue())

    def test_the_example_settings_file_is_scanned_too(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(SCAN, "ROOT", Path(tmp)):
            (Path(tmp) / ".env.example").write_text(f"DB_PASSWORD={V}\n", encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(SCAN.main([]), 1)


    def test_a_file_that_is_not_clean_text_is_scanned_too(self):
        for data in (f"DB_PASSWORD={V}\n".encode() + b"\xff\n", f"DB_PASSWORD={V}\n".encode("utf-16"),
                     f"DB_PASSWORD={V}\n".encode("utf-8-sig")):
            with self.subTest(data=data[:4]), tempfile.TemporaryDirectory() as tmp, mock.patch.object(SCAN, "ROOT", Path(tmp)):
                (Path(tmp) / ".env").write_bytes(data)
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(SCAN.main([]), 1)

    def test_a_file_that_cannot_be_read_fails(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(SCAN, "ROOT", Path(tmp)), \
                mock.patch.object(Path, "read_bytes", side_effect=PermissionError("no")), redirect_stdout(io.StringIO()):
            (Path(tmp) / "a.py").write_text("x = 1\n", encoding="utf-8")
            self.assertEqual(SCAN.main([]), 2)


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
        self.assertIn("new branch", out)  # editing the line again cannot clear this check

    def test_a_file_cannot_hide_behind_a_faked_header(self):
        head = self.commit("a.py", f'++ b/docs/brand/x.py\nDB_PASSWORD = "{V}"\n')
        self.assertEqual(self.scan(self.base, head)[0], 1)

    def test_odd_bytes_in_a_name_do_not_make_it_a_skipped_path(self):
        Path(self.dir, "blob").write_text(f'DB_PASSWORD = "{V}"\n', encoding="utf-8")
        blob = self.git("hash-object", "-w", "blob")
        names = ("docs\ufeff/brand/x.py".encode(), b"d\xffocs/brand/y.py", b"no\xffde_modules/z.py")
        for name in names:
            self.git("update-index", "--add", "--cacheinfo", b"100644," + blob.encode() + b"," + name)
        self.git("commit", "-qm", "c")
        code, out = self.scan(self.base, self.git("rev-parse", "HEAD"))
        self.assertEqual((code, out.count("possible")), (1, len(names)))

    def test_a_quote_in_a_file_name_does_not_switch_off_the_settings_rule(self):
        self.assertEqual(self.scan(self.base, self.commit('a"b.env', f"DB_PASSWORD={V}\n"))[0], 1)

    def test_a_value_added_only_while_resolving_a_merge_is_seen(self):
        main = self.git("branch", "--show-current")
        self.git("switch", "-qc", "side")
        self.commit("a.py", "x = 'side'\n")
        self.git("switch", "-q", main)
        self.commit("a.py", "x = 'main'\n")
        with self.assertRaises(subprocess.CalledProcessError):
            self.git("merge", "-q", "side")
        merge = self.commit("a.py", f'DB_PASSWORD = "{V}"\n')
        self.assertEqual(len(self.git("rev-list", "--parents", "-1", merge).split()), 3)
        code, out = self.scan(self.base, self.commit("a.py", "x = 2\n"))
        self.assertEqual((code, out.count("possible")), (1, 1))

    def test_a_file_that_is_not_read_is_named_once(self):
        self.commit("build/a.py", "x = 1\ny = 2\n")
        self.commit("docs/brand/b c.svg", "<svg/>\n")
        code, out = self.scan(self.base, self.commit("build/a.py", "x = 3\n"))
        self.assertEqual(code, 0)
        self.assertEqual([line for line in out.splitlines() if "not scanned" in line],
                         ["not scanned: build/a.py", "not scanned: docs/brand/b c.svg"])  # newest commit first

    def test_an_unknown_commit_fails(self):
        self.assertEqual(self.scan("0" * 40, self.base)[0], 2)

    def test_a_range_without_commits_fails(self):
        for base, head in (("", ""), ("HEAD", "HEAD"), (self.base, self.base)):
            with self.subTest(base=base, head=head):
                self.assertEqual(self.scan(base, head)[0], 2)

    def test_only_full_commit_ids_are_accepted(self):
        self.commit("b.py", "y = 1\n")
        self.assertEqual(self.scan(self.base, "HEAD")[0], 2)

    def test_a_pull_request_cannot_mark_its_files_as_binary(self):
        self.commit(".gitattributes", "* -diff\n*.py binary\n")
        self.assertEqual(self.scan(self.base, self.commit("a.py", f'DB_PASSWORD = "{V}"\n'))[0], 1)

    def test_a_zero_byte_a_space_or_a_rename_does_not_hide_a_file(self):
        head = self.commit("my settings.env", f"\0\nDB_PASSWORD={V}\n")
        self.assertEqual(self.scan(self.base, head)[0], 1)
        self.git("mv", "my settings.env", "b c.env")
        self.assertEqual(self.scan(head, self.commit("a.py", "x = 3\n"))[0], 1)

    def test_clean_commits_pass(self):
        code, out = self.scan(self.base, self.commit("b.py", "y = 1\n"))
        self.assertEqual((code, out.strip()), (0, "secret scan: 0 hit(s) in 1 commit(s)"))


if __name__ == "__main__":
    unittest.main()
