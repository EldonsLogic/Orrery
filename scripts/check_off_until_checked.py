#!/usr/bin/env python3
"""Off for real customers until checked (ADR-0164). A change to this file needs the own read of both founders.

In plain words, this check turns red when:
  1. the list docs/security/off-until-checked.md is missing, does not name all seven parts, names no switch and no
     "none" for a part, or names other switches or other checkers than this file;
  2. a switch of the list is on, and the list names no complete result for exactly that switch and version from every
     person who must check it;
  3. any switch is on, or any component is marked for real companies, while a part that has no switch (sign-in,
     separation of customers, secrets) has no result that names that switch and version;
  4. the list claims a result, and the file is not there or not complete;
  5. a switch cannot be found or read, is a link to somewhere else, is changed in a second place in the code, or the
     lock behind it lets more through than before;
  6. a file that sets up a server names it a test machine, or the code counts more servers as test machines than before,
     because the locks do not hold on a test machine; or product code sets a server variable under a name that is not
     written out, or loads code from a tests folder, because this check could not see what that does;
  7. ADR-0164, the list, this file, its tests, a file that could switch them off, a result or a workflow that runs this
     check changed, and no session log added by the same change has the line
     Founder read: <eldon|partner> (<what, such as: the page>, <where>, <YYYY-MM-DD>, text <12 characters>)
     It says in its brackets what that founder has read, and nothing more. The 12 characters stand for the exact text of
     all guarded files at that moment (this check prints them), so a later edit needs a new read.
     One line is not enough for the core of the rule (the list, this file, its tests, ADR-0164, off-until-checked.yml):
     that takes the lines of both founders. While ADR-0164 is not Accepted on main, every change takes both lines and
     the Accepted record.
It reads commits as git data and runs nothing from them. It cannot see a server, a setting changed by hand, code that is
written to go round a switch, or whether a line is true: the other side's review of the pull request is the control.

Usage:
  check_off_until_checked.py                             the last commit: points 1 to 6 (uncommitted files are not seen)
  check_off_until_checked.py --pr <commit> [--main <ref>]  a pull request as it would be on main: points 1 to 7
  check_off_until_checked.py --guard --base <commit> --head <commit>  what changed on main: point 7
"""
import argparse
import ast
import hashlib
import json
import re
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import PurePosixPath

LIST = "docs/security/off-until-checked.md"
SCRIPT = "scripts/check_off_until_checked.py"
TEST = "scripts/tests/test_check_off_until_checked.py"
RECORDS = "docs/security"
RULE = "docs/decisions/ADR-0164-risky-changes-off-until-an-outside-check.md"
CI = ".github/workflows/ci.yml"
CORE = (LIST, SCRIPT, TEST, RULE, ".github/workflows/off-until-checked.yml")  # a change of these takes both founders
# Files that could switch the tests of this check off.
TEST_SETUP = re.compile(r"(scripts/(tests/)?)?(conftest\.py|\.?pytest\.(ini|toml)|tox\.ini|setup\.cfg|pyproject\.toml)")
FOUNDERS = ("eldon", "partner")
EXPERT, ACCOUNTANT = "outside security expert", "qualified accountant"
FIRST_DAY = date(2026, 12, 25)  # the day of the founders' answers: no read, yes or result under this rule is older

# Part -> (who must check it, its switches). The list must say the same.
PARTS = {
    "Sign-in": ((EXPERT,), ()),
    "Separation of customers": ((EXPERT,), ()),
    "Secrets": ((EXPERT,), ()),
    "Tax": ((EXPERT, ACCOUNTANT), ("country-pack", "pack-signing-key")),
    "Ledger": ((EXPERT, ACCOUNTANT), ("opening-balances", "sales.trading_distribution")),
    "Payroll": ((EXPERT, ACCOUNTANT), ("core.hrms_skeleton",)),
    "E-invoicing": ((EXPERT, ACCOUNTANT), ("compliance.zatca_sa",)),
}

