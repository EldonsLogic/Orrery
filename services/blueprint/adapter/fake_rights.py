"""Rights while a module is off, in the in-memory fake adapter (contracts/engine-adapter.md 5.6.6): what a role loses ends at
once, what it gains on a record whose mapping entry went with its module waits, and an undo gives back exactly what was taken."""
from __future__ import annotations

CLOSED = {None: 0, "read": 1, "none": 2}  # how closed a field is for a role: open, read-only, hidden
MOST = 100  # entities in one `moduleOff` (plan.schema.json)


def role_right(role: dict | None, name: str) -> tuple[set, dict | None]:
    """(actions, field -> how closed) that a Blueprint role has on an entity; no row for it: no action, every field hidden.
    Two rows count together, as two grants do: every action, and a field only as closed as in the more open one."""
    rows = [p for p in (role or {}).get("permissions", []) if p["entity"] == name]
    closed = [{**{f: 1 for f in p.get("readOnlyFields", [])}, **{f: 2 for f in p.get("hiddenFields", [])}} for p in rows]
    if not rows:
        return set(), None
    return {a for p in rows for a in p["actions"]}, {f: min(c.get(f, 0) for c in closed) for c in closed for f in c}


def granted(m: dict, role: str, name: str) -> tuple[set, list[dict]]:
    """(actions, the masks of each grant) that a mapping gives; what is given twice counts together."""
    grants = [g for r in m.get("roles", []) if r["blueprintRole"] == role for g in r["grants"] if g["blueprintEntity"] == name]
    return {a for g in grants for a in g["actions"]}, [
        {f["blueprintField"]: CLOSED[f["access"]] for f in g.get("fieldMasks", [])} for g in grants]


# --- a role step while a module is off
def gone_entries(built: dict, now: dict) -> dict[str, str]:
    """Each entity whose mapping entry went with a module, and the (first) module that brings it back."""
    here = {e["blueprintEntity"] for e in now["entities"]}
    return {e["blueprintEntity"]: min(e["concepts"]).split(".")[0] for e in built["entities"]
            if e.get("concepts") and e["blueprintEntity"] not in here}


def role_change(before: dict | None, after: dict, name: str) -> tuple[set, set]:
    """(what a `role.upsert` takes away on the records of this entity, what it adds): actions, fields, and "records", the
    range that the role's `scope` gives. Fields and range count only while the role has a permission on both sides."""
    (had, closed), (has, closed_now) = role_right(before, name), role_right(after, name)
    takes, adds = {f"action {a}" for a in had - has}, {f"action {a}" for a in has - had}
    if closed is None or closed_now is None:
        return takes, adds
    for f in closed.keys() | closed_now.keys():
        was, now = closed.get(f, 0), closed_now.get(f, 0)
        if was != now:
            (takes if now > was else adds).add(f"field {f}")
    less, more = _range_change(before["scope"], after["scope"])
    return takes | ({"records"} if less else set()), adds | ({"records"} if more else set())


def _range_change(was: dict, now: dict) -> tuple[bool, bool]:
    """(takes records away, adds records). Every range lies inside `company`, and fewer locations of one kind inside more of
    them. Of any other two ranges neither lies inside the other for sure, so that change counts as both."""
    if was["type"] != now["type"]:
        return now["type"] != "company", was["type"] != "company"
    a, b = set(was.get("values", [])), set(now.get("values", []))
    return bool(a - b), bool(b - a)


def role_refusal(before: dict | None, after: dict, gone: dict[str, str], undo_of: tuple | None = None,
                 last: dict[str, dict | None] | None = None) -> tuple[str, list] | None:
    """What a role step adds on an entity whose entry is gone is blocked, and the step with it: the reason code, and `moduleOff`
    of the plan, which says what waits for which module. The one exception is the undo of a step (`undo_of`: its role before and after), which gives
    back exactly what that step took. `last`: an entity that this plan brings back -> this role as it was when the entity
    left: what the step adds is what goes beyond the right that it had then."""
    if undo_of and undo_of == (after, before):
        return None
    waits = [name for name in sorted(gone) if role_change((last or {}).get(name, before), after, name)[1]]
    return ("module_off", [{"role": after["id"], "entity": name, "module": gone[name]} for name in waits[:MOST]]) if waits else None


def refused_role(config: dict, step: dict, known: set, gone: dict[str, str], taken: dict[str, dict], last: dict[str, dict]) -> dict | None:
    """What `plan` says of a `role.upsert` on this site, or None. `known`: the entities with an entry in the mapping, or with a
    record that the adapter built or builds in this plan; a right on any other one reaches what is not the Blueprint's.
    `taken`: in an undo, each role as it was before the run that is undone; the site still has it as that run left it. `last`:
    an entity that this plan brings back -> the roles it left with."""
    name, after = step["pointer"].rsplit("/", 1)[1], step["params"]["definition"]
    before = role_of(config, name)
    try:
        if {p["entity"] for p in after.get("permissions", [])} - known:
            return {"reasonCode": "protected_subject"}
        found = role_refusal(before, after, gone, (taken[name], before) if name in taken else None,
                             {entity: roles.get(name) for entity, roles in last.items()})
    except (AttributeError, KeyError, TypeError):  # a role of a shape no compiler makes: nobody can say what it adds
        return {"reasonCode": "unsupported_value_type"}
    return {"reasonCode": found[0], "moduleOff": found[1]} if found else None


def role_of(config: dict, name: str) -> dict | None:
    return next((r for r in config["roles"] if r["id"] == name), None)


def reach(config: dict, mapping: dict | None, role: str, entity: str) -> dict | None:
    """What a role reaches on the records of an entity: what the Blueprint gives it, and on an entity with an entry no wider than
    the grant in the mapping that the records were built with. None: nothing."""
    own = role_of(config, role)
    actions, closed = role_right(own, entity)
    if closed is None:
        return None
    if mapping is not None and entity in {e["blueprintEntity"] for e in mapping["entities"]}:
        acts, masks = granted(mapping, role, entity)
        actions &= acts
        closed = {f: max(closed.get(f, 0), min((m.get(f, 0) for m in masks), default=2)) for f in {*closed, *(f for m in masks for f in m)}}
    return {"actions": sorted(actions), "closed": {f: n for f, n in closed.items() if n}, "scope": own["scope"]} if actions else None
