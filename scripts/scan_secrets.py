#!/usr/bin/env python3
"""Regex secret scan over the working tree, or with --commits BASE HEAD over the lines those commits add.

Exit 1 on any hit, 2 when it cannot scan. It prints where a hit is, never the value."""
import argparse
import hashlib
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build"}
SKIP_PREFIXES = ("docs/brand/",)
SKIP_FILES = {"scripts/scan_secrets.py"}
BIN_EXT = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".pdf", ".woff", ".woff2", ".ttf", ".otf", ".zip", ".gz"}

PATTERNS = [
    ("private key", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY")),
    ("AWS access key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b|\bgithub_pat_[A-Za-z0-9_]{50,}\b")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b")),
    ("Anthropic key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}")),
    ("OpenAI-style key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{32,}")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("Stripe live key", re.compile(r"\b[sr]k_live_[A-Za-z0-9]{16,}")),
    ("signed token", re.compile(r"(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{20,}")),
    ("password assignment", re.compile(r"""(?i)\b(?:password|passwd|pwd|secret|api[_-]?key|token)\b\s*[:=]\s*["'][^"'\s$<{][^"'\s]{7,}["']""")),
]
PLACEHOLDER = re.compile(r"(?i)(example|placeholder|changeme|your[_-]|xxxx|dummy|test|sample|redacted|<)")

# INF-006: the last pattern above needs the bare word, so DB_PASSWORD, clientSecret, "password":, unquoted values and
# "?token=..." passed. These see them. Such names are common in code and tests, so the value must also look made by a machine or
# chosen as a password (LOOKS_REAL); a value of plain words under such a name still passes.
_NAME = (r"(?<![A-Za-z0-9])[A-Za-z0-9_.-]{0,64}?"
         r"(?:password|passwd|passphrase|(?<![A-Za-z])pass|pwd|credentials?|secret|api[_-]?key|access[_-]?key|private[_-]?key|token)(?:[_-]?(?:key|value))?"
         r"(?:[_-](?:base|prod|production|staging|dev|old|new|[0-9]{1,3}))*")
_TYPE = r"(?:\s*:\s*(?:string|str|bytes|Final(?:\[str\])?|Optional\[str\]|str \| None))?"
QUOTED = re.compile(rf"""(?i){_NAME}["']?\]?{_TYPE}\s*(?::=|=>|[:=])\s*[bru]{{0,2}}(["'])(?P<value>[^"'\s$<{{][^"'\s]{{7,}})\1""")
BARE = re.compile(rf"""(?i)^\s*(?:-\s+)?(?://[^\s=]{{1,200}}:)?(?:(?:export|env|arg|set)\s+)?{_NAME}\s*[:=]\s*(?P<value>[^\s"'$<{{(\[*&#][^\s"'#]{{7,}})\s*(?:#.*)?$""")
# The value may hold a bracket or a comma, so these may follow it but do not cut it. "?" must stay among them: it also starts a
# match, and without it a line of repeated "?token=" takes minutes.
INNER = re.compile(rf"""(?i)["'?&;]\s?{_NAME}=(?P<value>[^\s"'&;$<{{(\[*%\\][^\s"'&;<{{(\\]{{7,}})(?=["'?&;)>,}}`\]\\\s]|$)""")
DEFAULT = re.compile(rf"""(?i)(?:(?:getenv|environ\.get|environ\.setdefault|env\.get)\(\s*["']{_NAME}["']\s*,\s*["']|\$\{{{_NAME}:?[-=]"""
                     rf"""|process\.env\.{_NAME}\s*(?:\?\?|\|\|)\s*["'])(?P<value>[^"'\s$<{{}}]{{8,}})""")
URL = re.compile(r"""(?i)\b[a-z][a-z0-9+.-]{0,20}://[^\s/:@"'<>{}$]{0,64}:(?P<value>[^\s/@"'<>{}$]{6,})@""")
CONFIG = re.compile(r"(?i)(?:^|/)(?:\.env[^/]*|[^/]*\.(?:ya?ml|ini|cfg|conf|cnf|toml|properties|env|sh|bash|md)|Dockerfile[^/]*|\.npmrc|\.pypirc)$")
LOOKS_REAL = re.compile(r"[0-9].*[A-Za-z]|[A-Za-z].*[0-9]|[a-z][A-Z]|[!@#%^&*+=]")
HINTS = ("pass", "pwd", "secret", "credential", "key", "token", "://", "akia", "asia", "ghp_", "gho_", "ghu_", "ghs_", "ghr_",
         "github_pat_", "xox", "sk-", "aiza", "k_live_", "eyj")

# Made-up values in test files, each bound to its file and to the hash of its value: another value there is still a hit.
# Never add a real secret here: rotate it (SECURITY.md).
ALLOWED = {
    ("components/compliance/country_pack/tests/vectors/signed_record_vectors.json", "237549dafc2d0cf2"),
    ("components/compliance/country_pack/tests/vectors/signed_record_vectors.json", "d280e668682f978a"),
    ("components/compliance/country_pack/tests/vectors/signed_record_vectors.json", "f30854dba9e5b0d0"),
    ("infra/dev/docker/tests/test_ce_sec_005_real_bench_ci.py", "a0a546c73988eccd"),
    ("infra/dev/docker/tests/test_ce_sec_005_real_bench_ci.py", "be15cc6119dc9269"),
    ("infra/dev/docker/tests/test_engine_entrypoint.py", "ba8dbfd0344ae8a2"),
    ("infra/dev/docker/tests/test_erp_031_real_bench_valuation.py", "bfbccf6cbe21931e"),
    ("infra/dev/docker/tests/test_erp_031_real_bench_valuation.py", "3bb187ccf921e8df"),
    ("infra/dev/docker/tests/test_inf_015_redis_auth.py", "9a8dcd172976099a"),
    ("infra/dev/docker/tests/test_inf_015_redis_hardening.py", "10ab2e5f6d106b35"),
    ("services/operate/tests/search/test_search_service.py", "20d2fe5e369db54e"),
}


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()[:16]


