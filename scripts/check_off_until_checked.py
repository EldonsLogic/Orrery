#!/usr/bin/env python3
"""Off for real customers until checked (ADR-0164). A change to this file needs a founder's own read (ADR-0164 point 6).

In plain words, this check stops a change (it turns red) when:
  1. the list docs/security/off-until-checked.md is missing, does not name all seven parts, names no switch and no
     "none" for a part, or names other switches or other checkers than this file;
  2. a switch of the list is on, and the list names no complete result for exactly that switch from every person who
     must check it;
  3. any switch is on while a part that has no switch (sign-in, separation of customers, secrets) has no result;
  4. the list claims a result, and the file is not there or not complete;
  5. a switch cannot be found or read, or the lock behind it lets more through than before;
  6. a workflow that runs this check no longer does so;
  7. with --guard: the list, this file, its test or a result changed, and no session log added by the same change has
     the line  Founder read: <eldon|partner> (<where>, <YYYY-MM-DD>, text <12 characters>)
     The 12 characters stand for the exact text that was read (--fingerprint prints them), so a later edit needs a new read.
It reads committed files only. It cannot see a server, a setting changed by hand, or whether a line is true: the other
side's review of the pull request is the control for that.

Usage: check_off_until_checked.py | --guard --base <sha> [--head <sha>] | --fingerprint [--head <sha>]
"""
import argparse
import ast
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

LIST = "docs/security/off-until-checked.md"
SCRIPT = "scripts/check_off_until_checked.py"
TEST = "scripts/tests/test_check_off_until_checked.py"
RECORDS = "docs/security"
CI, MAIN_GUARD = ".github/workflows/ci.yml", ".github/workflows/main-guard.yml"
FOUNDERS = ("eldon", "partner")
EXPERT, ACCOUNTANT = "outside security expert", "qualified accountant"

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
OPENING, OPENING_NAME = f"{ENGINE}/importer/live_store.py", "LIVE_POSTING_ALLOWED"
CODE = ("apps", "services", "components", "connectors", "infra")
OFF_LEVELS = ("draft", "tested", "reviewed")
REAL_LEVELS = {"certified", "regulated"}
# The locks behind the "certified" switches: only these two levels reach a real company.
LOCKS = [("services/blueprint/registry/registry.py", "ELIGIBLE_LEVELS"),
         (f"{ENGINE}/adapter/engine.py", "ELIGIBLE_LEVELS"),
         ("components/compliance/country_pack/loader.py", "PRODUCTION_STATUSES")]
RUNS = {CI: ('python3 "$GUARD" --guard --base "$BASE_SHA" --head "$HEAD_SHA"', f"python3 {SCRIPT}"),
        MAIN_GUARD: (f"python3 {SCRIPT}",)}

RECORD_FILE = re.compile(r"outside-check-[a-z-]+-\d+\.md")
FIELDS = ("Part", "Checked by", "Role", "Date", "What was checked", "Commit", "Result", "Switches")
MODELS = re.compile(r"claude|opus|sonnet|haiku|fable|gpt|codex|gemini|antigravity|\bai\b|\bagent\b|\bmodel\b", re.I)
UNDECIDED = re.compile(r"[<>]|\b(open|pending|tbd|todo|none|unknown)\b", re.I)
READ_LINE = re.compile(r"(?:- )?Founder read: (eldon|partner) \((.+)\)\s*")
YES_LINE = re.compile(r"(?:- )?Founder yes: (eldon|partner) \((.+)\)\s*")
DAY = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")


class Unreadable(Exception):
    """A switch, lock or commit that cannot be read. Always red."""


def git(root, *args):
    r = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    if r.returncode:
        raise Unreadable(f"git {args[0]}: {r.stderr.strip()[:200]}")
    return r.stdout


def slug(part):
    return part.lower().replace(" ", "-")


# --- the switches in the code -----------------------------------------------------------------------------------------

