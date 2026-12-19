#!/usr/bin/env python3
"""QA-028: engine image build licence gate, ADR-0074 rule 7 (blocklist plus allowlist) for the engine image.

Checks three kinds of input against docs/legal/licence-register.md and scripts/licence_policy.json (read only):
 1. Static, always run: every Dockerfile under infra/ and apps/engine/ (or --dockerfile FILE, repeatable).
    * image layers: each FROM image (a later stage's own alias is skipped) must be pinned as name@sha256:digest
      and have a register row, e.g. frappe/erpnext -> ERPNext, mariadb -> MariaDB. The one variable accepted is
      a whole `${ENGINE_BASE_IMAGE}` (ERP-040): it is read from the engine-pins.json beside the Dockerfile,
      and only when nothing but comments, blank lines and the exact line `ARG ENGINE_BASE_IMAGE` stands before
      the first FROM. Any other variable or line there, or a manifest without a pinned value, fails closed.
    * a line that Docker could split or join differently from this script fails closed (unreadable_lines).
    * installed apps: `git clone`, `bench get-app`, `bench install-app` and `pip install ... /apps/<name>`
      name an app; each needs a register row. An apps.txt under those folders is read the same way.
 2. Runtime, when given (scripts/engine_image_inventory.py takes all three from a built image, and
    .github/workflows/engine-image-licences.yml runs it, QA-043):
    --apps FILE    `bench list-apps` output or apps.txt: first word of every line is an app name.
    --pip FILE     JSON list of {name, version, licence}: `check_licence_inventory.py --collect` run inside
                   the image, or any list with those keys (licence may be missing).
    --layers FILE  one image reference per line (`docker history` or `docker inspect` base images).
Rules (each failing item prints one line):
 * a name in register section 2 (Forbidden components, the AGPL apps) fails everywhere;
 * an app or layer with no register row fails; so does every pip package with no register row, whatever
   its metadata says (research rule 7: a row per package in the image);
 * a pip licence id outside the policy allow-list passes only when that register row names the same id or a
   policy exception covers the package; a WITH operand must be in the policy's withExceptions; metadata that
   conflicts with the register is never replaced by the row. Only missing metadata (empty, NONE, NOASSERTION,
   UNKNOWN) falls back to the row, and only when the row records the inventory's version;
 * an image layer matches a register row by its canonical source (registry and path, not the basename; Docker
   Hub names are normalised, tag and digest are dropped), and a clone or get-app URL must be a source the row
   records; the clone's source decides the app, never its destination folder;
 * a blocklisted licence (AGPL, SSPL, BUSL, Elastic, PolyForm, Commons-Clause) fails wherever it appears;
 * GPL is allowed only for ERPNext, HRMS, Webshop and the separate MariaDB program, and for three Python
   packages in the engine image: frappe-bench, barcodenumber and Unidecode (founders, 2026-12-10; register
   section 1f; lawyer to confirm). A register row is still needed (Webshop has none today, so adding it fails
   until the register has one); LGPL needs its register row; "Proprietary" only for our own change engine.
A licence is read from the register row's Licence column (apps, layers) or from the package metadata (pip).
Free text that names no known licence fails closed.
Fail closed: a missing register, policy or infra/ folder, no input at all, an empty or unreadable input file.
Not covered: compose or base images outside a Dockerfile FROM, apt packages, files copied into the image,
and apps added by a script the Dockerfile only calls. A Dockerfile `pip install` line is read only for an
`/apps/<name>` path: a named package or a git+ or other URL there passes the static scan (founder decision:
static gate only; the image's real package inventory is the --pip input, QA-043). Lines are checked as
written; no other build ARG is expanded.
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

GPL_OK = {
    "erpnext", "hrms", "webshop", "mariadb",  # ADR-0074 rule 7; register section 1 and 3
    "frappe-bench", "barcodenumber", "unidecode",  # QA-043, engine image only; register section 1f
}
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
# GPL by short or long name, but not AGPL or LGPL; always searched ignoring case
GPL_NAME = r"(?<![AL])GPL|(?<!Lesser[ _.-])(?<!Affero[ _.-])General[ _.-]*Public[ _.-]*Licen[cs]e"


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


URL_ID = re.compile(r"(?<![\w.-])([a-z0-9][a-z0-9.-]*\.[a-z]{2,})[/:]([\w.-]+)/([\w.-]+?)(?:\.git)?(?=$|[/#@?\s)\]'\"])", re.I)
HUB = {"docker.io", "index.docker.io", "registry-1.docker.io"}


def source_ids(text):
    """{host/org/repo} (lowercase) for every repository URL (https://, git@host:) or bare host/org/repo in text."""
    return {f"{h}/{o}/{r}".lower() for h, o, r in URL_ID.findall(text)}


def register_rows(text):
    """[{section, names, licence, forbidden, text, sources, images}] for every table row of the register."""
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
        src = " ".join(c for j, c in enumerate(cells) if j < len(header) and ("source" in header[j] or "upstream" in header[j]))
        sources = source_ids(src or " ".join(cells[1:]))
        images = {"/".join(s_.split("/")[1:3]) for s_ in sources}  # host/org/repo -> org/repo, as on Docker Hub
        images.update(t for t in (b.strip().lower().strip("/") for b in re.findall(r"`([^`]+)`", src)) if IMAGE_TOKEN.match(t))
        rows.append({"section": section, "names": names_of(cells[0], links), "licence": lic, "forbidden": section == "2",
                     "text": line, "sources": sources, "images": images})
    return rows


IMAGE_TOKEN = re.compile(r"^[a-z0-9][a-z0-9._-]*(/[a-z0-9][a-z0-9._-]*)*$")


def find(rows, name):
    """(forbidden row or None, usable row or None) for a package, app or image name."""
    n = short(name)
    keys = {n, ALIASES.get(n, n)}
    hits = [r for r in rows if keys & r["names"]]
    return (next((r for r in hits if r["forbidden"]), None), next((r for r in hits if not r["forbidden"]), None))


def ids_from_text(text):
    ids = [i for pat, i in BLOCKED_TEXT if re.search(pat, text, re.I)]
    if re.search(GPL_NAME, text, re.I):
        ids.append("GPL-3.0")
    if re.search(r"\bLGPL|Lesser General Public", text):
        ids.append("LGPL-3.0-or-later")
    ids += [i for pat, i in PERMISSIVE_TEXT if re.search(pat, text)]
    return ids


def id_problem(name, lic, policy, has_row, authorized=True):
    """None when one SPDX-like id is acceptable for this item, else the reason.

    authorized: a register row or a policy exception names this id for the item (needed for an id that is not
    on the allow-list)."""
    n = short(name)
    if cl.matches(lic, policy["blockedAnywhere"]):
        return f"{lic} is blocklisted"
    if lic == "LicenseRef-Proprietary":
        return None if n in OWN_PROPRIETARY else "proprietary licence on a third-party item"
    # GPL_NAME anywhere in the id: also bare "GPL", "gpl3+", "GNU-GPL-3.0", "LicenseRef-GPL"
    if cl.matches(lic, policy["neverAllowed"]) or re.search(GPL_NAME, lic, re.I):
        return None if n in GPL_OK and has_row else (
            f"{lic} is allowed only for ERPNext, HRMS, Webshop and MariaDB, and the packages frappe-bench, "
            "barcodenumber and Unidecode, each with a register row")
    if lic in policy["allowed"]:
        return None
    return None if has_row and authorized else (
        f"{lic} is not on the allow-list and no licence-register row or policy exception authorizes it")


def row_problem(name, row, policy):
    """Problem for an app or layer from the licence column of its register row."""
    ids = ids_from_text(row["licence"])
    if not ids:
        return f"register licence {row['licence']!r} names no known licence; fail closed"
    reasons = [r for r in (id_problem(name, i, policy, True) for i in ids) if r]
    return "; ".join(reasons) if reasons else None


def row_names_id(row, lic):
    """The row's Licence column spells this exact id, or a policy exception covers it (the caller checks that)."""
    return row is not None and re.search(rf"(?<![\w.-]){re.escape(lic)}(?![\w.-])", row["licence"], re.I) is not None


def expr_problem(name, expr, policy, row):
    tree = cl.parse(expr)
    if tree is None:
        raise ValueError("empty")
    blocked = [x for _, lic, op in cl.leaves(tree) for x in (lic, op) if x and cl.matches(x, policy["blockedAnywhere"])]
    if blocked:
        return f"{blocked[0]} is blocklisted"
    unreviewed = [f"WITH operand {op} is unreviewed" for _, _, op in cl.leaves(tree)
                  if op and op not in policy["withExceptions"]]
    if unreviewed:
        return "; ".join(unreviewed)

    def authorized(lic):
        return row_names_id(row, lic) or cl.exception_for(name, lic, policy) is not None

    def walk(node):
        if node[0] == "ID":
            return id_problem(name, node[1], policy, row is not None, authorized(node[1]))
        reasons = [walk(c) for c in node[1]]
        if node[0] == "OR":
            return None if any(r is None for r in reasons) else "; ".join(reasons)
        return "; ".join(r for r in reasons if r) or None

    return walk(tree)


def check_named(kind, name, where, rows, policy, source=None):
    forbidden, row = find(rows, name)
    if forbidden:
        return [f"{where}: {kind} {name} is a forbidden component (register section 2, AGPL)"]
    if row is None:
        return [f"{where}: {kind} {name} has no row in docs/legal/licence-register.md (ADR-0074 rule 7)"]
    if source and not (source_ids(source) & row["sources"]):
        return [f"{where}: {kind} {name} is fetched from {source}, which is not a source recorded in its "
                "licence-register row (ADR-0074 rule 7)"]
    why = row_problem(name, row, policy)
    return [f"{where}: {kind} {name} ({row['licence']}): {why}"] if why else []


MISSING_METADATA = {"", "none", "noassertion", "unknown"}


def version_recorded(row, version):
    """The row's text records this exact version (or a `N.N.x` pattern that covers it)."""
    if not isinstance(version, str) or not version.strip():
        return False
    v, text = version.strip(), row["text"]
    if re.search(rf"(?<![\w.]){re.escape(v)}(?![\w]|\.\d)", text):
        return True
    return any(v.startswith(p + ".") for p in re.findall(r"(?<![\w.])(\d+(?:\.\d+)*)\.x\b", text))


def pip_licence_problem(name, item, row, policy):
    """Reason string, or None, for one pip inventory entry's licence against its register row (may be None)."""
    expr = item.get("licence")
    if expr is not None and not isinstance(expr, str):
        return f"licence metadata {expr!r} is not a string; fail closed"
    if (expr or "").strip().lower() in MISSING_METADATA:
        if row is None:
            return "licence unknown (no parseable metadata) and no licence-register row"
        if not version_recorded(row, item.get("version")):
            return (f"licence metadata is missing and the register row does not record version "
                    f"{item.get('version', '?')}; record it or fix the metadata")
        return row_problem(name, row, policy)
    row_missing = "has no licence-register row (ADR-0074 rule 7)" if row is None else None
    try:
        why = expr_problem(name, expr, policy, row)
    except ValueError:
        ids = ids_from_text(expr)  # free text: judged by the ids it names, never replaced by the row
        if not ids:
            why = "licence metadata is not an SPDX expression and names no known licence; fail closed"
        else:
            why = "; ".join(r for r in (id_problem(name, i, policy, row is not None, row_names_id(row, i)) for i in ids) if r) or None
    return "; ".join(r for r in (row_missing, why) if r) or None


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
        expr = item.get("licence")
        blocked = [i for pat, i in BLOCKED_TEXT if isinstance(expr, str) and re.search(pat, expr, re.I)]
        if blocked:  # free-text metadata ("AGPLv3", "GNU Affero General Public License v3") is not strict SPDX
            problems.append(f"{where}: pip {label} ({expr}): {blocked[0]} is blocklisted")
            continue
        why = pip_licence_problem(name, item, row, policy)
        if why:
            problems.append(f"{where}: pip {label} ({expr or 'no licence'}): {why}")
    return problems


# Characters str.splitlines() or strip() treats as a line end or space and Docker does not (or the reverse).
ODD_CHAR = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u2028\u2029\ufeff]|\r(?!\n)")


