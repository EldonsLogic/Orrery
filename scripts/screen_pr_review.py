#!/usr/bin/env python3
"""QA-025: automated first-pass review for screen-only PRs (ADR-0076 item 22).

The only result that matters is `tier1=ok|no`, written to the step summary and to
$GITHUB_OUTPUT. `tier1=ok` only when the PR is eligible and EVERY deterministic check passed
for the PR's head commit:
  1. Every changed path is on the positive screen allow-list, misses the substring deny list,
     is a plain added, modified or deleted text file (no rename, binary, symlink or submodule).
  2. No added line hits a content deny (server code, env, cookies, network, raw HTML) and no
     removed line drops auth, session, role or redirect logic.
  3. The i18n and token checks find nothing (heuristics, never proof a PR is clean).
  4. The diff is not over MAX_DIFF characters (an oversize diff blocks).
Anything else is `tier1=no`. There is no model review: the gate rests on these checks only.
Not screen-only: summary, exit 0 (the PR stays Tier 2). Screen-only but not ok: exit 1.
A crash or missing result is tier1=no. A green check alone never makes a PR Tier 1; only
`tier1=ok` on the head commit does. The workflow runs this file from the BASE commit, never PR code.
No secret, key or network call is used.
Usage: python3 -I screen_pr_review.py --base <sha> --head <sha> [--repo-dir DIR] [--summary FILE]
"""
import argparse
import os
import re
import subprocess
import sys
import unicodedata

MAX_DIFF = 60000

# --- 1. paths -------------------------------------------------------------------------
# Positive allow-list: web/app only, one named folder per module screen row (WEB-031..035), and
# only .tsx and .css in them (a .ts file is logic, not a screen). Adding a folder is a change to
# this file, reviewed as Tier 3 (it widens the gate). The staff console, factory, records, chat,
# shell, auth, login and settings folders and the marketing site are not listed: they stay Tier 2.
SCREEN_FOLDERS = "crm|projects|manufacturing|marketing|inbox"
_SEG = r"[A-Za-z0-9_.()\[\]@-]+"  # ASCII only: no homoglyphs, no spaces
ALLOW = re.compile(
    r"^web/app/("
    rf"src/components/({SCREEN_FOLDERS})/({_SEG}/)*{_SEG}\.(tsx|css)"
    rf"|src/app/\(app\)/({SCREEN_FOLDERS})/({_SEG}/)*(page|loading|error|not-found)\.tsx"
    r"|src/ui/[A-Za-z0-9_.-]+\.(tsx|css)"
    r"|src/styles/[A-Za-z0-9_.-]+\.css"
    r"|messages/(ar|en)\.json"
    r")$"
)
NEW_LOG = re.compile(r"^docs/log/[A-Za-z0-9._-]+\.md$")
# Case-insensitive substring deny, on the whole path (ADR-0076 item 22: no auth, tenancy,
# contracts, money, connectors or server code).
DENY_SUBSTR = (
    "auth", "session", "tenant", "guard", "proxy", "instrumentation", "middleware", "login",
    "password", "staff", "secret", "credential", "server", "contract", "billing", "payment",
    "invoice", "ledger", "connector", "gateway", "payroll", "grant", "permission", "/shell/",
    "generated", "console", "audit", "provider", "factory", "approv", "confirm", "export", "import",
    "tenancy", "rbac", "csrf", "oidc", "jwt",
)
# Short words that would hit innocent names as substrings: whole path segments only.
DENY_SEGMENT = re.compile(
    r"(^|/)(api|access|roles?|money|vat|wps|zatca|tax|actions?|route|env|config|sso)(/|\.|$)|\.env", re.I)
# Matched per added line; bare identifiers (not just calls) so `const f = fetch` or a call split over
# lines is still caught. A blacklist can never be complete: it narrows what reaches Tier 1.
# A string literal that opens with a scheme or `//` loads or links off-origin (img, link, video, a,
# srcSet, poster). Opening quotes only, so `'x' // comment` is not hit.
EXTERNAL_URL = ("external-url", re.compile(
    r"""(?:^|[=(\[{,:?+|&]|\breturn\b)\s*['"`]\s*(?:(?:[a-z][a-z0-9+.-]*:)?//|(?:javascript|data|blob|vbscript):)""", re.I))
