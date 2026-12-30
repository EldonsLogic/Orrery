"""Which roles of a person give a right to a figure. One check for every way that shows figures: a report run from the
chat (`reports/run.py`), a report drafted and saved there (`reports/save.py`), the report and department routes
(`readroutes/core.py`) and `metric.query` (`runtime/metric_tool.py`).

A role gives a right to a figure only if it covers the whole company, is named by the metric and may read every record
type the figure counts (`MetricDef.records`). One role has to hold all of it: rights are never added up. Every figure
covers the whole company, the metric layer cannot narrow one, and nothing says which fields it is counted from, so one
hidden field stops all of them (ADR-0126 item 17, ADR-0153 items 4 and 7, ADR-0168 items 3 and 4). A value that the tool
calls keep from this person because it is made through a link (ADR-0153 item 14, `toolapi/made_of.py`) counts as one,
whichever way asks: a record that no tool reads for this person counts as unread, also when a role of theirs that the
chat may not act for reads it. What the tool calls leave out of an item because of a narrower role (ADR-0153 item 11)
closes each figure that counts a record made of it, or one with an amount that the plan does not prove. When the chat may
act for a company role and a narrower one and both read a record type with different scopes (any but a shared one), the
tool calls refuse the single record (ADR-0153 item 4), and `metric.query` still gives the company role's figure if no rule
above closes it: no field is hidden and no scopes are added up. A saved report shared with both roles gives none (`opens`).
The setup is the
live one of the person's company, read at every call. If it cannot be read, `with_rights` raises and the caller
refuses."""
from __future__ import annotations

from dataclasses import replace

from toolapi.made_of import SHARED, UNKNOWN, UNREAD, Hidden, mark_rings, sources
from toolapi.schema import FieldError, field_schema

COMPANY = {"type": "company"}


def with_rights(person, setup: dict, *, chat: bool = False) -> tuple:
    """(`person` with only the roles that cover the whole company and what each of them may read, all their roles ->
    does it cover the whole company). With anything hidden, no role is left. A role that the setup does not have, or
    has twice, counts as one that hides: nobody knows what it hides.
    `chat`: a role the chat may not act for is left out of both; what it hides stays hidden, and what only it reads
    counts as unread, with `chat` and without."""
    held = [r for r in setup["roles"] if r["id"] in person.role_ids]
    entities = {e["id"]: e for e in setup["entities"]}
    hidden = sorted(r["id"] for r in held) != sorted(person.role_ids) or any(
        _hides(r["id"], p, entities) for r in held for p in r["permissions"])
    with_tools = [r for r in held if r.get("canUseChatActions", True) is True]
    asked = with_tools if chat else held
    whole = {r["id"]: r["scope"] == COMPANY for r in asked}
    less = None if hidden else _kept_back(with_tools, setup["roles"], entities)
    giving = [] if less is None else [r for r in asked if whole[r["id"]]]
    reads = frozenset((r, t) for r, t in _reads(giving) if t not in less)
    return replace(person, role_ids=frozenset(r["id"] for r in giving), reads=reads), whole


def _reads(roles: list) -> frozenset:
    """(role, record type) for each record type a role may read."""
    return frozenset((r["id"], p["entity"]) for r in roles for p in r["permissions"]
                     if isinstance(p["actions"], list) and "read" in p["actions"])


def giving_roles(metric, person) -> frozenset:
    """The roles of the person that give the right to this figure. A metric that names no record types gives none.
    `reads` is None for a person whose setup nobody asked (`with_rights`): that person has no right to any figure."""
    if person.reads is None or not metric.records:
        return frozenset()
    return frozenset(r for r in metric.roles & person.role_ids if all((r, t) in person.reads for t in metric.records))


def opens(held: dict, readers) -> bool:
    """Is something shared with the roles `readers` open to the person? If several of their roles are readers, all of
    them must cover the whole company: scopes are never added up. Ask it only beside `with_rights`."""
    mine = [whole for r, whole in held.items() if r in readers] if isinstance(readers, list) else []
    return bool(mine) and all(mine)


