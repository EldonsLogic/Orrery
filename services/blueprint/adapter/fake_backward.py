"""The 0.4.0 duties of the in-memory fake adapter (contracts/engine-adapter.md 9.4 item 7 and 5.6.4): what a step names, a
module step of 0.5.0 included, has to be there when it runs, and an entity's relations and workflow link are steps of their own."""
from __future__ import annotations

import json
from collections import Counter
from typing import Any

from .contract import CONTRACTS
from .fake_model import _cfg_segs, _esc, _key, _MISSING, _Site, _walk

INLINE_SCHEMAS = ("0.1.0", "0.2.0", "0.3.0")  # entity.add carries relations and workflow, and a step may name a later one
BEFORE_MODULES = (*INLINE_SCHEMAS, "0.4.0")
LINK = "/workflow"
LINK_SEEN = "\U0010ffff"  # sorts after every pointer
EINVOICING = "/eInvoicing"
# The engine has these entities before any step runs, so naming one is never too early.
BUILT_IN = frozenset(json.loads((CONTRACTS / "engine-builtin-entities.json").read_text(encoding="utf-8"))["entities"])


def named(step: dict) -> list[str]:
    """Pointers of the elements this step names, by the list in 9.4 item 7. Written from the contract and kept apart from
    the compiler's own list: an adapter does not trust that the compiler ordered its steps (15.3). `binding.*` is not here:
    the fake supports none of these kinds, so it never gets as far as the names."""
    kind, params = step["kind"], step["params"]
    d, prop, after = params.get("definition") or {}, params.get("property"), params.get("after")
    refs: list[tuple[str, Any]] = []
    if kind == "entity.add":
        refs += [("components", c["component"]) for c in d.get("components", [])]
        refs += [("entities", f.get("target")) for f in d.get("fields", []) if f["type"] == "link"]
    elif kind == "relation.add" or (kind == "field.add" and d["type"] == "link"):
        refs.append(("entities", d.get("target")))
    elif kind in ("field.set_property", "relation.set_property") and prop == "/target":
        refs.append(("entities", after))
    elif kind == "location.upsert":
        refs.append(("locations", d.get("parent")))
    elif kind == "role.upsert":
        refs += [("entities", p["entity"]) for p in d.get("permissions", [])]
        refs += [("locations", v) for v in d.get("scope", {}).get("values", [])]
    elif kind == "approval.upsert":
        refs.append(("entities", d["appliesTo"]["entity"]))
        refs += [("roles", s.get(k)) for s in d.get("steps", []) for k in ("approverRole", "escalateToRole")]
    elif kind == "workflow.upsert":
        refs.append(("entities", d["entity"]))
        for t in d.get("transitions", []):
            refs += [("approvals", t.get("approval")), *(("roles", r) for r in [*t.get("allowedRoles", []), *t.get("notify", [])])]
    elif kind == "report.upsert":
        refs += [("entities", d.get("entity")), *(("roles", r) for r in d.get("visibleToRoles", []))]
    elif kind == "entity.set_property" and prop == LINK:
        refs.append(("workflows", after))
    elif kind in ("module.enable", "module.configure"):
        node = d or after
        refs += [("components", node["component"]), ("components", node.get("timesheets", {}).get("invoicingComponent"))]
        refs += [("entities", e) for e in node["entities"].values()] + [("locations", w) for w in node.get("warehouses", {}).values()]
        refs += [("roles", r) for part in ("manage", "work", "view") for r in node["roles"].get(part, [])]
        refs += [("roles", r) for part in ("views", "segments") for e in node.get(part, []) for r in e.get("visibleToRoles", [])]
    elif kind == "settings.set" and step["pointer"] == "/compliance" and prop in (EINVOICING, EINVOICING + "/componentId"):
        refs.append(("components", after.get("componentId") if isinstance(after, dict) else after))
    return sorted({f"/{section}/{_esc(i)}" for section, i in refs if i is not None})


def names_what_is_missing(site: _Site, step: dict) -> bool:
    """Whether a named element is not active on the site as this step finds it. An entity may link to itself. A definition of a
    shape in which the names cannot be read counts as naming what is missing: the closed side."""
    own = step["pointer"] if step["kind"] == "entity.add" else None
    try:
        refs = named(step)
    except (AttributeError, KeyError, TypeError):
        return True
    return any(_walk(site.config, _cfg_segs(ref)) is _MISSING for ref in refs
               if ref != own and ref.removeprefix("/entities/") not in BUILT_IN)


def is_link(step: dict) -> bool:
    return step["kind"] == "entity.set_property" and step["params"]["property"] == LINK


