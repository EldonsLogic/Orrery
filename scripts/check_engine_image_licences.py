#!/usr/bin/env python3
"""QA-028: engine image build licence gate, ADR-0074 rule 7 (blocklist plus allowlist) for the engine image.

Checks three kinds of input against docs/legal/licence-register.md and scripts/licence_policy.json (read only):
 1. Static, always run: every Dockerfile under infra/ and apps/engine/ (or --dockerfile FILE, repeatable).
    * image layers: each FROM image (a later stage's own alias is skipped; ARG-built names fail closed) must
      have a register row, e.g. frappe/erpnext -> ERPNext, mariadb -> MariaDB.
    * installed apps: `git clone`, `bench get-app`, `bench install-app` and `pip install ... /apps/<name>`
      name an app; each needs a register row. An apps.txt under those folders is read the same way.
 2. Runtime, when given (what a real build would pipe in; the repo has no such wiring yet):
    --apps FILE    `bench list-apps` output or apps.txt: first word of every line is an app name.
    --pip FILE     JSON list of {name, version, licence}: `check_licence_inventory.py --collect` run inside
                   the image, or any list with those keys (licence may be missing).
    --layers FILE  one image reference per line (`docker history` or `docker inspect` base images).
Rules (each failing item prints one line):
 * a name in register section 2 (Forbidden components, the AGPL apps) fails everywhere;
 * an app or layer with no register row fails; so does a pip package whose licence is not on the policy
   allow-list and which has no register row (a package with an allow-listed licence needs no row);
 * a blocklisted licence (AGPL, SSPL, BUSL, Elastic, PolyForm, Commons-Clause) fails wherever it appears;
 * GPL is allowed only for ERPNext, HRMS, Webshop and the separate MariaDB program (a register row is still
   needed; Webshop has none today, so adding it fails until the register has one); LGPL needs its register row;
   "Proprietary" only for our own change engine.
A licence is read from the register row's Licence column (apps, layers) or from the package metadata with the
register row as fallback (pip). Free text that names no known licence fails closed.
Fail closed: a missing register, policy or infra/ folder, no input at all, an empty or unreadable input file.
Not covered: compose or base images outside a Dockerfile FROM, apt packages, files copied into the image,
and apps added by a script the Dockerfile only calls. Lines are checked as written; build ARGs are not expanded.
Prints one line per problem and exits 1, or prints OK.
Usage: check_engine_image_licences.py [--root DIR] [--dockerfile FILE]... [--apps FILE] [--pip FILE] [--layers FILE]
"""
import argparse
import json
import re
import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_licences as cl  # noqa: E402

GPL_OK = {"erpnext", "hrms", "webshop", "mariadb"}  # ADR-0074 rule 7; register section 1 and 3
OWN_PROPRIETARY = {"change-engine"}
ALIASES = {"frappe": "frappe-framework", "zatca-erpgulf": "erpgulf-zatca", "change-engine": "change-engine-module"}
BLOCKED_TEXT = (
    (r"AGPL|Affero", "AGPL-3.0"), (r"SSPL|Server Side Public", "SSPL-1.0"), (r"BUSL|Business Source", "BUSL-1.1"),
    (r"Elastic", "Elastic-2.0"), (r"PolyForm", "PolyForm-Noncommercial-1.0.0"), (r"Commons[- ]Clause", "Commons-Clause"),
)
PERMISSIVE_TEXT = (
    (r"\bMIT\b", "MIT"), (r"Apache", "Apache-2.0"), (r"\bBSD", "BSD-3-Clause"), (r"\bISC\b", "ISC"),
    (r"\bMPL", "MPL-2.0"), (r"Proprietary", "LicenseRef-Proprietary"),
)
OPTS_WITH_ARG = {"--branch", "-b", "--depth", "--origin", "-o", "--name", "--cache-key", "--platform", "--config"}


def short(name):
    return re.sub(r"[\s_.-]+", "-", name.strip()).lower()


