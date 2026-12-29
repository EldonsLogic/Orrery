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
closes each figure that counts a record made of it. When a company role and a narrower one both read a record type with
different scopes (any but a shared one), the tool calls refuse the single record (ADR-0153 item 4), and the company
role's figure still opens if no rule above closes it: no field is hidden and no scopes are added up. The setup is the
live one of the person's company, read at every call. If it cannot be read, `with_rights` raises and the caller
refuses."""
from __future__ import annotations

from dataclasses import replace

from toolapi.made_of import SHARED, paid, says_amounts, sources
from toolapi.schema import field_schema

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
    hidden = hidden or _told_by_a_link(with_tools, setup["roles"], entities)
    asked = with_tools if chat else held
    whole = {r["id"]: r["scope"] == COMPANY for r in asked}
    giving = [] if hidden else [r for r in asked if whole[r["id"]]]
    less = _shown_in_part(with_tools, entities) if giving else set()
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


def _told_by_a_link(with_tools: list, roles: list, entities: dict) -> bool:
    """Is some value made through a link to a record that no tool reads for this person, while the plan hides a field of that
    record or of its rows from anybody? The tool calls hide such a value and all that is made of it (`toolapi/made_of.py`,
    `Hidden.of`). `with_tools`: the person's roles that the chat may act for. No other role gives a tool, and a record that
    is only there for rows has none."""
    read = {entity for _, entity in _reads(with_tools) if entities[entity].get("kind") != "child"}
    through = {t for e in entities.values() for t in _linked(e)} - read
    parts = through | {r["target"] for e in entities.values() if e["id"] in through for r in _tables(e)}
    return any(p["entity"] in parts and _hides(r["id"], p, entities) for r in roles for p in r["permissions"])


def _shown_in_part(with_tools: list, entities: dict) -> set:
    """The record types of which the tool calls keep something from this person by ADR-0153 item 11: a shared record
    (`SHARED`), when no role of theirs that reads it covers the whole company, and all that is made of what is left out of it
    (`paid`), through links and rows, in any number of steps, a link in the rows included (`_by_rows`). Who may not read the
    shared record is judged by the record that is made of it (`toolapi/made_of.py`, `Hidden.narrow`)."""
    company: dict = {}  # record type -> does each role that a tool reads it for cover the whole company
    for r in with_tools:
        for _, t in _reads([r]):
            if entities[t].get("kind") != "child":
                company.setdefault(t, []).append(r["scope"] == COMPANY)
    out = set()
    for shared in SHARED & set(entities):
        fields = _schemas(entities[shared], entities)
        fields.update((r["id"], {}) for r in entities[shared].get("relations") or [])  # a link or rows: never plain
        less = {e["id"]: {f["id"] for f in _made(e)} for e in entities.values()} | {shared: paid(fields)}
        made, more = set(), {shared} if paid(fields) else set()
        while more:
            made |= more
            more = {i for i, e in entities.items() if made & (_linked(e) | {r["target"] for r in _tables(e)})
                    or _by_rows(e, entities, {t: less[t] for t in made})} - made
        out |= {t for t in made if not any(company.get(shared) or company.get(t) or [True])}
    return out


def _by_rows(entity: dict, entities: dict, less: dict) -> bool:
    """Does something of what `less` (record type -> fields) leaves out come back through a link in the rows of this record: in a
    value made of rows that do not say what a line comes to, or under its own name in a row (`toolapi/made_of.py`)?"""
    for row in (entities[r["target"]] for r in _tables(entity)):
        to = {x.get("target") for x in [*(row.get("fields") or []), *(row.get("relations") or [])]} & set(less)
        if to and (any(f["type"] not in ("date", "datetime") for f in _made(entity)) and not says_amounts(_schemas(row, entities))
                   or any(f["id"] in less[t] for t in to for f in row.get("fields") or [])):
            return True
    return False


def _schemas(entity: dict, entities: dict) -> dict:
    return {f["id"]: {**field_schema(f, set(entities)), "x-made-of": sources(f, entity, ())} for f in entity.get("fields") or []}


def _made(entity: dict) -> list:
    """The fields that code makes."""
    return [f for f in entity.get("fields") or [] if f.get("computed") or f.get("readOnly")]


def _tables(entity: dict) -> list:
    return [r for r in entity.get("relations") or [] if r.get("kind") == "child_table"]


def _linked(entity: dict) -> set:
    """The record types that the plan names, by a link, as what one of the values of this record is made of. Its rows are no
    such record: they come with it, and their rules are its own (`_hides`)."""
    fields = entity.get("fields") or []
    made_of = {i for f in fields for i in (f.get("computed") or {}).get("inputs") or ()}
    links = [*fields, *(r for r in entity.get("relations") or [] if r.get("kind") != "child_table")]
    return {x.get("target") for x in links if x.get("id") in made_of}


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
