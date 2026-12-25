"""The records of the practice company (WEB-062): every record type of an approved plan, with the rows of its sample month, in the
shape the record screens read (web/app/src/records/types.ts). The test month computes every amount and says what waits for a person,
so a record can't differ from the practice page. A type the month has no records of has no rows. Code only, like this package.

A name, a city and a `by` are {en, ar}; money is {value, currency}. Text of the plan and the month is plain text, never markup. Every
field comes along with the plan's own rights for each role: any use outside the demo must filter by role (`field_access`)."""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from ...datasets.loader import load_market
from . import approved_plan, closed
from .build import NOTICES, STAND_IN, checked_output, make_tools
from .month import (ID, INVOICES, MAX_TEXT, MONEY, ORDERS, PERCENT, QUANTITY, UNSEEN, _date, _names, _need, _number, check_month, minor_to_str,
                    run_month, to_minor)
from .progress import STATES, progress
from .stock import count_stock

AMOUNT = re.compile(r"[0-9]{1,16}(\.[0-9]{1,2})?")   # a digit more than a plan's largest limit: a credit limit covers the order just above it
MASTERS = {"customer": "customers", "supplier": "suppliers", "item": "items"}   # record type -> its list in the month
# The keys a record takes from the month as they stand, if the plan has the field. The rest of a record is worked out here.
TAKEN = {"customer": ("customer_code", "customer_type", "customer_group", "vat_number", "cr_number", "phone", "email", "city",
                      "payment_terms_days", "credit_limit", "disabled"),
         "supplier": ("supplier_code", "supplier_type", "vat_number", "phone", "email", "city", "payment_terms_days", "disabled"),
         "item": ("item_code", "item_group", "unit", "barcode", "cost_price", "selling_price", "vat_rate", "reorder_level", "disabled"),
         "sales_order": ("branch", "warehouse"), "purchase_order": ("warehouse",), "sales_invoice": ("branch", "due_date"),
         "purchase_invoice": ("supplier_invoice_number", "due_date"), "payment": ("method", "bank_reference"),
         "price_list": ("customer_group", "is_default"), "sales_quote": ("branch", "valid_until"), "credit_note": ("branch", "reason"),
         "stock_transfer": ("source_warehouse", "destination_warehouse")}
ASKED = (*ORDERS, *INVOICES, "payment")   # the types a person may be asked about
MOVED = {"delivery": ("delivery_note", "customer", "delivery_date"), "receipt": ("purchase_receipt", "supplier", "receipt_date")}
ORDER_OF = dict(zip(INVOICES, ORDERS))
VERBS = ("list", "get", "create", "update", "export")   # moving a record on belongs to the approvals, not to these screens
SAMPLE = {"en": "The sample month", "ar": "الشهر التجريبي"}
YOU = {"en": "You", "ar": "أنت"}   # who approves in the demo, whichever role of the plan is asked
DRAFT = {"id": "draft", "kind": "initial", "labels": {"en": "Draft", "ar": "مسودة"}}
WAITING = {"id": "waiting_for_person", "kind": "normal", "locksEditing": True, "labels": STATES["waiting"]}
RECORDED = {"id": "recorded", "kind": "final", "locksEditing": True, "labels": STATES["recorded"]}


def _keep(source: dict, *keys: str) -> dict:
    return {k: source[k] for k in keys if source.get(k) is not None}


def _fits(field: dict, value, where: str):
    """A value of the month, refused when it is not of the field's type."""
    kind = field["type"]
    if kind in ("money", "decimal", "percent"):
        _number(value, {"money": AMOUNT, "decimal": QUANTITY, "percent": PERCENT}[kind], where, zero=True)
    elif kind == "date":
        _date(value, where)
    elif kind in ("integer", "boolean"):
        _need(type(value) is (int if kind == "integer" else bool), where)
    elif kind == "select":
        _need(value in [o["value"] for o in field["options"]], where)
    else:
        _need(isinstance(value, str) and len(value) <= MAX_TEXT and not UNSEEN.search(value), where)
    return value


def _entity(e: dict) -> dict:
    """What the screens read of a record type."""
    fields = [{**_keep(f, "id", "type", "labels", "required", "readOnly", "target", "maxLength", "precision"),
               **({"computed": True} if f.get("computed") is not None else {}),
               **({"options": [_keep(o, "value", "labels") for o in f["options"]]} if f.get("options") else {})} for f in e["fields"]]
    return {**_keep(e, "id", "labels", "pluralLabels", "kind", "workflow"), "fields": fields,
            "relations": [_keep(r, "id", "target", "cardinality", "kind", "labels") for r in e.get("relations", [])]}


