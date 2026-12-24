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
    arriving        the same for the purchase orders that do not wait, less what is received of them
    totals          item -> pieces in all places
    values          (place, item) -> minor units at cost price, without VAT; None when the plan's items have no cost price
    promised, coming   item -> pieces in all places still to deliver, still to receive
    left            item -> pieces in all places, once the goods still to deliver are taken off and the goods still to receive are added
    levels          item -> its reorder level; None when the plan's items have none
    low             the items with no more left than their reorder level; None without such levels, or when the plan's orders name no
                    warehouse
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

    on_hand, moves = Counter(), []
    for row in stock["opening"]:
        on_hand.update(pieces(row["warehouse"], [row], "opening stock"))
    orders = {kind: month["documents"].get(of, []) for kind, (of, _) in OF.items()}
    placed = {o["id"] for found in orders.values() for o in found if "warehouse" in o and o["id"] not in waiting}
    ordered = {kind: Counter() for kind in OF}   # of the orders that do not wait: what is not delivered, or not received, yet
    for kind, found in orders.items():
        for order in found:
            if order["id"] in placed:
                ordered[kind].update(pieces(order["warehouse"], order["lines"], order["id"]))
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
        if counts:
            (on_hand.update if kind == "receipt" else on_hand.subtract)(moved)
            if order in placed:
                ordered[kind].subtract(moved)
    _need(min((n for part in (on_hand, *ordered.values()) for n in part.values()), default=0) >= 0, "stock below zero")

    def each(field: str, pattern, read):
        found = {i: read(Decimal(_number(r[field], pattern, f"item {i} {field}", zero=True))) for i, r in items.items() if field in r}
        return found if len(found) == len(items) else None

    totals, promised, coming = Counter(), Counter(), Counter()
    for found, part in ((totals, on_hand), (promised, ordered["delivery"]), (coming, ordered["receipt"])):
        for (_, item), n in part.items():
            found[item] += n
    costs, levels = each("cost_price", MONEY, lambda v: to_minor(v, sample.currency)), each("reorder_level", QUANTITY, Decimal)

    def net(total: int) -> int:   # cost prices may include VAT; then it is taken out by the rule of the invoices
        return total - _vat(total, sample.rate, True) if sample.included else total
    named = {kind: all("warehouse" in o for o in found) for kind, found in orders.items()}
    left = {i: totals[i] - promised[i] + coming[i] for i in items}
    to_deliver, arriving = (ordered[kind] if orders[kind] and named[kind] else None for kind in OF)
    return SimpleNamespace(places=places, items=items, on_hand=on_hand, to_deliver=to_deliver, arriving=arriving,
                           totals=totals, values={cell: net(n * costs[cell[1]]) for cell, n in on_hand.items()} if costs else None,
                           promised=promised, coming=coming, left=left, levels=levels,
                           low=[i for i, n in levels.items() if left[i] <= n] if levels and all(named.values()) else None,
                           moves=moves, alone={k: alone[k] for k in {m["kind"]: 0 for m, _ in moves}})


def low_table(stock) -> list:
    """[the low items, all warehouses together, with the numbers that make them so], or nothing when none is low. The unit "number" may be
    below zero, a "count" never is: more can be promised than there is and is ordered."""
    columns = {"item": "name", "left": "number", "reorder_level": "count", "on_hand": "count", "to_deliver": "count", "arriving": "count"}
    for column, part in (("to_deliver", stock.to_deliver), ("arriving", stock.arriving)):
        if part is None:
            del columns[column]
    rows = []
    for item in stock.low or ():
        cells = {"item": item, "left": stock.left[item], "reorder_level": int(stock.levels[item]),   # pieces are whole, so part of one changes nothing
                 "on_hand": stock.totals[item], "to_deliver": stock.promised[item], "arriving": stock.coming[item]}
        rows.append([cells[c] for c in columns])
    return [{"id": "low_stock", "columns": [{"id": c, "unit": u} for c, u in columns.items()], "rows": rows, "madeUp": True}] if rows else []


def stock_table(stock, text) -> dict:
    """What lies in each warehouse, in the plan's order. `text` writes minor units as an exact decimal."""
    columns = {"warehouse": "name", "item": "name", "on_hand": "count", "to_deliver": "count", "arriving": "count", "value": "money"}
    for column, part in (("to_deliver", stock.to_deliver), ("arriving", stock.arriving), ("value", stock.values)):
        if part is None:
            del columns[column]
    rows = []
    for place in stock.places:
        for item in stock.items:
            if (place, item) in stock.on_hand:
                n = stock.on_hand[place, item]
                cells = {"warehouse": place, "item": item, "on_hand": n, "to_deliver": (stock.to_deliver or {}).get((place, item), 0),
                         "arriving": (stock.arriving or {}).get((place, item), 0),
                         "value": text(stock.values[place, item]) if stock.values else None}
                rows.append([cells[c] for c in columns])
    return {"id": "by_warehouse", "columns": [{"id": c, "unit": u} for c, u in columns.items()], "rows": rows, "madeUp": True,
            "alone": dict(stock.alone)}
