"""ADR-0153 items 6, 11 and 14 a second time, slowly: read from the Blueprint, field by field, again and again until nothing
changes. It shares no code with `toolapi/made_of.py` and looks at no generated tool. Also: random plans to compare them on."""
import copy
from functools import wraps

NUMBERS = ("money", "decimal", "percent", "integer")
ITEM_NUMBERS = ("vat_rate", "reorder_level", "total_stock")
OWN_PRICE, HOW_MANY = ("price", "unit_price", "cost", "unit_cost", "rate", "unit_rate"), ("quantity", "qty")
PRICE_WORDS = {"cost", "buy", "buying", "purchase", "valuation", "landed", "margin", "markup", "price", "supplier", "vendor"}


def once(ask):
    """Asked again, the plan gives the same answer: the object keeps it, and takes it along when it goes."""
    @wraps(ask)
    def kept(self, *of):
        answers = self.__dict__.setdefault("_answers", {})
        key = (ask.__name__, *of)
        if key not in answers:
            answers[key] = ask(self, *of)
        return answers[key]
    return kept


class Slow:
    def __init__(self, bp):
        self.entity = {e["id"]: e for e in bp["entities"]}
        self.role = {r["id"]: r for r in bp["roles"]}
        self.chat = {r["id"] for r in bp["roles"] if r.get("canUseChatActions", True)}  # the others give no tool; their rules count
        self.fields = {e: {f["id"]: f for f in x.get("fields") or []} for e, x in self.entity.items()}
        self.tables = {e: {r["id"]: r["target"] for r in x.get("relations") or [] if r["kind"] == "child_table"}
                       for e, x in self.entity.items()}
        self.records = [e for e in self.entity if any(self.opens(r, e) for r in self.role)]
        # (record, "" or "lines.", entity the fields come from, field)
        self.places = [(e, at, part, f) for e in self.records
                       for at, part in [("", e), *((f"{t}.", r) for t, r in self.tables[e].items())] for f in self.fields[part]]

    def said(self, role, entity, key="hiddenFields"):
        return {f for p in self.role[role]["permissions"] if p["entity"] == entity for f in p.get(key) or []}

    def reads(self, role, entity):
        return any(p["entity"] == entity and "read" in p["actions"] for p in self.role[role]["permissions"])

    def opens(self, role, entity):
        """Does this role give a tool that reads the entity?"""
        return role in self.chat and self.reads(role, entity)

    def unread(self, role):
        """Does the plan hide something from this role on a record that no tool reads?"""
        return any(self.rule_on(role, e) for e in self.entity if e not in self.records)

    def rule_on(self, role, e):
        """Does the plan hide something of this record, or of its rows, from the role?"""
        return any(self.ruled(role, (e, "", part, f)) for part in (e, *self.tables[e].values()) for f in self.fields[part])

    def ruled(self, role, place):
        """Does the plan itself hide this field from the role? A list of who sees it speaks to those who read the record, or
        the one that its rows are made of."""
        e, _, part, f = place
        listed = self.fields[part][f].get("visibleToRoles")
        reads = self.reads(role, e) or self.reads(role, part)
        return f in self.said(role, part) or bool(listed) and role not in listed and reads

    def inputs(self, place):
        field = self.fields[place[2]][place[3]]
        return (field.get("computed") or {}).get("inputs") or []

    def made(self, place):
        field = self.fields[place[2]][place[3]]
        return bool(field.get("computed") or field.get("readOnly"))

    @once
    def origins(self, place):
        """One step back: the places this value is made of, as far as the plan says."""
        e, at, part, _ = place
        if not self.made(place):
            return []
        return [(e, at, part, i) for i in self.inputs(place)] + [
            p for p in self.places if p[0] in self.through(place) or p[0] == e and p[1] and not at]

    @once
    def links(self, e):
        out = {f["target"] for f in self.fields[e].values() if f["type"] == "link"}
        return out | {r["target"] for r in self.entity[e].get("relations") or [] if r["kind"] != "child_table"}

    @once
    def leads(self, e):
        """The records that somebody who has this one can go on to: its links and those of its rows."""
        return self.links(e).union(*(self.links(r) for r in self.tables[e].values()))

    @once
    def near(self, some):
        """All that can be reached from these, step by step; from a record that no tool reads nobody knows where it leads."""
        for _ in self.entity:
            some = some.union(*(self.leads(e) for e in some if e in self.records))
        return some

    @once
    def through(self, place):
        """The records a value may be read from, when it names a link; a day only from the linked one."""
        targets = {self.link(place, i) for i in self.inputs(place)} - {None}
        return targets if self.fields[place[2]][place[3]]["type"] in ("date", "datetime") else self.near(frozenset(targets))

    def link(self, place, name):
        kinds = {r["id"]: r["target"] for r in self.entity[place[2]].get("relations") or [] if r["kind"] != "child_table"}
        return self.fields[place[2]].get(name, {}).get("target") or kinds.get(name)

    def typed(self, rows, f, steps):
        """The fields a person types that this one is made of; None as soon as one of them cannot be named."""
        place = (rows, "", rows, f)
        if not self.made(place):
            return {f}
        below = [self.typed(rows, i, steps - 1) for i in self.inputs(place)] if steps else []
        return set().union(*below) if below and None not in below else None

    def priced(self, rows):
        """Is some money in these rows a price times a quantity, both typed in the row?"""
        fields = self.fields[rows]
        for f, x in fields.items():
            of = x["type"] == "money" and self.made((rows, "", rows, f)) and self.typed(rows, f, len(fields)) or ()
            if any(i in HOW_MANY for i in of) and any(i in OWN_PRICE and fields[i]["type"] == "money" for i in of):
                return True
        return False

    @once
    def unproven(self, place):
        """Could this value hold an amount that the plan does not show the way to?"""
        e, at, part, f = place
        kind, kinds = self.fields[part][f]["type"], [self.fields[part].get(i, {}).get("type") for i in self.inputs(place)]
        if not self.made(place) or kind in ("date", "datetime"):
            return False
        if self.through(place):
            return True
        if part == "item" and f in ITEM_NUMBERS:
            return False
        tables = [r for r in ([] if at else self.tables[e].values()) if self.links(r) or any(
            x["type"] in (*NUMBERS, "attachment", "phone") for x in self.fields[r].values())]
        if not all(self.priced(r) for r in tables):
            return True
        return kind in NUMBERS and self.unexplained(place) or kind == "money" and not tables and "money" not in kinds

    @once
    def own_origin(self, place):
        seen, todo = [], self.origins(place)
        while todo:
            p = todo.pop()
            if p == place:
                return True
            if p not in seen:
                seen.append(p)
                todo += self.origins(p)
        return False

    def unexplained(self, place):
        e, at, part, f = place
        kinds = [self.fields[part][i]["type"] for i in self.inputs(place)]
        texts_only = self.fields[part][f]["type"] in NUMBERS and not any(k in (*NUMBERS, "date", "datetime", "link") for k in kinds)
        return self.made(place) and (not kinds or texts_only or self.own_origin(place))

    def paid(self, place):
        e, _, part, f = place
        kind = self.fields[part][f]["type"]
        return part == "item" and f not in ("selling_price", *ITEM_NUMBERS) and (
            kind in (*NUMBERS, "link") or bool(set(f.split("_")) & PRICE_WORDS))

    def hidden(self, held, narrow):
        """({record: names}, rounds). `narrow`: does this person get items without what the company pays? Something is hidden
        from this person as soon as one field is, or a rule speaks of a record that no tool reads, or items are kept in part and
        a record leads to them that no tool reads."""
        dark = {p for p in self.places if self.unexplained(p)}
        closed = {e for e in self.entity if not any(self.opens(r, e) for r in held) and any(self.rule_on(r, e) for r in self.role)}
        elsewhere = any(self.unread(r) for r in held)
        loose = {p for p in self.places if self.unproven(p)}
        blind = narrow and "item" not in self.records and any("item" in self.leads(e) for e in self.records)
        gone, rounds = {p for p in self.places if any(self.ruled(r, p) for r in held)}, 0
        for with_paid in (False, True) if narrow else (False,):
            if with_paid:
                gone |= {p for p in self.places if self.paid(p)}
            else:
                anything = elsewhere
            while True:
                some = bool(gone) or elsewhere or with_paid and blind
                new = {p for p in self.places if p not in gone and (
                    some and p in loose or self.falls(p, gone, closed, dark, anything))}
                gone |= new
                now = anything or not with_paid and bool(gone)
                if not new and now == anything:
                    break
                anything, rounds = now, rounds + bool(new)
        return {e: {at + f for r, at, _, f in gone if r == e} for e in self.records}, rounds

    def falls(self, place, gone, closed, dark, anything):
        e, at, part, f = place
        if at and any(p != place and p[3] == f and p[0] in self.near(frozenset({part} | self.links(part))) for p in gone):
            return True
        if not self.made(place):
            return False
        beside = any(p[0] == e for p in gone)  # something in the same record is hidden
        if any((e, at, part, i) in gone for i in self.inputs(place)):
            return True
        if any(r in closed or any(p[0] == r for p in gone) for r in self.through(place)):
            return True
        if part == "item" and f in ITEM_NUMBERS:
            return False
        return not at and any(p[0] == e and p[1] for p in gone) or place in dark and (anything or beside)


