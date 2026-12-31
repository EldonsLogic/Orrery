"""The mapping of each revision in the in-memory fake adapter (contracts/engine-mapping.md rule 11, engine-adapter.md 9.4 item
8). Without a mapping each entity has a record of its own, and only the concepts in the artifact itself are checked.

A pair is a mapping with the configuration it belongs to: a Blueprint revision, or what the site holds of one."""
from __future__ import annotations

import copy

from . import fake_modules
from .contract import canon
from .fake_model import _MISSING, SEMANTIC_PROPS, _segs, _Site, _walk
from .fake_rights import gone_entries, granted, refused_role, role_of, role_right

NO_MAPPING: dict = {"entities": []}
TYPE_PROPS = (SEMANTIC_PROPS - {"/required"}) | {"/target"}  # what a field is on its record; whether it must be filled is not


# --- what the adapter keeps of all it built
def remember(built: tuple[dict, dict] | None, now: tuple[dict, dict]) -> tuple[dict, dict]:
    """What the mappings and the Blueprint said when the records were built: `now`, and from before (`built`) all that `now`
    says nothing of: entries of entities, with what names them, and modules that are off."""
    (old, first), (m, config) = built or (NO_MAPPING, {}), now
    there, on = {e["id"] for e in config["entities"]}, config["modules"]
    entries = [e for e in m["entities"] if e["blueprintEntity"] in there]
    gone = {e["blueprintEntity"] for e in old["entities"]} - {e["blueprintEntity"] for e in entries}
    mapping = {"entities": entries + [e for e in old["entities"] if e["blueprintEntity"] in gone],
               "moduleSettings": [s for s in m.get("moduleSettings", []) if _module(s["setting"]) in on]
               + [s for s in old.get("moduleSettings", []) if _module(s["setting"]) not in on],
               "marketingAudience": (m if "marketing" in on else old).get("marketingAudience")}
    for part in ("operations", "unmapped"):
        mapping[part] = [x for x in m.get(part, []) if not _names(x) & gone] + [x for x in old.get(part, []) if _names(x) & gone]
    mapping["roles"] = [{**r, "grants": [g for g in r["grants"] if (g["blueprintEntity"] in gone) is before]}
                        for source, before in ((m, False), (old, True)) for r in source.get("roles", [])]
    rows = {r["id"]: [p for p in r.get("permissions", []) if p.get("entity") not in gone] for r in config["roles"]}
    for role in first.get("roles", []):
        rows.setdefault(role["id"], []).extend(p for p in role["permissions"] if p.get("entity") in gone)
    entities = {**{e["id"]: e for e in first.get("entities", [])}, **{e["id"]: e for e in config["entities"] if e["id"] not in gone}}
    return copy.deepcopy((mapping, {"modules": {**first.get("modules", {}), **on}, "entities": list(entities.values()),
                                    "roles": [{"id": r, "permissions": p} for r, p in rows.items()]}))


def _module(name: str) -> str:
    return name.split(".")[0]


def _names(part: dict) -> set:
    """The entities that an operation or an `unmapped` line names."""
    return {part[k] for k in ("fromEntity", "toEntity", "blueprintEntity") if k in part}


def undone(built: tuple[dict, dict], now: tuple[dict, dict]) -> tuple[dict, dict]:
    """`built` with what a run made before it failed, `now` the site just before the undo: the modules it switched on and the
    entities it added are kept, so they come back only as they were made."""
    m, config = now
    before = {e["id"] for e in built[1]["entities"]}
    made = [e for e in m["entities"] if e["blueprintEntity"] not in before or {_module(c) for c in e.get("concepts", [])} & set(config["modules"])]
    kept = remember(None, ({**m, "entities": made}, config))
    return remember(kept, (built[0], built[1]))


def records(entry: dict) -> list[str]:
    """The engine records of an entry; none for one that the platform holds itself."""
    return sorted({r for r in (entry.get("engineDocType"), *(x["engineDocType"] for x in entry.get("engineRecords", []))) if r})