def read_dockerfile(path):
    """The text with its line ends as written: Path.read_text() turns a lone CR into a newline, Docker does not."""
    return Path(path).read_bytes().decode("utf-8")


def unreadable_lines(text):
    """[(line number, reason)] for each line Docker could split or join differently from logical_lines()."""
    bad, continued = [], False
    for n, raw in enumerate(text.split("\n"), 1):
        odd = ODD_CHAR.search(raw + "\n")
        raw = raw.removesuffix("\r")
        if odd:
            bad.append((n, f"control or line-separator character U+{ord(odd.group()):04X}"))
        if re.match(r"\s*#\s*escape\s*=", raw, re.I):
            bad.append((n, "an `# escape=` directive changes how Docker joins lines"))
        if raw.lstrip().startswith("#"):
            continue
        if continued and not raw.strip():
            bad.append((n, "blank line inside a continued instruction"))
        continued = raw.rstrip().endswith("\\")
        if continued and not re.search(r"(?:^|[^\\])\\[ \t]*$", raw):
            bad.append((n, "the backslash at the end of this line does not continue it in Docker"))
    return bad


def logical_lines(text):
    """(line number, text) of Dockerfile instructions with continuations joined and comments dropped.

    Joined as Docker does, with nothing in between: `FRO\\` and `M x` is `FROM x`."""
    out, buf, start = [], "", 0
    for n, raw in enumerate(text.splitlines(), 1):
        if raw.lstrip().startswith("#"):
            continue
        if not buf:
            start = n
        if raw.rstrip().endswith("\\"):
            buf += raw.rstrip()[:-1]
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


