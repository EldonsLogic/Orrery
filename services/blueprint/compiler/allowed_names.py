"""The record types and row types an engine mapping may name (contracts/engine-allowed-names.json, engine-mapping.md rule 10,
ADR-0199, BPL-047). Rigid zone: every name that is not on the list is refused, in sandbox and in production (CMP-MAP-014).

A name can stand in these places, and `check` looks at each of them:
- directly: the record of an entry (a row type when the entry is a child), of an activity record and the parents of its rows, of
  `engineRows`, `engineRow`, `via`, a link, a target of a setting, a consent flag, and the records that an operation names;
- through a table field: the engine takes the row type from the table field and not from the name beside it, so rows stand only
  in the table field that holds their row type, and nothing else writes a table field;
- in a value: a field that names a record type is written by a fixed value only, and that value is a name of the list.

Every name has one use (`uses` in the list), and the exact spelling counts. This is the first check. The refused lists and the
rigid fields (rigid.py) are the second one. They overlap, and each refuses some things that the other does not look at, so a compile
runs both. This check closes names, not the fields of an allowed record. A list that is missing, too old, empty or of another shape,
or that has a name of a refused list, stops the compile (CMP-INTERNAL-001)."""
from __future__ import annotations

import json
from functools import lru_cache
from typing import Any, Iterator

from ._deps import CONTRACTS, semver
from .result import Issue, ptr
from .rigid import method_records, refused_record
from .rigid_list import FIELD_NAME, key

CODE = "CMP-MAP-014"
FILE = "engine-allowed-names.json"
MIN_VERSION = "0.1.0"
USES = frozenset({"record", "row", "setting", "link"})
RECORD, ROW = frozenset({"record"}), frozenset({"row"})
SETTING, LINK = frozenset({"record", "row", "setting"}), frozenset({"record", "link"})
LINK_TYPES = frozenset({"Link", "Dynamic Link"})
BARE_VERBS = frozenset({"insert", "submit", "cancel"})
HINT = (f"use a name of contracts/{FILE} for its own use, or list the field under unmapped; a new name is one reviewed "
        "change of that contract (ADR-0199)")


def _need(ok: bool, where: str) -> None:
    if not ok:
        raise ValueError(f"{FILE}: {where}")


def _name(value: Any) -> bool:
    return isinstance(value, str) and value.isascii() and value.isprintable() and " ".join(value.split()) == value != ""


def checked(data: Any) -> dict:
    """`data` when every part that `check` reads has its shape; raises ValueError otherwise."""
    _need(isinstance(data, dict), "the file is not a map")
    version, oldest = semver.parse_version(data.get("version")), semver.parse_version(MIN_VERSION)
    _need(version[0] == oldest[0] and semver.compare(version, oldest) >= 0, f"version {MIN_VERSION} or later is needed")
    names = data.get("names")
    _need(isinstance(names, dict) and bool(names), "names is not a map with entries")
    _need(len({key(n) for n in names}) == len(names), "a name stands twice")
    for name, spec in names.items():
        _need(_name(name) and isinstance(spec, dict), f"{name!r} is not a name with an entry")
        _need(isinstance(spec.get("use"), str) and spec["use"] in USES, f"{name} has no use")
        if spec["use"] == "link":
            continue
        tables, values = spec.get("tables"), spec.get("namesRecords")
        _need(isinstance(tables, dict) and all(FIELD_NAME.fullmatch(f) and _name(r) for f, r in tables.items()), f"{name} tables")
        _need(isinstance(values, list) and all(isinstance(f, str) and FIELD_NAME.fullmatch(f) for f in values), f"{name} namesRecords")
    return data


@lru_cache(maxsize=1)
def allowed() -> dict[str, dict]:
    names = checked(json.loads((CONTRACTS / FILE).read_text(encoding="utf-8")))["names"]
    for name in names:
        _need(refused_record(name) is None, f"{name} is on a refused list of engine-rigid-fields.json too")
    return names


def name_problem(name: Any, uses: frozenset[str]) -> str | None:
    """Why this name cannot stand in a place for these uses, or None."""
    spec = allowed().get(name) if isinstance(name, str) else None
    if spec is None:
        near = next((n for n in allowed() if key(n) == key(name)), None) if isinstance(name, str) else None
        return f"{name!r}, which is " + (f"another spelling of the listed '{near}'" if near else "not on the list of allowed names")
    return None if spec["use"] in uses else f"{name!r}, which the list allows as a {spec['use']} only"


def _names(mapping: dict) -> Iterator[tuple[str, Any, frozenset[str]]]:
    """(pointer, name, uses that fit) for every place that holds a name."""
    for i, em in enumerate(mapping["entities"]):
        if "engineDocType" in em:
            yield ptr("entities", i, "engineDocType"), em["engineDocType"], ROW if "parent" in em or em["kind"] == "child" else RECORD
        for k, rows in enumerate(em.get("engineRows", [])):
            yield ptr("entities", i, "engineRows", k, "engineDocType"), rows["engineDocType"], ROW
        for j, fm in enumerate(em["fields"]):
            if "engineRow" in fm:
                yield ptr("entities", i, "fields", j, "engineRow"), fm["engineRow"], ROW
            if "engineLinkDoctype" in fm:
                yield ptr("entities", i, "fields", j, "engineLinkDoctype"), fm["engineLinkDoctype"], LINK
            if "via" in fm:
                yield ptr("entities", i, "fields", j, "via", "engineDocType"), fm["via"]["engineDocType"], RECORD
        for k, rec in enumerate(em.get("engineRecords", [])):
            yield ptr("entities", i, "engineRecords", k, "engineDocType"), rec["engineDocType"], ROW if "asRowsOf" in rec else RECORD
            for p, parent in enumerate((rec.get("asRowsOf") or {}).get("engineDocTypes", [])):
                yield ptr("entities", i, "engineRecords", k, "asRowsOf", "engineDocTypes", p), parent, RECORD
    for i, s in enumerate(mapping.get("moduleSettings", [])):
        for j, t in enumerate(s["engineTargets"]):
            yield ptr("moduleSettings", i, "engineTargets", j, "engineDocType"), t["engineDocType"], SETTING
    flags = ((mapping.get("marketingAudience") or {}).get("consent") or {}).get("engineFlags", [])
    for k, flag in enumerate(flags):
        yield ptr("marketingAudience", "consent", "engineFlags", k, "engineDocType"), flag["engineDocType"], RECORD
    for k, op in enumerate(mapping.get("operations", [])):
        for record in method_records(op["engineMethod"]):
            yield ptr("operations", k, "engineMethod"), record, RECORD


