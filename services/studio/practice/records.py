"""The records of the practice company (WEB-062): every record type of an approved plan, with the rows of its sample month, in the
shape the record screens read (web/app/src/records/types.ts). The test month computes every amount and says what waits for a person,
so a record can't differ from the practice page. A type the month has no records of has no rows. Code only, like this package.

A name, a city and a `by` are {en, ar}; money is {value, currency}. The plan's own rights come along for every role."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from ...datasets.loader import load_market
from .build import NOTICES, STAND_IN, PracticeError, check_plan, checked_output, make_tools
from .month import INVOICES, ORDERS, check_month, minor_to_str, run_month, to_minor
from .stock import count_stock

MASTERS = {"customer": "customers", "supplier": "suppliers", "item": "items"}   # record type -> its list in the month
VERBS = ("list", "get", "create", "update", "export")   # moving a record on belongs to the approvals, not to these screens
SAMPLE = {"en": "The sample month", "ar": "الشهر التجريبي"}
YOU = {"en": "You", "ar": "أنت"}   # who approves in the demo, whichever role of the plan is asked
PAID = "paid"   # the product's step of an invoice nothing is owed on; a type without that step stays as it was entered
DRAFT = {"id": "draft", "kind": "initial", "labels": {"en": "Draft", "ar": "مسودة"}}
WAITING = {"id": "waiting_for_person", "kind": "normal", "locksEditing": True, "labels": {"en": "Waiting for a person", "ar": "بانتظار قرار شخص"}}
RECORDED = {"id": "recorded", "kind": "final", "locksEditing": True, "labels": {"en": "Recorded", "ar": "مسجّلة"}}


def _keep(source: dict, *keys: str) -> dict:
    return {k: source[k] for k in keys if source.get(k) is not None}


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
    plan's own. A posting that waits gets one step more, and a type without steps gets three, so that its list can say it too."""
    own = next((w for w in plan["workflows"] if w["id"] == entity.get("workflow")), None)
    if own is None:
        entity["workflow"] = entity["id"] + "_practice"
        return {"id": entity["workflow"], "entity": entity["id"], "states": [DRAFT, WAITING, RECORDED]}, WAITING["id"], RECORDED["id"]
    kinds = {t["id"]: t["kind"] for x in tools if x["entity"] == entity["id"] for t in x.get("transitions", [])}
    first = next(s["id"] for s in own["states"] if s["kind"] == "initial")
    gate = next((t["from"] for t in own["transitions"] if t.get("approval") and entity["id"] in ORDERS), WAITING["id"])
    after = next((t["to"] for t in own["transitions"] if t["from"] == first and t["to"] != gate and kinds.get(t["id"]) == "advance"), first)
    states = [_keep(s, "id", "kind", "locksEditing", "labels") for s in own["states"]] + ([WAITING] if gate == WAITING["id"] else [])
    return {"id": own["id"], "entity": entity["id"], "states": states}, gate, after