def source_of(arg):
    """The argument when it is not a bare app name (a URL, path or org/repo): it must then be a recorded source."""
    return arg if re.search(r"[/:@]", arg) else None


BASE_ARG = "ENGINE_BASE_IMAGE"
ENGINE_PINS = Path(__file__).resolve().parent.parent / "infra" / "dev" / "docker" / "engine-pins.json"
PINNED = re.compile(r"[a-z0-9][a-z0-9._:/-]*@sha256:[0-9a-f]{64}")


def manifest_base(pins):
    """The digest-pinned ENGINE_BASE_IMAGE of one engine-pins.json, or None when it has no such value."""
    try:
        ref = json.loads(Path(pins).read_text(encoding="utf-8"))["services"]["engine"]["build"]["args"][BASE_ARG]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return ref if isinstance(ref, str) and PINNED.fullmatch(ref) else None


def base_arg_problem(text):
    """Why a FROM ${ENGINE_BASE_IMAGE} in this Dockerfile cannot be trusted to be the manifest's value, or None.

    Before the first FROM, Docker reads the default from any ARG, however it is spelled. So the physical lines
    there are compared with an exact list instead of being parsed. A later ARG may not name the argument either."""
    declared = False
    for n, raw in enumerate(text.split("\n"), 1):
        line = raw.removesuffix("\r")
        if re.match(r"[ \t]*FROM[ \t]", line, re.I):
            break
        if line == f"ARG {BASE_ARG}":
            declared = True
        elif line.strip(" \t") and not line.lstrip(" \t").startswith("#"):
            return f"line {n}: only comments, blank lines and exactly `ARG {BASE_ARG}` may stand before the first FROM"
    if not declared:
        return f"no `ARG {BASE_ARG}` line before the first FROM"
    for n, line in logical_lines(text):
        word, rest = (line.strip().split(None, 1) + ["", ""])[:2]
        if word.upper() != "ARG" or rest == BASE_ARG:
            continue
        if BASE_ARG in re.sub(r"[\"'\\]", "", rest):
            return f"line {n}: an ARG gives {BASE_ARG} a value"
        if "$" in rest:
            return f"line {n}: an ARG line that uses a variable is not analysed; write its value without `$`"
    return None