def findings(rel, line):
    """(label, value) for each possible secret on one line of the file `rel`."""
    low = line.lower()
    if not any(hint in low for hint in HINTS):
        return []
    hits = []
    for label, rx in PATTERNS:
        m = rx.search(line)
        if m and not (label == "password assignment" and PLACEHOLDER.search(m.group(0))):
            hits.append((label, m.group(0)))
    if not hits:
        for label, rx in (("secret in a named value", QUOTED), ("secret in a named value", BARE),
                          ("secret inside a text", INNER), ("secret as a default", DEFAULT), ("password in an address", URL)):
            if rx is BARE and not CONFIG.search(rel):
                continue
            for m in rx.finditer(line):
                value = m.group("value")
                if PLACEHOLDER.search(value) or (rx is not URL and not LOOKS_REAL.search(value[:256])):
                    continue
                hits.append((label, value))
    return [(label, value) for label, value in hits if (rel, digest(value)) not in ALLOWED]


def skipped(rel):
    path = Path(rel)
    return bool(set(path.parts) & SKIP_DIRS) or rel in SKIP_FILES or rel.startswith(SKIP_PREFIXES) or path.suffix.lower() in BIN_EXT


def decode(data):
    """Never gives up on a file: drops bad bytes, byte-order marks and zero bytes, so UTF-16 reads as plain text too."""
    return data.decode("utf-8", "ignore").replace("\0", "").replace("\ufeff", "")


def tree_lines():
    for p in ROOT.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(ROOT).as_posix()
        if skipped(rel):
            continue
        try:
            text = decode(p.read_bytes())
        except FileNotFoundError:  # removed while the scan ran
            continue
        for n, line in enumerate(text.splitlines(), 1):
            yield f"{rel}:{n}", rel, line


def read_commits(base, head):
    """The added lines of every commit of base..head. --text: a PR's own .gitattributes must not hide a file as binary."""
    return subprocess.run(
        ["git", "-c", "core.quotePath=false", "log", "-p", "-U0", "--text", "--no-color", "--no-ext-diff", "--no-textconv",
         "--no-renames", "--diff-merges=remerge", "--src-prefix=a/", "--dst-prefix=b/", "--format=commit %H", f"{base}..{head}", "--"],
        cwd=ROOT, capture_output=True, check=True).stdout.split(b"\n")


def commit_lines(log):
    """A secret removed again by a later commit is still in the history, so each commit is read, not only the result."""
    commit = rel = ""
    unread = set()
    in_hunk = False  # an added line may itself look like a header
    for line in log:
        if line.startswith(b"commit "):
            commit, rel, in_hunk = line[7:16].decode(), "", False
        elif line.startswith(b"diff --git "):
            rel, in_hunk = "", False
        elif line.startswith(b"@@"):
            in_hunk = True
        elif not in_hunk and line.startswith(b"+++ b/"):
            rel = line[6:].decode("utf-8", "replace").rstrip("\t")  # not decode(): a dropped byte could make it a skipped path
        elif not in_hunk and line.startswith(b'+++ "b/'):  # git quotes a name that holds a quote or a control character
            rel = line[7:].decode("utf-8", "replace").rstrip('\t"')
        elif in_hunk and line.startswith(b"+") and rel not in unread:
            if skipped(rel):
                unread.add(rel)
                print(f"not scanned: {rel}")
            else:
                yield f"{commit} {rel}", rel, decode(line[1:])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--commits", nargs=2, metavar=("BASE", "HEAD"), help="scan the lines added by the commits of BASE..HEAD")
    args = ap.parse_args(argv)
    hits, scope = 0, ""
    try:
        lines = tree_lines()
        if args.commits:
            if not all(re.fullmatch(r"[0-9a-f]{40}", commit) for commit in args.commits):
                raise ValueError("BASE and HEAD must be full commit ids")
            log = read_commits(*args.commits)
            count = sum(line.startswith(b"commit ") for line in log)
            if not count:
                raise ValueError("there is no commit between BASE and HEAD")
            lines, scope = commit_lines(log), f" in {count} commit(s)"
        for where, rel, line in lines:
            for label, _ in findings(rel, line):
                print(f"{where}: possible {label}")
                hits += 1
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"secret scan: cannot scan: {decode(getattr(exc, 'stderr', None) or b'').strip() or exc}")
        return 2
    if hits and args.commits:
        print("The commit that added it stays in this pull request, so editing the line does not clear this check. "
              "A real secret: rotate it first (SECURITY.md). A made-up one: put a word such as example, dummy or test in the value, "
              "then open a new branch from main with the corrected files, and a new pull request.")
    elif hits:
        print("A real secret: rotate it first (SECURITY.md); removing the line does not take it out of the history. "
              "A made-up one: put a word such as example, dummy or test in the value.")
    print(f"secret scan: {hits} hit(s){scope}")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