def records_of(site: _Site, mapping: dict | None) -> dict[str, set[str]]:
    """Entity -> its engine records, also while its entry is gone with a module."""
    m, _ = remember(site.built, (mapping or NO_MAPPING, site.config))
    return {e["blueprintEntity"]: set(records(e)) for e in m["entities"]}


def stays(entry: dict) -> bool:
    """Rule 11: the entry is there without its concepts too, so an entity on the site without it was built as something else."""
    return "engineDocType" in entry and bool(entry.get("fields"))


def _entry(m: dict, entity: str) -> dict | None:
    return next((e for e in m["entities"] if e["blueprintEntity"] == entity), None)


def _moved(built: tuple[dict, dict], now: dict, entity: str) -> bool:
    """Whether the mapping gives an entity that was built before another record than the one it has."""
    held, entry = _entry(built[0], entity), _entry(now, entity)
    if entry is None or entity not in {e["id"] for e in built[1]["entities"]}:
        return False
    return stays(entry) if held is None else records(held) != records(entry)


# --- what a plan refuses
def bindings(modules: dict) -> dict[str, list[str]]:
    """Entity -> the concepts, sorted, that these modules bind it to. A node of an unreadable shape binds nothing here: `known`
    refuses it."""
    out: dict[str, list[str]] = {}
    for key, node in modules.items():
        bound = node.get("entities") if isinstance(node, dict) else None
        for concept, entity in (bound.items() if isinstance(bound, dict) else ()):
            out.setdefault(str(entity), []).append(f"{key}.{concept}")
    return {entity: sorted(names) for entity, names in out.items()}


def refused(site: _Site, end: _Site, artifact: dict, was: dict | None, now: dict | None, undo: dict) -> dict[int, dict]:
    """seq -> what `plan` says of each step that the mappings do not allow, for the base revision (`was`) and the target
    (`now`). `site`: before the plan; `end`: as all its steps would leave it; `undo`: what the site keeps of the run that this
    artifact undoes, its roles from before and the properties it changed; empty for any other artifact."""
    nodes = {s["subject"]["id"]: s["params"].get("after", s["params"].get("definition"))
             for s in artifact["steps"] if s["kind"] in ("module.enable", "module.configure")}
    bound, out = bindings(nodes), {}
    built = remember(site.built, (was or NO_MAPPING, site.config)) if was or now else (NO_MAPPING, {})
    added = {_segs(s["pointer"])[1] for s in artifact["steps"] if s["kind"] == "entity.add"}
    back = added & site.left.keys()  # not new: it was here
    away = {_segs(p)[1] for p in site.retained if p.count("/") == 2 and p.startswith("/entities/")} - added
    known = added | {e["id"] for e in site.config["entities"]} | {e["blueprintEntity"] for e in (now or NO_MAPPING)["entities"]}
    gone = _gone(built, was or NO_MAPPING, now, site, back) if was or now else {}
    conflict = {"reasonCode": "definition_conflict"}
    for step in artifact["steps"]:
        kind, segs = step["kind"], _segs(step["pointer"])
        if kind == "entity.add":  # "Checks the concepts", and no record moves
            if step["params"].get("concepts", []) != bound.get(segs[1], []) or (now and _moved(built, now, segs[1])):
                out[step["seq"]] = conflict
        elif now and step["subject"]["id"] in nodes and fake_modules.is_module(step):
            key = step["subject"]["id"]
            target = (now, {**end.config, "modules": {key: nodes[key]}})
            held = built  # settings that may be mended (5.6) are the module node alone: all else is as the undone run built it
            if fake_modules.mended(site, step):
                held = (built[0], {**built[1], "modules": {**built[1]["modules"], key: nodes[key]}})
            if not _as_mapped(built, now, {key: nodes[key]}) or _changed(held, (was or NO_MAPPING, site.config), target):
                out[step["seq"]] = conflict
        elif now and segs[0] == "entities" and len(segs) > 2 and _entry(built[0], segs[1]) and not _entry(now, segs[1]) and _new(site, step, undo):
            out[step["seq"]] = {"reasonCode": "unsupported_value_type"}  # "Keeps an entity on its record": no entry says how to build it
        elif kind == "role.upsert" and (found := refused_role(site.config, step, known, away, gone, undo.get("roles", {}), {n: site.left[n] for n in back})):
            out[step["seq"]] = found
    return out