CONTENT_DENY = [
    ("use-server", re.compile(r"""['"]use server['"]""")),
    ("server-module", re.compile(
        r"""['"](server-only|next/headers|next/server|(node:)?(child_process|fs|fs/promises|net|tls|dgram|http|https|"""
        r"""os|vm|worker_threads|cluster|process))['"]|['"]node:""")),
    ("dynamic-import", re.compile(r"\bimport\s*\(|\brequire\s*\(")),
    ("process-env", re.compile(r"\bprocess\b|\bimport\.meta\.env\b|\bglobalThis\b")),
    ("cookies", re.compile(r"\bcookies\b|document\s*\.\s*cookie")),
    ("network", re.compile(r"\bfetch\b|\bXMLHttpRequest\b|\bWebSocket\b|\bsendBeacon\b|\bEventSource\b|"
                           r"\bserviceWorker\b|\bnew\s+Image\b|<\s*(form|script|iframe|object|embed)\b", re.I)),
    ("raw-html", re.compile(r"dangerouslySetInnerHTML|\binnerHTML\b|\bouterHTML\b")),
    ("eval", re.compile(r"\beval\b|\bFunction\s*\(")),
    ("css-remote", re.compile(r"@import\b|\burl\s*\(\s*['\"]?\s*(https?:|//|\\\\)", re.I)),
    ("browser-state", re.compile(
        r"localStorage|sessionStorage|indexedDB|\b(window|document|self|top|parent)\s*\??\.\s*location\b|"
        r"""\blocation\s*\.\s*(href|assign|replace)\b|\{[^}]*\blocation\b[^}]*\}\s*=\s*(window|document|self|top|parent)\b|"""
        r"""\b(window|document|self|top|parent|globalThis)\s*(\?\.)?\s*\[\s*['"]location['"]\s*\]|window\.open|postMessage|\bnavigator\b|\bopener\b""")),
    EXTERNAL_URL,
]
# Message bundles are data, not code: code words ("location", "process", "cookies") are ordinary
# copy there, so only the external-URL rule applies to them.
MESSAGES = re.compile(r"^web/app/messages/(ar|en)\.json$")
# "On fixtures" is a heuristic: an added import whose specifier names a sensitive area blocks.
IMPORT_SPEC = re.compile(r"""(?:\bfrom|\bimport)\s*['"]([^'"]+)['"]""")


def sensitive_import(text):
    # every import on the line counts, not just the first
    return any(any(w in m.group(1).lower() for w in DENY_SUBSTR) or bool(DENY_SEGMENT.search(m.group(1)))
               for m in IMPORT_SPEC.finditer(text))

# A removed line that mentions access control or routing changes behaviour a screen PR must not touch.
REMOVED_DENY = re.compile(
    r"auth|session|tenant|role(?!\s*=)|permission|guard|login|logout|redirect|notfound|cookie|audit|grant|approv|"
    r"\bheaders\s*\(|middleware|allowed|forbidden|unauthori[sz]ed|\bcan(Edit|View|Access|Manage|Delete)", re.I)


def classify(entries):
    """entries: list of (status, old_mode, new_mode, path). Return (screen_only, reasons)."""
    reasons = []
    for status, old_mode, new_mode, p in entries:
        low = p.lower()
        if any(ord(c) < 32 for c in p):
            reasons.append(f"{p!r}: control character in path")
        elif low.startswith(".github/"):
            reasons.append(f"{p}: workflow or CI change; always Tier 3, never Tier 1")
        elif status not in ("A", "M", "D"):
            reasons.append(f"{p}: change type {status} (rename, copy or type change) is not screen-only")
        elif {old_mode, new_mode} - {"000000", "100644"}:
            reasons.append(f"{p}: file mode {old_mode}->{new_mode} (symlink, submodule or executable)")
        elif status == "A" and NEW_LOG.match(p):
            continue  # the session log every PR must add (AGENTS.md); not code
        elif not ALLOW.match(p):
            reasons.append(f"{p}: outside the screen allow-list")
        elif any(w in low for w in DENY_SUBSTR) or DENY_SEGMENT.search(p):
            reasons.append(f"{p}: sensitive path (auth, session, tenancy, contracts, money, connectors or server code)")
    if not entries:
        reasons.append("empty change")
    elif not any(ALLOW.match(p) for _s, _o, _n, p in entries):
        reasons.append("no screen file changed")
    return (not reasons, reasons)


def check_content(files):
    out = []
    for f, n, t in iter_added(files):
        if f.startswith("docs/log/"):
            continue
        for rid, rx in ([EXTERNAL_URL] if MESSAGES.match(f) else CONTENT_DENY):
            if rx.search(t):
                out.append(finding(f, n, f"content-{rid}", "server, env, network or raw-HTML code is not screen-only; stays Tier 2"))
        if not MESSAGES.match(f) and sensitive_import(t):
            out.append(finding(f, n, "content-sensitive-import", "imports auth, tenancy, console or server code; not a screen on fixtures; stays Tier 2"))
    return out


def check_removed(removed):
    """removed: {path: [(old_line_no, text)]}. Removing access or routing logic is never screen-only."""
    return [finding(f, n, "removed-access-logic", "removes auth, session, role or redirect logic; stays Tier 2")
            for f, lines in removed.items() if not f.startswith("docs/log/")
            for n, t in lines if REMOVED_DENY.search(t)]