def dockerfile_items(text, pins=ENGINE_PINS):
    """([(line, image)], [(line, app, source or None)], [(line, why it cannot be verified)]) found in one Dockerfile.

    pins: the manifest a FROM ${ENGINE_BASE_IMAGE} is read from; a FROM that cannot be resolved keeps its `$`."""
    images, apps, bad, stages = [], [], unreadable_lines(text), set()
    for n, line in logical_lines(text):
        head = line.strip().split(None, 1)
        if not head:
            continue
        if head[0].upper() == "FROM":
            try:
                toks = [t for t in shlex.split(head[1]) if not t.startswith("--")]
            except ValueError:
                bad.append((n, f"FROM line cannot be parsed: {line.strip()[:60]}"))
                continue
            if toks and toks[0] not in stages and toks[0].lower() != "scratch":
                ref = toks[0]
                is_base = ref in (f"${BASE_ARG}", f"${{{BASE_ARG}}}")
                why = base_arg_problem(text) if is_base else None
                if why:
                    bad.append((n, f"FROM {ref} is not accepted: {why}"))
                else:
                    images.append((n, (manifest_base(pins) or ref) if is_base else ref))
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
                    if pos:  # the source decides the app; the destination folder is only a name we do not trust
                        apps.append((n, app_name(pos[0]), source_of(pos[0])))
                elif tok in ("get-app", "install-app") and i and toks[i - 1] == "bench":
                    apps += [(n, app_name(p), source_of(p)) for p in positionals(toks[i + 1:])]
            if re.search(r"\bpip3?\s+install\b", cmd):
                apps += [(n, m, None) for m in re.findall(r"/apps/([A-Za-z0-9_.-]+)", cmd)]
    return images, apps, bad