ENGINE = "apps/engine/change_engine/change_engine"
PACKS = "components/compliance/country_pack/packs"
KEYS = "components/compliance/country_pack/trusted_publish_keys.production.json"
LIBRARY = "services/blueprint/library/"
OPENING, OPENING_NAME = f"{ENGINE}/importer/live_store.py", "LIVE_POSTING_ALLOWED"
REGISTRY = "services/blueprint/registry/registry.py"
OFF_LEVELS = ("draft", "tested", "reviewed")
REAL_LEVELS = {"certified", "regulated"}
# The locks behind the "certified" switches: only these two levels reach a real company.
LOCKS = [(REGISTRY, "ELIGIBLE_LEVELS"),
         (f"{ENGINE}/adapter/engine.py", "ELIGIBLE_LEVELS"),
         ("services/blueprint/adapter/fake.py", "ELIGIBLE_LEVELS"),
         ("components/compliance/country_pack/loader.py", "PRODUCTION_STATUSES"),
         (f"{ENGINE}/print_formats/uae_invoice_routing.py", "_PRODUCTION_STATUSES")]
SECOND_NAME = "_ELIGIBLE_LEVELS"  # the registry class holds the lock under this name too

# On a machine called dev or test the locks above do not hold. So the names that count as one are locked as well.
TEST_MACHINE, ITS_NAME = "CHANGE_ENGINE_ENV", "ENGINE_ENV_VAR"
CI_TESTS = ".github/workflows/tests.yml"  # the one place that may say so, once
STORE = f"{ENGINE}/adapter/store_api.py"  # it has a third name, "development", and asks in a form of its own
TEST_NAMES = [(f"{ENGINE}/adapter/frappe_backend.py", "OFFLINE_SIMULATOR_ENVS"),
              (f"{ENGINE}/print_formats/document_labels.py", "REVIEW_EXEMPT_ENVS"),
              (f"{ENGINE}/queued_invoice_email.py", "REVIEW_EXEMPT_ENVS"),
              (STORE, "DEV_ENVIRONMENTS")]

_PLACES = [*LOCKS, *TEST_NAMES, (OPENING, OPENING_NAME), (REGISTRY, SECOND_NAME)]
HOMES = {name: {p for p, n in _PLACES if n == name} for _, name in _PLACES}

RECORD_FILE = re.compile(r"outside-check-[a-z-]+-\d+\.md")
FIELDS = ("Part", "Checked by", "Role", "Date", "What was checked", "Commit", "Result", "Switches")
INSIDERS = r"\b(eldon|eldonslogic|sam|sayegh9?|partner|founders?|internal|our|staff|seshna|orrery)\b"
MODELS = r"claude|opus|sonnet|haiku|fable|gpt|codex|gemini|antigravity|\bai\b|\bagent\b|\bmodel\b"
UNDECIDED = re.compile(r"[<>]|\b(open|pending|tbd|todo|none|unknown|not|yet|nobody|never|later)\b", re.I)
READ_LINE = re.compile(r"(?:- )?Founder read: (eldon|partner) \((the [^,()]+), (.+)\)\s*")
YES_LINE = re.compile(r"(?:- )?Founder yes: (eldon|partner) \((.+)\)\s*")
DAY = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
# The founders' own words in the record: `open`, or words in quotes with the place, the day, the time and a link.
_WORDS = (r'(?:open|"[^"\n]{1,400}" \((?:chat|comment), \d{4}-\d{2}-\d{2}, (?:about )?(?:[01]\d|2[0-3]):[0-5]\dZ'
          r', \[PR #\d+\]\(https://github\.com/EldonsLogic/Orrery/pull/\d+#(?:issuecomment|pullrequestreview)-\d+\)\))')
ANSWERS = re.compile(rf"Eldon's answer: {_WORDS}\. The partner's answer: {_WORDS}\.")


class Unreadable(Exception):
    """A switch, lock or commit that cannot be read. Always red."""


def git(root, *args, ok=(0,)):
    r = subprocess.run(["git", *args], cwd=root, capture_output=True, encoding="utf-8", errors="replace")
    if r.returncode not in ok:
        raise Unreadable(f"git {args[0]}: {r.stderr.strip()[:200]}")
    return r.stdout


