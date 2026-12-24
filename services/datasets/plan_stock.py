"""The stock of an approved plan's sample month (WEB-062): made-up opening quantities for the plan's own warehouses, and what the
month's documents move. And the records beside the month's documents: the purchase orders behind the supplier invoices, price lists,
quotes that became orders, a credit note and a stock transfer. Pure, like plan_month: no clock, no chance."""
from __future__ import annotations

from collections import Counter

KEEPS_STOCK = {"stock_transfer", "delivery_note", "purchase_receipt"}   # with any of them the plan keeps stock
HAVE_WAREHOUSE = ("sales_order", "delivery_note", "purchase_order", "purchase_receipt")
ORDERED_ON = ("2026-10-01", "2026-10-08", "2026-10-15")   # each before its supplier invoice (plan_month.BILLS)
QUOTES = (("QT-0001", "SO-0003", "2026-10-05", "2026-10-19"), ("QT-0002", "SO-0005", "2026-10-07", "2026-10-21"))   # its order, day, valid until
TRANSFER = ("ST-0001", "2026-10-28", "ITEM-003", "10")
MANY = 10   # a plan with more branches gets the default price list only: its answer is large already
STEPS = (100, 50, 10, 5)   # of a reorder level
FULL = 2   # so many warehouses open with every item; a later one only with the items its documents name


def _warehouses(entities: dict) -> dict:
    """id -> both names, in the plan's order, as the plan's documents offer them."""
    options = [o for kind in HAVE_WAREHOUSE for o in entities.get(kind, {}).get("warehouse", {}).get("options", [])]
    return {o["value"]: {"ar": o["labels"]["ar"], "en": o["labels"]["en"]} for o in options}


def sample_stock(entities: dict, market: dict, documents: dict):
    """`entities` is {record type: {field: definition}} of the plan. None when the plan keeps no stock by warehouse.

    A delivery belongs to a sales invoice and leaves the warehouse of its order; a receipt belongs to a supplier invoice in the same
    way. Without an order the warehouses take turns. Whether a move counts is for the reader of the month to say."""
    names = _warehouses(entities)
    if "item" not in entities or not KEEPS_STOCK & set(entities) or not names:
        return None
    places = list(names)
    note = {i["id"]: i["delivery_note"] for i in market["sales_invoices"]}
    orders = {o["id"]: o for o in (*documents["sales_order"], *documents["purchase_order"])}
    moves = []
    for kind, invoices in (("delivery", documents["sales_invoice"]), ("receipt", documents["purchase_invoice"])):
        for n, invoice in enumerate(invoices):   # the dataset delivers and bills on one day
            order = orders.get(invoice.get("against"), {})
            moves.append({"id": note[invoice["id"]] if kind == "delivery" else f"GR-{n + 1:04d}", "kind": kind, "date": invoice["date"],
                          "warehouse": order.get("warehouse", places[n % len(places)]), **({"order": order["id"]} if order else {}),
                          "invoice": invoice["id"], "lines": _quantities(invoice)})

    named = {(doc["warehouse"], line["item"]) for doc in (*documents["sales_order"], *documents["purchase_order"], *moves)
             if "warehouse" in doc for line in doc["lines"]}
    lists = [{r["item"]: r["quantity"] for r in market["opening_stock"] if r["warehouse"] == w["code"]} for w in market["warehouses"]]
    opening = []
    for n, place in enumerate(places):   # the dataset's lists in turn; an item one list lacks takes the quantity of the other
        quantities = {**lists[(n + 1) % len(lists)], **lists[n % len(lists)]}
        opening += [{"warehouse": place, "item": i["code"], "quantity": str(quantities[i["code"]])}
                    for i in market["items"] if n < FULL or (place, i["code"]) in named]
    return {"made_up": True, "warehouses": [{"id": i, "name": name} for i, name in names.items()], "opening": opening, "moves": moves}


def _quantities(document: dict) -> list:
    return [{"item": line["item"], "quantity": line["quantity"]} for line in document["lines"]]


