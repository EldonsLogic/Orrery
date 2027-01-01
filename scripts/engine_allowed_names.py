"""Compares contracts/engine-allowed-names.json with the source of the pinned engine apps, for scripts/check_engine_rigid_list.py
(BPL-047, ADR-0199): each name is a record type of the source and is used as what it is there, its table fields and the fields
whose value names a record are complete, no name is on a refused list, and the entries were read at the pinned commits. It
parses, it runs nothing."""
from __future__ import annotations

from pathlib import Path

from engine_rigid_source import ROWS, Source

LIST = Path(__file__).resolve().parents[1] / "contracts" / "engine-allowed-names.json"
REFUSED = ("ledgerRecords", "ledgerRepostRecords", "engineConfigRecords")
READ = ("full", "writing lines")


def key(name: str) -> str:
    """As in services/blueprint/compiler/rigid_list.py."""
    return "".join(ch for ch in name.casefold() if ch.isalnum())


def names_records(fields: list[dict]) -> set[str]:
    """The fields whose value names a record type: a link to DocType, and the field that a dynamic link reads its type from."""
    out = {f["fieldname"] for f in fields if f.get("fieldtype") == "Link" and f.get("options") == "DocType"}
    return out | {f["options"] for f in fields if f.get("fieldtype") == "Dynamic Link" and f.get("options")}


def problems(src: Source, allowed: dict, rigid: dict, pins: dict[str, str]) -> list[str]:
    refused, out = {key(n): part for part in REFUSED for n in rigid[part]}, []
    for name, spec in allowed["names"].items():
        where = f"{LIST.name} {name}"
        if part := refused.get(key(name)):
            out.append(f"{where}: it is in {part} of engine-rigid-fields.json too")
        if (kind := src.types.get(name)) is None:
            out.append(f"{where}: no such record type in the source")
            continue
        fields, use = kind.get("fields", []), spec["use"]
        if bool(kind.get("istable")) != (use == "row"):
            out.append(f"{where}: its use is {use}, and in the source it is {'a' if kind.get('istable') else 'no'} row type")
        if use != "link" and bool(kind.get("issingle")) != (use == "setting"):
            out.append(f"{where}: its use is {use}, and in the source it is {'a' if kind.get('issingle') else 'no'} settings record")
        if use != "link" and bool(kind.get("is_submittable")) != ("onSubmit" in spec):
            out.append(f"{where}: onSubmit stands where the record can be submitted, and only there")
        if spec.get("read") not in READ or not all(spec.get(k) for k in ("reason", "neededBy", "onSave")):
            out.append(f"{where}: it needs a reason, what needs it, what its save does and how it was read")
        if use == "link":
            continue
        tables = {f["fieldname"]: f.get("options") for f in fields if f.get("fieldtype") in ROWS}
        if spec["tables"] != tables:
            out.append(f"{where}: its tables are {tables} in the source")
        if set(spec["namesRecords"]) != names_records(fields):
            out.append(f"{where}: its namesRecords are {sorted(names_records(fields))} in the source")
    if allowed.get("readAt") != pins:
        out.append(f"readAt in {LIST.name} differs from the pinned commits; read every entry again, then set it")
    return out