class Tree:
    """The files of one commit, read as git data."""

    def __init__(self, root, rev):
        self.root, self.rev, self.files, self.texts = root, rev, {}, {}
        for row in filter(None, git(root, "ls-tree", "-r", "-z", "--full-tree", rev).split("\0")):
            meta, path = row.split("\t", 1)
            mode, _, oid = meta.split()
            self.files[path] = (mode, oid)
        self.fetch(p for p in self.files if p.startswith((".github/workflows/", f"{RECORDS}/outside-check-"))
                   or p.startswith(("components/", LIBRARY)) and p.endswith(".json"))

    def fetch(self, paths):
        """Read many files in one go; a link is never followed and has no text."""
        paths = [p for p in paths if p not in self.texts and self.files[p][0] in ("100644", "100755")]
        ask = "".join(f"{self.files[p][1]}\n" for p in paths).encode()
        r = subprocess.run(["git", "cat-file", "--batch"], cwd=self.root, input=ask, capture_output=True)
        at = 0
        for p in paths:
            end = r.stdout.find(b"\n", at)
            head = r.stdout[at:end].split()
            if end < 0 or len(head) != 3 or head[1] != b"blob":
                raise Unreadable(f"{p}: git cannot give its text")
            at = end + 1 + int(head[2])
            self.texts[p] = r.stdout[end + 1:at].decode("utf-8", errors="replace")
            at += 1

    def text(self, path):
        if path not in self.files:
            raise Unreadable(f"{path}: is not there")
        self.fetch([path])
        if path not in self.texts:
            raise Unreadable(f"{path}: is a link")
        return self.texts[path]

    def load(self, path):
        try:
            data = json.loads(self.text(path))
        except ValueError:
            raise Unreadable(f"{path}: is not JSON") from None
        if not isinstance(data, dict):
            raise Unreadable(f"{path}: is not an object")
        return data

    def naming(self, words):
        """Files that name one of the words, without this check, texts (.md) and Python files in a tests folder."""
        found = git(self.root, "grep", "-l", "-z", "-w", "-E", "|".join(words), self.rev, ok=(0, 1)).split("\0")
        paths = [p for p in (f.split(":", 1)[1] for f in found if f)
                 if (product(p) or not p.endswith(".py")) and p != SCRIPT and not p.endswith(".md")]
        self.fetch(paths)
        return paths


def product(path):
    return "tests" not in PurePosixPath(path).parts


def joined(root, main, head):
    """The files as they would be on main after the merge. A conflict leaves its marks in the file, which is a change."""
    return Tree(root, git(root, "merge-tree", "--write-tree", "--no-messages", main, head, ok=(0, 1)).split("\n")[0])


def slug(part):
    return part.lower().replace(" ", "-")


# --- the switches in the code -----------------------------------------------------------------------------------------

def parse(tree, path):
    try:
        return ast.parse(tree.text(path))
    except (ValueError, SyntaxError) as e:
        raise Unreadable(f"{path}: {type(e).__name__}") from None


def constant(tree, path, name):
    """The value of a name that is set exactly once, at the top level of the file, to a plain value."""
    code = parse(tree, path)
    stores = [n for n in ast.walk(code) if isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, ast.Store)]
    values = [n.value for n in code.body if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None
              and any(t in stores for t in (n.targets if isinstance(n, ast.Assign) else [n.target]))]
    if not stores:
        raise Unreadable(f"{path}: {name} is not there")
    if len(stores) != 1 or len(values) != 1:
        return "set more than once"
    value = values[0]
    if isinstance(value, ast.Call) and getattr(value.func, "id", "") == "frozenset" and len(value.args) == 1:
        value = value.args[0]
    try:
        return ast.literal_eval(value)
    except ValueError:
        return "worked out while running"


def is_question(name, node, up, over):
    """True when the code only asks for the value: a yes/no switch, `x in LEVELS`, or `LEVELS.get(x)`."""
    if name == OPENING_NAME:
        return True
    if isinstance(up, ast.Compare):
        return node in up.comparators and all(isinstance(op, (ast.In, ast.NotIn)) for op in up.ops)
    return isinstance(up, ast.Attribute) and up.attr == "get" and isinstance(over, ast.Call) and over.func is up


