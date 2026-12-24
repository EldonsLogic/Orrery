"""The stock of an approved plan's sample month (WEB-062): made-up opening quantities for the plan's own warehouses, and what the
month's documents move. Pure, like plan_month: no clock, no chance. The month's documents are only read."""
from __future__ import annotations

KEEPS_STOCK = {"stock_transfer", "delivery_note", "purchase_receipt"}   # with any of them the plan keeps stock
HAVE_WAREHOUSE = ("sales_order", "delivery_note", "purchase_order", "purchase_receipt")
FULL = 2   # so many warehouses open with every item; a later one only with the items its documents name


def _warehouses(entities: dict) -> dict:
    """id -> both names, in the plan's order, as the plan's documents offer them."""
    options = [o for kind in HAVE_WAREHOUSE for o in entities.get(kind, {}).get("warehouse", {}).get("options", [])]
    return {o["value"]: {"ar": o["labels"]["ar"], "en": o["labels"]["en"]} for o in options}


def sample_stock(entities: dict, market: dict, documents: dict):
    """`entities` is {record type: {field: definition}} of the plan. None when the plan keeps no stock by warehouse.

    A delivery belongs to a sales invoice and leaves the warehouse of its order. A receipt belongs to a supplier invoice and has
    its id; the warehouses take turns. Whether a move counts is for the reader of the month to say."""
    names = _warehouses(entities)
    if "item" not in entities or not KEEPS_STOCK & set(entities) or not names:
        return None
    places = list(names)
    note = {i["id"]: i["delivery_note"] for i in market["sales_invoices"]}
    orders = {o["id"]: o for o in documents["sales_order"]}
    moves = []
    for n, invoice in enumerate(documents["sales_invoice"]):
        order = orders.get(invoice["against"], {})
        moves.append({"id": note[invoice["id"]], "kind": "delivery", "date": invoice["date"],   # the dataset delivers and bills on one day
                      "warehouse": order.get("warehouse", places[n % len(places)]), **({"order": order["id"]} if order else {}),
                      "invoice": invoice["id"], "lines": _quantities(invoice)})
    for n, bill in enumerate(documents["purchase_invoice"]):
        moves.append({"id": bill["id"], "kind": "receipt", "date": bill["date"], "warehouse": places[n % len(places)],
                      "invoice": bill["id"], "lines": _quantities(bill)})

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
