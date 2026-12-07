"""Shared helpers for docs scripts (stdlib only)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATUSES = ("todo", "doing", "done", "blocked")
GATES = ("G0", "G1", "G2", "G3", "G4", "G5")
OWNERS = ("eldon", "partner", "unassigned")
ID_RE = re.compile(r"^[A-Z]+(?:-[A-Z]+)*-\d{3}$")
COLUMNS = ["ID", "Item", "Part", "Gate", "Depends", "Owner", "Status"]
FOLDED_HEADING = "## Folded rows"
FOLDED_RE = re.compile(r"^- ([A-Z]+(?:-[A-Z]+)*-\d{3}): folded into (#\d+|[A-Z]+(?:-[A-Z]+)*-\d{3})\b")
DEPENDS_SPLIT = re.compile(r"[,;\s]+")


def folded_hosts(path=None):
    """Map each folded ID to its host: a plan row ID, or `#N` for the open PR that carries all of its work.

    Folded rows are listed under "## Folded rows" below the table, one `- ID: folded into <ROW-ID or #N>` line each.
    They stay valid where they are already named (session logs, Depends) but are not plan rows,
    so no count, status or gate report includes them."""
    path = path or ROOT / "docs" / "PLAN.md"
    if not path.exists():
        return {}
    out, inside = {}, False
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            inside = line.strip() == FOLDED_HEADING
            continue
        m = FOLDED_RE.match(line) if inside else None
        if m:
            out[m.group(1)] = m.group(2)
    return out


def folded_ids(path=None):
    return set(folded_hosts(path))


def split_depends(text):
    """The IDs a Depends cell names ("-" or empty for none)."""
    return [] if text.strip() in ("-", "") else [d for d in DEPENDS_SPLIT.split(text.strip()) if d]


def resolve_id(i, ids, hosts):
    """The plan row an ID stands for: itself if it is a row, its host row if it is folded into one, else None."""
    if i in ids:
        return i
    host = hosts.get(i)
    return host if host in ids else None


def parse_plan(path=None):
    """Return (rows, errors). Each row is a dict keyed by COLUMNS, plus `line` and `deps`.

    `deps` lists the plan rows the row depends on, with folded IDs resolved to their host row. A Depends entry
    that names a folded ID with no host row (folded into a PR) is an error, so callers fail closed."""
    path = path or ROOT / "docs" / "PLAN.md"
    rows, errors = [], []
    if not path.exists():
        return rows, ["docs/PLAN.md is missing"]
    seen = set()
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not cells or not ID_RE.match(cells[0]):
            continue
        if len(cells) != len(COLUMNS):
            errors.append(f"PLAN.md:{n}: expected {len(COLUMNS)} columns, got {len(cells)}")
            continue
        row = dict(zip(COLUMNS, cells))
        if row["ID"] in seen:
            errors.append(f"PLAN.md:{n}: duplicate ID {row['ID']}")
        seen.add(row["ID"])
        if row["Status"] not in STATUSES:
            errors.append(f"PLAN.md:{n}: {row['ID']} bad Status '{row['Status']}'")
        if row["Gate"] not in GATES:
            errors.append(f"PLAN.md:{n}: {row['ID']} bad Gate '{row['Gate']}'")
        if row["Owner"] not in OWNERS:
            errors.append(f"PLAN.md:{n}: {row['ID']} bad Owner '{row['Owner']}'")
        row["line"] = n
        rows.append(row)
    ids = {r["ID"] for r in rows}
    hosts = folded_hosts(path)
    for d in sorted(set(hosts) & ids):
        errors.append(f"PLAN.md: {d} is both a plan row and a folded row")
    for d, host in sorted(hosts.items()):
        if not host.startswith("#") and host not in ids:
            errors.append(f"PLAN.md: folded {d} names host '{host}', which is not a plan row")
    for r in rows:
        r["deps"] = []
        for d in split_depends(r["Depends"]):
            target = resolve_id(d, ids, hosts)
            if target is None:
                if d in hosts:
                    errors.append(f"PLAN.md:{r['line']}: {r['ID']} depends on folded ID '{d}', whose host "
                                  f"'{hosts[d]}' is not a plan row; name a plan row instead")
                else:
                    errors.append(f"PLAN.md:{r['line']}: {r['ID']} depends on unknown ID '{d}'")
                r["deps"].append(d)  # kept unresolved so readiness checks never treat it as done
            elif target != r["ID"] and target not in r["deps"]:
                r["deps"].append(target)
    return rows, errors


def current_gate():
    p = ROOT / "docs" / "GATES.md"
    if p.exists():
        m = re.search(r"^Current gate:\s*(G[0-5])", p.read_text(encoding="utf-8"), re.M)
        if m:
            return m.group(1)
    return "UNKNOWN"


def log_files():
    d = ROOT / "docs" / "log"
    if not d.is_dir():
        return []
    return sorted(
        (f for f in d.glob("*.md") if f.name not in ("README.md", "TEMPLATE.md")),
        key=lambda f: f.name,
        reverse=True,
    )


def log_summary(path):
    text = path.read_text(encoding="utf-8")
    m = re.search(r"^## Summary\s*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    if not m:
        return ""
    for line in m.group(1).splitlines():
        if line.strip():
            return line.strip().lstrip("- ").strip()
    return ""


def adr_files():
    d = ROOT / "docs" / "decisions"
    return sorted(d.glob("ADR-*.md")) if d.is_dir() else []


def adr_status(path):
    m = re.search(r"^Status:\s*(.+)$", path.read_text(encoding="utf-8"), re.M)
    return m.group(1).strip() if m else "UNKNOWN"