# --- diff parsing ---------------------------------------------------------------------
def parse_raw(z):
    """Parse `git diff --raw -z --no-renames`: ':old new osha nsha S\\0path\\0'."""
    parts, out, i = z.split("\0"), [], 0
    while i + 1 < len(parts) and parts[i].startswith(":"):
        meta = parts[i][1:].split()
        out.append((meta[4][:1], meta[0], meta[1], parts[i + 1]))
        i += 2
    return out


def binary_paths(z):
    """Paths that `git diff --numstat -z` reports as binary ('-\\t-\\tpath')."""
    return [rec.split("\t", 2)[2] for rec in z.split("\0") if rec.startswith("-\t-\t")]


HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def parse_hunks(diff, removed=None):
    """Return hunks [(start_line, [added lines in order with line numbers])] of one file's -U0 diff.
    Tracks hunk state: inside a hunk the old/new line counts decide which lines are content, so a
    content line starting with '++', '+++' or '---' is never read as a header. When `removed` is a
    list, removed lines are appended to it as (old_line_no, text)."""
    hunks, old_left, new_left, cur, n, o = [], 0, 0, None, 0, 0
    for raw in diff.split("\n"):
        if old_left > 0 or new_left > 0:
            tag, text = raw[:1], raw[1:]
            if tag == "+":
                n += 1
                new_left -= 1
                cur.append((n, text))
            elif tag == "-":
                o += 1
                old_left -= 1
                if removed is not None:
                    removed.append((o, text))
            elif tag == " ":
                n += 1
                o += 1
                old_left -= 1
                new_left -= 1
            elif tag == "\\":
                continue
            continue
        m = HUNK.match(raw)
        if m:
            old_left = int(m.group(2) if m.group(2) is not None else 1)
            new_left = int(m.group(4) if m.group(4) is not None else 1)
            n = int(m.group(3)) - 1 if new_left else int(m.group(3))
            o = int(m.group(1)) - 1 if old_left else int(m.group(1))
            cur = []
            hunks.append(cur)
    return hunks


def iter_added(files):
    """files: {path: [hunk]}. Yield (file, line_no, text) for every added line."""
    for f, hunks in files.items():
        for h in hunks:
            for n, t in h:
                yield f, n, t


def finding(f, n, rule, msg, blocking=True):
    return {"file": f, "line": n, "rule": rule, "msg": msg, "blocking": blocking}


# --- 3. token check (same colour and font rules as web/scripts/check-tokens-only.mjs) ------
# Exempt only the exact generated token copies that check-tokens-only.mjs also exempts.
EXEMPT_TOKENS = re.compile(r"^web/(app|marketing)/src/styles/tokens(\.proposed)?\.generated\.css$")
TOKEN_RULES = [
    ("colour-hex", re.compile(r"#[0-9a-fA-F]{3,8}\b"), "hex colour literal; use a var(--color-*) token"),
    ("colour-fn", re.compile(r"\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\(", re.I), "colour function literal; use a var(--color-*) token"),
    ("font-family", re.compile(r"font-family\s*:(?!\s*var\()", re.I), "font-family literal; use var(--font-*)"),
    ("font-family-js", re.compile(r"\bfontFamily\s*:(?!\s*['\"`]?var\()"), "fontFamily literal; use var(--font-*)"),
]
CODE_OR_CSS = re.compile(r"\.(css|ts|tsx)$")


def check_tokens(files):
    out = []
    for f, n, t in iter_added(files):
        if not CODE_OR_CSS.search(f) or EXEMPT_TOKENS.match(f):
            continue
        for rid, rx, msg in TOKEN_RULES:
            if rx.search(t):
                out.append(finding(f, n, rid, msg))
    return out


# --- 2. i18n check ----------------------------------------------------------------------
# A heuristic, never proof a PR is clean: it misses strings built in code and plain string
# literals passed as props. JSX text is matched over each joined added hunk, so text that spans
# lines is caught too.
JSX_TEXT = re.compile(r">\s*([^<>{}=;&|()]*[A-Za-z؀-ۿ]{2,}[^<>{}=;&|()]*?)\s*<")
ATTR = re.compile(r"\b(aria-label|placeholder|title|alt|label)\s*=\s*\"([^\"{}]*[A-Za-z؀-ۿ]{2,}[^\"{}]*)\"")
ARABIC_LITERAL = re.compile(r"['\"`][^'\"`]*[؀-ۿ][^'\"`]*['\"`]")
TEST_FILE = re.compile(r"\.test\.[tj]sx?$")
SKIP_LINE = ("//", "*", "/*", "import ", "export type", "type ")