def _gone(built: tuple[dict, dict], was: dict, now: dict | None, site: _Site, back: set) -> dict[str, str]:
    """Entity on the site, or brought back by this plan (`back`) -> the module without which it has no entry (5.6.6). Only a concept
    says that an entity belongs to a module: one that the adapter has kept, or that the mapping of this plan names. An entity
    without any is a custom one, and a right on it is an ordinary change."""
    held = {e["blueprintEntity"]: e for e in [*(now or NO_MAPPING)["entities"], *built[0]["entities"]]}
    there = {e["id"] for e in site.config["entities"]}
    gone = {e: m for e, m in gone_entries({"entities": list(held.values())}, was).items() if e in there}
    for name in back & held.keys():  # the base revision lacks it, so its entry there says nothing: the entry itself and its modules do
        modules = {_module(c) for c in held[name].get("concepts", [])}
        if modules and not stays(held[name]) and not modules & site.config["modules"].keys():
            gone[name] = min(modules)
    return gone


def _changed(*pairs: tuple[dict, dict]) -> bool:
    try:
        return bool(returned_conflicts(*pairs))
    except (AttributeError, KeyError, TypeError):  # a role or a node of a shape no compiler makes: the closed side
        return True


def _as_mapped(built: tuple[dict, dict], now: dict, node: dict) -> bool:
    """Each concept of this module has an entry, that of the entity it binds, on the record which the entity has."""
    given = {c: e["blueprintEntity"] for e in now["entities"] for c in e.get("concepts", [])}
    return all(given.get(c) == entity and not _moved(built, now, entity) for entity, names in bindings(node).items() for c in names)


def _new(site: _Site, step: dict, undo: dict) -> bool:
    """Whether the step builds something on the record of an entity: a field, or another type of one. What was removed and comes
    back is there already, and so is the type that an undo gives back exactly as it was."""
    if step["kind"].endswith(".add"):
        return step["pointer"] not in site.retained
    return step["params"].get("property") in TYPE_PROPS and not _mirrors(site, undo, step)


def _mirrors(site: _Site, undo: dict, step: dict) -> bool:
    """Whether a step of the undo turns one step of the run round: the same property, `before` and `after` the other way round,
    and the field still as the run left it. An undo with a step that is not reversible never gets here (5.7)."""
    pointer, params = step["pointer"], step["params"]
    ran = undo.get("changed", {}).get((pointer, params["property"]))
    if ran is None:
        return False
    held = _walk(site.config, [*_segs(pointer), *_segs(params["property"])])
    left = _given(ran, "after")
    return _given(params, "after") == _given(ran, "before") and _given(params, "before") == left == canon([] if held is _MISSING else [held])


def _given(params: dict, side: str) -> bytes:
    return canon([params[side]] if side in params else [])