def classes(bp):
    """The registry entry that a plan's own entities need (TAPI-CLASS-001)."""
    known = ("customer", "item", "sales_order", "sales_invoice")
    return {"source": "test", "entity_classes": {e["id"]: "plain" for e in bp["entities"] if e["id"] not in known}}


def field(fid, kind="money", **more):
    return {"id": fid, "type": kind, "labels": {"ar": "حقل", "en": fid}, **more}


def made_of(fid, inputs, kind="money"):
    """`inputs` None: the plan says only that code sets it."""
    return field(fid, kind, readOnly=True, **({} if inputs is None else {"computed": {"function": "sample.made", "inputs": inputs}}))


def table(rid, target):
    return {"id": rid, "target": target, "cardinality": "many", "kind": "child_table", "labels": {"ar": "بنود", "en": rid}}


def with_silent_roles(bp, rng):
    """One role more that the chat may not act for, sometimes a second one, and sometimes a record that only they read."""
    names, silent = {e["id"]: [f["id"] for f in e["fields"]] for e in bp["entities"]}, copy.deepcopy(bp["roles"][-1])
    if rng.random() < .5:
        only = rng.choice(["e1", "e2", "e3", "e4"])
        for p in (p for r in bp["roles"] for p in r["permissions"] if p["entity"] == only):
            p["actions"] = ["create"]
    if rng.random() < .4:
        rng.choice(bp["roles"][1:])["canUseChatActions"] = False
    silent.update(id="auditor_ui", canUseChatActions=False, scope={"type": "company"}, permissions=[
        {"entity": e, "actions": rng.choice([["read"], ["create"]]), **({"hiddenFields": [rng.choice(names[e])]} if rng.random() < .3 else {})}
        for e in names if rng.random() < .7])
    bp["roles"].append(silent)
    return bp