def load(root, path):
    try:
        data = json.loads((root / path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise Unreadable(f"{path}: {type(e).__name__}") from None
    if not isinstance(data, dict):
        raise Unreadable(f"{path}: not an object")
    return data


def constant(root, path, name):
    """The value of a name that is set exactly once, at the top level of the file, to a plain value; else Unreadable."""
    try:
        tree = ast.parse((root / path).read_text(encoding="utf-8"))
    except (OSError, ValueError, SyntaxError) as e:
        raise Unreadable(f"{path}: {type(e).__name__}") from None
    stores = [n for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, ast.Store)]
    values = [n.value for n in tree.body if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None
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


def set_elsewhere(root):
    """Product files that name the opening-balances switch in quotes, or set it although it is not theirs."""
    quoted = rf"[\"']{OPENING_NAME}[\"']"
    hit = re.compile(rf"(?<!\w){OPENING_NAME}\s*(?::[^=\n]+)?=(?!=)|{quoted}")
    found = []
    for top in CODE:
        for folder, dirs, files in os.walk(root / top):
            dirs[:] = [d for d in dirs if d not in ("tests", "node_modules", "__pycache__", ".venv")]
            for f in (Path(folder) / n for n in files if n.endswith(".py")):
                rel = f.relative_to(root).as_posix()
                text = f.read_text(encoding="utf-8", errors="replace")
                if re.search(quoted, text) if rel == OPENING else hit.search(text):
                    found.append(rel)
    return found


def switches_on(root):
    """({switch name: [what exactly is on]}, [problems]). Anything that is not plainly off is on."""
    on, bad = {}, []

    def read(name, reader):
        try:
            on[name] = reader()
        except Unreadable as e:
            on[name] = []
            bad.append(f"switch {name} cannot be read ({e})")

    def packs():
        found = sorted((root / PACKS).rglob("pack.json"))
        if not found:
            raise Unreadable(f"no country pack under {PACKS}")
        out = []
        for p in found:
            folder = p.parent.relative_to(root)
            level = (load(root, folder / "manifest.json").get("certification") or {}).get("level")
            if load(root, folder / "pack.json").get("status") not in OFF_LEVELS or level not in OFF_LEVELS:
                out.append(f"country-pack:{p.parent.relative_to(root / PACKS).as_posix()}")
        return out

    def opening():
        others = set_elsewhere(root)
        return [] if constant(root, OPENING, OPENING_NAME) is False and not others else ["opening-balances"]

    read("country-pack", packs)
    read("pack-signing-key", lambda: [] if load(root, KEYS).get("keys") == [] else ["pack-signing-key"])
    read("opening-balances", opening)

    wanted = {s for _, names in PARTS.values() for s in names if "." in s}
    paths = [p for p in (root / "components").rglob("manifest.json")
             if "tests" not in p.parts and root / PACKS not in p.parents]
    paths += (root / "services/blueprint/library").rglob("*.json")
    for p in sorted(paths):
        rel = p.relative_to(root).as_posix()
        try:
            m = load(root, rel)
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
            bad.append(f"{rel}: {name} touches money and is marked for real companies, but no part of the list names it")
    bad += [f"switch {s} cannot be read (no component has this id)" for s in sorted(wanted - set(on))]

    for path, name in LOCKS:
        try:
            value = constant(root, path, name)
        except Unreadable as e:
            bad.append(f"a lock cannot be read ({e})")
            continue
        levels = value.get("production") if isinstance(value, dict) else value
        if not isinstance(levels, (tuple, list, set)) or not set(levels) <= REAL_LEVELS:
            bad.append(f"{path}: {name} lets more through to real companies than {sorted(REAL_LEVELS)}")
    return on, bad


# --- the list and the results -----------------------------------------------------------------------------------------

def dated(text):
    """The day in `text`, when it is a real one and not in the future (one day of slack for time zones); else None."""
    m = DAY.search(text)
    try:
        day = date.fromisoformat(m[0]) if m else None
    except ValueError:
        return None
    return day if day and day <= datetime.now(timezone.utc).date() + timedelta(days=1) else None


def where_and_when(text):
    """True for "chat with X, 2026-12-26": a real day plus words that say where, nothing left open."""
    return bool(dated(text) and re.search(r"[^\W\d_]{3}", DAY.sub("", text)) and not UNDECIDED.search(text))


def read_record(root, part, name):
    """(role, [switches], [problems]) of one result file."""
    path = f"{RECORDS}/{name}"
    try:
        lines = (root / path).read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        return None, [], [f"{part}: the list names {path}, which is not there"]
    got = {f: [ln.split(": ", 1)[1].strip() for ln in lines if re.match(rf"(?:- )?{f}: \S", ln)] for f in FIELDS}
    bad = [f"{path}: needs the line '{f}: ...' exactly once" for f in FIELDS if len(got[f]) != 1]
    if bad:
        return None, [], bad
    v = {f: got[f][0] for f in FIELDS}
    insiders = json.loads((root / "scripts/lanes.json").read_text(encoding="utf-8"))["founders"]
    names = "|".join(re.escape(x) for x in {*insiders, *insiders.values()})
    if v["Part"] != part:
        bad.append(f"{path}: Part says {v['Part']!r}, the list names it for {part!r}")
    if v["Role"] not in PARTS[part][0]:
        bad.append(f"{path}: Role must be one of: {', '.join(PARTS[part][0])}")
    if UNDECIDED.search(v["Checked by"]) or MODELS.search(v["Checked by"]) or re.search(names, v["Checked by"], re.I):
        bad.append(f"{path}: Checked by must name a person or firm from outside, no founder and no AI model")
    if not dated(v["Date"]):
        bad.append(f"{path}: Date must be a day that has been, as YYYY-MM-DD")
    if v["Result"] != "passed":
        bad.append(f"{path}: Result must be exactly 'passed'")
    try:
        if not re.fullmatch(r"[0-9a-f]{40}", v["Commit"]):
            raise Unreadable
        git(root, "merge-base", "--is-ancestor", v["Commit"], "HEAD")
    except Unreadable:
        bad.append(f"{path}: Commit must be the full 40 characters of a commit in this history")
    yes = {m[1] for m in map(YES_LINE.fullmatch, lines) if m and where_and_when(m[2])}
    if yes != set(FOUNDERS):
        bad.append(f"{path}: needs one line 'Founder yes: <name> (<where>, <YYYY-MM-DD>)' from each founder")
    return v["Role"], re.findall(r"`([^`]+)`", v["Switches"]), bad


def read_list(root):
    """({part: [(role, [switches])]}, [problems]) from the table of the list."""
    try:
        text = (root / LIST).read_text(encoding="utf-8")
    except (OSError, ValueError):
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
            role, names, faults = read_record(root, part, f)
            bad += faults
            if not faults:
                claims[part].append((role, names))
    return claims, bad


def problems(root):
    root = Path(root)
    claims, bad = read_list(root)
    on, faults = switches_on(root)
    bad += faults
    everything_on = [i for name in on for i in on[name]]
    for part, (roles, switches) in PARTS.items():
        done = claims.get(part, [])
        for instance in (i for s in switches for i in on.get(s, [])):
            for role in roles:
                if not any(r == role and instance in names for r, names in done):
                    bad.append(f"{part}: switch {instance} is on, and no complete result of the {role} names it")
        if not switches and everything_on:
            for role in roles:
                if not any(r == role for r, _ in done):
                    bad.append(f"{part} has no switch and no result of the {role} on record, so nothing on the list may "
                               f"be on; on is: {', '.join(everything_on)}")
    for path, commands in RUNS.items():
        lines = [ln.strip() for ln in (root / path).read_text(encoding="utf-8").splitlines()] if (root / path).exists() else []
        bad += [f"{path} no longer runs: {cmd}" for cmd in commands if cmd not in lines]
    return bad


# --- a change needs a founder's own read ------------------------------------------------------------------------------

def protected(path):
    return path in (LIST, SCRIPT, TEST) or (path.startswith(f"{RECORDS}/")
                                            and bool(RECORD_FILE.fullmatch(path[len(RECORDS) + 1:])))


def fingerprint(root, head):
    """12 characters for the exact text of the list, this file, its test and every result at `head`."""
    rows = [ln for ln in git(root, "ls-tree", "-r", head, "--", RECORDS, SCRIPT, TEST).splitlines()
            if protected(ln.split("\t", 1)[1])]
    return hashlib.sha256("\n".join(rows).encode("utf-8")).hexdigest()[:12]


def steps(root, commit, path):
    """The commands of RUNS that the workflow file at `path` has at `commit`."""
    if not git(root, "ls-tree", commit, "--", path):
        return set()
    return {ln.strip() for ln in git(root, "show", f"{commit}:{path}").splitlines()} & set(RUNS[path])


def guard(root, base, head):
    try:
        gone = [f"{p} no longer runs: {cmd}" for p in RUNS for cmd in sorted(steps(root, base, p) - steps(root, head, p))]
        if gone:
            return gone
        changed = [f for f in git(root, "diff", "--no-renames", "--name-only", base, head).splitlines() if protected(f)]
        if not changed:
            return []
        want, old = fingerprint(root, head), False
        for f in git(root, "diff", "--no-renames", "--name-only", "--diff-filter=A", base, head, "--", "docs/log").splitlines():
            text = re.sub(r"```.*?(```|\Z)|~~~.*?(~~~|\Z)|<!--.*?(-->|\Z)", "", git(root, "show", f"{head}:{f}"), flags=re.S)
            for m in filter(None, map(READ_LINE.fullmatch, text.splitlines())):
                mark = re.search(r", text ([0-9a-f]{12})$", m[2])
                if mark and where_and_when(m[2][:mark.start()]):
                    if mark[1] == want:
                        return []
                    old = True
    except Unreadable as e:
        return [f"cannot compare the change ({e})"]
    return [f"{', '.join(changed)} changed: a founder has to read {LIST} and the change (ADR-0164 point 6). "
            + ("A read is on record, but for an earlier text. " if old else "")
            + f"Only after that read, the session log gets the line:  Founder read: <eldon|partner> (<where>, <YYYY-MM-DD>, text {want})"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--guard", action="store_true")
    ap.add_argument("--fingerprint", action="store_true")
    ap.add_argument("--base")
    ap.add_argument("--head", default="HEAD")
    a = ap.parse_args()
    if a.guard and not a.base:
        ap.error("--guard needs --base")
    root = Path(git(".", "rev-parse", "--show-toplevel").strip())
    if a.fingerprint:
        print(fingerprint(root, a.head))
        return 0
    bad = guard(root, a.base, a.head) if a.guard else problems(root)
    label = "Founder read of the off-until-checked list" if a.guard else "Off until checked"
    print(f"{label} FAILED:" if bad else f"{label} OK")
    for b in bad:
        print("  - " + b)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