def second_changes(code, path):
    """(line, name) of every place that does more with a switch or lock than define it once or ask for its value."""
    above = {child: n for n in ast.walk(code) for child in ast.iter_child_nodes(n)}
    names = re.compile(rf"(?<!\w)({'|'.join(HOMES)})(?!\w)")
    for n in ast.walk(code):
        up = above.get(n)
        over = above.get(up)
        if isinstance(n, (ast.Name, ast.Attribute)):
            name = n.id if isinstance(n, ast.Name) else n.attr
            fine = name not in HOMES or isinstance(n.ctx, ast.Load) and is_question(name, n, up, over)
            if not fine and isinstance(n, ast.Name) and path in HOMES[name]:
                second = (isinstance(up, ast.Assign) and isinstance(up.value, ast.Name) and up.value.id == "ELIGIBLE_LEVELS"
                          and [getattr(t, "id", "") for t in up.targets] == [SECOND_NAME] and path == REGISTRY)
                # One definition is fine; `constant` sees a second one. The class name has exactly one form.
                fine = second or isinstance(n.ctx, ast.Store) and name != SECOND_NAME
        elif isinstance(n, ast.alias):
            name = n.asname or n.name
            fine = not {n.name, n.asname} & set(HOMES) or isinstance(up, ast.ImportFrom) and not n.asname and path not in HOMES[name]
            if n.name == "*":
                fine = not any(path in home for home in HOMES.values())
        elif isinstance(n, ast.Constant):
            found = names.search(n.value) if isinstance(n.value, str) else None
            name = found[1] if found else ""
            in_all = isinstance(over, ast.Assign) and [getattr(t, "id", "") for t in over.targets] == ["__all__"]
            fine = not found or isinstance(up, ast.Expr) or in_all and n.value == name
        else:
            words = [w for _, v in ast.iter_fields(n) for w in (v if isinstance(v, list) else [v]) if isinstance(w, str)]
            name = next((w for w in words if w in HOMES), "")
            fine = not name
        if not fine:
            yield getattr(n, "lineno", 0), name


def is_test_machine_question(n, above, path):
    """True for `os.environ.get("CHANGE_ENGINE_ENV", "").strip().lower() in {"dev", "test"}` or in one of TEST_NAMES."""
    at = above.get(n)
    if not (isinstance(at, ast.Call) and ast.unparse(at.func) in ("os.environ.get", "os.getenv") and at.args[:1] == [n]
            and not at.keywords and [ast.unparse(a) for a in at.args[1:]] in ([], ["''"])):
        return False
    up = above.get(at)
    if path == STORE:
        return isinstance(up, ast.IfExp) and up.body is at and isinstance(above.get(up), ast.Assign)
    while isinstance(up, ast.Attribute) and up.attr in ("strip", "lower") and isinstance(above.get(up), ast.Call):
        at = above[up]
        up = above.get(at)
    if not (isinstance(up, ast.Compare) and up.left is at and len(up.ops) == 1 and isinstance(up.ops[0], (ast.In, ast.NotIn))):
        return False
    names = up.comparators[0]
    if isinstance(names, (ast.Name, ast.Attribute)):
        return getattr(names, "id", getattr(names, "attr", "")) in {name for _, name in TEST_NAMES}
    return isinstance(names, (ast.Set, ast.Tuple, ast.List)) and all(
        isinstance(e, ast.Constant) and e.value in ("dev", "test") for e in names.elts)


def test_machine_faults(code, path):
    """Lines that do more with the test machine variable than ask whether this is a test machine, in the known form."""
    above = {child: n for n in ast.walk(code) for child in ast.iter_child_nodes(n)}
    for n in ast.walk(code):
        up = above.get(n)
        words = [w.decode("latin-1") if isinstance(w, bytes) else w for _, v in ast.iter_fields(n)
                 for w in (v if isinstance(v, list) else [v]) if isinstance(w, (str, bytes))]
        if not any(TEST_MACHINE in w or w == ITS_NAME for w in words):
            continue
        its_definition = (isinstance(up, ast.Assign) and isinstance(up.value, ast.Constant) and up.value.value == TEST_MACHINE
                          and [getattr(t, "id", "") for t in up.targets] == [ITS_NAME])
        its_import = isinstance(n, ast.alias) and isinstance(up, ast.ImportFrom) and not n.asname
        if not (its_definition or its_import or isinstance(up, ast.Expr) or is_test_machine_question(n, above, path)):
            yield getattr(n, "lineno", 0)


