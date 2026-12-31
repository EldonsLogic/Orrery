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
                 last: dict[str, tuple[dict | None, list[dict]]] | None = None) -> tuple[str, list] | None:
    """What a role step adds on an entity whose entry is gone is blocked, and the step with it: the reason code, and `moduleOff`
    of the plan, which says what waits for which module. The one exception is the undo of a step (`undo_of`: its role before and after), which gives
    back exactly what that step took. `last`: an entity that this plan brings back -> (this role as it was when the entity left, every
    range that the role had since then): what the step adds is what goes beyond that right, or beyond one of those ranges."""
    if undo_of and undo_of == (after, before):
        return None
    def adds(name: str) -> bool:
        was, ranges = (last or {}).get(name, (before, []))
        return bool(role_change(was, after, name)[1]) or any(_range_change(r, after["scope"])[1] for r in ranges if role_right(after, name)[0])
    waits = [name for name in sorted(gone) if adds(name)]
    return ("module_off", [{"role": after["id"], "entity": name, "module": gone[name]} for name in waits[:MOST]]) if waits else None


def refused_role(config: dict, step: dict, known: set, away: set, gone: dict[str, str], taken: dict[str, dict], last: dict[str, dict]) -> dict | None:
    """What `plan` says of a `role.upsert` on this site, or None. `known`: the entities with an entry in the mapping, or with a
    record that the adapter built or builds in this plan; a right on any other one reaches what is not the Blueprint's. `away`: the
    ones it built that were removed; nobody can have a right there now.
    `taken`: in an undo, each role as it was before the run that is undone; the site still has it as that run left it. `last`:
    an entity that this plan brings back -> what the site keeps of the roles since it left (`_Site.left`)."""
    name, after = step["pointer"].rsplit("/", 1)[1], step["params"]["definition"]
    before = role_of(config, name)
    try:
        if other := {p["entity"] for p in after.get("permissions", [])} - known:
            return {"reasonCode": "protected_subject" if other - away else "subject_missing"}
        found = role_refusal(before, after, gone, (taken[name], before) if name in taken else None,
                             {entity: (kept["roles"].get(name), kept["ranges"].get(name, [])) for entity, kept in last.items()})
    except (AttributeError, KeyError, TypeError):  # a role of a shape no compiler makes: nobody can say what it adds
        return {"reasonCode": "unsupported_value_type"}
    return {"reasonCode": found[0], "moduleOff": found[1]} if found else None


def left_with(left: dict[str, dict], roles: dict[str, dict], gone: set, config: dict) -> dict[str, dict]:
    """`_Site.left` after a run that finished, or that ended for a person to repair: for each entity that left
    the site the roles as they were then (`gone`: in this run, from `roles`), and every range that a role had since. The range is the one part of a right that can change meanwhile."""
    now, out = {r["id"]: r["scope"] for r in config["roles"]}, {}
    for name, kept in {**left, **{name: {"roles": roles, "ranges": {}} for name in gone}}.items():
        ranges = {r: [s for s in kept["ranges"].get(r, []) if s != now.get(r)] for r in {*kept["ranges"], *now}}
        out[name] = {**kept, "ranges": {r: [*seen, *([now[r]] if r in now else [])] for r, seen in ranges.items()}}
    return out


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