def company_records(blueprint: dict, month: dict, released=(), *, approved_digest: str) -> dict:
    """`month` is a sample month, `released` the ids the owner approved so far and `approved_digest` the digest of the plan the
    owner approved, as for `release`. Raises PracticeError."""
    plan, digest = check_plan(blueprint)
    if digest != approved_digest:
        raise PracticeError("PRACTICE-PLAN", "plan: not the approved one")
    tools = make_tools(plan)
    sample = check_month(month, plan)
    _, held, released = run_month(plan, sample, tools, digest, released)
    waits = {h["id"]: _keep(h, "reason", "approvers") for h in held}
    market = load_market(plan["company"]["country"])
    cities = {r["code"]: {"en": r["city_en"], "ar": r["city_ar"]} for r in market["customers"] + market["suppliers"]}
    stock = count_stock(month, sample, set(waits), tools)
    entities = {e["id"]: _entity(e) for e in plan["entities"]}
    rows = {i: [] for i, e in entities.items() if e["kind"] != "child"}
    flows = {w["id"]: {"id": w["id"], "entity": w["entity"], "states": [_keep(s, "id", "kind", "locksEditing", "labels") for s in w["states"]]}
             for w in plan["workflows"]}
    opened = {"at": sample.period[0], "by": SAMPLE, "event": "created"}
    arrives = {m["order"]: m["date"] for m, _ in stock.moves if m["kind"] == "delivery" and "order" in m} if stock else {}

    def minor(units: int) -> dict:
        return {"value": minor_to_str(units, sample.currency), "currency": sample.currency}

    def money(amount) -> dict:
        return minor(to_minor(Decimal(amount), sample.currency))

    def fitting(kind: str, ident: str, values: dict) -> dict:
        """The values whose field the plan has."""
        return {"id": ident, **{f["id"]: values[f["id"]] for f in entities[kind]["fields"] if values.get(f["id"]) is not None}}

    def steps(kind: str) -> tuple:
        flow, waiting, after = _steps(plan, tools["tools"], entities[kind])
        flows[flow["id"]] = {**flow, "states": [{**s, "waits": s["id"] == waiting} for s in flow["states"]]}   # for the colour of its word
        return flow, waiting, after

    def lines_of(kind: str):
        return next((r for r in entities[kind]["relations"] if r["kind"] == "child_table"), None)

    for kind, source in MASTERS.items():
        for r in month[source] if kind in rows else []:
            amounts = {f["id"]: money(r[f["id"]]) for f in entities[kind]["fields"] if f["type"] == "money" and f["id"] in r}
            both = cities.get(r["id"], {})
            city = both if r.get("city") in both.values() else r.get("city")
            pieces = str(stock.totals[r["id"]]) if stock and kind == "item" else None
            rows[kind].append({**fitting(kind, r["id"], {**r, **amounts, f"{kind}_name": r["name"], "city": city, "total_stock": pieces}),
                               "history": [opened]})

    for kind in (*ORDERS, *INVOICES, "payment"):
        if kind not in rows:
            continue
        flow, waiting, after = steps(kind)
        table = lines_of(kind)
        price = "unit_cost" if table and any(f["id"] == "unit_cost" for f in entities[table["target"]]["fields"]) else "unit_price"
        for d in month["documents"].get(kind, []):
            doc, day = sample.docs[d["id"]], d["date"]
            party = "supplier" if doc["kind"] in ("purchase_order", "purchase_invoice", "payment_out") else "customer"
            values = {**d, party: d["party"], "order_date": day, "invoice_date": day, "posting_date": day, "delivery_date": arrives.get(d["id"])}
            if kind == "payment":
                values.update({"amount": minor(doc["total"]), sample.docs[doc["against"]]["kind"]: doc["against"]})
            else:
                values.update(subtotal=minor(doc["total"] - doc["vat"]), vat_amount=minor(doc["vat"]), total_amount=minor(doc["total"]),
                              discount_percent=d.get("discount_percent", "0"), sales_order=d.get("against"))
            settled = []
            if kind in INVOICES:
                if d.get("due_date"):
                    values["payment_terms_days"] = (date.fromisoformat(d["due_date"]) - date.fromisoformat(day)).days
                if d["id"] not in waits:   # nothing is paid or owed on an invoice that is not posted yet
                    paying = [(p["date"], i) for i, p in sample.docs.items() if p["against"] == d["id"] and i not in waits]
                    paid = sum(sample.docs[i]["total"] for _, i in paying)
                    values.update(paid_amount=minor(paid), outstanding_amount=minor(doc["total"] - paid))
                    if paying and paid == doc["total"] and PAID in [s["id"] for s in flow["states"]]:
                        last_day, last = max(paying)
                        settled = [{"at": last_day, "by": YOU if last in released else SAMPLE, "event": "state", "to": PAID}]
            row = fitting(kind, d["id"], values)
            if table and d["lines"]:
                row[table["id"]] = [{"item": n["item"], "quantity": n["quantity"], price: money(n["unit_price"]),
                                     "line_total": money(Decimal(n["quantity"]) * Decimal(n["unit_price"]))} for n in d["lines"]]
            held_first = d["id"] in waits or d["id"] in released
            row["state"] = waiting if d["id"] in waits else PAID if settled else after
            row["history"] = [*settled, *([{"at": day, "by": YOU, "event": "state", "to": after}] if d["id"] in released else []),   # latest first
                              {"at": day, "by": SAMPLE, "event": "state", "to": waiting if held_first else after},
                              {"at": day, "by": SAMPLE, "event": "created"}]
            if d["id"] in waits:
                row["waiting"] = waits[d["id"]]
            rows[kind].append(row)

    def unasked(kind: str, ident: str, day: str, values: dict, lines: list, done: bool) -> None:
        """A record no one is asked about: it is recorded, or still a draft."""
        (flow, _, after), table = steps(kind), lines_of(kind)
        rows[kind].append({**fitting(kind, ident, values), **({table["id"]: lines} if table else {}),
                           "state": after if done else next(s["id"] for s in flow["states"] if s["kind"] == "initial"),
                           "history": [{"at": day, "by": SAMPLE, "event": "created"}]})

    for move, counts in stock.moves if stock else []:
        if move["kind"] == "delivery" and "delivery_note" in rows:   # a draft while its order waits
            unasked("delivery_note", move["id"], move["date"], {**move, "sales_order": move.get("order"), "delivery_date": move["date"],
                                                                "customer": sample.docs[move["invoice"]]["party"]}, move["lines"], counts)

    return checked_output({**STAND_IN, "notices": {"company": NOTICES["company"]}, "planDigest": digest, "period": list(sample.period),
                           "currency": sample.currency, "entities": list(entities.values()), "workflows": list(flows.values()),
                           "roles": [_keep(r, "id", "labels") for r in plan["roles"]],
                           "tools": [_tool(t) for t in tools["tools"] if t["entity"] in rows and t["name"].split(".")[-1] in VERBS], "rows": rows})