def unreadable_ways(code):
    """(line, what) of code that sets a server variable under a name not written out, or loads code from a tests folder."""
    def written(key):
        return isinstance(key, ast.Constant) and not isinstance(key.value, bytes)

    def all_written(value):
        return isinstance(value, ast.Dict) and all(map(written, value.keys))

    bare = {a.asname or a.name for n in ast.walk(code) if isinstance(n, ast.ImportFrom) and n.module == "os"
            for a in n.names if a.name in ("environ", "environb")}

    def environ(n):
        return isinstance(n, ast.Attribute) and n.attr in ("environ", "environb") or isinstance(n, ast.Name) and n.id in bare

    for n in ast.walk(code):
        fine = True
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            if any("tests" in m.split(".") for m in [getattr(n, "module", "") or "", *(a.name for a in n.names)]):
                yield n.lineno, "loads code from a tests folder, which this check does not read"
        elif isinstance(n, ast.AugAssign) and environ(n.target):
            fine = all_written(n.value)
        elif isinstance(n, ast.Assign):
            fine = not any(environ(t) for t in n.targets)
        elif isinstance(n, ast.Subscript) and isinstance(n.ctx, ast.Store) and environ(n.value):
            fine = written(n.slice)
        elif isinstance(n, ast.Call):
            name = getattr(n.func, "attr", getattr(n.func, "id", ""))
            if name == "putenv" or name in ("setdefault", "__setitem__") and environ(getattr(n.func, "value", None)):
                fine = bool(n.args) and written(n.args[0])
            elif name == "update" and environ(getattr(n.func, "value", None)):
                fine = all(map(all_written, n.args)) and all(k.arg for k in n.keywords)
        if not fine:
            yield n.lineno, "sets a server variable under a name that is not written out as text"


def switches_on(tree):
    """({switch name: [what exactly is on]}, [problems]). Anything that is not plainly off is on."""
    on, bad = {}, []

    def read(name, reader):
        try:
            on[name] = reader()
        except Unreadable as e:
            on[name] = []
            bad.append(f"switch {name} cannot be read ({e})")

    def packs():
        found = sorted(p for p in tree.files if p.endswith("/pack.json") and product(p))
        if not any(p.startswith(f"{PACKS}/") for p in found):
            raise Unreadable(f"no country pack under {PACKS}")
        out = []
        for p in found:
            folder = p.rsplit("/", 1)[0]
            level = (tree.load(f"{folder}/manifest.json").get("certification") or {}).get("level")
            if tree.load(p).get("status") not in OFF_LEVELS or level not in OFF_LEVELS:
                out.append(f"country-pack:{folder.removeprefix(PACKS + '/')}")
        return out

    read("country-pack", packs)
    read("pack-signing-key", lambda: [] if tree.load(KEYS).get("keys") == [] else ["pack-signing-key"])
    read("opening-balances", lambda: [] if constant(tree, OPENING, OPENING_NAME) is False else ["opening-balances"])

    for p in tree.naming(["certification"]):  # a component in any other place, such as a folder of examples
        if not (p.endswith(".json") and product(p)) or p.startswith((LIBRARY, f"{PACKS}/")) or p.startswith("components/") and p.endswith("/manifest.json"):
            continue
        try:
            m = json.loads(tree.text(p))
        except (ValueError, Unreadable):
            bad.append(f"{p} names a certification and cannot be read")
            continue
        cert = m.get("certification") if isinstance(m, dict) else None
        if isinstance(cert, dict) and cert.get("level", "draft") not in OFF_LEVELS:
            bad.append(f"{p}: a component is marked for real companies in a place where no part of the list looks for it")

    wanted = {s for _, names in PARTS.values() for s in names if "." in s}
    for p, (mode, _) in sorted(tree.files.items()):
        if not p.startswith(("components/", LIBRARY)):
            continue
        if mode in ("120000", "160000"):
            bad.append(f"{p} is a link to somewhere else; a component or country pack must lie here itself")
        is_library = p.startswith(LIBRARY) and p.endswith(".json")
        if not (is_library or p.endswith("/manifest.json") and product(p) and not p.startswith(f"{PACKS}/")):
            continue
        try:
            m = tree.load(p)
        except Unreadable as e:
            bad.append(f"a component cannot be read ({e})")
            continue
        cert = m.get("certification") if isinstance(m.get("certification"), dict) else {}
        name = str(m.get("id"))
        on.setdefault(name, [])
        if cert.get("level") in OFF_LEVELS:
            continue
        on[name].append(f"{name}@{m.get('version')}")
        if name not in wanted and (m.get("kind") == "rigid" or cert.get("touchesLedgerOrTax") is not False):
            bad.append(f"{p}: {name} touches money and is marked for real companies, but no part of the list names it")
    bad += [f"switch {s} cannot be read (no component has this id)" for s in sorted(wanted - set(on))]

    for path, name in LOCKS:
        try:
            value = constant(tree, path, name)
        except Unreadable as e:
            bad.append(f"a lock cannot be read ({e})")
            continue
        if name == "ELIGIBLE_LEVELS" and (not isinstance(value, dict) or set(value) != {"sandbox", "production"}):
            bad.append(f"{path}: {name} has to name sandbox and production, and no third kind of site")
            continue
        levels = value["production"] if isinstance(value, dict) else value
        if not isinstance(levels, (tuple, list, set)) or not set(levels) <= REAL_LEVELS:
            bad.append(f"{path}: {name} lets more through to real companies than {sorted(REAL_LEVELS)}")
    for path, name in TEST_NAMES:
        fine = {"dev", "test"} | ({"development"} if path == STORE else set())
        try:
            value = constant(tree, path, name)
        except Unreadable as e:
            bad.append(f"a lock cannot be read ({e})")
            continue
        if not isinstance(value, (tuple, list, set)) or not set(value) <= fine:
            bad.append(f"{path}: {name} counts more servers as a test machine than {sorted(fine)}")
    return on, bad


