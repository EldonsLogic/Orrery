"""The mapping of each revision in the in-memory fake adapter (contracts/engine-mapping.md rule 11, engine-adapter.md 9.4 item
8). Without a mapping each entity has a record of its own, and only the concepts in the artifact itself are checked.

A pair is a mapping with the configuration it belongs to: a Blueprint revision, or what the site holds of one."""
from __future__ import annotations

import copy

from . import fake_modules
from .contract import canon
from .fake_model import SEMANTIC_PROPS, _segs, _Site

NO_MAPPING: dict = {"entities": []}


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
    rows = {r["id"]: [p for p in r["permissions"] if p["entity"] not in gone] for r in config["roles"]}
    for role in first.get("roles", []):
        rows.setdefault(role["id"], []).extend(p for p in role["permissions"] if p["entity"] in gone)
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


def refused(site: _Site, end: _Site, artifact: dict, was: dict | None, now: dict | None) -> dict[int, str]:
    """seq -> reason code of each step that the mappings do not allow, for the base revision (`was`) and the target (`now`).
    `site`: before the plan; `end`: as all its steps would leave it."""
    nodes = {s["subject"]["id"]: s["params"].get("after", s["params"].get("definition"))
             for s in artifact["steps"] if s["kind"] in ("module.enable", "module.configure")}
    bound, out = bindings(nodes), {}
    built = remember(site.built, (was or NO_MAPPING, site.config))
    for step in artifact["steps"]:
        kind, segs = step["kind"], _segs(step["pointer"])
        if kind == "entity.add":  # "Checks the concepts", and no record moves
            if step["params"].get("concepts", []) != bound.get(segs[1], []) or (now and _moved(built, now, segs[1])):
                out[step["seq"]] = "definition_conflict"
        elif now and step["subject"]["id"] in nodes and fake_modules.is_module(step):
            key = step["subject"]["id"]
            back = (now, {**end.config, "modules": {key: nodes[key]}})
            if not _as_mapped(built, now, {key: nodes[key]}) or _changed(built, (was or NO_MAPPING, site.config), back):
                out[step["seq"]] = "definition_conflict"
        elif now and segs[0] == "entities" and len(segs) > 2 and _entry(built[0], segs[1]) and not _entry(now, segs[1]) and _new(site, step):
            out[step["seq"]] = "unsupported_value_type"  # "Keeps an entity on its record": no entry says how to build it
    return out


def _changed(*pairs: tuple[dict, dict]) -> bool:
    try:
        return bool(returned_conflicts(*pairs))
    except (AttributeError, KeyError, TypeError):  # a role or a node of a shape no compiler makes: the closed side
        return True


def _as_mapped(built: tuple[dict, dict], now: dict, node: dict) -> bool:
    """Each concept of this module has an entry, that of the entity it binds, on the record which the entity has."""
    given = {c: e["blueprintEntity"] for e in now["entities"] for c in e.get("concepts", [])}
    return all(given.get(c) == entity and not _moved(built, now, entity) for entity, names in bindings(node).items() for c in names)


def _new(site: _Site, step: dict) -> bool:
    """Whether the step builds something on the record of an entity. What was removed and comes back is there already."""
    if step["kind"].endswith(".add"):
        return step["pointer"] not in site.retained
    return step["ddlImpact"] != "none" or step["params"].get("property") in SEMANTIC_PROPS | {"/target"}


# --- a module comes back as it was
def returned_conflicts(built: tuple[dict, dict], base: tuple[dict, dict], target: tuple[dict, dict]) -> list[str]:
    """9.4 item 8: what has changed in the modules, and in the entries, that come back in this plan. Each argument is a
    mapping with its Blueprint revision: the one the records were built on, the one without the modules, and the one that
    brings them back. The adapter's check: the compiler has no `built`."""
    (held, first), (was, off), (back, now) = built, base, target
    on = [set(bp.get("modules", {})) for bp in (first, off, now)]
    returned, stayed = (on[0] - on[1]) & on[2], {e["blueprintEntity"] for e in was["entities"]}
    # an entry comes back with a module that it had, or under another one
    names = {n for k in returned for n in first["modules"][k]["entities"].values()}
    names |= {n for k in on[2] for n in now["modules"][k]["entities"].values()}
    names &= {e["blueprintEntity"] for e in held["entities"]} - stayed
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


CLOSED = {None: 0, "read": 1, "none": 2}  # how closed a field is for a role: open, read-only, hidden


def _role_right(bp: dict, role: str, name: str) -> tuple[set, dict | None]:
    return _right(next((r for r in bp["roles"] if r["id"] == role), None), name)


def _right(role: dict | None, name: str) -> tuple[set, dict | None]:
    """(actions, field -> how closed) that a Blueprint role has on an entity; no row for it: no action, every field hidden."""
    row = next((p for p in (role or {}).get("permissions", []) if p["entity"] == name), None)
    if row is None:
        return set(), None
    return set(row["actions"]), {**{f: 1 for f in row.get("readOnlyFields", [])}, **{f: 2 for f in row.get("hiddenFields", [])}}


def _granted(m: dict, role: str, name: str) -> tuple[set, list[dict]]:
    """(actions, the masks of each grant) that a mapping gives; what is given twice counts together."""
    grants = [g for r in m.get("roles", []) if r["blueprintRole"] == role for g in r["grants"] if g["blueprintEntity"] == name]
    return {a for g in grants for a in g["actions"]}, [
        {f["blueprintField"]: CLOSED[f["access"]] for f in g.get("fieldMasks", [])} for g in grants]


def _grant_conflict(built: tuple, target: tuple, role: str, name: str, same: set) -> bool:
    """What the Blueprint did not change in the role comes back as it was. What it did change since the records were built,
    an action or how closed a field is, comes back no wider than the role says now."""
    (acts, masks), (again, now_masks) = _granted(built[0], role, name), _granted(target[0], role, name)
    (may, closed), (may_now, closed_now) = _role_right(built[1], role, name), _role_right(target[1], role, name)
    for action in acts | again:
        if (action in again) != (action in acts) if (action in may) == (action in may_now) else action in again - may_now:
            return True
    for field in {f["id"] for e in target[1]["entities"] if e["id"] == name for f in e["fields"]}:
        before, after = (2 if c is None else c.get(field, 0) for c in (closed, closed_now))
        mask, now = (min((g.get(field, 0) for g in given), default=2) for given in (masks, now_masks))
        if now != mask if field in same and before == after else now < after:
            return True
    return False
