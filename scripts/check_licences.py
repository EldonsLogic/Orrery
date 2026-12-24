#!/usr/bin/env python3
"""QA-031: every dependency licence is on the allow-list (ADR-0076 item 9, Proposed).

Policy: scripts/licence_policy.json. Every SPDX id in an expression must be reviewed: in "allowed",
in the font list (font packages only), covered by a matching "exceptions" entry, or in
"neverAllowed" / "blockedAnywhere". Any other id (NOASSERTION, Unknown, made up) fails, even inside
an OR. "blockedAnywhere" (AGPL family, SSPL, BUSL, Elastic, PolyForm, Commons-Clause) fails wherever
it appears: as an OR alternative, as a WITH operand, even with an exception. "neverAllowed" (GPL)
fails as the chosen licence but is fine as an unchosen OR alternative (MIT OR GPL-3.0 passes).
WITH operands must be in "withExceptions". An exception also needs a row in section 1d of
docs/legal/licence-register.md (first column = its "register" key; the row names the package
pattern and the licence in backticks).

Checks:
- Python: requirements*.txt (following -r and -c) and pyproject.toml (dependencies, optional
  dependencies, dependency groups, build requirements). Each name needs a policy entry; an exact
  pin must be a recorded version, a range inherits the per-name licence. An exact pin may be
  followed by the sha256 hashes of its files. Options, local paths,
  archives and direct URLs fail as "unsupported requirement form". uv.lock, poetry.lock,
  Pipfile.lock and pylock*.toml fail as "lockfile not supported yet".
- npm (--npm FILE --lockfile FILE): the `pnpm licenses list --json` report must be non-empty and
  cover every package in the pnpm lockfile. Only a platform-restricted package (os/cpu/libc, or
  optional) may be absent, and only if "platformPackages" gives its licence, which is then checked.

NOT covered: transitive Python dependencies (no Python lockfile), pip installs in Dockerfiles and
workflows, and the engine image apps (QA-028). Licences in the policy are recorded by hand.
Prints one line per problem and exits 1, or prints OK.
Usage: check_licences.py [--root DIR] [--npm FILE --lockfile FILE]
"""
import argparse
import fnmatch
import json
import re
import sys
import tomllib
from pathlib import Path

SPDX_STOP = ("(", ")", "AND", "OR", "WITH")
SPEC = r"(?:===|==|~=|!=|<=|>=|<|>)\s*[A-Za-z0-9.*+!_-]+"
REQ = re.compile(rf"^([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*((?:{SPEC})(?:\s*,\s*{SPEC})*)?\s*(?:;.*)?$")
# pip's hash-checking form: an exact pin, then nothing but SHA-256 hashes of its files.
HASHED = re.compile(r"^(\S+?==[^\s,;*]+)((?:\s+--hash=sha256:[0-9a-f]{64})+)$")
ARCHIVE = re.compile(r"\.(whl|zip|tgz|tar(\.\w+)?)$", re.I)
PY_LOCKS = ("uv.lock", "poetry.lock", "Pipfile.lock", "pylock*.toml")


