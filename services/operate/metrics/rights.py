"""Which roles of a person give a right to a figure. One check for every way that shows figures: a report run from the
chat (`reports/run.py`), the report and department routes (`readroutes/core.py`) and `metric.query`
(`runtime/metric_tool.py`).

Every figure covers the whole company, the metric layer cannot narrow one, and nothing says which fields it is counted
from. So a role gives a right to figures only if it covers the whole company, and one hidden field stops all of them
(ADR-0153 items 4 and 7, ADR-0168 items 3 and 4). The setup is the live one of the person's company, read at every call.
If it cannot be read, these functions raise and the caller refuses."""
from __future__ import annotations

COMPANY = {"type": "company"}


def held_roles(setup: dict, role_ids, *, chat: bool = False) -> tuple:
    """(the person's roles -> does it cover the whole company, is anything hidden from the person).
    A role that the setup does not have, or has twice, counts as one that hides: nobody knows what it hides.
    `chat`: a role the chat may not act for is left out of the first part; what it hides stays hidden."""
    held = [r for r in setup["roles"] if r["id"] in role_ids]
    entities = {e["id"]: e for e in setup["entities"]}
    hidden = sorted(r["id"] for r in held) != sorted(set(role_ids)) or any(
        _hides(r["id"], p, entities) for r in held for p in r["permissions"])
    asked = [r for r in held if not chat or r.get("canUseChatActions", True) is True]
    return {r["id"]: r["scope"] == COMPANY for r in asked}, hidden


def counting_roles(held: dict, hidden: bool) -> frozenset:
    """The roles whose right to a figure counts. None: the person gets no figure."""
    return frozenset() if hidden else frozenset(r for r, whole in held.items() if whole)


def opens(held: dict, readers) -> bool:
    """Is something shared with the roles `readers` open to the person? If several of their roles are readers, all of
    them must cover the whole company: scopes are never added up. Ask it only beside `counting_roles`."""
    mine = [whole for r, whole in held.items() if r in readers] if isinstance(readers, list) else []
    return bool(mine) and all(mine)


def _hides(role: str, permission: dict, entities: dict) -> bool:
    """A field of this record type, or of the rows inside it, is kept from the role (as `field_access` of the tool
    generator reads the setup)."""
    entity = entities[permission["entity"]]
    rows = [entities[r["target"]] for r in entity.get("relations") or [] if r.get("kind") == "child_table"]
    fields = [f for e in (entity, *rows) for f in e.get("fields") or []]
    return bool(permission.get("hiddenFields")) or any(
        f.get("visibleToRoles") and role not in f["visibleToRoles"] for f in fields)
