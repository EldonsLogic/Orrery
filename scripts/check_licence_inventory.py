#!/usr/bin/env python3
"""QA-027: licence scanner, rest of ADR-0074 rule 7 (builds on QA-031's scripts/check_licences.py).

QA-031 checks declared Python dependencies and the npm lockfile against the allow-list. This adds:
1. Register row per package: every Python package in scripts/licence_policy.json needs a table row
   in docs/legal/licence-register.md whose first cell names it.
2. Install commands: every `pip install` in Dockerfiles, shell scripts and workflows may name only
   packages in the policy (exact pins must be recorded versions), `-r` files (already checked),
   local paths and `-e` editable installs of our own code. Anything else fails closed.
3. Resolved inventory (--resolved FILE, made by `--collect` in the CI environment after pip install):
   every installed distribution, transitive ones included, is checked with the same rules as
   check_licences.py. Licence = package metadata SPDX expression (License-Expression, or a License
   field that parses as SPDX); else the hand-recorded policy licence for that name; else NOASSERTION,
   which fails. AGPL-family, unknown and NOASSERTION fail wherever they appear.
NOT covered: engine image apps (QA-028), npm packages outside web/.
Prints one line per problem and exits 1, or prints OK.
Usage: check_licence_inventory.py [--root DIR] [--resolved FILE]  |  --collect
"""
import argparse
import json
import re
import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_licences as cl  # noqa: E402

SCAN_GLOBS = ("Dockerfile*", "*.sh", "*.yml", "*.yaml")
WHEEL = re.compile(r"/([A-Za-z0-9_.]+?)-(\d[^-]*)-[^/]*\.whl(?:#.*)?$")
NOASSERTION = "NOASSERTION"


def register_names(text):
    """Normalised first-cell names of every table row in the register."""
    names = set()
    for line in text.splitlines():
        if line.startswith("|") and not line.startswith("|---"):
            first = line.strip("|").split("|")[0]
            first = re.sub(r"\(.*?\)|[*`]", " ", first)
            names.update(cl.norm(w) for w in re.split(r"[\s,/]+", first) if w)
    return names


def check_register_rows(policy, register_text):
    have = register_names(register_text)
    return [f"Python package {name} is in scripts/licence_policy.json but has no row in docs/legal/licence-register.md"
            for name in policy["python"] if not name.startswith("_") and cl.norm(name) not in have]


def pip_commands(text):
    """Argument lists of every `pip install` in a file (continuations joined)."""
    joined = re.sub(r"\\\n", " ", text)
    for line in joined.splitlines():
        if line.lstrip().startswith("#"):
            continue
        m = re.search(r"\bpip3?\s+install\b(.*)$", line)
        if m:
            rest = re.split(r"\s*(?:&&|\|\||;|\|)\s*", m.group(1))[0]
            try:
                yield shlex.split(rest)
            except ValueError:
                yield ["<unparseable>"]


def check_installs(root, policy):
    known = {cl.norm(k): v for k, v in policy["python"].items() if not k.startswith("_")}
    problems = []
    files = []
    for pattern in SCAN_GLOBS:
        files += list(cl.tracked(root, pattern))  # skips dot folders, so workflows are added below
        files += list((root / ".github").rglob(pattern))
    for path in sorted(set(files)):
        rel = path.relative_to(root).as_posix()
        if rel.startswith(("docs/", "web/")):
            continue
        for args in pip_commands(path.read_text(encoding="utf-8", errors="replace")):
            skip = False
            for tok in args:
                if skip:
                    skip = False
                    continue
                if tok in ("-r", "--requirement", "-c", "--constraint", "-e", "--editable"):
                    skip = True  # requirement files are checked by check_licences; editable = our code
                    continue
                if tok.startswith("-") or tok.startswith(("/", ".", "$")) or "${" in tok or "$(" in tok:
                    continue  # plain options and local paths or shell variables (our own code)
                wheel = WHEEL.search(tok) if tok.startswith("http") else None
                if wheel:
                    name, pin = wheel.group(1), wheel.group(2)
                else:
                    req = cl.parse_requirement(tok)
                    if req is None:
                        problems.append(f"{rel}: pip install of an unverifiable requirement ({tok!r})")
                        continue
                    name, pin = req
                entry = known.get(cl.norm(name))
                if entry is None:
                    problems.append(f"{rel}: pip install {name} has no licence in scripts/licence_policy.json")
                elif pin is not None and pin not in entry["versions"]:
                    problems.append(f"{rel}: pip install {name}=={pin} is not a recorded version {entry['versions']}")
    return problems


def collect():
    """Installed distributions of this environment: [{name, version, licence}]."""
    from importlib import metadata
    out = []
    for dist in metadata.distributions():
        md = dist.metadata
        expr = md.get("License-Expression")
        if not expr:
            lic = (md.get("License") or "").strip()
            expr = lic if lic and len(lic) < 80 and "\n" not in lic else None
        out.append({"name": md["Name"], "version": dist.version, "licence": expr})
    return sorted(out, key=lambda d: d["name"].lower())


def resolved_licence(item, known):
    """SPDX expression to check: metadata if it parses, else the recorded policy licence, else NOASSERTION."""
    expr = item.get("licence")
    if expr:
        try:
            if cl.parse(expr) is not None:
                return expr
        except ValueError:
            pass
    entry = known.get(cl.norm(item.get("name", "")))
    return entry["licence"] if entry else NOASSERTION


def check_resolved(inventory, policy, rows):
    if not isinstance(inventory, list) or not inventory:
        return ["resolved Python inventory is empty or not a list"]
    known = {cl.norm(k): v for k, v in policy["python"].items() if not k.startswith("_")}
    problems = []
    for item in inventory:
        name = item.get("name", "?")
        expr = resolved_licence(item, known)
        if expr == NOASSERTION:
            problems.append(f"resolved {name}=={item.get('version', '?')}: licence is unknown (NOASSERTION); "
                            f"record it in scripts/licence_policy.json python after reading package metadata")
            continue
        why = cl.expression_problem(name, expr, policy, rows)
        if why:
            problems.append(f"resolved {name}=={item.get('version', '?')} ({expr}): {why}")
    return problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument("--resolved", help="JSON made by --collect")
    ap.add_argument("--collect", action="store_true", help="print the installed-distribution inventory as JSON")
    args = ap.parse_args()
    if args.collect:
        print(json.dumps(collect(), indent=1))
        return 0
    root = Path(args.root).resolve()
    policy = json.loads((root / "scripts" / "licence_policy.json").read_text(encoding="utf-8"))
    register = root / "docs" / "legal" / "licence-register.md"
    text = register.read_text(encoding="utf-8") if register.exists() else ""
    rows, problems = cl.register_1d(text)
    problems += check_register_rows(policy, text)
    problems += check_installs(root, policy)
    if args.resolved:
        try:
            inventory = json.loads(Path(args.resolved).read_text(encoding="utf-8"))
        except (OSError, ValueError) as err:
            inventory = None
            problems.append(f"resolved Python inventory unreadable: {err}")
        if inventory is not None:
            problems += check_resolved(inventory, policy, rows)
    if problems:
        print("\n".join(problems))
        print("Fix: use an allowed licence, record the package in the policy and the register (ADR-0074 rule 7).")
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