# --- a module comes back as it was
def returned_conflicts(built: tuple[dict, dict], base: tuple[dict, dict], target: tuple[dict, dict]) -> list[str]:
    """9.4 item 8: what has changed in the modules, and in the entries, that come back in this plan or that a module of it binds for
    the first time. Each argument is a
    mapping with its Blueprint revision: the one the records were built on, the one without the modules, and the one that
    brings them back. The adapter's check: the compiler has no `built`."""
    (held, first), (was, off), (back, now) = built, base, target
    on = [set(bp.get("modules", {})) for bp in (first, off, now)]
    returned, stayed = (on[0] - on[1]) & on[2], {e["blueprintEntity"] for e in was["entities"]}
    # an entry comes back with a module that it had, or under another one
    names = {n for k in returned for n in first["modules"][k]["entities"].values()}
    names |= {n for k in on[2] for n in now["modules"][k]["entities"].values()}
    kept = {e["blueprintEntity"]: e.get("concepts", []) for e in held["entities"]}
    # an entity that was there before a module binds it: only the concept may be new, whatever the mapping between says
    late = {n for k in on[2] for c, n in now["modules"][k]["entities"].items() if n in kept and f"{k}.{c}" not in kept[n]}
    names = names & kept.keys() - stayed | late
    fields = [{e["id"]: {f["id"] for f in e["fields"]} for e in bp["entities"]} for bp in (first, now)]
    out = []
    for name in sorted(names & fields[0].keys() & fields[1].keys()):
        same = fields[0][name] & fields[1][name]  # also what was removed meanwhile and is added again: its values were kept
        out += _differ(_entry_parts(held, name, same), _entry_parts(back, name, same))
        roles = sorted({r["blueprintRole"] for m in (held, back) for r in m.get("roles", [])})
        out += [f"grant {role}.{name}" for role in roles if _grant_conflict((held, first), (back, now), role, name, same)]
    return sorted(out + _differ(_module_parts(held, first, returned), _module_parts(back, now, returned)))


def _differ(a: list[tuple], b: list[tuple]) -> list[str]:
    """The names that two lists of (name, value) do not say the same of; what is given twice counts twice."""
    said: tuple[dict, dict] = ({}, {})
    for side, pairs in zip(said, (a, b)):
        for name, value in pairs:
            side.setdefault(name, []).append(canon(value))  # 1 and true are two values
    return [k for k in said[0].keys() | said[1].keys() if said[0].get(k) != said[1].get(k)]


def _entry_parts(m: dict, name: str, same: set) -> list[tuple]:
    """The entry without its grants. A field counts when it is in `same`; the reason of an `unmapped` line is a remark."""
    entries = [e for e in m["entities"] if e["blueprintEntity"] == name]
    return ([(f"{name} {k}", v) for e in entries for k, v in e.items() if k not in ("concepts", "fields")]
            + [(f"field {name}.{f['blueprintField']}", f) for e in entries for f in e["fields"] if f["blueprintField"] in same]
            + [(f"operation {o['id']}", o) for o in m.get("operations", []) if name in (o.get("fromEntity"), o.get("toEntity"))]
            + [(f"unmapped {name}.{f}", None) for f in sorted({u["blueprintField"] for u in m.get("unmapped", [])
                                                                if u["blueprintEntity"] == name} & same)])


def _module_parts(m: dict, bp: dict, keys: set) -> list[tuple]:
    return ([(f"module {k}", fake_modules.bare(bp["modules"][k])) for k in keys]
            + [(f"setting {s['setting']}", s) for s in m.get("moduleSettings", []) if s["setting"].split(".")[0] in keys]
            + [("marketingAudience", m.get("marketingAudience"))] * ("marketing" in keys))


def _grant_conflict(built: tuple, target: tuple, role: str, name: str, same: set) -> bool:
    """What the Blueprint did not change in the role comes back as it was. What it did change since the records were built,
    an action or how closed a field is, comes back no wider than the role says now."""
    (acts, masks), (again, now_masks) = granted(built[0], role, name), granted(target[0], role, name)
    (may, closed), (may_now, closed_now) = (role_right(role_of(bp, role), name) for bp in (built[1], target[1]))
    for action in acts | again:
        if (action in again) != (action in acts) if (action in may) == (action in may_now) else action in again - may_now:
            return True
    for field in {f["id"] for e in target[1]["entities"] if e["id"] == name for f in e["fields"]}:
        before, after = (2 if c is None else c.get(field, 0) for c in (closed, closed_now))
        mask, now = (min((g.get(field, 0) for g in given), default=2) for given in (masks, now_masks))
        if now != mask if field in same and before == after else now < after:
            return True
    return False
