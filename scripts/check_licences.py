#!/usr/bin/env python3
"""QA-031: every dependency licence is on the allow-list (ADR-0076 item 9, Proposed).

Allowed: the licences in scripts/licence_policy.json ("allowed"), plus OFL for font packages.
Anything else needs an exception entry naming the package, the licence, and a row in
docs/legal/licence-register.md ("register"); LGPL is allowed only that way. A "neverAllowed"
licence (AGPL, SSPL, BUSL, source-available, GPL) fails even with an exception: the engine and
its GPL apps come from the pinned bench and are never a declared dependency (ADR-0080).

Checks:
- Python: every requirement in requirements*.txt files and in pyproject.toml (dependencies,
  optional dependencies, dependency groups and build requirements) is listed in
  the policy's "python" map with an allowed licence (declared dependencies only; transitive
  Python dependencies, setup.cfg and pip installs inside Dockerfiles or workflows are not checked,
  and the licences in the map are recorded by hand from package metadata).
- npm (with --npm FILE): the output of `pnpm licenses list --json`, run in web/ after install.
Prints one line per problem and exits 1, or prints OK.
Usage: check_licences.py [--root DIR] [--npm FILE]
"""
import argparse
import fnmatch
import json
import re
import sys
import tomllib
from pathlib import Path

REQ_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


def norm(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def matches(name, patterns):
    return any(fnmatch.fnmatchcase(name, p) for p in patterns)


def parse(expr):
    """Parse an SPDX expression into a tree: ("ID", id), ("AND", [..]) or ("OR", [..]).

    AND binds tighter than OR and parentheses nest. Raises ValueError on a malformed expression,
    so the caller fails closed.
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
        if tok is None or tok in (")", "AND", "OR"):
            raise ValueError("malformed licence expression")
        take()
        if tok == "(":
            node = disjunction()
            if peek() != ")":
                raise ValueError("unbalanced parentheses")
            take()
            return node
        if peek() == "WITH":  # a licence exception (for example GPL-2.0 WITH Classpath-exception-2.0)
            take()
            take()
        return ("ID", tok)

    def conjunction():
        parts = [atom()]
        while peek() == "AND":
            take()
            parts.append(atom())
        return parts[0] if len(parts) == 1 else ("AND", parts)

    def disjunction():
        parts = [conjunction()]
        while peek() == "OR":
            take()
            parts.append(conjunction())
        return parts[0] if len(parts) == 1 else ("OR", parts)

    if not tokens:
        return None
    tree = disjunction()
    if pos != len(tokens):
        raise ValueError("malformed licence expression")
    return tree


def register_keys(register_text):
    """First-column values of the licence register's table rows."""
    keys = set()
    for line in register_text.splitlines():
        if line.startswith("|") and not line.startswith("|---"):
            keys.add(line.strip("|").split("|")[0].strip().strip("*`"))
    return keys


def licence_ok(package, licence_id, policy, register_text):
    """Return None when one licence id is acceptable for this package, else the reason."""
    if matches(licence_id, policy["neverAllowed"]):
        return f"{licence_id} is never allowed"
    if licence_id in policy["allowed"]:
        return None
    if licence_id in policy["fonts"]["licences"] and matches(package, policy["fonts"]["packages"]):
        return None
    for ex in policy["exceptions"]:
        if ex["licence"] == licence_id and fnmatch.fnmatchcase(package, ex["package"]):
            if ex.get("register") and ex["register"] in register_keys(register_text):
                return None
            return f"exception for {licence_id} has no matching row in the licence register"
    return f"{licence_id} is not on the allow-list and has no exception"


def expression_problem(package, expr, policy, register_text):
    try:
        tree = parse(expr)
    except ValueError as err:
        return f"{err}: {expr!r}"
    if tree is None:
        return "no licence declared"

    def walk(node):
        kind, value = node
        if kind == "ID":
            return licence_ok(package, value, policy, register_text)
        reasons = [walk(child) for child in value]
        if kind == "OR":
            return None if any(r is None for r in reasons) else "; ".join(r for r in reasons if r)
        bad = [r for r in reasons if r]
        return "; ".join(bad) if bad else None

    return walk(tree)


def tracked(root, pattern):
    """Files under root matching pattern, skipping dot folders (worktrees, caches) and node_modules."""
    for path in sorted(root.rglob(pattern)):
        rel = path.relative_to(root)
        if any(part.startswith(".") or part == "node_modules" for part in rel.parts[:-1]):
            continue
        yield path


def python_requirements(root):
    found = []
    for path in tracked(root, "requirements*.txt"):
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            line = line.split("#", 1)[0].strip()
            if not line or line.startswith("-"):
                continue
            m = REQ_NAME.match(line)
            if m:
                found.append((path.relative_to(root).as_posix(), n, m.group(1)))
    for path in tracked(root, "pyproject.toml"):
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        project = data.get("project", {})
        items = list(project.get("dependencies", []))
        for extra in project.get("optional-dependencies", {}).values():
            items += extra
        items += data.get("build-system", {}).get("requires", [])
        for group in data.get("dependency-groups", {}).values():
            items += [i for i in group if isinstance(i, str)]  # include-group tables are skipped
        for item in items:
            m = REQ_NAME.match(item)
            if m:
                found.append((path.relative_to(root).as_posix(), 0, m.group(1)))
    return found


def check_python(root, policy, register_text):
    known = {norm(k): v for k, v in policy["python"].items() if not k.startswith("_")}
    problems = []
    for rel, line, name in python_requirements(root):
        where = f"{rel}:{line}" if line else rel
        lic = known.get(norm(name))
        if lic is None:
            problems.append(f"{where}: Python dependency {name} has no licence in scripts/licence_policy.json")
            continue
        why = expression_problem(name, lic, policy, register_text)
        if why:
            problems.append(f"{where}: Python dependency {name} ({lic}): {why}")
    return problems


def check_npm(data, policy, register_text):
    problems = []
    for licence, packages in sorted(data.items()):
        for pkg in packages:
            name = pkg.get("name", "?")
            why = expression_problem(name, licence, policy, register_text)
            if why:
                versions = ",".join(pkg.get("versions", [])) or "?"
                problems.append(f"npm {name}@{versions} ({licence}): {why}")
    return problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument("--npm", help="file with `pnpm licenses list --json` output")
    args = ap.parse_args()
    root = Path(args.root)
    policy = json.loads((root / "scripts" / "licence_policy.json").read_text(encoding="utf-8"))
    register = root / "docs" / "legal" / "licence-register.md"
    register_text = register.read_text(encoding="utf-8") if register.exists() else ""
    problems = check_python(root, policy, register_text)
    if args.npm:
        problems += check_npm(json.loads(Path(args.npm).read_text(encoding="utf-8")), policy, register_text)
    if problems:
        print("\n".join(problems))
        print("Fix: use an allowed licence, or add an exception with a licence-register row (ADR-0076 item 9).")
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