def names_of(first, links=""):
    """Normalised names a register row answers to: first cell, backticked words, repo names, frappe- stripped."""
    out = set()
    cleaned = re.sub(r"\(.*?\)", " ", first).replace("*", "").replace("`", "").strip()
    if cleaned:
        out.add(short(cleaned))
    out.update(short(b) for b in re.findall(r"`([^`]+)`", first))
    out.update(short(m.rstrip("/").removesuffix(".git")) for m in re.findall(r"github\.com/[^/\s)]+/([^/\s)#]+)", links))
    out.update(n[len("frappe-"):] for n in list(out) if n.startswith("frappe-") and len(n) > len("frappe-"))
    return {n for n in out if n}


def register_rows(text):
    """[{section, names, licence, forbidden}] for every table row of the register."""
    rows, section, header = [], None, None
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("#"):
            m = re.match(r"#+\s+(\d+[a-z0-9-]*)\.", line)
            section, header = (m.group(1) if m else None), None
            continue
        if not line.startswith("|"):
            header = None
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if header is None:
            header = [c.lower() for c in cells]
            continue
        if line.startswith("|---") or set(line.replace("|", "").strip()) <= set("-: "):
            continue
        lic = next((cells[j] for j, h in enumerate(header) if h == "licence" and j < len(cells)), "")
        links = " ".join(cells[1:]) if section == "2" else ""
        rows.append({"section": section, "names": names_of(cells[0], links), "licence": lic, "forbidden": section == "2"})
    return rows


def find(rows, name):
    """(forbidden row or None, usable row or None) for a package, app or image name."""
    n = short(name)
    keys = {n, ALIASES.get(n, n)}
    hits = [r for r in rows if keys & r["names"]]
    return (next((r for r in hits if r["forbidden"]), None), next((r for r in hits if not r["forbidden"]), None))


def ids_from_text(text):
    ids = [i for pat, i in BLOCKED_TEXT if re.search(pat, text, re.I)]
    if re.search(r"(?<![AL])GPL\b", text):
        ids.append("GPL-3.0")
    if re.search(r"\bLGPL", text):
        ids.append("LGPL-3.0-or-later")
    ids += [i for pat, i in PERMISSIVE_TEXT if re.search(pat, text)]
    return ids


def id_problem(name, lic, policy, has_row):
    """None when one SPDX-like id is acceptable for this item, else the reason."""
    n = short(name)
    if cl.matches(lic, policy["blockedAnywhere"]):
        return f"{lic} is blocklisted"
    if lic == "LicenseRef-Proprietary":
        return None if n in OWN_PROPRIETARY else "proprietary licence on a third-party item"
    if cl.matches(lic, policy["neverAllowed"]):
        return None if n in GPL_OK and has_row else (
            f"{lic} is allowed only for ERPNext, HRMS, Webshop and MariaDB, each with a register row")
    if lic in policy["allowed"]:
        return None
    return None if has_row else f"{lic} is not on the allow-list and has no licence-register row"


def row_problem(name, row, policy):
    """Problem for an app or layer from the licence column of its register row."""
    ids = ids_from_text(row["licence"])
    if not ids:
        return f"register licence {row['licence']!r} names no known licence; fail closed"
    reasons = [r for r in (id_problem(name, i, policy, True) for i in ids) if r]
    return "; ".join(reasons) if reasons else None


def expr_problem(name, expr, policy, has_row):
    tree = cl.parse(expr)
    if tree is None:
        raise ValueError("empty")
    blocked = [x for _, lic, op in cl.leaves(tree) for x in (lic, op) if x and cl.matches(x, policy["blockedAnywhere"])]
    if blocked:
        return f"{blocked[0]} is blocklisted"

    def walk(node):
        if node[0] == "ID":
            return id_problem(name, node[1], policy, has_row)
        reasons = [walk(c) for c in node[1]]
        if node[0] == "OR":
            return None if any(r is None for r in reasons) else "; ".join(reasons)
        return "; ".join(r for r in reasons if r) or None

    return walk(tree)


def check_named(kind, name, where, rows, policy):
    forbidden, row = find(rows, name)
    if forbidden:
        return [f"{where}: {kind} {name} is a forbidden component (register section 2, AGPL)"]
    if row is None:
        return [f"{where}: {kind} {name} has no row in docs/legal/licence-register.md (ADR-0074 rule 7)"]
    why = row_problem(name, row, policy)
    return [f"{where}: {kind} {name} ({row['licence']}): {why}"] if why else []