def _kept_back(with_tools: list, roles: list, entities: dict) -> set | None:
    """The record types of which the tool calls keep something from this person, whom no rule of the plan names: what the
    company pays for an item (ADR-0153 item 11) and every value that may be made of it (item 14). None: a value made through a
    link to a record that no tool reads for this person, of which the plan hides something from anybody, is kept too; then no
    figure opens. The answer is the one of the tool calls (`toolapi/made_of.py`, `Hidden`), worked out over the setup.
    `with_tools`: the person's roles that the chat may act for; no other role gives a tool."""
    plan, held = _graph(roles, entities), [r["id"] for r in with_tools]
    if any(plan.of(held).values()):
        return None
    less, items = set(), any(r in plan.records[e]["requires"]["roles"] for r in held for e in SHARED & set(plan.records))
    for eid, tool in plan.records.items():
        mine = [r for r in held if r in tool["requires"]["roles"]]
        # a record that only a role without a tool reads for this person is judged as the item is
        kept = plan.of(held, plan.narrow(held, tool, mine))[eid] if mine or items else ()
        less |= {eid} if kept else set()
    # what is made of what in a record that no tool reads (rows too) is not in the graph: closed as soon as anything is hidden
    ruled = any(t["field_access"]["hidden_by_role"] or t["field_access"][UNREAD] for t in plan.tools)
    return less | (set(entities) - set(plan.records) if less or ruled else set())


def _graph(roles: list, entities: dict) -> Hidden:
    """The setup as the tool definitions that `Hidden` reads: a `get` for each record type that a tool reads, with its fields,
    its rows, its roles, and which roles the plan hides something from (which field does not matter here)."""
    ruled: dict = {}  # record type -> the roles that something of it, or of its rows, is hidden from
    readers: dict = {}
    for r in roles:
        for p in r["permissions"]:
            if _hides(r["id"], p, entities):
                ruled.setdefault(p["entity"], set()).add(r["id"])
        if r.get("canUseChatActions", True) is True:
            for _, t in _reads([r]):
                if entities[t].get("kind") != "child":
                    readers.setdefault(t, {})[r["id"]] = r["scope"]
    by = {e: ruled.get(e, set()).union(*(ruled.get(t["target"], ()) for t in _tables(x))) for e, x in entities.items()}
    unread: dict = {}
    for e, r in ((e, r) for e in entities if e not in readers for r in by[e]):
        unread.setdefault(r, []).append(e)
    tools = []
    for e, scopes in readers.items():
        fields = {t["id"]: {"items": {"properties": _schemas(entities[t["target"]], entities, ())}, "x-rows-of": t["target"]}
                  for t in _tables(entities[e])}
        fields = {"id": {"type": "string", "x-made-of": []}, **_schemas(entities[e], entities, fields), **fields}
        tools.append({"name": f"{e}.get", "entity": e, "requires": {"roles": sorted(scopes), "scopes_by_role": scopes},
                      "field_access": {"hidden_by_role": {r: ["*"] for r in by[e]}, UNREAD: unread},
                      "output_schema": {"properties": fields}})
    mark_rings(tools)
    return Hidden(tools)


def _schemas(entity: dict, entities: dict, tables) -> dict:
    """The fields and links of a record as its tools show them, each with what it is made of. A field of a type that cannot be
    read may be anything (`*`); of a shared record it raises, because what is kept back there goes by the type."""
    def shown(f: dict) -> dict:
        try:
            return {**field_schema(f, set(entities)), "x-made-of": sources(f, entity, tables)}
        except FieldError:
            if entity["id"] in SHARED:
                raise
            return {"x-made-of": [UNKNOWN]}
    links = {r["id"]: {"x-entity-ref": r["target"], "x-made-of": []} for r in entity.get("relations") or []
             if r.get("kind") != "child_table"}
    return {**links, **{f["id"]: shown(f) for f in entity.get("fields") or []}}


def _tables(entity: dict) -> list:
    return [r for r in entity.get("relations") or [] if r.get("kind") == "child_table"]


def _hides(role: str, permission: dict, entities: dict) -> bool:
    """A field of this record type, of the rows inside it, or of rows inside those to any depth, is kept from the role."""
    if permission.get("hiddenFields"):
        return True
    seen, ahead = set(), [permission["entity"]]
    while ahead:
        name = ahead.pop()
        if name in seen:
            continue
        seen.add(name)
        entity = entities[name]
        if any(f.get("visibleToRoles") and role not in f["visibleToRoles"] for f in entity.get("fields") or []):
            return True
        ahead += [r["target"] for r in _tables(entity)]
    return False