def image_name(ref):
    return re.split(r"[@:]", ref.rsplit("/", 1)[-1])[0]


def image_identity(ref):
    """Canonical source of an image reference: [registry/]path without tag or digest; Docker Hub names are
    normalised (no registry, no library/ prefix), so `docker.io/library/mariadb:11` is `mariadb`."""
    path = ref.split("@")[0]
    last = path.rsplit("/", 1)[-1]
    if ":" in last:
        path = path[: len(path) - len(last)] + last.split(":")[0]
    parts = path.lower().split("/")
    if len(parts) > 1 and ("." in parts[0] or ":" in parts[0] or parts[0] == "localhost"):
        registry, parts = parts[0], parts[1:]
    else:
        registry = None
    if registry in HUB:
        registry = None
    if registry is None and parts[0] == "library" and len(parts) > 1:
        parts = parts[1:]
    return "/".join(([registry] if registry else []) + parts)


def check_image(ref, where, rows, policy):
    if "$" in ref:
        return [f"{where}: image {ref} is built from a variable that does not resolve to a pinned "
                "digest in engine-pins.json and cannot be checked; fail closed"]
    name, ident = image_name(ref), image_identity(ref)
    forbidden, _ = find(rows, name)  # a forbidden basename fails under any registry or namespace
    if forbidden:
        return [f"{where}: image layer {name} is a forbidden component (register section 2, AGPL)"]
    row = next((r for r in rows if not r["forbidden"] and ident in r["images"]), None)
    if row is None:
        return [f"{where}: image layer {ident} has no row for this source in docs/legal/licence-register.md "
                "(ADR-0074 rule 7)"]
    why = row_problem(name, row, policy)
    return [f"{where}: image layer {ident} ({row['licence']}): {why}"] if why else []


def one_line(text):
    """A problem as one log line with no `::`: package metadata is untrusted and CI reads `::` as a command."""
    return re.sub(r":(?=:)", ": ", " ".join(text.splitlines()))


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
            text = read_dockerfile(path)
        except (OSError, UnicodeDecodeError) as err:
            problems.append(f"{rel(path)}: unreadable ({err.__class__.__name__}); fail closed")
            continue
        images, apps, bad = dockerfile_items(text, path.parent / ENGINE_PINS.name)
        problems += [f"{rel(path)}:{n}: {t}; fail closed" for n, t in bad]
        for n, ref in images:
            problems += check_image(ref, f"{rel(path)}:{n}", rows, policy)
            if "$" not in ref and not PINNED.fullmatch(ref):
                problems.append(f"{rel(path)}:{n}: FROM {ref} is not pinned as name@sha256:digest; fail closed")
        for n, name, source in sorted(set(apps), key=lambda a: (a[0], a[1], a[2] or "")):
            problems += check_named("app", name, f"{rel(path)}:{n}", rows, policy, source)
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
        print("\n".join(one_line(p) for p in problems))
        print("Fix: remove the item, or record its licence in docs/legal/licence-register.md (ADR-0074 rule 7).")
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
