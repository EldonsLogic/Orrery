#!/usr/bin/env python3
"""Says of each switch-like field of the records a mapping may write whether it is closed or open, and fails when one has no
answer (BPL-047, ADR-0199 point 7). It is the repeatable search behind `switchFields` of contracts/engine-rigid-fields.json:

    python3 scripts/check_engine_field_list.py               the stored list only, no download
    python3 scripts/check_engine_field_list.py --source DIR  also compares it with the source of the pinned engine apps
                                                             (DIR/frappe, DIR/erpnext and DIR/hrms)
    python3 scripts/check_engine_field_list.py --source DIR --write   stores the fields of that source in `searchedFields`

Run it with --source when a pin moves, when a name joins contracts/engine-allowed-names.json and when a rule below changes. The
records are those of engine-allowed-names.json that a mapping can write, the settings record that module settings reach among them.

Switch-like, by what the engine's own record type says and never by a judgement: (1) each Check and each Select; (2) each number,
so each percentage, allowance, limit, rate, amount and quantity; (3) each date and time; (4) each field that holds code; (5) each
link that decides an account or an access: to Account, Cost Center or Tax Category, to a record that holds an account itself or
in its rows, and to a record that `engineConfigRecords` refuses (a user, a role, an automation), and the type field of a link.
Out of the search: free text, pictures, table fields (rows have a rule of their own, CMP-MAP-014) and links to other records.

A field has an answer when it is one of these and no second one:
- closed: in `switchFields`, or a reserved key or consent flag, which no mapping writes at all;
- rigid: in `recordTypes`, so a Blueprint field never reaches it and a module setting only through the certified component;
- open: in `openFields`, under a short reason. A rule keeps the links to a record that no mapping may name out of `openFields`.
It parses the source, it runs nothing."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "services" / "blueprint"))

from compiler.rigid import CONSENT_FIELDS, RESERVED_KEYS  # noqa: E402
from engine_allowed_names import LIST as ALLOWED, names_records  # noqa: E402
from engine_rigid_source import ROWS, Source  # noqa: E402

LIST = REPO / "contracts" / "engine-rigid-fields.json"
NUMBERS = ("Currency", "Float", "Int", "Percent", "Duration", "Rating")
DATES = ("Date", "Datetime", "Time")
TYPES = frozenset(("Check", "Select", "Code", *NUMBERS, *DATES))
ACCOUNTS = frozenset(("Account", "Cost Center", "Tax Category"))
NEVER = CONSENT_FIELDS | RESERVED_KEYS


def writable(allowed: dict) -> list[str]:
    """The records and row types a mapping can write: every name of the list that is more than the target of a link."""
    return [name for name, spec in allowed["names"].items() if spec["use"] != "link"]


def rigid_fields(rigid: dict) -> set[tuple[str, str]]:
    """(record, field) of `recordTypes`; a row type counts in every record that lists it."""
    out = set()
    for record, spec in rigid["recordTypes"].items():
        for name, groups in ((record, spec["fields"]), *spec.get("rows", {}).items()):
            out |= {(name, field) for fields in groups.values() for field in fields}
    return out


def deciding(src: Source, rigid: dict) -> set[str]:
    """Record types that a link to decides an account or an access."""
    def holds(name: str) -> bool:
        return any(f.get("fieldtype") == "Link" and f.get("options") == "Account" for f in src.types.get(name, {}).get("fields", []))

    out = {*ACCOUNTS, *rigid["engineConfigRecords"]}
    for name, kind in src.types.items():
        if holds(name) or any(holds(f["options"]) for f in kind.get("fields", []) if f.get("fieldtype") in ROWS and f.get("options")):
            out.add(name)
    return out


def searched(src: Source, allowed: dict, rigid: dict) -> dict[str, dict[str, str | None]]:
    """record -> its switch-like fields, each with the record it links to or None."""
    targets, out = deciding(src, rigid), {}
    for name in writable(allowed):
        fields = src.types.get(name, {}).get("fields", [])
        typed = names_records(fields)
        out[name] = {f["fieldname"]: f.get("options") if f.get("fieldtype") == "Link" else None for f in fields if "fieldname" in f and (
            f.get("fieldtype") in TYPES or f["fieldname"] in typed or f.get("fieldtype") == "Link" and f.get("options") in targets)}
    return out


def opened(rigid: dict) -> tuple[dict[tuple[str, str], str], list[str]]:
    """((record, field) -> reason, problems) of `openFields`."""
    out, bad = {}, []
    for reason, records in rigid["openFields"].items():
        if len(reason.split()) < 3:
            bad.append(f"openFields {reason!r}: that is no reason")
        for record, fields in records.items():
            for field in fields:
                if (record, field) in out:
                    bad.append(f"{record}.{field} is in openFields twice")
                out[record, field] = reason
    return out, bad


def stored_problems(rigid: dict, allowed: dict) -> list[str]:
    """What is wrong in the stored list by itself: a field with no answer or with two, or an answer to no field."""
    fields = {(record, field) for record, names in rigid["searchedFields"].items() for field in names}
    closed = {(record, field) for record, names in rigid["switchFields"].items() for field in names}
    open_, out = opened(rigid)
    held = rigid_fields(rigid)
    if set(rigid["searchedFields"]) != set(writable(allowed)):
        out.append(f"searchedFields has other records than {ALLOWED.name}: {sorted({*rigid['searchedFields']} ^ {*writable(allowed)})}")
    for record, field in sorted(fields):
        if (record, field) not in closed | held | open_.keys() and field not in NEVER:
            out.append(f"{record}.{field} is in no list: close it in switchFields, or give the reason in openFields")
    for record, field in sorted(open_.keys() & (closed | held) | {k for k in open_ if k[1] in NEVER}):
        out.append(f"{record}.{field} is open and also closed or rigid")
    return out + [f"{record}.{field} is in openFields and the search does not find it" for record, field in sorted(open_.keys() - fields)]


def source_problems(src: Source, rigid: dict, allowed: dict) -> list[str]:
    """How the stored list differs from the source, and each open link to a record that no mapping may name."""
    found, out = searched(src, allowed, rigid), []
    for record in sorted(found.keys() | rigid["searchedFields"].keys()):
        now, stored = set(found.get(record, ())), set(rigid["searchedFields"].get(record, ()))
        out += [f"{record}.{field} is in the source and not in searchedFields" for field in sorted(now - stored)]
        out += [f"{record}.{field} is in searchedFields and the search of the source does not find it" for field in sorted(stored - now)]
    for record, field in sorted(opened(rigid)[0]):
        to = found.get(record, {}).get(field)
        if to not in (None, "DocType") and to not in allowed["names"]:
            out.append(f"{record}.{field} is open and links to {to}, which no mapping may name")
    return out


def counts(rigid: dict) -> dict[str, int]:
    """The numbers that the contract texts give."""
    fields = [(record, field) for record, names in rigid["searchedFields"].items() for field in names]
    closed = [(record, field) for record, names in rigid["switchFields"].items() for field in names]
    return {"searched": len(fields), "records": len(rigid["searchedFields"]), "closed": len(closed), "closedRecords": len(rigid["switchFields"]),
            "closedFound": len({*closed} & {*fields}), "open": len(opened(rigid)[0]), "reasons": len(rigid["openFields"])}


def written(text: str, found: dict) -> str:
    """The text of the list with `searchedFields` from the source, one record to a line."""
    start = text.index('  "searchedFields": {')
    end = text.index("\n  }", start)
    lines = ",\n".join(f"    {json.dumps(record)}: {json.dumps(sorted(found[record]))}" for record in sorted(found))
    return f'{text[:start]}  "searchedFields": {{\n{lines}{text[end:]}'


def main(args: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", type=Path, help="a folder with the source of the pinned commits")
    ap.add_argument("--write", action="store_true", help="store the fields of the source in searchedFields first")
    opts = ap.parse_args(args)
    if opts.write and opts.source is None:
        ap.error("--write needs --source")
    allowed, src = json.loads(ALLOWED.read_text(encoding="utf-8")), None
    if opts.source is not None:
        import check_engine_rigid_list
        src = Source(opts.source, check_engine_rigid_list.SHIPPED)
    if opts.write:
        text = LIST.read_text(encoding="utf-8")
        LIST.write_text(written(text, searched(src, allowed, json.loads(text))), encoding="utf-8")
    rigid = json.loads(LIST.read_text(encoding="utf-8"))
    bad = stored_problems(rigid, allowed) + (source_problems(src, rigid, allowed) if src else [])
    n = counts(rigid)
    print("\n".join(bad) or f"Engine fields OK ({n['searched']} switch-like fields on {n['records']} records; {n['closed']} closed on "
                            f"{n['closedRecords']}, {n['open']} open with a reason{'' if src else '; the source was not read'})")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
