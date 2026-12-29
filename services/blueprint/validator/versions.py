"""The one registry of Blueprint schema versions (BPL-047, ADR-0144 Proposed; Q-88, Q-89, Q-141).

`contracts/blueprint-versions.json` lists every value `meta.schemaVersion` can have, oldest first, each with its schema
file; the last one is current. A reader asks `schema_of(document)` and never opens a schema file itself, so a document
is always checked against the version it names. A version that is missing, malformed, unknown or newer than ours is
refused with the field and the fix; nothing is guessed. Standard library only.
"""
from __future__ import annotations

import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

VERSIONS_PATH = Path(__file__).resolve().parents[3] / "contracts" / "blueprint-versions.json"
_VER = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")


class VersionRefused(ValueError):
    """The document's version cannot be used. `kind`: missing, malformed, unknown or newer. The text names the field
    and the fix, and repeats a version number at most, never other text of the document."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind


def parse_version(v: Any) -> tuple | None:
    """(major, minor, patch) of a strict `X.Y.Z` with ASCII digits, else None."""
    m = _VER.fullmatch(v) if isinstance(v, str) and len(v) <= 32 else None
    return tuple(int(x) for x in m.groups()) if m else None


@lru_cache(maxsize=4)
def _load(path: str) -> dict[str, dict]:
    rows, folder = json.loads(Path(path).read_text(encoding="utf-8"))["versions"], Path(path).parent.resolve()
    out: dict[str, dict] = {}
    for i, row in enumerate(rows):
        version, file = row["schemaVersion"], (folder / row["schema"]).resolve()
        if not file.is_relative_to(folder):  # `../`, an absolute path or a link that leads out of `contracts/`
            raise ValueError(f"blueprint-versions.json names a schema file outside its folder for {version}")
        raw = file.read_bytes()
        schema, last = json.loads(raw), parse_version([*out][-1]) if out else (-1,)
        agrees = (parse_version(version) or (-1,)) > last \
            and schema["$defs"]["meta"]["properties"]["schemaVersion"] == {"const": version}
        if i == len(rows) - 1:
            # Q-88: one version number. No hash here: the current file may still get other words, and a forgotten hash
            # would stop every plan. contracts/tests pins its shape.
            agrees = agrees and schema["version"] == version
        else:
            agrees = agrees and hashlib.sha256(raw).hexdigest() == row["sha256"]
        if not agrees:
            raise ValueError(f"blueprint-versions.json and the schema file of {version} do not agree")
        out[version] = schema
    if not out:
        raise ValueError("blueprint-versions.json lists no version")
    return out


def load_versions(path: str | None = None) -> dict[str, dict]:
    """Version -> schema, oldest first. Raises unless the list and every file it names agree."""
    return _load(str(path or VERSIONS_PATH))


def known_versions() -> tuple[str, ...]:
    return tuple(load_versions())


def current_version() -> str:
    return known_versions()[-1]


def check_version(blueprint: Any, known: Iterable[str] | None = None) -> str:
    """The version the document names, or VersionRefused. `known`: other versions than the registry's (tests)."""
    names = sorted(known if known is not None else known_versions(), key=parse_version)
    choice = " or ".join(names)
    meta = blueprint.get("meta") if isinstance(blueprint, dict) else None
    if not isinstance(meta, dict) or "schemaVersion" not in meta:
        raise VersionRefused("missing", f"meta.schemaVersion is missing. Add the version the document was written in: {choice}.")
    version = meta["schemaVersion"]
    parsed = parse_version(version)
    if parsed is None:
        raise VersionRefused("malformed", "meta.schemaVersion is not a version number (three whole numbers with dots). "
                                          f"Write the version the document was written in: {choice}.")
    if parsed > parse_version(names[-1]):
        raise VersionRefused("newer", f"meta.schemaVersion {version} is newer than {names[-1]}, the newest version this "
                                      "release reads. Open it with the release that wrote it, or update this one.")
    if version not in names:
        raise VersionRefused("unknown", f"meta.schemaVersion {version} is not a version a Blueprint was ever written in. "
                                        f"Correct it to the version the document was written in: {choice}.")
    return version


def schema_of(blueprint: Any) -> dict:
    """The schema of the version the document names, or VersionRefused."""
    return load_versions()[check_version(blueprint)]