def detached(artifact: dict) -> dict[str, tuple[list[dict], Any]]:
    """Pointer of each entity.add -> (the relations that follow in steps of their own, the workflow its link step sets)."""
    if artifact["artifactSchema"] in INLINE_SCHEMAS:
        return {}
    out: dict[str, tuple[list[dict], Any]] = {s["pointer"]: ([], None) for s in artifact["steps"] if s["kind"] == "entity.add"}
    for s in artifact["steps"]:
        if s["kind"] == "relation.add" and (owner := s["pointer"].rsplit("/relations/", 1)[0]) in out:
            out[owner][0].append(s["params"]["definition"])
        elif is_link(s) and s["pointer"] in out:
            out[s["pointer"]] = (out[s["pointer"]][0], s["params"].get("after"))
    return out


def out_of_order(artifact: dict) -> list[str]:
    """Pointers of the relations of a new entity that do not come in the order of 9.4: by pointer, and before its workflow
    link. The adapter checks the order again (15.3): run as they stand, a fault could leave what 5.6.4 does not restore."""
    wrong = set()
    for part in (artifact, artifact.get("inverse") or artifact):
        last: dict[str, str] = {}  # entity of the part's entity.add -> the last relation seen; its link comes after every one
        own = {} if part["artifactSchema"] in INLINE_SCHEMAS else {s["pointer"] for s in part["steps"] if s["kind"] == "entity.add"}
        for s in part["steps"]:
            owner = s["pointer"].rsplit("/relations/", 1)[0]
            if is_link(s) and owner in own:
                last[owner] = LINK_SEEN
            elif s["kind"] == "relation.add" and owner in own:
                if s["pointer"] < last.get(owner, ""):
                    wrong.add(s["pointer"])
                last[owner] = max(last.get(owner, ""), s["pointer"])
    return sorted(p[:256] for p in wrong)[:32]


def goes_with_its_entity(step: dict, made: set[str]) -> bool:
    """5.6.3 and 5.6.4: a split or detached step on an entity that the same run adds (`made`, pointers) has no undo of its own. The
    entity's undo retains it with every field, in order, every relation and its link."""
    pointer = step["pointer"]
    return (is_link(step) and pointer in made) or (step["kind"] in ("field.add", "field.reorder", "relation.add")
                                                   and "/".join(pointer.split("/")[:3]) in made)


def without_other_half(artifact: dict) -> list[str]:
    """9.6 (since 0.5.0): pointers of the steps that find no partner in the embedded undo, or in the forward part for a step of the
    undo: the same pointer and property, each used once, as the undo itself pairs them. A failed run needs the first, a failed
    rollback the second. An artifact without an undo is undone from the journal (5.6.2)."""
    inverse = artifact.get("inverse")
    if inverse is None or artifact["artifactSchema"] in BEFORE_MODULES:
        return []
    halves = []
    for part in (artifact, inverse):
        made = {s["pointer"] for s in part["steps"] if s["kind"] == "entity.add"}
        halves.append([Counter((s["pointer"], s["params"].get("property")) for s in part["steps"] if own or not goes_with_its_entity(s, made))
                       for own in (True, False)])
    (forward, owed), (undo, owed_back) = halves
    return sorted({p[:256] for p, _ in [*(owed - undo), *(owed_back - forward)]})[:32]


def restorable(held: dict, accepted: list[dict], later: tuple[list[dict], Any] | None) -> bool:
    """5.6.4: a retained entity may come back when it is one of the definitions that 5.6.3 accepts plus a leading part of the
    relations that follow, and has the workflow of the link step only with all of them. A fault leaves nothing else."""
    if later is None:
        return held in accepted
    relations, workflow = later
    kept = sorted(held.get("relations", []), key=_key)
    return (_bare(held) in [_bare(d) for d in accepted] and kept == relations[:len(kept)]
            and ("workflow" not in held or (held["workflow"] == workflow and len(kept) == len(relations))))


def _bare(entity: dict) -> dict:
    return {k: v for k, v in entity.items() if k not in ("relations", "workflow")}


# --- what a restored entity had and gets back only from the steps that follow (`_Site.waiting`)
def set_aside(site: _Site, pointer: str, entity: dict, definition: dict) -> None:
    """The entity.add brings back what its own definition has; relations and link stay inactive until their steps run."""
    if entity.get("relations") and not definition.get("relations"):
        site.waiting.setdefault(pointer, {})["relations"] = entity["relations"]
        entity["relations"] = []
    if "workflow" in entity and "workflow" not in definition:
        site.waiting.setdefault(pointer, {})["workflow"] = entity.pop("workflow")


def give_back(site: _Site, pointer: str, entity: dict) -> None:
    """The entity as it was, with all that still waits: it goes to `retained` again, or its quarantine is undone."""
    waits = site.waiting.pop(pointer, {})
    active = {_key(r) for r in entity.get("relations", [])}
    if left := [r for r in waits.get("relations", []) if _key(r) not in active]:
        entity["relations"] = [*entity.get("relations", []), *left]
    if "workflow" in waits:
        entity.setdefault("workflow", waits["workflow"])