def _rows(mapping: dict) -> Iterator[tuple[str, Any, str, Any]]:
    """(pointer, record, table field, row type) for every place that writes rows; the record None when there is not exactly one."""
    entries = {e["blueprintEntity"]: e for e in mapping["entities"]}
    for i, em in enumerate(mapping["entities"]):
        if "parent" in em:
            parent = entries.get(em["parent"]["blueprintEntity"], {})
            yield ptr("entities", i, "parent", "engineField"), parent.get("engineDocType"), em["parent"]["engineField"], em.get("engineDocType")
        for k, rows in enumerate(em.get("engineRows", [])):
            yield ptr("entities", i, "engineRows", k, "engineField"), em.get("engineDocType"), rows["engineField"], rows["engineDocType"]
        for k, rec in enumerate(em.get("engineRecords", [])):
            for parent in (rec.get("asRowsOf") or {}).get("engineDocTypes", []):
                yield ptr("entities", i, "engineRecords", k, "asRowsOf", "engineField"), parent, rec["asRowsOf"]["engineField"], rec["engineDocType"]


def _targets(mapping: dict) -> Iterator[tuple[str, Any, str, Any]]:
    """(pointer, record, field, fixed value or None) for every other field that a mapping writes."""
    for i, em in enumerate(mapping["entities"]):
        for j, fm in enumerate(em["fields"]):
            if fm.get("engineField"):
                yield (ptr("entities", i, "fields", j, "engineField"), fm.get("engineRow") or em.get("engineDocType"), fm["engineField"], None)
            if "via" in fm:
                for field in (fm["via"]["engineField"], *fm["via"].get("key", {})):
                    yield ptr("entities", i, "fields", j, "via"), fm["via"]["engineDocType"], field, None
        for k, rec in enumerate(em.get("engineRecords", [])):
            for name, field in rec.get("fieldTargets", {}).items():
                if field:
                    yield ptr("entities", i, "engineRecords", k, "fieldTargets", name), rec["engineDocType"], field, None
            for field, value in rec.get("fixedValues", {}).items():
                yield ptr("entities", i, "engineRecords", k, "fixedValues", field), rec["engineDocType"], field, value
    for i, s in enumerate(mapping.get("moduleSettings", [])):
        for j, t in enumerate(s["engineTargets"]):
            yield ptr("moduleSettings", i, "engineTargets", j, "engineField"), t["engineDocType"], t["engineField"], None


def _problems(mapping: dict) -> Iterator[tuple[str, str]]:
    names = allowed()

    def spec(record: Any) -> dict:
        return names.get(record, {}) if isinstance(record, str) else {}

    for where, name, uses in _names(mapping):
        if problem := name_problem(name, uses):
            yield where, f"names {problem}"
    for where, record, field, row in _rows(mapping):
        if row is None or spec(record).get("tables", {}).get(field) != row:
            yield where, f"puts rows of {row!r} in {field!r}, which is no table field of {record!r} that holds them"
    for where, record, field, value in _targets(mapping):
        if field in spec(record).get("tables", {}):
            yield where, f"writes the table field {field!r} of {record!r}; only a child entry, engineRows or asRowsOf puts rows in it"
        elif field in spec(record).get("namesRecords", []):
            if value is None:
                yield where, f"writes {field!r} of {record!r}, whose value names a record; only a fixed value writes it"
            elif problem := name_problem(value, LINK):
                yield where, f"writes the name {problem}, in {field!r} of {record!r}"
    for i, em in enumerate(mapping["entities"]):
        held = {rows["engineDocType"] for rows in em.get("engineRows", [])}
        for j, fm in enumerate(em["fields"]):
            if "engineRow" in fm and fm["engineRow"] not in held:
                yield ptr("entities", i, "fields", j, "engineRow"), f"names the row {fm['engineRow']!r}, which engineRows of the entry does not have"
            if fm.get("engineType") in LINK_TYPES and "engineLinkDoctype" not in fm:
                yield ptr("entities", i, "fields", j, "engineLinkDoctype"), "is a link that does not name the record it links to"
    for k, op in enumerate(mapping.get("operations", [])):
        if op["engineMethod"] not in BARE_VERBS and not method_records(op["engineMethod"]):
            yield ptr("operations", k, "engineMethod"), "names no record in a form that can be read"


def check(mapping: dict) -> list[Issue]:
    """CMP-MAP-014, one issue for each place. Called after the schema check passed."""
    found: dict[str, list[str]] = {}
    for where, problem in _problems(mapping):
        found.setdefault(where, []).append(problem)
    return [Issue(CODE, where, f"this place {'; it '.join(dict.fromkeys(problems))}; {HINT}") for where, problems in found.items()]
