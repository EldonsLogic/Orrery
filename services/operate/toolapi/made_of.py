"""What a plan hides from a person, values that are made of hidden ones included (ADR-0153 items 6, 11 and 14, Q-1007): with
one line on an order the subtotal is the price. One answer over all records, rows and links of the plan (`Hidden`), used by
the tool calls, the filter for the chat and the live feed, and search. Pure.

The generator writes `x-made-of` on every field of a record and of its rows (`sources`), from the plan and from nothing
else, so a new total is marked without anybody thinking of it:
- `[]`: somebody types it, or the platform sets it (id, version, state);
- names: the fields of the same record or row in `computed.inputs`. A link among them stands for the linked record. A
  record with rows has its tables among them always: the plan's inputs cannot name what is summed over the rows. Rows that
  do not say what a line comes to (`says_amounts`) bring in the records they link to: the price stands there;
- `*`: code makes it and the plan does not say of what (`readOnly` alone, no inputs, a number that names no source a number
  can come from, such as what a customer owes, known by the customer's code, or a value that leads back to itself).
A field without a mark counts as `*`."""
from __future__ import annotations

from .classify import tokens

UNKNOWN = "*"
UNREAD = "unread_by_role"  # in `field_access` of every `get`; `{}` when there is nothing to say
_NUMBERS = frozenset({"money", "decimal", "percent", "integer"})
_COUNTED = _NUMBERS | {"date", "datetime", "link"}
# Read whole (get and list) by everybody whose role may read them, whatever their scope (ADR-0153, question 1). Price
# lists stay out until a plan can say which prices are buying prices or one customer's own.
SHARED = frozenset({"item"})
# What a caller with a narrow scope gets of a shared record besides plain fields. The plan has no mark for a buying price,
# so a number that is not listed here stays out, and so does a plain field whose name holds one of the words in `_PAID`.
_KEPT = frozenset({"id", "version", "selling_price"})
# These are not made of a price either, although the plan does not say of what (ADR-0153 item 11).
_NOT_PRICED = frozenset({"vat_rate", "reorder_level", "total_stock"})
_PAID = frozenset({"cost", "costs", "buy", "buying", "purchase", "purchasing", "valuation", "landed", "margin", "markup",
                   "price", "prices", "supplier", "suppliers", "vendor", "vendors"})
_ANY = ("", UNKNOWN)  # stands for: the plan hides some field from this person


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


def link_of(schema: dict) -> str | None:
    """The record that a link, or a list of links, leads to."""
    return schema.get("x-entity-ref") or (schema.get("items") or {}).get("x-entity-ref")


def says_amounts(row: dict) -> bool:
    """Do rows with these fields say what a line comes to: money that code makes, in any number of steps, of money somebody
    types or of a link beside it? If not, a total over them takes its amounts from somewhere else."""
    def marks(s: dict) -> list:
        return s["x-made-of"] if isinstance(s.get("x-made-of"), list) else [UNKNOWN]

    def money(s: dict) -> bool:
        return "currency" in (s.get("properties") or ())
    seen, todo = set(), [m for s in row.values() if money(s) for m in marks(s)]
    while todo:
        name = todo.pop()
        if name in row and name not in seen:
            seen.add(name)
            if link_of(row[name]) or money(row[name]) and not marks(row[name]):
                return True
            todo += marks(row[name])
    return False


def record_of(tool: dict) -> dict:
    """The fields of the record a tool answers with; the `rows` of a list are the records themselves."""
    shown = tool["output_schema"]["properties"]
    listed = rows_of(shown["rows"]) if "rows" in shown and "id" not in shown else None
    return shown if listed is None else listed


def rules(tool: dict, held, rule: str = "hidden_by_role") -> set:
    """The fields a rule of the plan hides from (or locks for) one of these roles. A list that cannot be read raises."""
    out, by_role = set(), tool["field_access"][rule]
    for role in held:
        names = by_role.get(role, [])
        if not isinstance(names, list) or not all(isinstance(n, str) and n for n in names):
            raise ValueError("field rules cannot be read")
        out.update(names)
    return out