def check_pip(inventory, rows, policy, where):
    if not isinstance(inventory, list) or not inventory:
        return [f"{where}: pip inventory is empty or not a list; fail closed"]
    problems = []
    for item in inventory:
        if not isinstance(item, dict) or not item.get("name"):
            problems.append(f"{where}: pip inventory entry without a name: {item!r}")
            continue
        name, label = item["name"], f"{item['name']}=={item.get('version', '?')}"
        forbidden, row = find(rows, name)
        if forbidden:
            problems.append(f"{where}: pip {label} is a forbidden component (register section 2, AGPL)")
            continue
        expr, why = item.get("licence"), None
        blocked = [i for pat, i in BLOCKED_TEXT if isinstance(expr, str) and re.search(pat, expr, re.I)]
        if blocked:  # free-text metadata ("AGPLv3", "GNU Affero General Public License v3") is not strict SPDX
            problems.append(f"{where}: pip {label} ({expr}): {blocked[0]} is blocklisted")
            continue
        try:
            why = expr_problem(name, expr, policy, row is not None)
        except ValueError:
            if row is None:
                why = "licence unknown (no parseable metadata) and no licence-register row"
            else:
                why = row_problem(name, row, policy)
        if why:
            problems.append(f"{where}: pip {label} ({expr or 'no licence'}): {why}")
    return problems


def logical_lines(text):
    """(line number, text) of Dockerfile instructions with continuations joined and comments dropped."""
    out, buf, start = [], "", 0
    for n, raw in enumerate(text.splitlines(), 1):
        if raw.lstrip().startswith("#"):
            continue
        if not buf:
            start = n
        if raw.rstrip().endswith("\\"):
            buf += raw.rstrip()[:-1] + " "
            continue
        out.append((start, buf + raw))
        buf = ""
    if buf:
        out.append((start, buf))
    return out


def split_cmds(line):
    return [c for c in re.split(r"\s*(?:&&|\|\||;|\|)\s*", line) if c.strip()]


def positionals(tokens):
    out, skip = [], False
    for tok in tokens:
        if skip:
            skip = False
        elif tok in OPTS_WITH_ARG:
            skip = True
        elif not tok.startswith("-"):
            out.append(tok)
    return out


def app_name(ref):
    return re.sub(r"\.git$", "", ref.rstrip("/").rsplit("/", 1)[-1].split("@")[0].split("#")[0])


def dockerfile_items(text):
    """([(line, image)], [(line, app)], [(line, unverifiable text)]) found in one Dockerfile."""
    images, apps, bad, stages = [], [], [], set()
    for n, line in logical_lines(text):
        head = line.strip().split(None, 1)
        if not head:
            continue
        if head[0].upper() == "FROM":
            try:
                toks = [t for t in shlex.split(head[1]) if not t.startswith("--")]
            except ValueError:
                bad.append((n, line.strip()[:60]))
                continue
            if toks and toks[0] not in stages and toks[0].lower() != "scratch":
                images.append((n, toks[0]))
            if len(toks) >= 3 and toks[1].upper() == "AS":
                stages.add(toks[2])
            continue
        for cmd in split_cmds(line):
            try:
                toks = shlex.split(cmd)
            except ValueError:
                continue
            for i, tok in enumerate(toks):
                if tok == "clone" and i and toks[i - 1] == "git":
                    pos = positionals(toks[i + 1:])
                    if pos:
                        dest = pos[1] if len(pos) > 1 else ""
                        apps.append((n, app_name(dest) if "/apps/" in dest else app_name(pos[0])))
                elif tok in ("get-app", "install-app") and i and toks[i - 1] == "bench":
                    apps += [(n, app_name(p)) for p in positionals(toks[i + 1:])]
            if re.search(r"\bpip3?\s+install\b", cmd):
                apps += [(n, m) for m in re.findall(r"/apps/([A-Za-z0-9_.-]+)", cmd)]
    return images, apps, bad


