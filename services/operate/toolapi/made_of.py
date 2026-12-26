"""Values that code makes out of other values (ADR-0153 item 14, Q-1007). Who may not see a part does not see what is made
of it: with one line on an order the subtotal is the price. Pure.

The generator writes `x-made-of` on every field of a record and of its rows (`sources`), from the plan and from nothing
else, so a new total is marked without anybody thinking of it:
- `[]`: somebody types it, or the platform sets it (id, version, state);
- names: the fields of the same record or row in `computed.inputs`. A link among them stands for the linked record. A
  record with rows has its tables among them always: the plan's inputs cannot name what is summed over the rows;
- `*`: code makes it and the plan does not say of what (`readOnly` alone, no inputs, or a number that names no source a
  number can come from, such as what a customer owes, known by the customer's code).
A field without a mark counts as `*`."""
from __future__ import annotations

UNKNOWN = "*"
_NUMBERS = frozenset({"money", "decimal", "percent", "integer"})
# Numbers of a shared record that are not made of a price, although the plan does not say of what (ADR-0153 item 11).
NOT_PRICED = {"item": frozenset({"vat_rate", "reorder_level", "total_stock"})}
_COUNTED = _NUMBERS | {"date", "datetime", "link"}


def sources(field: dict, entity: dict, tables) -> list:
    """What the plan says this field is made of; `tables` are the tables of rows in the same record."""
    computed = field.get("computed")
    if not computed and not field.get("readOnly"):
        return []
    kinds = {f.get("id"): f.get("type") for f in entity.get("fields") or []}
    kinds.update({r.get("id"): "link" for r in entity.get("relations") or []})
    said = set(computed.get("inputs") or ()) if isinstance(computed, dict) else set()
    told = said and said <= set(kinds) and (field.get("type") not in _NUMBERS or {kinds[i] for i in said} & _COUNTED)
    return sorted((said & set(kinds)) | set(tables) | (set() if told else {UNKNOWN}))


def ours(fields: dict) -> dict:
    """Fields the platform sets by itself: a record's id, its version, its state."""
    return {k: {**s, "x-made-of": []} for k, s in fields.items()}


def rows_of(schema: dict) -> dict | None:
    """The fields of one row when `schema` is a table of rows, else None."""
    items = schema.get("items")
    return items.get("properties") if isinstance(items, dict) else None


def with_made(record: dict, hidden, entity: str, *, hides, anything: bool) -> set:
    """`hidden` and every field of the record (its output schema) that is made of something hidden, in any number of steps.
    `hides(entity)`: could a link to that entity tell this caller something hidden? `anything`: does the plan hide any
    field at all from them? For the numbers in `NOT_PRICED` only a field that the plan names as a source counts."""
    out, before = set(hidden), None
    known = set(NOT_PRICED.get(entity, ())) | {
        f"{n}.{f}" for n, s in record["properties"].items() if rows_of(s) for f in NOT_PRICED.get(s.get("x-rows-of"), ())}
    parts = [("", record["properties"])] + [(f"{n}.", rows_of(s)) for n, s in record["properties"].items() if rows_of(s)]

    def gone(source, at: str, fields: dict, name: str) -> bool:
        if source not in fields:  # `*`, or a name that is not there
            return (anything or bool(out)) and name not in known
        if name in known and rows_of(fields[source]) is not None:
            return False
        if at + source in out or any(n.startswith(f"{at}{source}.") for n in out):
            return True
        entity = fields[source].get("x-entity-ref") or (fields[source].get("items") or {}).get("x-entity-ref")
        return entity is not None and hides(entity)

    while before != len(out):
        before = len(out)
        for at, fields in parts:
            for f, s in fields.items():
                if at + f not in out and rows_of(s) is None:
                    marks = s.get("x-made-of")
                    if any(gone(x, at, fields, at + f) for x in (marks if isinstance(marks, list) else [UNKNOWN])):
                        out.add(at + f)
    return out