def other_ways_on(tree):
    """Problems from code that changes a switch in a second place, from code that this check cannot follow, and from files
    that set up a server as a test machine."""
    bad = []
    glued = f"[[:alnum:]_]*{TEST_MACHINE}[[:alnum:]_]*"  # also `-eCHANGE_ENGINE_ENV=test`
    for p in tree.naming([*HOMES, glued, ITS_NAME, "environ", "environb", "putenv", "tests"]):
        try:
            text = tree.text(p)
            if p.endswith(".py"):
                code = parse(tree, p)
                if any(name in text for name in HOMES):
                    bad += [f"{p}, line {line}: {name} is used for more than a question about its value"
                            for line, name in sorted(set(second_changes(code, p)))]
                # Asked of the code as read, not of its text: "CHANGE\x5fENGINE_ENV" is the same name.
                bad += [f"{p}, line {line}: {TEST_MACHINE} is used for more than the known question about it; "
                        "a server that counts as a test machine has no locks" for line in sorted(set(test_machine_faults(code, p)))]
                bad += [f"{p}, line {line}: {what}" for line, what in sorted(set(unreadable_ways(code)))]
        except Unreadable as e:
            bad.append(f"a file that names a switch cannot be read ({e})")
            continue
        if not p.endswith(".py"):
            real = rf"{TEST_MACHINE}\W+production\b"  # every mention on the line, and nothing after the last one
            hits = [ln for ln in text.splitlines() if TEST_MACHINE in ln
                    and (len(re.findall(real, ln)) != ln.count(TEST_MACHINE) or not re.search(real + r"\W*$", ln))]
            if len(hits) > (p == CI_TESTS):
                bad.append(f"{p} sets {TEST_MACHINE}: a server set up as a test machine has no locks")
    return bad


# --- the list and the results -----------------------------------------------------------------------------------------

def dated(text):
    """The day in `text`, when it is a real one, not before this rule and not in the future (one day for time zones)."""
    m = DAY.search(text)
    try:
        day = date.fromisoformat(m[0]) if m else None
    except ValueError:
        return None
    return day if day and FIRST_DAY <= day <= datetime.now(timezone.utc).date() + timedelta(days=1) else None


def where_and_when(text):
    """True for "chat with X, 2026-12-26": a real day plus words that say where, nothing left open."""
    return bool(dated(text) and re.search(r"[^\W\d_]{3}", DAY.sub("", text)) and not UNDECIDED.search(text))


def is_commit_of(root, commit, history):
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        return False
    try:
        git(root, "cat-file", "-e", f"{commit}^{{commit}}")
        bases = [git(root, "merge-base", commit, h, ok=(0, 1)).strip() for h in history]
    except Unreadable:
        return False
    return commit in bases