def _tool(t: dict) -> dict:
    return {**_keep(t, "name", "kind", "risk_class", "agent_creatable", "entity", "field_access"), "requires": {"roles": t["requires"]["roles"]}}


def _steps(plan: dict, tools: list, entity: dict) -> tuple:
    """(the steps of a type the month has documents of, the step of a document that waits, the step it goes to). The steps are the
    plan's own. A posting that waits gets one step more, and a type without steps gets three (two when no one is asked about it), so
    that its list can say it too."""
    own = next((w for w in plan["workflows"] if w["id"] == entity.get("workflow")), None)
    more = [WAITING] if entity["id"] in ASKED else []
    if own is None:
        entity["workflow"] = entity["id"] + "_practice"
        last = {**RECORDED, "kind": "normal"} if entity["id"] in INVOICES else RECORDED   # an invoice still has to be paid
        return {"id": entity["workflow"], "entity": entity["id"], "states": [DRAFT, *more, last]}, WAITING["id"], RECORDED["id"]
    kinds = {t["id"]: t["kind"] for x in tools if x["entity"] == entity["id"] for t in x.get("transitions", [])}
    first = next(s["id"] for s in own["states"] if s["kind"] == "initial")
    gate = next((t["from"] for t in own["transitions"] if t.get("approval") and entity["id"] in ORDERS), WAITING["id"])
    after = next((t["to"] for t in own["transitions"] if t["from"] == first and t["to"] != gate and kinds.get(t["id"]) == "advance"), first)
    states = [_keep(s, "id", "kind", "locksEditing", "labels") for s in own["states"]] + (more if gate == WAITING["id"] else [])
    return {"id": own["id"], "entity": entity["id"], "states": states}, gate, after


def company_records(blueprint: dict, month: dict, released=(), *, approved_digest: str) -> dict:
    """`month` is a sample month, `released` the ids the owner approved so far and `approved_digest` the digest of the plan the
    owner approved, as for `release`. Raises PracticeError."""
    with closed():
        return _records(*approved_plan(blueprint, approved_digest), month, list(released))