def line_total(*of):
    return lambda before: [field("unit_price"), made_of("net", ["unit_price", "quantity"]), made_of("line_total", list(of))]


# What a line may hold beside its item and its quantity. Only `STATED` say what the line comes to.
LINES = {"price": line_total("unit_price", "quantity"), "price in steps": line_total("net"),
         "looped": lambda before: [field("unit_price"), made_of("line_total", ["unit_price", "quantity", "line_total"])],
         "no quantity": lambda before: [field("unit_price"), made_of("price_vat", ["unit_price"])],
         "deposit": lambda before: [field("deposit"), made_of("deposit_vat", ["deposit"])],
         "discount": lambda before: [field("discount_amount"), made_of("net_discount", ["discount_amount", "quantity"])],
         "fee": lambda before: [field("surcharge", "link", target=before[-1]), made_of("handling_fee", ["surcharge", "quantity"])],
         "a number": lambda before: [made_of("line_total", ["quantity"])]}

STATED = ["price", "price in steps"]


def random_plan(mini, rng, rings=True):
    """The minimal plan with six more entities, two of them for rows only, which hold lines as a plan may write them (`LINES`),
    and totals over them. Fields name each other, links and the rows; roles
    read, only create, or have no right at all. `rings`: any field may name any other, itself too, and a link may lead
    anywhere. Without: a field names only what stands before it, a link leads only to an entity before this one, and the
    plan mostly says what a value is made of, so chains get long."""
    bp = copy.deepcopy(mini)
    like, free, rows = copy.deepcopy(bp["entities"][0]), ["e1", "e2", "e3", "e4"], ["l1", "l2"]
    for e in free + rows:
        bp["entities"].append({**copy.deepcopy(like), "id": e, "components": [], "fields": []})
    entity = {e["id"]: e for e in bp["entities"]}
    order = ["item", "customer", "l1", "e1", "l2", "e2", "e3", "e4"]
    for at, e in enumerate(order):
        own = entity[e]["fields"]
        before = [x for x in order[:at] if x != "l2"] if not rings else [*free, "item", "customer", "l1"]
        own += [field("amount"), field("note", "string")]
        own += [field("to_one", "link", target=rng.choice(before[-3:] if not rings else before))] if before else []
        links = ["to_one", "to_one"] if before else []
        names = [f"m{i}" for i in range(rng.randint(2, 4))]
        for i, n in enumerate(names):
            pool = [*(names if rings else names[:i]), "amount", *(["note"] if rings else []), *links]
            said = [sorted(set(rng.choices(pool, k=rng.randint(1, 2)))) for _ in range(6)]
            own.append(made_of(n, rng.choice([None, [], *said] if rings or rng.random() < .05 else said),
                               rng.choice(["money", "string"])))
        if e in rows and rng.random() < .8:
            kinds = rng.sample(sorted(LINES if rings else {*LINES} - {"looped"}), 1) + rng.sample(STATED, rng.randint(0, 1))
            if rng.random() < .4:  # a line as in the trading plan: what is typed, and its price
                own[:], kinds = [f for f in own if not f.get("readOnly")], rng.sample(STATED, 1)
            own += [field("quantity", "decimal"), *(f for kind in dict.fromkeys(kinds) for f in LINES[kind](before))]
            own[:] = {f["id"]: f for f in own}.values()
        if e == "item" and rng.random() < .5:
            own.append(made_of("total_stock", rng.choice([None, ["note"], ["amount"]]), "decimal"))
        rng.shuffle(own)
        if e in free and rng.random() < .6:
            entity[e]["relations"] = [table("parts", rng.choice(["item", "l1"] if e == "e1" and not rings else [*rows, "item"]))]
            own += [field("discount_percent", "percent"), made_of("subtotal", ["discount_percent"]), made_of("vat", ["subtotal"])]
        if rng.random() < .15:
            rng.choice(own)["visibleToRoles"] = rng.sample([r["id"] for r in bp["roles"]], 1)
    for r in bp["roles"]:
        if rng.random() < .3:
            r["permissions"] = [p for p in r["permissions"] if p["entity"] != "item"]
        r["permissions"] += [{"entity": e, "actions": rng.choice([["read", "export"], ["read"], ["read", "create"], ["create"]])}
                             for e in [*free, *rows[:1]] if rng.random() < .8]
        for p in r["permissions"]:
            p.pop("hiddenFields", None)
            if rng.random() < .12 and p["entity"] in order:
                p["hiddenFields"] = [rng.choice(entity[p["entity"]]["fields"])["id"]]
    return bp
