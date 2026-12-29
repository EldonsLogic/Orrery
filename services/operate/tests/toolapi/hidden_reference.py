"""ADR-0153 items 6, 11 and 14 a second time, slowly: read from the Blueprint, field by field, again and again until nothing
changes. It shares no code with `toolapi/made_of.py` and looks at no generated tool. Also: random plans to compare them on."""
import copy

NUMBERS = ("money", "decimal", "percent", "integer")
ITEM_NUMBERS = ("vat_rate", "reorder_level", "total_stock")
PRICE_WORDS = {"cost", "buy", "buying", "purchase", "valuation", "landed", "margin", "markup", "price", "supplier", "vendor"}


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

    def origins(self, place):
        """One step back: the places this value is made of, as far as the plan says."""
        e, at, part, f = place
        out = [(r, "", r, f) for r in (part, *self.links(part)) if at and r in self.records and f in self.fields[r]]
        if self.made(place):
            out += [(e, at, part, i) for i in self.inputs(place)]
            linked = {self.fields[part][i].get("target") for i in self.inputs(place)}
            linked |= set() if at or self.fields[part][f]["type"] in ("date", "datetime") else self.beyond(e)
            out += [p for p in self.places if p[0] in linked or p[0] == e and p[1] and not at]
        return out

    def links(self, e):
        return {f["target"] for f in self.fields[e].values() if f["type"] == "link"}

    def beyond(self, e):
        """The records that rows of this one link to, where the rows do not say what a line comes to."""
        return set().union(*(self.links(rows) for rows in self.tables[e].values() if not self.amounts(rows)), set())

    def amounts(self, rows):
        """Is some money in these rows made of money that is typed there, or of a link, in as many steps as they have fields?"""
        fields = self.fields[rows]
        told = {f for f, x in fields.items() if x["type"] == "link" or x["type"] == "money" and not self.made((rows, "", rows, f))}
        for _ in fields:
            told |= {f for f in fields if set(self.inputs((rows, "", rows, f))) & told}
        return any(fields[f]["type"] == "money" and self.inputs((rows, "", rows, f)) for f in told)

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
        """({record: names}, rounds). `narrow`: does this person get items without what the company pays?"""
        dark = {p for p in self.places if self.unexplained(p)}
        closed = {e for e in self.entity if not any(self.opens(r, e) for r in held) and any(self.rule_on(r, e) for r in self.role)}
        elsewhere = any(self.unread(r) for r in held)
        gone, rounds = {p for p in self.places if any(self.ruled(r, p) for r in held)}, 0
        for with_paid in (False, True) if narrow else (False,):
            if with_paid:
                gone |= {p for p in self.places if self.paid(p)}
            else:
                anything = elsewhere
            while True:
                new = {p for p in self.places if p not in gone and self.falls(p, gone, closed, dark, anything)}
                gone |= new
                now = anything or not with_paid and bool(gone)
                if not new and now == anything:
                    break
                anything, rounds = now, rounds + bool(new)
        return {e: {at + f for r, at, _, f in gone if r == e} for e in self.records}, rounds

    def falls(self, place, gone, closed, dark, anything):
        e, at, part, f = place
        if at and any((r, "", r, f) in gone for r in (part, *self.links(part))):
            return True
        if not self.made(place):
            return False
        beside = any(p[0] == e for p in gone)  # something in the same record is hidden
        for i in self.inputs(place):
            to = self.fields[part][i].get("target")
            if (e, at, part, i) in gone or to in closed or to and any(p[0] == to for p in gone):
                return True
            if to and to not in self.records and (anything or beside):  # nobody reads that record: what it holds is not known
                return True
        if part == "item" and f in ITEM_NUMBERS:
            return False
        for to in set() if at or self.fields[part][f]["type"] in ("date", "datetime") else self.beyond(e):
            if any(p[0] == to for p in gone) or to not in self.records and (anything or beside):
                return True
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


def random_plan(mini, rng, rings=True):
    """The minimal plan with six more entities, two of them for rows only. Fields name each other, links and the rows; roles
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
        if e == "item" and rng.random() < .5:
            own.append(made_of("total_stock", rng.choice([None, ["note"], ["amount"]]), "decimal"))
        rng.shuffle(own)
        if e in free and rng.random() < .6:
            entity[e]["relations"] = [table("parts", rng.choice(["item", "l1"] if e == "e1" and not rings else [*rows, "item"]))]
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
