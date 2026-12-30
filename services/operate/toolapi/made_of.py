"""What a plan hides from a person, values that are made of hidden ones included (ADR-0153 items 6, 11 and 14, Q-1007): with
one line on an order the subtotal is the price. One answer over all records, rows and links of the plan (`Hidden`), used by
the tool calls, the filter for the chat and the live feed, and search. Pure.

The generator writes `x-made-of` on every field of a record and of its rows (`sources`), from the plan and from nothing
else, so a new total is marked without anybody thinking of it:
- `[]`: somebody types it, or the platform sets it (id, version, state);
- names: the fields of the same record or row in `computed.inputs`. A link among them stands for the linked record. A
  record with rows has its tables among them always: the plan's inputs cannot name what is summed over the rows;
- `*`: code makes it and the plan does not say of what (`readOnly` alone, no inputs, a number that names no source a number
  can come from, such as what a customer owes, known by the customer's code, or a value that leads back to itself).
A field without a mark counts as `*`.

What code makes is hidden from whoever has anything hidden, unless the plan proves where it comes from (`_unproven`): every
source is a field beside it, an amount of money has money among them, and the rows of a table count as proof only when they
state their own price (`states_price`). A link proves nothing: code can read on from the linked record, wherever it leads."""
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
# How a row states its own price: by exactly these names, both typed by a person (contracts/tool-api.md, `x-made-of`).
PRICES = frozenset({"price", "unit_price", "cost", "unit_cost", "rate", "unit_rate"})
QUANTITIES = frozenset({"quantity", "qty"})
_ANY = ("", UNKNOWN)  # stands for: the plan hides some field from this person
_SOME = ("", "")  # the same, or what the company pays for an item is kept from this person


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


def _marks(s: dict) -> list:
    return s["x-made-of"] if isinstance(s.get("x-made-of"), list) else [UNKNOWN]


def _money(s: dict) -> bool:
    return "currency" in (s.get("properties") or ())


def _plain(s: dict) -> bool:
    """Text, choices, dates and yes or no. Money, other numbers, links, files (all with a pattern or no text) and rows are not."""
    return s.get("type") == "boolean" or s.get("type") == "string" and "pattern" not in s


def _day(s: dict) -> bool:
    return s.get("format") in ("date", "date-time")


def states_price(row: dict) -> bool:
    """Do rows with these fields prove what a line comes to: money that code makes of a price and a quantity that a person
    types in the row (`PRICES`, `QUANTITIES`), in any number of steps? What names anything unknown, or itself, proves nothing."""
    typed = {n: {n} for n, s in row.items() if _marks(s) == []}  # name -> the typed fields it is made of
    more = True
    while more:
        more = {n: set().union(*(typed[m] for m in _marks(s))) for n, s in row.items()
                if n not in typed and set(_marks(s)) <= set(typed)}
        typed.update(more)
    return any(_money(row[n]) and of & QUANTITIES and any(_money(row[p]) for p in of & PRICES)
               for n, of in typed.items())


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
    """Fields of a shared record that could tell what the company pays, or whom: all that are not plain, and by name."""
    def plain(f: str, s: dict) -> bool:
        return _plain(s) or f in _NOT_PRICED and s.get("type") == "string"
    return {f for f, s in fields.items() if f not in _KEPT and (not plain(f, s) or set(tokens(f)) & _PAID)}