def check_i18n(files):
    out = []
    for f, hunks in files.items():
        if not f.endswith(".tsx") or TEST_FILE.search(f):
            continue
        for h in hunks:
            kept = [(n, t) for n, t in h if not t.strip().startswith(SKIP_LINE)]
            hit_lines = {n for n, t in kept if ATTR.search(t) or ARABIC_LITERAL.search(t)}
            joined, starts, pos = "", [], 0
            for n, t in kept:
                starts.append((pos, n))
                joined += t + "\n"
                pos = len(joined)
            for m in JSX_TEXT.finditer(joined):
                hit_lines.add(max((n for p, n in starts if p <= m.start(1)), default=kept[0][0] if kept else 0))
            for n in sorted(hit_lines):
                out.append(finding(f, n, "i18n-literal", "hard-coded user-facing string; use the i18n messages (ar and en)"))
    return out


# --- driver -------------------------------------------------------------------------------
def clean(value):
    """Make any text safe for stdout and the summary: one line, no workflow commands, no markup."""
    s = "".join(c for c in str(value) if unicodedata.category(c) not in ("Cf", "Cc") or c in "\t\n")
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"(?i)\b(h)tt(ps?):", r"\1xx\2:", s).replace("www.", "www[.]")  # no auto-links
    s = s.replace("::", ": :").replace("`", "").replace("<", "&lt;").replace(">", "&gt;")
    return s.replace("[", "\\[").replace("]", "\\]")


def render(eligible, reasons, findings, tier1, head):
    lines = ["## QA-025 first-pass review", "", f"**tier1={tier1}** for head `{clean(head)}`", ""]
    if not eligible:
        lines += ["Not screen-only, so this PR stays Tier 2 (ADR-0076 item 22):", *[f"- {clean(r)}" for r in reasons]]
        return "\n".join(lines)
    blocking = [f for f in findings if f["blocking"]]
    lines.append(f"Screen-only: yes. Blocking findings: {len(blocking)}. Notes: {len(findings) - len(blocking)}.")
    for f in findings:
        lines.append(f"- {'BLOCKING' if f['blocking'] else 'note'} {clean(f['file'])}:{f['line']} "
                     f"[{clean(f['rule'])}] {clean(f['msg'])}")
    return "\n".join(lines)


def git(args, cwd):
    out = subprocess.run(["git", "-c", "core.quotePath=false", *args], cwd=cwd, capture_output=True, check=True).stdout
    return out.decode("utf-8", errors="replace")


DIFF_OPTS = ["--no-renames", "--no-ext-diff", "--no-textconv"]


def review(a):
    """Return (eligible, reasons, findings, tier1). tier1 is "ok" only when no finding blocks."""
    rng = f"{a.base}...{a.head}"
    entries = parse_raw(git(["diff", "--raw", "-z", *DIFF_OPTS, rng], a.repo_dir))
    eligible, reasons = classify(entries)
    if not eligible:
        return False, reasons, [], "no"
    findings = [finding(p, 0, "binary", "binary file; cannot be reviewed")
                for p in binary_paths(git(["diff", "--numstat", "-z", *DIFF_OPTS, rng], a.repo_dir))]
    files, removed, diff = {}, {}, ""
    for _, _, _, p in entries:
        d = git(["diff", "-U0", *DIFF_OPTS, rng, "--", f":(literal){p}"], a.repo_dir)
        removed[p] = []
        files[p] = parse_hunks(d, removed[p])
        diff += d
    findings += check_content(files) + check_removed(removed) + check_i18n(files) + check_tokens(files)
    if len(diff) > MAX_DIFF:
        findings.append(finding("-", 0, "diff-too-large", "diff too large for first-pass review; stays Tier 2"))
    ok = not any(f["blocking"] for f in findings)
    return True, reasons, findings, "ok" if ok else "no"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--head", required=True)
    ap.add_argument("--repo-dir", default=".")
    ap.add_argument("--summary", default=os.environ.get("GITHUB_STEP_SUMMARY"))
    ap.add_argument("--output", default=os.environ.get("GITHUB_OUTPUT"))
    a = ap.parse_args(argv)
    try:
        eligible, reasons, findings, tier1 = review(a)
    except Exception as e:  # fail closed; do not echo details
        eligible, reasons, tier1 = True, [], "no"
        findings = [finding("-", 0, "internal", f"first-pass review crashed ({type(e).__name__}); treat as blocking")]
    text = render(eligible, reasons, findings, tier1, a.head)
    print(text)
    if a.summary:
        with open(a.summary, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    if a.output:
        with open(a.output, "a", encoding="utf-8") as fh:
            sha = a.head if re.fullmatch(r"[0-9a-f]{7,64}", a.head) else "unknown"
            fh.write(f"tier1={tier1}\ntier1_sha={sha}\n")
    if tier1 == "ok":
        return 0
    return 1 if eligible else 0


if __name__ == "__main__":
    sys.exit(main())
