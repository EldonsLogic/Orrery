"""The stock of the practice company (WEB-062): the month's opening quantities, less what is delivered, plus what is received.

Goods move without a person where the plan's own tool list lets the tool run; then a move waits only while its order waits. Without
such a tool they move once a person has approved the invoice. Whole numbers and minor units only; below zero is an error."""
from __future__ import annotations

import re
from collections import Counter
from decimal import Decimal
from types import SimpleNamespace

from .build import AUTO_RUN
from .month import ID, INVOICES, MONEY, ORDERS, QUANTITY, _date, _names, _need, _number, _vat, to_minor

WHOLE = re.compile(r"[0-9]{1,15}")   # as long as the largest amount a plan may hold: an order just below that limit has such quantities
TOOL = {"delivery": "delivery_note.submit", "receipt": "purchase_receipt.submit"}
OF = dict(zip(TOOL, zip(ORDERS, INVOICES)))   # kind of move -> the kinds of the order and the invoice it belongs to


def count_stock(month: dict, sample, waiting, tools: dict):
    """`sample` is the checked month (month.check_month), `waiting` the ids that wait for a person. None when the month keeps no
    stock, or a namespace:
    places, items   id -> names, id -> the month's record
    on_hand         (place, item) -> pieces
    to_deliver      the same for the orders that do not wait, less their deliveries; None when the plan's orders name no warehouse
    totals          item -> pieces in all places
    values          (place, item) -> minor units at cost price, without VAT; None when the plan's items have no cost price
    low             how many items are at their reorder level or below, once the goods still to deliver are taken off; None when the
                    plan's items have no such level, or its orders no warehouse
    moves           (own copy of the move, whether it counts) for every delivery and receipt
    alone           kind of move -> whether it runs without a person"""
    stock = month.get("stock")
    if stock is None:
        return None
    places, items = _names(stock["warehouses"], "warehouses"), {i["id"]: i for i in month["items"]}

    def pieces(place, lines, where: str) -> Counter:
        found = Counter()
        for line in lines:
            _need(place in places and line["item"] in items, where)
            found[place, line["item"]] += int(_number(line["quantity"], WHOLE, where))
        return found

    on_hand, to_deliver, moves = Counter(), Counter(), []
    for row in stock["opening"]:
        on_hand.update(pieces(row["warehouse"], [row], "opening stock"))
    orders = month["documents"].get("sales_order", [])
    placed = {o["id"]: o for o in orders if "warehouse" in o}
    for order in placed.values():
        if order["id"] not in waiting:
            to_deliver.update(pieces(order["warehouse"], order["lines"], order["id"]))
    alone = {kind: any(t["name"] == name and t["risk_class"] in AUTO_RUN for t in tools["tools"]) for kind, name in TOOL.items()}
    seen = set()
    for given in stock["moves"]:
        kind, order, invoice, ident = given["kind"], given.get("order"), given["invoice"], given["id"]
        _need(isinstance(ident, str) and ID.fullmatch(ident) and ident not in seen and kind in TOOL
              and [sample.docs.get(i, {}).get("kind") for i in (order, invoice)] == [OF[kind][0] if order else None, OF[kind][1]], "stock move")
        seen.add(ident)
        _date(given["date"], f"{ident} date")
        moved = pieces(given["warehouse"], given["lines"], ident)
        counts = (order if alone[kind] else invoice) not in waiting
        moves.append(({**{k: given[k] for k in ("id", "kind", "date", "warehouse", "invoice")}, "order": order,
                       "lines": [{k: line[k] for k in ("item", "quantity")} for line in given["lines"]]}, counts))
        if counts and kind == "receipt":
            on_hand.update(moved)
        elif counts:
            on_hand.subtract(moved)
            if order in placed and order not in waiting:
                to_deliver.subtract(moved)
    _need(min((*on_hand.values(), *to_deliver.values()), default=0) >= 0, "stock below zero")

    def each(field: str, pattern, read):
        found = {i: read(Decimal(_number(r[field], pattern, f"item {i} {field}", zero=True))) for i, r in items.items() if field in r}
        return found if len(found) == len(items) else None

    totals, promised = Counter(), Counter()
    for found, part in ((totals, on_hand), (promised, to_deliver)):
        for (_, item), n in part.items():
            found[item] += n
    costs, levels = each("cost_price", MONEY, lambda v: to_minor(v, sample.currency)), each("reorder_level", QUANTITY, Decimal)

    def net(total: int) -> int:   # cost prices may include VAT; then it is taken out by the rule of the invoices
        return total - _vat(total, sample.rate, True) if sample.included else total
    return SimpleNamespace(places=places, items=items, on_hand=on_hand, to_deliver=to_deliver if len(placed) == len(orders) > 0 else None,
                           totals=totals, values={cell: net(n * costs[cell[1]]) for cell, n in on_hand.items()} if costs else None,
                           low=sum(1 for i, level in levels.items() if totals[i] - promised[i] <= level) if levels and len(placed) == len(orders) else None,
                           moves=moves, alone={k: alone[k] for k in {m["kind"]: 0 for m, _ in moves}})


def stock_table(stock, text) -> dict:
    """What lies in each warehouse, in the plan's order. `text` writes minor units as an exact decimal."""
    columns = {"warehouse": "name", "item": "name", "on_hand": "count", "to_deliver": "count", "value": "money"}
    if stock.to_deliver is None:
        del columns["to_deliver"]
    if stock.values is None:
        del columns["value"]
    rows = []
    for place in stock.places:
        for item in stock.items:
            if (place, item) in stock.on_hand:
                n = stock.on_hand[place, item]
                cells = {"warehouse": place, "item": item, "on_hand": n, "to_deliver": (stock.to_deliver or {}).get((place, item), 0),
                         "value": text(stock.values[place, item]) if stock.values else None}
                rows.append([cells[c] for c in columns])
    return {"id": "by_warehouse", "columns": [{"id": c, "unit": u} for c, u in columns.items()], "rows": rows, "madeUp": True,
            "alone": dict(stock.alone)}