def read_record(tree, history, part, name):
    """(role, [switches], [problems]) of one result file."""
    path = f"{RECORDS}/{name}"
    try:
        lines = tree.text(path).splitlines()
    except Unreadable:
        return None, [], [f"{part}: the list names {path}, which is not there"]
    got = {f: [ln.split(": ", 1)[1].strip() for ln in lines if re.match(rf"(?:- )?{f}: \S", ln)] for f in FIELDS}
    bad = [f"{path}: needs the line '{f}: ...' exactly once" for f in FIELDS if len(got[f]) != 1]
    if bad:
        return None, [], bad
    v = {f: got[f][0] for f in FIELDS}
    logins = tree.load("scripts/lanes.json")["founders"]
    names = "|".join([*(re.escape(x) for x in {*logins, *logins.values()}), INSIDERS, MODELS])
    switches = re.findall(r"`([^`]+)`", v["Switches"])
    if v["Part"] != part:
        bad.append(f"{path}: Part says {v['Part']!r}, the list names it for {part!r}")
    if v["Role"] not in PARTS[part][0]:
        bad.append(f"{path}: Role must be one of: {', '.join(PARTS[part][0])}")
    if UNDECIDED.search(v["Checked by"]) or re.search(names, v["Checked by"], re.I):
        bad.append(f"{path}: Checked by must name a person or firm from outside, no founder and no AI model")
    if not dated(v["Date"]):
        bad.append(f"{path}: Date must be a day that has been, from {FIRST_DAY} on, as YYYY-MM-DD")
    if v["Result"] != "passed":
        bad.append(f"{path}: Result must be exactly 'passed'")
    if not switches:
        bad.append(f"{path}: Switches must name, in `code`, each switch with its version that this result counts for")
    if not is_commit_of(tree.root, v["Commit"], history):
        bad.append(f"{path}: Commit must be the full 40 characters of a commit in this history")
    yes = {m[1] for m in map(YES_LINE.fullmatch, lines) if m and where_and_when(m[2])}
    if yes != set(FOUNDERS):
        bad.append(f"{path}: needs one line 'Founder yes: <name> (<where>, <YYYY-MM-DD>)' from each founder")
    return v["Role"], switches, bad


def read_list(tree, history):
    """({part: [(role, [switches])]}, [problems]) from the table of the list."""
    try:
        text = tree.text(LIST)
    except Unreadable:
        return {}, [f"{LIST} is missing or cannot be read"]
    rows = [[cell.strip() for cell in ln.split("|")[1:-1]] for ln in text.splitlines() if ln.startswith("|")][2:]
    if [r[0] for r in rows] != list(PARTS) or any(len(r) != 5 for r in rows):
        return {}, [f"{LIST}: the table must name the seven parts, in this order, in five columns: {', '.join(PARTS)}"]
    claims, bad = {}, []
    for part, _, switch, who, record in rows:
        roles, switches = PARTS[part]
        if tuple(re.findall(r"`([^`]+)`", switch)) != switches or (not switches and switch != "none"):
            bad.append(f"{LIST}: {part}: the switch column must name {', '.join(switches) or 'none'}")
        if who != " and ".join(roles):
            bad.append(f"{LIST}: {part}: who must check it is: {' and '.join(roles)}")
        files = re.findall(rf"\[({RECORD_FILE.pattern})\]\(\1\)", record)
        if record != "none" and record != ", ".join(f"[{f}]({f})" for f in files) or record == "":
            bad.append(f"{LIST}: {part}: claims a check without naming a result file (or 'none')")
        claims[part] = []
        for f in files:
            role, names, faults = read_record(tree, history, part, f)
            bad += faults
            claims[part].append((role, names))
    return claims, bad


def problems(tree, history):
    claims, bad = read_list(tree, history)
    on, faults = switches_on(tree)
    bad += faults + other_ways_on(tree)
    everything_on = [i for name in on for i in on[name]]
    for part, (roles, switches) in PARTS.items():
        must_name = [i for s in switches for i in on.get(s, [])] if switches else everything_on
        missing = "" if switches else f"{part} has no switch of its own; "
        for instance in must_name:
            for role in roles:
                if not any(r == role and instance in names for r, names in claims.get(part, [])):
                    bad.append(f"{part}: {missing}switch {instance} is on, and no complete result of the {role} names it")
    return bad


# --- a change needs a founder's own read ------------------------------------------------------------------------------

# A workflow or job that names the check, or has a name that is worked out while running and so could become that name.
_NAME = r"(?:^[ \t]*|[{,][ \t]*)[\"']?name[\"']?[ \t]*:"
NAMES_THE_CHECK = re.compile(rf"off.until.checked|pr-log-gate|{_NAME}\s*(?:[>|&*!]|[^\n]*(?:\$\{{\{{|\\))", re.M)


def guard_part(text):
    """The text of ci.yml without its other jobs: what is left decides whether this check runs there, under which name."""
    top, jobs, rest = text.partition("\njobs:\n")
    blocks = re.split(r"(?m)^(?=  [^\s#]|\S)", rest)
    other = re.compile(r"  (?!pr-log-gate:)[a-z][a-z-]*:[ ]*\n")
    return top + jobs + "".join(b for b in blocks if not other.match(b) or NAMES_THE_CHECK.search(b))


