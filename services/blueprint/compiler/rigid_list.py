"""Reads contracts/engine-rigid-fields.json for the compiler. A list that is missing, too old, empty or of another shape
raises, so the compile stops (CMP-INTERNAL-001): a check that reads nothing would pass everything. Rigid zone."""
from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Any

from ._deps import CONTRACTS, semver

# The oldest list that has everything the checks read. Raise it with the list when a check starts to need more.
MIN_VERSION = "0.5.0"
FIELD_NAME = re.compile(r"^[a-z][a-z0-9_]*$")

# The keys of records no mapping may name, with why (engine-mapping.md rule 10).
REFUSED_KEYS = {
    "ledgerRecords": "a ledger record the engine alone writes",
    "ledgerRepostRecords": "a record that rewrites or deletes ledger history, or posts or queues posting",
    "engineConfigRecords": "an engine configuration, code or access record, or one that sends data out",
}


def _need(ok: bool, where: str) -> None:
    if not ok:
        raise ValueError(f"engine-rigid-fields.json: {where}")


def _names(value: Any, where: str, field: bool = False, empty: bool = False) -> None:
    _need(isinstance(value, list) and (empty or bool(value)), f"{where} is not a list with names in it")
    _need(all(isinstance(n, str) and (FIELD_NAME.fullmatch(n) if field else n.strip() == n != "") for n in value),
          f"{where} holds a value that is not a name")


def _map(value: Any, where: str, empty: bool = False) -> dict:
    _need(isinstance(value, dict) and (empty or bool(value)), f"{where} is not a map with entries")
    return value


def checked(data: Any) -> dict:
    """`data` when every part the checks read has its shape; raises ValueError otherwise."""
    _map(data, "the file")
    version = semver.parse_version(data.get("version"))
    oldest = semver.parse_version(MIN_VERSION)
    _need(version[0] == oldest[0] and semver.compare(version, oldest) >= 0, f"version {MIN_VERSION} or later is needed")
    for key in REFUSED_KEYS:
        _names(data.get(key), key)
    for record, fields in _map(data.get("switchFields"), "switchFields").items():
        _names(fields, f"switchFields {record}", field=True)
    for record, spec in _map(data.get("recordTypes"), "recordTypes").items():
        rows = _map(_map(spec, record).get("rows", {}), f"{record} rows", empty=True)
        for where, groups in [(record, spec.get("fields")), *((f"{record} row {row}", g) for row, g in rows.items())]:
            for names in _map(groups, where, empty=True).values():
                _names(names, where, field=True)
    for concept, records in _map(data.get("concepts"), "concepts").items():
        _names(records, concept, empty=True)  # a platform record has no engine record
        _need(set(records) <= set(data["recordTypes"]), f"{concept} names a record that recordTypes does not have")
    return data


@lru_cache(maxsize=1)
def rigid_list() -> dict:
    return checked(json.loads((CONTRACTS / "engine-rigid-fields.json").read_text(encoding="utf-8")))


def key(name: str) -> str:
    """A record name without case, spaces and hidden characters."""
    return "".join(ch for ch in name.casefold() if ch.isalnum())


@lru_cache(maxsize=1)
def _switches() -> dict[str, frozenset[str]]:
    return {key(record): frozenset(fields) for record, fields in rigid_list()["switchFields"].items()}


def is_switch(record: Any, field: str) -> bool:
    """Whether this field of this record, in any spelling of the record, is one of the list's `switchFields`."""
    return isinstance(record, str) and field in _switches().get(key(record), ())