def paid(fields: dict) -> set:
    """Fields of a shared record that could tell what the company pays, or whom. Plain are text, choices, dates and yes or
    no; money, other numbers, links, files (all with a pattern or no text at all) and rows are not."""
    def plain(f: str, s: dict) -> bool:
        return s.get("type") == "boolean" or s.get("type") == "string" and ("pattern" not in s or f in _NOT_PRICED)
    return {f for f, s in fields.items() if f not in _KEPT and (not plain(f, s) or set(tokens(f)) & _PAID)}


class Hidden:
    """The plan as one graph. A node is a field, `(record, "total")` or `(record, "lines.price")`, and beside the fields
    `(record, "")`: something in this record is hidden; `(record, ".")`: a link to it tells something hidden;
    `(record, "lines.")`: something in these rows is hidden. `feeds` leads from a node to all that is hidden with it, so
    one walk from what the rules hide finds everything, in any number of steps and through rings."""

    def __init__(self, tools, tool: dict | None = None):
        """`tools`: all definitions of the plan. `tool`: the one definition a caller knows, for a record that has no `get`
        in `tools`. A definition that cannot be read raises."""
        self.tools, self.records = list(tools), {}
        for t in self.tools:
            if t.get("entity") is not None and t["name"] == f"{t['entity']}.get":
                if t["entity"] in self.records:
                    raise ValueError("two definitions of one record")
                self.records[t["entity"]] = t
        if tool is not None:
            self.records.setdefault(tool["entity"], tool)
        self.fields = {e: record_of(t) for e, t in self.records.items()}
        self.feeds, self.unsaid, self.rows, self.marked = {}, {}, [], {}
        for entity, fields in self.fields.items():
            self.feeds.setdefault((entity, ""), []).append((entity, "."))
            self._add(entity, "", entity, fields)
            for name, s in fields.items():
                if rows_of(s) is not None:
                    self._add(entity, f"{name}.", s.get("x-rows-of"), rows_of(s))
                    self.rows.append((entity, f"{name}.", s.get("x-rows-of"), rows_of(s)))

    def _add(self, entity: str, at: str, made_of, fields: dict) -> None:
        def feed(source, node) -> None:
            self.feeds.setdefault(source, []).append(node)

        for name, s in fields.items():
            me = (entity, at + name)
            feed(me, (entity, ""))
            if at:
                if not isinstance(made_of, str) or not made_of:  # rows of nobody knows what
                    self._unsaid(entity, me)
                feed(me, (entity, at))
                for of in {made_of, *map(link_of, fields.values())}:
                    if name in self.fields.get(of, ()):  # hidden there, hidden in rows made of it or linked to it
                        feed((of, name), me)
            if rows_of(s) is not None:
                continue
            marks = s.get("x-made-of")
            self.marked[me] = marks = marks if isinstance(marks, list) else [UNKNOWN]
            known = made_of in SHARED and name in _NOT_PRICED
            for source in marks:
                if source not in fields:  # `*`, or a name that is not there
                    if not known:
                        self._unsaid(entity, me)
                elif rows_of(fields[source]) is None:
                    feed((entity, at + source), me)
                    to = link_of(fields[source])
                    if to is not None:
                        feed((to, "."), me)
                    if to is not None and to not in self.fields:  # no tool reads it: what it holds is not known here
                        self._unsaid(entity, me)
                elif not known:
                    feed((entity, source), me)
                    feed((entity, f"{source}."), me)
                    rows = rows_of(fields[source])
                    whole = s.get("format") in ("date", "date-time") or says_amounts(rows)  # a day holds no amount
                    for to in set() if whole else {*map(link_of, rows.values())} - {None}:
                        feed((to, ""), me)  # the plan cannot name this link, so what this person has hidden there decides
                        if to not in self.fields:
                            self._unsaid(entity, me)

    def _unsaid(self, entity: str, me: tuple) -> None:
        """May be made of anything: hidden when the plan hides any field, or when anything in the same record is hidden."""
        self.unsaid.setdefault(_ANY, []).append(me)
        self.unsaid.setdefault((entity, ""), []).append(me)

    def narrow(self, held, tool: dict, roles) -> frozenset:
        """The shared records of which this person gets no more than a scope narrower than the company shows: decided as on
        the record itself; for a person who may not read it, by the scope on the document that `roles` give (`tool`)."""
        def company(t: dict, who) -> bool:
            given = t["requires"].get("scopes_by_role") or {}
            return any(given.get(r) == {"type": "company"} for r in who)

        def whole(entity: str) -> bool:
            own = self.records.get(entity)
            readers = [r for r in held if own and r in own["requires"]["roles"]]
            return company(tool, roles) if tool["entity"] == entity or not readers else company(own, readers)
        return frozenset(e for e in SHARED if not whole(e))

    def unread(self, roles=None) -> set:
        """The records that no tool reads and of which the plan hides something from one of `roles` (None: from anybody).
        Every `get` says it; one that does not raises."""
        gets = [t for t in self.records.values() if t["name"] == f"{t['entity']}.get"]
        return {e for t in gets for e in rules(t, t["field_access"][UNREAD] if roles is None else roles, UNREAD)}

    def of(self, held, narrow=frozenset(), also=()) -> dict:
        """{record: the fields to keep from a person with these roles}. A rule counts whichever role gives the tool and
        whether or not its role may read the record. A record the person may not read at all tells something hidden when
        the plan hides any field of it from anybody. For a record that no tool reads the answer is `*`: something of it is
        hidden from this person. `also`: more hidden fields, as nodes."""
        start = [(e, f) for e, t in self.records.items() for f in rules(t, held)] + list(also)
        start += [(e, ".") for e, t in self.records.items()
                  if not set(held) & set(t["requires"]["roles"]) and any(t["field_access"]["hidden_by_role"].values())]
        mine = self.unread(held)
        start += [(e, ".") for e in self.unread()] + ([_ANY] if mine else [])
        gone = self._spread(start, set(), plan_hides=True)
        more = [(e, f) for e in narrow for f in paid(self.fields.get(e, {}))]
        more += [(e, at + f) for e, at, made_of, fields in self.rows if made_of in narrow for f in paid(fields)]
        # what the company pays is kept back by us, not by the plan: it does not hide what the plan leaves unsaid elsewhere
        self._spread(more, gone, plan_hides=False)
        out = {e: set() for e in self.records}
        for e, name in gone:
            if e and name and not name.endswith("."):
                out[e].add(name)
        for e in mine:
            out.setdefault(e, set()).add(UNKNOWN)
        return {e: frozenset(names) for e, names in out.items()}

    def _spread(self, todo: list, gone: set, plan_hides: bool) -> set:
        while todo:
            node = todo.pop()
            if node not in gone:
                gone.add(node)
                todo += self.feeds.get(node, ())
                todo += self.unsaid.get(node, ())
                if plan_hides and node[1] and not node[1].endswith("."):
                    todo.append(_ANY)
        return gone

    def rings(self) -> list:
        """The fields that lead back to themselves by what the plan says they are made of."""
        out = []
        for me, marks in self.marked.items():
            if set(marks) - {UNKNOWN}:
                seen, todo = set(), list(self.feeds.get(me, ()))
                while todo and me not in seen:
                    node = todo.pop()
                    if node not in seen:
                        seen.add(node)
                        todo += self.feeds.get(node, ())
                if me in seen:
                    out.append(me)
        return out


def mark_rings(tools: list) -> None:
    """A value that is made of itself says nothing of where it comes from: `*` on it in every tool of its record."""
    for entity, name in Hidden(tools).rings():
        table, _, field = name.rpartition(".")
        for t in tools:
            if t["entity"] == entity:
                fields = record_of(t)
                fields = rows_of(fields[table]) if table in fields else {} if table else fields
                if field in fields:
                    fields[field]["x-made-of"] = sorted({*fields[field]["x-made-of"], UNKNOWN})