def guarded(tree):
    """{path: its exact text, as a short sum} of everything that only a founder's own read may change."""
    out = {}
    for path, (mode, oid) in tree.files.items():
        name = path.removeprefix(f"{RECORDS}/")
        if path in CORE or TEST_SETUP.fullmatch(path) or name != path and RECORD_FILE.fullmatch(name):
            out[path] = f"{mode} {oid}"
        elif path.startswith(".github/workflows/"):
            text = tree.text(path) if mode.startswith("100") else ""
            if path == CI:
                out[path] = hashlib.sha256(guard_part(text).encode("utf-8")).hexdigest()
            elif not text or NAMES_THE_CHECK.search(text):
                out[path] = f"{mode} {oid}"
    return out


def fingerprint(tree, first=False):
    """12 characters for the exact text of all guarded files. At the start, while main has no Accepted record, a mark takes
    the place of the Status line and of the founders' words, in their one form and without hidden characters: they come in
    after both have read."""
    texts = guarded(tree)
    if first and RULE in texts:
        text = re.sub(r"(?m)^Status: (?:Accepted|Proposed\..*)$", "Status: <>", tree.text(RULE), count=1)
        texts[RULE] = hashlib.sha256(ANSWERS.sub(lambda m: "<>" if m[0].isprintable() else m[0], text).encode("utf-8")).hexdigest()
    return hashlib.sha256(json.dumps(sorted(texts.items())).encode("utf-8")).hexdigest()[:12]


def accepted(tree):
    """True when the record of this rule is there and its first Status line says Accepted and nothing else."""
    text = tree.text(RULE) if RULE in tree.files else ""
    return re.findall(r"^Status:.*$", text, re.M)[:1] == ["Status: Accepted"]


def guard(base, head):
    """Problems with what changed from `base` to `head` (two trees)."""
    before, after = guarded(base), guarded(head)
    changed = sorted(p for p in {*before, *after} if before.get(p) != after.get(p))
    if not changed:
        return []
    first = not accepted(base)
    want, old, have = fingerprint(head, first), False, set()
    for path in sorted(p for p in head.files if p.startswith("docs/log/") and p not in base.files):
        text = re.sub(r"```.*?(```|\Z)|~~~.*?(~~~|\Z)|<!--.*?(-->|\Z)", "", head.text(path), flags=re.S)
        for m in filter(None, map(READ_LINE.fullmatch, text.splitlines())):
            mark = re.search(r", text ([0-9a-f]{12})$", m[3])
            if mark and where_and_when(m[3][:mark.start()]) and not UNDECIDED.search(m[2]):
                if mark[1] == want:
                    have.add(m[1])
                old = old or mark[1] != want
    missing = [f for f in FOUNDERS if f not in have]
    both = first or not set(CORE).isdisjoint(changed)
    why = "ADR-0164 is not Accepted on main yet" if first else "This is the core of the rule"
    bad = []
    if missing if both else not have:
        bad.append(f"{', '.join(changed)} changed: that needs a founder's own read (ADR-0164 point 6). "
                   + (f"{why}, so both founders have to; missing: {', '.join(missing)}. " if both else "")
                   + ("A read is on record, but for an earlier text. " if old else "")
                   + "Only after that read, the session log gets the line:  "
                   f"Founder read: <eldon|partner> (<what, such as: the page>, <where>, <YYYY-MM-DD>, text {want})  "
                   "It says in its brackets what that founder has read, and nothing more.")
    if first and not accepted(head):
        bad.append(f"{RULE} does not say 'Status: Accepted': the rule starts when both founders have accepted it and it is on main")
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pr")
    ap.add_argument("--main", default="HEAD")
    ap.add_argument("--guard", action="store_true")
    ap.add_argument("--base")
    ap.add_argument("--head", default="HEAD")
    a = ap.parse_args()
    if a.guard and not a.base:
        ap.error("--guard needs --base")
    try:
        root = git(".", "rev-parse", "--show-toplevel").strip()
        if a.guard:
            bad = guard(Tree(root, a.base), Tree(root, a.head))
        elif a.pr is not None:  # an empty one cannot be read, so it is red
            tree = joined(root, a.main, a.pr)
            bad = problems(tree, [a.main, a.pr]) + guard(Tree(root, a.main), tree)
        else:
            bad = problems(Tree(root, a.head), [a.head])
    except Unreadable as e:
        bad = [f"cannot be read, so it counts as a failure ({e})"]
    print("Off until checked FAILED:" if bad else "Off until checked OK")
    for b in bad:
        print("  - " + re.sub(r"[\x00-\x1f\x7f]", "?", b))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
