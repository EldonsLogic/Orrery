"""What an undo would leave of a change, in the in-memory fake adapter (contracts/engine-adapter.md 5.7 since 0.4.3, ADR-0186
Proposed): the undo runs on a copy of the site, and the end is compared with the record of the site from before the change."""
from __future__ import annotations

import copy
from typing import Any

from .fake_model import SECTION_OF, _key, _Site

MOST = 32  # pointers that an error names (error.schema.json); `actual` counts all of them


def moved_by(artifact: dict) -> list[str]:
    """The lists that the change moved itself. A derived reorder only follows another step, so its order is no part of the change."""
    return [s["pointer"] for s in artifact["steps"] if s["kind"].endswith(".reorder") and not s.get("derivedFrom")]


def _parts(sections: dict) -> dict[str, Any]:
    """Pointer -> what stands there: settings, modules and elements, and each field and relation of an entity as a part of its own."""
    out = {f"/{name}": doc for name, doc in sections["settings"].items()}
    out.update({f"/modules/{key}": node for key, node in sections.get("modules", {}).items()})
    for section in SECTION_OF.values():
        for element in sections[section]:
            pointer = f"/{section}/{element['id']}"
            if section == "entities":
                for name in ("fields", "relations"):
                    for part in element.get(name, []):
                        out[f"{pointer}/{name}/{part['id']}"] = {**part, "options": sorted(part.get("options", []), key=_key)}
                element = {k: v for k, v in element.items() if k not in ("fields", "relations")}
            out[pointer] = element
    return out


def _order(sections: dict, pointer: str) -> list[str]:
    """The keys of a list of fields or of options, in their order; none when there is no such list any more."""
    _, _, entity, name, *rest = pointer.split("/")
    fields = next((e.get(name, []) for e in sections["entities"] if e["id"] == entity), [])
    return [_key(o) for o in (next((f.get("options", []) for f in fields if f["id"] == rest[0]), []) if rest else fields)]


def _left(before: dict, end: dict, moved: list[str]) -> list[str]:
    was, now = _parts(before), _parts(end)
    left = {p for p in was.keys() | now.keys() if was.get(p) != now.get(p)}
    whole = {p for p in left if p.count("/") == 2 and (p not in was or p not in now)}
    left = {p for p in left if p.count("/") == 2 or "/".join(p.split("/")[:3]) not in whole}  # an entity stands for its parts
    for pointer in moved:
        old, new = _order(before, pointer), _order(end, pointer)
        if [k for k in old if k in new] != [k for k in new if k in old]:
            left.add(pointer)
    return sorted(left)


def leaves(adapter: Any, site: _Site, kept: dict, inverse: dict) -> list[str]:
    """The pointers of what this undo would leave of the change; none when the site is then as it was. `kept`: what the site keeps
    of the change. A record that cannot be read proves nothing, so every pointer of the change counts as left."""
    trial = copy.deepcopy(site)
    for step in inverse["steps"]:
        try:
            adapter._exec(trial, step)
        except Exception:  # noqa: BLE001 (it would stop here; the plan of the undo refuses such a step first)
            return [step["pointer"]]
    try:
        return _left(kept["before"], adapter._export(trial)["sections"], kept["moved"])
    except (AttributeError, KeyError, TypeError):
        return kept["touched"]


def refusal(left: list[str]) -> dict:
    return {"reasonCode": "undo_incomplete", "fields": [p for p in left if len(p) <= 256][:MOST], "actual": len(left)}