def image_name(ref):
    return re.split(r"[@:]", ref.rsplit("/", 1)[-1])[0]


def check_image(ref, where, rows, policy):
    if "$" in ref:
        return [f"{where}: image {ref} is built from a variable and cannot be checked; fail closed"]
    return check_named("image layer", image_name(ref), where, rows, policy)


def read_lines(path):
    return [ln.split("#")[0].strip() for ln in Path(path).read_text(encoding="utf-8").splitlines()
            if ln.split("#")[0].strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument("--dockerfile", action="append", default=[])
    ap.add_argument("--apps")
    ap.add_argument("--pip")
    ap.add_argument("--layers")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    problems = []
    register, policy_file = root / "docs" / "legal" / "licence-register.md", root / "scripts" / "licence_policy.json"
    if not register.is_file() or not policy_file.is_file():
        print("docs/legal/licence-register.md or scripts/licence_policy.json is missing; fail closed (ADR-0074 rule 7)")
        return 1
    policy = json.loads(policy_file.read_text(encoding="utf-8"))
    rows = register_rows(register.read_text(encoding="utf-8"))
    if not any(not r["forbidden"] for r in rows) or not any(r["forbidden"] for r in rows):
        print("licence register has no component rows or no forbidden-components table; fail closed")
        return 1

    dockerfiles, appfiles = [Path(p) for p in args.dockerfile], []
    if not args.dockerfile:
        if not (root / "infra").is_dir():
            problems.append("infra/ is missing: no engine image build to check, fail closed (ADR-0074 rule 7)")
        for top in ("infra", "apps/engine"):
            base = root / top
            if base.is_dir():
                dockerfiles += [p for p in cl.tracked(base, "Dockerfile*") if p.is_file()]
                appfiles += [p for p in cl.tracked(base, "apps.txt") if p.is_file()]
    runtime = any((args.apps, args.pip, args.layers))
    if not dockerfiles and not appfiles and not runtime and not problems:
        problems.append("no Dockerfile, apps.txt or runtime input found: nothing to check, fail closed")

    def rel(p):
        try:
            return Path(p).resolve().relative_to(root).as_posix()
        except ValueError:
            return str(p)

    for path in sorted(dockerfiles):
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as err:
            problems.append(f"{rel(path)}: unreadable ({err.__class__.__name__}); fail closed")
            continue
        images, apps, bad = dockerfile_items(text)
        problems += [f"{rel(path)}:{n}: FROM line cannot be parsed: {t}; fail closed" for n, t in bad]
        for n, ref in images:
            problems += check_image(ref, f"{rel(path)}:{n}", rows, policy)
        for n, name in sorted(set(apps)):
            problems += check_named("app", name, f"{rel(path)}:{n}", rows, policy)
    for path in sorted(appfiles) + ([Path(args.apps)] if args.apps else []):
        try:
            names = [ln.split()[0] for ln in read_lines(path)]
        except (OSError, UnicodeDecodeError) as err:
            problems.append(f"{rel(path)}: unreadable ({err.__class__.__name__}); fail closed")
            continue
        if not names:
            problems.append(f"{rel(path)}: no app listed; fail closed")
        for name in names:
            problems += check_named("app", name, rel(path), rows, policy)
    if args.layers:
        try:
            refs = read_lines(args.layers)
        except (OSError, UnicodeDecodeError) as err:
            refs = []
            problems.append(f"{args.layers}: unreadable ({err.__class__.__name__}); fail closed")
        else:
            if not refs:
                problems.append(f"{args.layers}: no image listed; fail closed")
        for ref in refs:
            problems += check_image(ref, rel(args.layers), rows, policy)
    if args.pip:
        try:
            inventory = json.loads(Path(args.pip).read_text(encoding="utf-8"))
        except (OSError, ValueError) as err:
            problems.append(f"{args.pip}: pip inventory unreadable ({err.__class__.__name__}); fail closed")
        else:
            problems += check_pip(inventory, rows, policy, rel(args.pip))
    if problems:
        print("\n".join(problems))
        print("Fix: remove the item, or record its licence in docs/legal/licence-register.md (ADR-0074 rule 7).")
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
