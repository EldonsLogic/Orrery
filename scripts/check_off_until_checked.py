#!/usr/bin/env python3
"""Off for real customers until checked (ADR-0164). A change to this file needs a founder's own read (ADR-0164).

In plain words, this check turns red when:
  1. the list docs/security/off-until-checked.md is missing, does not name all seven parts, names no switch and no
     "none" for a part, or names other switches or other checkers than this file;
  2. a switch of the list is on, and the list names no complete result for exactly that switch and version from every
     person who must check it;
  3. any switch is on while a part that has no switch (sign-in, separation of customers, secrets) has no result that
     names that switch and version;
  4. the list claims a result, and the file is not there or not complete;
  5. a switch cannot be found or read, is a link to somewhere else, is changed in a second place in the code, or the
     lock behind it lets more through than before;
  6. a file that sets up a server names it a test machine, because the locks do not hold on a test machine;
  7. the list, this file, its tests, a result or a workflow that runs this check changed, and no session log added by
     the same change has the line  Founder read: <eldon|partner> (<where>, <YYYY-MM-DD>, text <12 characters>)
     The 12 characters stand for the exact text that was read (this check prints them), so a later edit needs a new read.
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
CI = ".github/workflows/ci.yml"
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
HOMES = {name: {p for p, n in [*LOCKS, (OPENING, OPENING_NAME), (REGISTRY, SECOND_NAME)] if n == name}
         for name in (OPENING_NAME, SECOND_NAME, *(n for _, n in LOCKS))}

# On a machine called dev or test the locks above do not hold.
TEST_MACHINE = "CHANGE_ENGINE_ENV"
CI_TESTS = ".github/workflows/tests.yml"  # the one place that may say so, once
_VAR = rf"(?:[\"']{TEST_MACHINE}[\"']|\bENGINE_ENV_VAR\b)"
SETS_MACHINE = re.compile(rf"{_VAR}\s*(?:\]\s*=(?!=)|:)|(?:setdefault|putenv|setenv)\(\s*{_VAR}|\b{TEST_MACHINE}\s*=")

RECORD_FILE = re.compile(r"outside-check-[a-z-]+-\d+\.md")
FIELDS = ("Part", "Checked by", "Role", "Date", "What was checked", "Commit", "Result", "Switches")
INSIDERS = r"\b(eldon|eldonslogic|sam|sayegh9?|partner|founders?|internal|our|staff|seshna|orrery)\b"
MODELS = r"claude|opus|sonnet|haiku|fable|gpt|codex|gemini|antigravity|\bai\b|\bagent\b|\bmodel\b"
UNDECIDED = re.compile(r"[<>]|\b(open|pending|tbd|todo|none|unknown|not|yet|nobody|never|later)\b", re.I)
READ_LINE = re.compile(r"(?:- )?Founder read: (eldon|partner) \((.+)\)\s*")
YES_LINE = re.compile(r"(?:- )?Founder yes: (eldon|partner) \((.+)\)\s*")
DAY = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")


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
        """Files, outside tests, this check and texts, that name one of the words."""
        found = git(self.root, "grep", "-l", "-z", "-w", "-E", "|".join(words), self.rev, ok=(0, 1)).split("\0")
        paths = [p for p in (f.split(":", 1)[1] for f in found if f)
                 if product(p) and p != SCRIPT and not p.endswith(".md")]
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
        if name in wanted:
            on[name].append(f"{name}@{m.get('version')}")
        elif m.get("kind") == "rigid" or cert.get("touchesLedgerOrTax") is not False:
            bad.append(f"{p}: {name} touches money and is marked for real companies, but no part of the list names it")
    bad += [f"switch {s} cannot be read (no component has this id)" for s in sorted(wanted - set(on))]

    for path, name in LOCKS:
        try:
            value = constant(tree, path, name)
        except Unreadable as e:
            bad.append(f"a lock cannot be read ({e})")
            continue
        levels = value.get("production") if isinstance(value, dict) else value
        if not isinstance(levels, (tuple, list, set)) or not set(levels) <= REAL_LEVELS:
            bad.append(f"{path}: {name} lets more through to real companies than {sorted(REAL_LEVELS)}")
    return on, bad


def other_ways_on(tree):
    """Problems from code that changes a switch in a second place, and from files that set up a server as a test machine."""
    bad = []
    for p in tree.naming([*HOMES, TEST_MACHINE, "ENGINE_ENV_VAR"]):
        try:
            text = tree.text(p)
            if p.endswith(".py") and any(name in text for name in HOMES):
                bad += [f"{p}, line {line}: {name} is used for more than a question about its value"
                        for line, name in sorted(set(second_changes(parse(tree, p), p)))]
        except Unreadable as e:
            bad.append(f"a file that names a switch cannot be read ({e})")
            continue
        lines = text.splitlines()
        if p.endswith(".py"):
            hits = [ln for ln in lines if SETS_MACHINE.search(ln)]
        else:
            hits = [ln for ln in lines if TEST_MACHINE in ln and not re.search(rf"{TEST_MACHINE}\W+production\W*$", ln)]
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

NAMES_THE_CHECK = re.compile(r"off.until.checked|pr-log-gate")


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
        if path in (LIST, SCRIPT, TEST) or name != path and RECORD_FILE.fullmatch(name):
            out[path] = f"{mode} {oid}"
        elif path.startswith(".github/workflows/"):
            text = tree.text(path) if mode.startswith("100") else ""
            if path == CI:
                out[path] = hashlib.sha256(guard_part(text).encode("utf-8")).hexdigest()
            elif not text or NAMES_THE_CHECK.search(text):
                out[path] = f"{mode} {oid}"
    return out


def fingerprint(tree):
    """12 characters for the exact text of all guarded files."""
    return hashlib.sha256(json.dumps(sorted(guarded(tree).items())).encode("utf-8")).hexdigest()[:12]


def guard(base, head):
    """Problems with what changed from `base` to `head` (two trees)."""
    before, after = guarded(base), guarded(head)
    changed = sorted(p for p in {*before, *after} if before.get(p) != after.get(p))
    if not changed:
        return []
    want, old = fingerprint(head), False
    for path in sorted(p for p in head.files if p.startswith("docs/log/") and p not in base.files):
        text = re.sub(r"```.*?(```|\Z)|~~~.*?(~~~|\Z)|<!--.*?(-->|\Z)", "", head.text(path), flags=re.S)
        for m in filter(None, map(READ_LINE.fullmatch, text.splitlines())):
            mark = re.search(r", text ([0-9a-f]{12})$", m[2])
            if mark and where_and_when(m[2][:mark.start()]):
                if mark[1] == want:
                    return []
                old = True
    return [f"{', '.join(changed)} changed: a founder has to read {LIST} and the change (ADR-0164 point 6). "
            + ("A read is on record, but for an earlier text. " if old else "")
            + f"Only after that read, the session log gets the line:  Founder read: <eldon|partner> (<where>, <YYYY-MM-DD>, text {want})"]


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
        elif a.pr:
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