class Hidden:
    """The plan as one graph. A node is a field, `(record, "total")` or `(record, "lines.price")`, and beside the fields
    `(record, "")`: something in this record is hidden; `(record, ".")`: a link to it tells something hidden;
    `(record, "lines.")`: something in these rows is hidden. `feeds` leads from a node to all that is made of it, `alike` to
    the fields of rows that repeat it by name, `unsaid` to what may be made of anything. One walk from what the rules hide
    finds everything, in any number of steps and through rings."""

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
        self.feeds, self.unsaid, self.alike, self.rows, self.marked, self.leads = {}, {_ANY: [_SOME]}, {}, [], {}, {}
        for entity, fields in self.fields.items():
            self.feeds.setdefault((entity, ""), []).append((entity, "."))
            self._add(entity, "", entity, fields)
            for name, s in fields.items():
                if rows_of(s) is not None:
                    self._add(entity, f"{name}.", s.get("x-rows-of"), rows_of(s))
                    self.rows.append((entity, f"{name}.", s.get("x-rows-of"), rows_of(s)))

    def _links(self, entity: str) -> set:
        """The records that this one leads to by a link of its own or of its rows."""
        if entity not in self.leads:
            fields = list(self.fields.get(entity, {}).values())
            rows = [s for f in fields for s in (rows_of(f) or {}).values()]
            self.leads[entity] = {*map(link_of, fields + rows)} - {None}
        return self.leads[entity]

    def reach(self, starts) -> set:
        """These records and all that links lead to from them, in any number of steps."""
        seen, todo = set(), [e for e in starts if isinstance(e, str)]
        while todo:
            entity = todo.pop()
            if entity not in seen:
                seen.add(entity)
                todo += self._links(entity)
        return seen

    def _add(self, entity: str, at: str, made_of, fields: dict) -> None:
        def feed(source, node) -> None:
            self.feeds.setdefault(source, []).append(node)

        near = [(of, f, f.rpartition(".")[2]) for of in (self.reach({made_of, *map(link_of, fields.values())}) if at else ())
                for f in self._names(of)]
        for name, s in fields.items():
            me = (entity, at + name)
            feed(me, (entity, ""))
            if at:
                if not isinstance(made_of, str) or not made_of:  # rows of nobody knows what
                    self._unsaid(entity, me)
                feed(me, (entity, at))
                for of, there, last in near:  # hidden there, hidden in rows made of it or that lead to it
                    if last == name and (of, there) != me:
                        self.alike.setdefault((of, there), []).append(me)
            if rows_of(s) is not None:
                continue
            self.marked[me] = marks = _marks(s)
            known = made_of in SHARED and name in _NOT_PRICED
            for source in marks:
                if source in fields and rows_of(fields[source]) is None:
                    feed((entity, at + source), me)
                    to = link_of(fields[source])
                    for of in () if to is None else {to} if _day(s) else self.reach({to}):  # a day holds no amount to read on for
                        feed((of, "."), me)
                elif source in fields and not known:
                    feed((entity, source), me)
                    feed((entity, f"{source}."), me)
            if self._unproven(s, fields, known):
                self.unsaid.setdefault(_SOME, []).append(me)
            elif not known and any(m not in fields for m in marks):
                self._unsaid(entity, me)

    def _names(self, entity: str) -> list:
        """The fields of this record and of its rows (`lines.rate`)."""
        return [n for f, s in self.fields.get(entity, {}).items() for n in [f, *(f"{f}.{r}" for r in rows_of(s) or ())]]

    @staticmethod
    def _unproven(s: dict, fields: dict, known: bool) -> bool:
        """May this value tell an amount that the plan does not show the origin of? Then it is hidden from whoever has anything
        hidden. A day holds no amount. `known`: one of the item's own numbers (`_NOT_PRICED`)."""
        marks = _marks(s)
        beside = [fields[m] for m in marks if m in fields]
        if not marks or _day(s):
            return False
        if any(map(link_of, beside)):
            return True
        if known:
            return False
        rows = [r for r in map(rows_of, beside) if r is not None and not all(map(_plain, r.values()))]  # plain rows hold no amount
        if not all(map(states_price, rows)):
            return True
        return not _plain(s) and (len(beside) < len(marks) or _money(s) and not rows and not any(map(_money, beside)))

    def _unsaid(self, entity: str, me: tuple) -> None:
        """A text, a choice or a day that the plan says nothing of: hidden when the plan hides any field, or when anything in
        the same record is hidden."""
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
        # a shared record that something leads to and no tool reads: what of it is kept back is not known here, only that it is
        more += [_SOME for e in narrow if e not in self.fields and any(e in self._links(x) for x in self.fields)]
        # what the company pays is kept back by us, not by the plan: it hides every amount without a proof, and no text or day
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
                todo += self.alike.get(node, ())
                todo += self.unsaid.get(node, ())
                if node[1] and not node[1].endswith(".") and node != _ANY:
                    todo.append(_ANY if plan_hides else _SOME)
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