def norm(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def matches(name, patterns):
    return any(fnmatch.fnmatchcase(name, p) for p in patterns)


def parse(expr):
    """Parse an SPDX expression into ("ID", id, with_operand), ("AND", [..]) or ("OR", [..]).

    AND binds tighter than OR, parentheses nest. Raises ValueError when malformed (fails closed).
    """
    tokens = re.findall(r"\(|\)|[^\s()]+", expr or "")
    pos = 0

    def peek():
        return tokens[pos] if pos < len(tokens) else None

    def take():
        nonlocal pos
        pos += 1
        return tokens[pos - 1]

    def atom():
        tok = peek()
        if tok is None or tok in (")", "AND", "OR", "WITH"):
            raise ValueError("malformed licence expression")
        take()
        if tok == "(":
            node = disjunction()
            if peek() != ")":
                raise ValueError("unbalanced parentheses")
            take()
            return node
        operand = None
        if peek() == "WITH":
            take()
            if peek() is None or peek() in SPDX_STOP:
                raise ValueError("malformed licence expression (WITH needs an exception id)")
            operand = take()
        return ("ID", tok, operand)

    def chain(word, item, kind):
        parts = [item()]
        while peek() == word:
            take()
            parts.append(item())
        return parts[0] if len(parts) == 1 else (kind, parts)

    def conjunction():
        return chain("AND", atom, "AND")
    def disjunction():
        return chain("OR", conjunction, "OR")

    if not tokens:
        return None
    tree = disjunction()
    if pos != len(tokens):
        raise ValueError("malformed licence expression")
    return tree


def leaves(node):
    for child in [node] if node[0] == "ID" else node[1]:
        yield from [child] if child[0] == "ID" else leaves(child)


def register_1d(register_text):
    """Rows of the table in section 1d only: ({key: row}, [problems])."""
    rows, problems, inside = {}, [], False
    for line in register_text.splitlines():
        if line.startswith("#"):
            inside = line.startswith("### 1d.")
        elif inside and line.startswith("|") and not line.startswith("|---"):
            key = line.strip("|").split("|")[0].strip().strip("*`")
            if key == "Register key":
                continue
            if key in rows:
                problems.append(f"licence register section 1d: duplicate key {key!r}")
            rows[key] = line
    return rows, problems


def exception_for(package, licence_id, policy):
    return next((ex for ex in policy["exceptions"]
                 if ex["licence"] == licence_id and fnmatch.fnmatchcase(package, ex["package"])), None)


def reviewed(package, lic, policy):
    return (lic in policy["allowed"] or matches(lic, policy["neverAllowed"] + policy["blockedAnywhere"])
            or (lic in policy["fonts"]["licences"] and matches(package, policy["fonts"]["packages"]))
            or exception_for(package, lic, policy) is not None)


def chosen_ok(package, lic, policy, rows):
    """None when this id is acceptable as the chosen licence, else the reason."""
    if matches(lic, policy["neverAllowed"]):
        return f"{lic} is never allowed"
    ex = exception_for(package, lic, policy)
    if ex:
        row = rows.get(ex.get("register"), "")
        if f"`{ex['package']}`" in row and f"`{lic}`" in row:
            return None
        return f"exception for {lic} has no matching row in the licence register (section 1d)"
    return None  # allowed or font; unreviewed ids were rejected before


def expression_problem(package, expr, policy, rows):
    try:
        tree = parse(expr)
    except ValueError as err:
        return f"{err}: {expr!r}"
    if tree is None:
        return "no licence declared"
    bad = []
    for _, lic, operand in leaves(tree):
        if matches(lic, policy["blockedAnywhere"]):
            bad.append(f"{lic} is blocked everywhere")
        elif not reviewed(package, lic, policy):
            bad.append(f"{lic} is not on the allow-list and has no exception")
        if operand is not None:
            if matches(operand, policy["blockedAnywhere"]):
                bad.append(f"{operand} is blocked everywhere")
            elif operand not in policy["withExceptions"]:
                bad.append(f"WITH operand {operand} is unreviewed")
    if bad:
        return "; ".join(bad)

    def walk(node):
        if node[0] == "ID":
            return chosen_ok(package, node[1], policy, rows)
        reasons = [walk(child) for child in node[1]]
        if node[0] == "OR":
            return None if any(r is None for r in reasons) else "; ".join(reasons)
        return "; ".join(r for r in reasons if r) or None

    return walk(tree)


def tracked(root, pattern):
    """Files under root matching pattern, skipping dot folders (worktrees, caches) and node_modules."""
    for path in sorted(root.rglob(pattern)):
        rel = path.relative_to(root)
        if not any(part.startswith(".") or part == "node_modules" for part in rel.parts[:-1]):
            yield path


def parse_requirement(text):
    """(name, exact_pin or None), or None for a form we cannot verify."""
    m = REQ.match(text.strip())
    if not m or ARCHIVE.search(m.group(1)):
        return None
    pins = re.findall(r"(?:^|,)\s*===?\s*([A-Za-z0-9.+!_-]+)", m.group(2) or "")
    return m.group(1), (pins[0] if len(pins) == 1 and "," not in m.group(2) else None)


def read_requirements(path, root, seen, out, problems):
    rel = path.relative_to(root).as_posix() if path.is_relative_to(root) else str(path)
    if path in seen:
        return
    seen.add(path)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as err:
        problems.append(f"{rel}: cannot read requirements file ({err.strerror})")
        return
    for n, line in enumerate(re.sub(r"\\\n", " ", text).splitlines(), 1):
        line = re.sub(r"(^|\s)#.*$", "", line).strip()
        if not line:
            continue
        inc = re.match(r"^(?:-r|--requirement|-c|--constraint)(?:\s+|=)(\S+)$", line)
        if inc:
            read_requirements((path.parent / inc.group(1)).resolve(), root, seen, out, problems)
        elif line.startswith("-"):
            problems.append(f"{rel}:{n}: unsupported requirement form (option {line.split()[0]})")
        else:
            hashed = HASHED.match(line)
            req = parse_requirement(hashed.group(1) if hashed else line)
            if req is None:
                problems.append(f"{rel}:{n}: unsupported requirement form ({line!r})")
            else:
                out.append((f"{rel}:{n}", *req))


def check_python(root, policy, rows):
    known = {norm(k): v for k, v in policy["python"].items() if not k.startswith("_")}
    root = root.resolve()
    problems, found = [], []
    for pattern in PY_LOCKS:
        for path in tracked(root, pattern):
            problems.append(f"{path.relative_to(root).as_posix()}: lockfile not supported yet (fail closed)")
    seen = set()
    for path in tracked(root, "requirements*.txt"):
        read_requirements(path.resolve(), root, seen, found, problems)
    for path in tracked(root, "pyproject.toml"):
        rel = path.relative_to(root).as_posix()
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
            project = data.get("project", {})
            items = list(project.get("dependencies", []))
            for extra in project.get("optional-dependencies", {}).values():
                items += extra
            items += data.get("build-system", {}).get("requires", [])
            for group in data.get("dependency-groups", {}).values():
                items += [i for i in group if isinstance(i, str)]  # include-group tables are skipped
        except (tomllib.TOMLDecodeError, OSError, AttributeError, TypeError) as err:
            problems.append(f"{rel}: unreadable pyproject.toml ({err})")
            continue
        for item in items:
            req = parse_requirement(item)
            if req is None:
                problems.append(f"{rel}: unsupported requirement form ({item!r})")
            else:
                found.append((rel, *req))
    for where, name, pin in found:
        entry = known.get(norm(name))
        if entry is None:
            problems.append(f"{where}: Python dependency {name} has no licence in scripts/licence_policy.json")
            continue
        if pin is not None and pin not in entry["versions"]:
            problems.append(f"{where}: Python dependency {name}=={pin} is not a recorded version {entry['versions']}")
            continue
        # An exception is matched by the exact name it gives; for Python every spelling of a name is the same package.
        written = next((e["package"] for e in policy["exceptions"] if norm(e["package"]) == norm(name)), name)
        why = expression_problem(written, entry["licence"], policy, rows)
        if why:
            problems.append(f"{where}: Python dependency {name} ({entry['licence']}): {why}")
    return problems


def lock_name_version(key):
    """'@scope/n@1.2.3(peer@1)' -> ('@scope/n', '1.2.3'); None when the key has no version."""
    key = key.strip().strip("'\"").split("(", 1)[0]
    at = key.find("@", 1)
    return (key[:at], key[at + 1:]) if at > 0 else None


def read_lockfile(path):
    """pnpm-lock.yaml (stdlib only): ({(name, version): restricted}, [problems])."""
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as err:
        return {}, [f"pnpm lockfile unreadable: {err}"]
    if not any(l.startswith("lockfileVersion:") for l in lines):
        return {}, ["pnpm lockfile malformed: no lockfileVersion"]
    pkgs, section, key = {}, None, None
    for line in lines:
        if line and not line.startswith(" "):
            section, key = line.rstrip(":").split(":")[0], None
        elif section in ("packages", "snapshots") and re.match(r"^  \S.*:$", line):
            key = lock_name_version(line.strip()[:-1])
            if key is None:
                return {}, [f"pnpm lockfile malformed: bad package key {line.strip()!r}"]
            if section == "packages":
                pkgs.setdefault(key, False)
        elif key and key in pkgs and (re.match(r"^    (os|cpu|libc):", line) or
                                      (section == "snapshots" and line.strip() == "optional: true")):
            pkgs[key] = True
    if not pkgs:
        return {}, ["pnpm lockfile malformed: no packages section"]
    return pkgs, []


def check_npm(report, lockfile, policy, rows):
    if not isinstance(report, dict) or not report:
        return ["npm licence report is empty or not an object"]
    reported, problems = set(), []
    for licence, packages in sorted(report.items()):
        for p in packages:
            name = p.get("name", "?")
            versions = [v for v in p.get("versions", []) if v]
            reported.update((name, v) for v in versions or [None])
            why = expression_problem(name, licence, policy, rows)
            if why:
                problems.append(f"npm {name}@{','.join(versions) or '?'} ({licence}): {why}")
    pkgs, lock_problems = read_lockfile(lockfile)
    problems += lock_problems
    for (name, version), restricted in sorted(pkgs.items()):
        if (name, version) in reported or (name, None) in reported:
            continue
        entry = next((e for e in policy["platformPackages"] if fnmatch.fnmatchcase(name, e["package"])), None)
        if restricted and entry:
            why = expression_problem(name, entry["licence"], policy, rows)
            if why:
                problems.append(f"npm {name}@{version} (platform package, {entry['licence']}): {why}")
        else:
            problems.append(f"npm {name}@{version}: in the pnpm lockfile but missing from the licence report "
                            f"(platform-restricted: {restricted}, platformPackages entry: {bool(entry)})")
    return problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument("--npm", help="file with `pnpm licenses list --json` output")
    ap.add_argument("--lockfile", help="web/pnpm-lock.yaml (required with --npm)")
    args = ap.parse_args()
    root = Path(args.root)
    policy = json.loads((root / "scripts" / "licence_policy.json").read_text(encoding="utf-8"))
    register = root / "docs" / "legal" / "licence-register.md"
    rows, problems = register_1d(register.read_text(encoding="utf-8") if register.exists() else "")
    problems += check_python(root, policy, rows)
    if args.npm:
        if not args.lockfile:
            problems.append("--npm needs --lockfile (the report is checked against the pnpm lockfile)")
        else:
            try:
                report = json.loads(Path(args.npm).read_text(encoding="utf-8"))
            except (OSError, ValueError) as err:
                report = None
                problems.append(f"npm licence report unreadable: {err}")
            if report is not None:
                problems += check_npm(report, args.lockfile, policy, rows)
    if problems:
        print("\n".join(problems))
        print("Fix: use an allowed licence, or add an exception with a licence-register row (ADR-0076 item 9).")
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