def _records(plan: dict, digest: str, month: dict, released: list) -> dict:
    tools = make_tools(plan)
    sample = check_month(month, plan)
    month = sample.month   # from here on only the copy that was checked
    _, held, released = run_month(plan, sample, tools, digest, released)
    waits = {h["id"]: _keep(h, "reason", "approvers") for h in held}
    market = load_market(plan["company"]["country"])
    cities = {r["code"]: {"en": r["city_en"], "ar": r["city_ar"]} for r in market["customers"] + market["suppliers"]}
    stock = count_stock(month, sample, set(waits), tools)
    went = progress(plan, sample, month, waits, released, stock)
    entities = {e["id"]: _entity(e) for e in plan["entities"]}
    rows = {i: [] for i, e in entities.items() if e["kind"] != "child"}
    flows = {w["id"]: {"id": w["id"], "entity": w["entity"], "states": [_keep(s, "id", "kind", "locksEditing", "labels") for s in w["states"]]}
             for w in plan["workflows"]}
    arrives = {m["order"]: m["date"] for m, counts in stock.moves if m["kind"] == "delivery" and counts} if stock else {}   # a draft moved nothing yet
    beside = month.get("records") or {}   # what enters no books: price lists, quotes, a credit note, a stock transfer
    lists = _names(beside.get("price_list", []), "price lists")
    rates = {p["id"]: {r["item"]: r["rate"] for r in p["lines"]} for p in beside.get("price_list", []) if p.get("is_default")}
    quoted = {q["order"]: q["id"] for q in beside.get("sales_quote", [])}

    def minor(units: int) -> dict:
        return {"value": minor_to_str(units, sample.currency), "currency": sample.currency}

    def money(amount) -> dict:
        return minor(to_minor(Decimal(amount), sample.currency))

    def fitting(kind: str, ident: str, values: dict) -> dict:
        """The values whose field the plan has."""
        return {"id": ident, **{f["id"]: values[f["id"]] for f in entities[kind]["fields"] if values.get(f["id"]) is not None}}

    def taken(kind: str, source: dict) -> dict:
        """What the month itself says of a record (TAKEN)."""
        said = {f["id"]: (f["type"], _fits(f, source[f["id"]], f"{kind} {source['id']} {f['id']}")) for f in entities[kind]["fields"]
                if f["id"] in TAKEN[kind] and source.get(f["id"]) is not None}
        return {k: money(v) if t == "money" else v for k, (t, v) in said.items()}

    def listed(lines: list):
        """The default price list, when it has the price of every line."""
        return next((i for i, known in rates.items() if all(known.get(n["item"]) == n["unit_price"] for n in lines)), None)

    def amounts(doc: dict) -> dict:
        return {"subtotal": minor(doc["total"] - doc["vat"]), "vat_amount": minor(doc["vat"]), "total_amount": minor(doc["total"])}

    def priced(lines: list, price: str = "unit_price") -> list:
        return [{"item": n["item"], "quantity": n["quantity"], price: money(n["unit_price"]),
                 "line_total": money(Decimal(n["quantity"]) * Decimal(n["unit_price"]))} for n in lines]

    def steps(kind: str, passed=()) -> tuple:
        """(the steps of a type, the one after its entry, state of progress.py -> its step here). `passed` are the states its documents
        pass: they have their words from there, and a step where the plan has none."""
        flow, waiting, after = _steps(plan, tools["tools"], entities[kind])
        at = {"waiting": waiting, **({"submitted": after} if kind not in ORDERS and after != RECORDED["id"] else {})}
        words = {at.get(s, s): labels for s, labels in STATES.items() if s in passed}
        own = [{**s, "labels": words.pop(s["id"], s["labels"])} for s in flow["states"]]
        place = next((n for n, s in enumerate(own, 1) if s["id"] == (waiting if kind in ORDERS else after)), len(own))
        own[place:place] = [{"id": i, "kind": "final" if i in ("invoiced", "paid") else "normal", "locksEditing": True, "labels": w} for i, w in words.items()]
        flows[flow["id"]] = {**flow, "states": [{**s, "waits": s["id"] == waiting} for s in own]}   # for the colour of its word
        return flow, after, at

    def lines_of(kind: str):
        return next((r for r in entities[kind]["relations"] if r["kind"] == "child_table"), None)

    for kind, source in MASTERS.items():
        for r in month[source] if kind in rows else []:
            values, both = taken(kind, r), cities.get(r["id"], {})
            if values.get("city") in both.values():
                values["city"] = both
            values[f"{kind}_name"] = _keep(r["name"], "en", "ar")
            if stock and kind == "item":
                values["total_stock"] = str(stock.totals[r["id"]])
            rows[kind].append(fitting(kind, r["id"], values))   # no history, as for the records of `unasked`

    for kind in (*ORDERS, *INVOICES, "payment"):
        if kind not in rows:
            continue
        *_, at = steps(kind, {s.state for d in month["documents"].get(kind, []) for s in went[d["id"]]})
        table = lines_of(kind)
        price = "unit_cost" if table and any(f["id"] == "unit_cost" for f in entities[table["target"]]["fields"]) else "unit_price"
        for d in month["documents"].get(kind, []):
            doc, day, where = sample.docs[d["id"]], d["date"], f"{kind} {d['id']}"
            party = "supplier" if doc["kind"] in ("purchase_order", "purchase_invoice", "payment_out") else "customer"
            values = {**taken(kind, d), party: d["party"], "order_date": day, "invoice_date": day, "posting_date": day,
                      "delivery_date": arrives.get(d["id"])}
            if kind == "payment":
                values.update({"payment_type": "receive" if party == "customer" else "pay", "amount": minor(doc["total"]),
                               sample.docs[doc["against"]]["kind"]: doc["against"]})
            else:
                values.update(amounts(doc), discount_percent=d.get("discount_percent", "0"))
            if kind == "sales_order":
                values.update(sales_quote=quoted.get(d["id"]), price_list=listed(d["lines"]))
            if kind in INVOICES:
                if d.get("against") is not None and ORDER_OF[kind] in rows:   # a plan without that order has nothing to link to
                    order = sample.docs.get(d["against"], {})
                    _need((order.get("kind"), order.get("party")) == (ORDER_OF[kind], d["party"]), where + " against")
                    values[ORDER_OF[kind]] = d["against"]
                if d.get("due_date") is not None:
                    values["payment_terms_days"] = (_date(d["due_date"], where + " due_date") - date.fromisoformat(day)).days
                if d["id"] not in waits:   # nothing is paid or owed on an invoice that is not posted yet
                    paid = sum(p["total"] for i, p in sample.docs.items() if p["against"] == d["id"] and i not in waits)
                    values.update(paid_amount=minor(paid), outstanding_amount=minor(doc["total"] - paid))
            row = fitting(kind, d["id"], values)
            if table and d["lines"]:
                row[table["id"]] = priced(d["lines"], price)
            row["history"] = [{"at": s.day, "by": YOU if s.by_visitor else SAMPLE, "event": "state", "to": at.get(s.state, s.state), **({"approved": s.approved} if s.approved else {})}
                              for s in reversed(went[d["id"]])] + [{"at": day, "by": SAMPLE, "event": "created"}]   # latest first
            row["state"] = row["history"][0]["to"]
            if d["id"] in waits:
                row["waiting"] = waits[d["id"]]
            rows[kind].append(row)

    def unasked(kind: str, ident: str, values: dict, lines: list, done=None) -> None:
        """A record no one is asked about: it is recorded, or still a draft (`done`), or of a type without steps. It has no history: its
        own fields say its day, and the answer is stored whole, with a limit on its size."""
        table, state = lines_of(kind), {}
        if done is not None:
            flow, after, _ = steps(kind)
            state = {"state": after if done else next(s["id"] for s in flow["states"] if s["kind"] == "initial")}
        rows[kind].append({**fitting(kind, ident, values), **({table["id"]: lines} if table else {}), **state})

    for move, counts in stock.moves if stock else []:
        kind, party, day = MOVED[move["kind"]]
        if kind in rows and move["order"]:   # a draft while its order waits
            unasked(kind, move["id"], {**move, sample.docs[move["order"]]["kind"]: move["order"], day: move["date"],
                                       party: sample.docs[move["invoice"]]["party"]}, move["lines"], counts)

    known = {i["id"] for i in month["items"]}
    for p in beside.get("price_list", []):
        _need(all(r["item"] in known for r in p["lines"]), "price lists")
        unasked("price_list", p["id"], {**taken("price_list", p), "price_list_name": lists[p["id"]]},
                [{"item": r["item"], "rate": money(_number(r["rate"], MONEY, "price lists"))} for r in p["lines"]])

    papers = beside.get("sales_quote", []) + beside.get("credit_note", [])   # worked out and checked like the month's own invoices
    docs = check_month({**month, "documents": {"sales_invoice": papers}}, plan).docs if papers else {}
    for kind, day, link, target, done in (("sales_quote", "quote_date", "order", "sales_order", None),
                                          ("credit_note", "credit_date", "against", "sales_invoice", False)):
        for d in beside.get(kind, []):
            to = sample.docs.get(d[link], {})
            _need((to.get("kind"), to.get("party")) == (target, d["party"]), f"{kind} {d['id']} {link}")
            unasked(kind, d["id"], {**taken(kind, d), "customer": d["party"], day: d["date"], target: d[link],
                                    "price_list": listed(d["lines"]), **amounts(docs[d["id"]])}, priced(d["lines"]), done)

    for d in beside.get("stock_transfer", []):
        _need(isinstance(d["id"], str) and ID.fullmatch(d["id"]) and d["source_warehouse"] != d["destination_warehouse"]
              and all(n["item"] in known for n in d["lines"]), "stock transfer")
        _date(d["date"], "stock transfer")
        unasked("stock_transfer", d["id"], {**taken("stock_transfer", d), "transfer_date": d["date"]},
                [{"item": n["item"], "quantity": _number(n["quantity"], QUANTITY, "stock transfer")} for n in d["lines"]], False)

    return checked_output({**STAND_IN, "notices": {"company": NOTICES["company"]}, "planDigest": digest, "period": list(sample.period),
                           "currency": sample.currency, "entities": list(entities.values()), "workflows": list(flows.values()),
                           "roles": [_keep(r, "id", "labels") for r in plan["roles"]],
                           "tools": [_tool(t) for t in tools["tools"] if t["entity"] in rows and t["name"].split(".")[-1] in VERBS], "rows": rows})