def _round_above(left: int, room: int) -> int:
    """The round number just above `left`, by the largest step that fits its size and stays below `left + room`. Without one, `left`."""
    for step in STEPS:
        level = (left // step + 1) * step
        if (left >= 10 * step or step == STEPS[-1]) and level < left + room:
            return level
    return left


def reorder_levels(month, limits: list, documents: dict, stock: dict) -> None:
    """A company orders an item when it is down to its reorder level. So the items of a purchase order that waits for a person get as their
    level the round number just above what is left of them while it waits: the opening stock, less the sales orders and plus the purchase
    orders nobody has to decide on. It stays below what is left once such an order is approved, also with every sales order, so that the item
    is low until then and not after. An item of which more is promised than that is low at any level and keeps its own, as the others do."""
    def waits(kind: str, order: dict) -> bool:
        total = month.total(order["lines"])
        return "discount_percent" in order or any(total > limit or op == "gte" and total == limit for of, op, limit in limits if of == kind)

    left, brings, takes = Counter(), {}, Counter()   # brings: the least that one order that waits brings; takes: all sales orders that wait
    for row in stock["opening"]:
        left[row["item"]] += int(row["quantity"])
    for kind, sign in (("sales_order", -1), ("purchase_order", 1)):
        for order in documents[kind]:
            if not waits(kind, order):
                for line in order["lines"]:
                    left[line["item"]] += sign * int(line["quantity"])
                continue
            pieces = Counter()
            for line in order["lines"]:
                pieces[line["item"]] += int(line["quantity"])
            if kind == "sales_order":
                takes += pieces
            else:
                brings.update({i: min(n, brings.get(i, n)) for i, n in pieces.items()})
    for item in month.items:
        ident = item["id"]
        if ident in brings and "reorder_level" in item and left[ident] >= 0:
            room = brings[ident] - takes[ident]   # none where the sales orders that wait take more than the order brings: they do not count then
            item["reorder_level"] = str(_round_above(left[ident], room if room > 0 else brings[ident]))


def order_bills(month, bills: list, orders: list) -> None:
    """One made-up purchase order behind each supplier invoice, after the orders there are. The invoice names it."""
    if "purchase_order" in month.entities:
        for n, (bill, day) in enumerate(zip(bills, ORDERED_ON)):
            bill["against"] = f"PO-{len(orders) + 1:04d}"
            orders.append(month.document("purchase_order", bill["against"], day, bill["party"],
                                         [(ln["item"], ln["quantity"]) for ln in bill["lines"]], n, made_up=True))


def sample_records(month, market: dict, documents: dict) -> dict:
    """Records that enter no books and move no goods, by record type, each marked as made up. Only the types the plan has."""
    fields, orders = month.entities, {o["id"]: (n, o) for n, o in enumerate(documents["sales_order"])}
    branches = fields.get("sales_order", {}).get("branch", {}).get("options", [])
    out = {"price_list": [{"id": p["code"], "name": {"ar": p["name_ar"], "en": p["name_en"]}, "customer_group": p["customer_groups"][0],
                           "is_default": p["is_default"], "lines": [{"item": i, "rate": rate} for i, rate in p["rates"].items()]}
                          for p in market["price_lists"] if p["is_default"] or len(branches) <= MANY]}

    def document(kind: str, ident: str, day: str, party: str, lines: list, n: int, **more) -> dict:
        """With the quantities and the prices of these lines, not the month's own prices."""
        made = month.document(kind, ident, day, party, [(ln["item"], ln["quantity"]) for ln in lines], n, **more)
        return {**made, "lines": [{**new, "unit_price": ln["unit_price"]} for new, ln in zip(made["lines"], lines)]}

    out["sales_quote"] = [document("sales_quote", quote, day, orders[order][1]["party"], orders[order][1]["lines"], orders[order][0],
                                   valid_until=until, order=order) for quote, order, day, until in QUOTES if order in orders]
    bills = {i["id"]: n for n, i in enumerate(documents["sales_invoice"])}
    out["credit_note"] = [document("credit_note", c["id"], c["credit_date"], c["customer"], c["lines"], bills[c["sales_invoice"]],
                                   against=c["sales_invoice"], reason=c["reason"]) for c in market["credit_notes"] if c["sales_invoice"] in bills]
    places = [o["value"] for o in fields.get("stock_transfer", {}).get("source_warehouse", {}).get("options", [])]
    ident, day, item, quantity = TRANSFER
    out["stock_transfer"] = [{"id": ident, "date": day, "source_warehouse": places[0], "destination_warehouse": places[1],
                              "lines": [{"item": item, "quantity": quantity}]}] if len(places) > 1 else []
    return {kind: [{**r, "made_up": True} for r in found] for kind, found in out.items() if found and kind in fields}
