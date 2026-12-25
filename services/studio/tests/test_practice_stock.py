"""WEB-062: the practice company counts its stock. Every expected number is worked out here by hand-written sums over the month."""
from __future__ import annotations

import copy
import json
from collections import Counter
from decimal import Decimal

import pytest

from test_practice import digest_of, plan, release, sample_month
from test_practice_figures import COMPANIES, by_metric, cents, figures, made
from test_practice_records import changed, without
from interview.apply_answers import _drop_entity, _drop_field
from services.studio.practice import PracticeError, build, figures as figures_mod
from services.studio.practice.records import company_records

VAT = {"vat_registered": True}


def cut(bp, *kinds):
    """The plan without these record types, as the interview takes one out."""
    bp = copy.deepcopy(bp)
    for kind in kinds:
        _drop_entity(kind)(bp)
    return bp


def held(bp, month, ids=()):
    return [h["id"] for h in release(bp, month, list(ids))["held"]]


def by_hand(month, waiting, delivery_alone=True, receipt_alone=True):
    """(pieces, still to deliver) for each (warehouse, item), read off the month's own lists."""
    pieces, due, waiting = Counter(), Counter(), set(waiting)
    for r in month["stock"]["opening"]:
        pieces[r["warehouse"], r["item"]] = int(r["quantity"])
    for o in month["documents"]["sales_order"]:
        for ln in o["lines"] if o["id"] not in waiting else []:
            due[o["warehouse"], ln["item"]] += int(ln["quantity"])
    for m in month["stock"]["moves"]:
        delivery = m["kind"] == "delivery"
        waits = m.get("order") if (delivery_alone if delivery else receipt_alone) else m["invoice"]
        for ln in m["lines"] if waits not in waiting else []:
            pieces[m["warehouse"], ln["item"]] += int(ln["quantity"]) * (-1 if delivery else 1)
            if delivery and m["order"] not in waiting:
                due[m["warehouse"], ln["item"]] -= int(ln["quantity"])
    return pieces, due


def on_the_way(month, waiting, receipt_alone=True):
    """(warehouse, item) -> pieces of the purchase orders nobody has to decide on any more, less what is received of them."""
    coming, waiting = Counter(), set(waiting)
    for o in month["documents"]["purchase_order"]:
        for ln in o["lines"] if o["id"] not in waiting else []:
            coming[o["warehouse"], ln["item"]] += int(ln["quantity"])
    for m in month["stock"]["moves"]:
        if m["kind"] == "receipt" and m.get("order") and not {m["order"], m["order"] if receipt_alone else m["invoice"]} & waiting:
            for ln in m["lines"]:
                coming[m["warehouse"], ln["item"]] -= int(ln["quantity"])
    return coming


def rows_of(found):
    return [dict(zip([c["id"] for c in found["columns"]], row)) for row in found["rows"]]


def table(out):
    found = out["reports"]["tables"]["stock_on_hand"][-1]
    assert found["id"] == "by_warehouse"
    return found, rows_of(found)


def low_rows(out):
    """The table of the low items, the same on the stock report and on the Inventory page: item -> its numbers. No table when none is low."""
    shown = out["reports"]["tables"]["stock_on_hand"][:-1]
    assert out["departments"]["tables"].get("inventory", []) == shown and len(shown) <= 1
    assert all(t["id"] == "low_stock" and t["rows"] and t["madeUp"] is True for t in shown)
    return {r.pop("item"): r for t in shown for r in rows_of(t)}


def check(bp, month, ids, **alone):
    out, waiting = figures(bp, month, ids), held(bp, month, ids)
    pieces, due = by_hand(month, waiting, **alone)
    coming = on_the_way(month, waiting, alone.get("receipt_alone", True))
    found, rows = table(out)
    assert {(r["warehouse"], r["item"]): r["on_hand"] for r in rows} == dict(pieces) and min(pieces.values()) >= 0
    assert all(r["to_deliver"] == due[r["warehouse"], r["item"]] >= 0 for r in rows)
    assert {(r["warehouse"], r["item"]): r["arriving"] for r in rows if r["arriving"]} == {cell: n for cell, n in coming.items() if n}
    assert min(coming.values()) >= 0
    cost, rate = {i["id"]: Decimal(i["cost_price"]) for i in month["items"]}, Decimal(month["tax"]["rate"])
    worth = {cell: n * cost[cell[1]] for cell, n in pieces.items()}
    if month["prices_include_vat"]:   # each row without its VAT, as an invoice of the same goods has it
        worth = {cell: total - cents(total - total / (1 + rate), month["currency"]) for cell, total in worth.items()}
    assert {(r["warehouse"], r["item"]): Decimal(r["value"]) for r in rows} == worth
    shown = by_metric(out["departments"]["homes"]["inventory"]["figures"])
    assert Decimal(shown["inventory.stock_value"]) == sum(worth.values())
    assert shown["inventory.items_in_stock"] == len({i for (_, i), n in pieces.items() if n}) == len(month["items"])
    left = Counter({i["id"]: 0 for i in month["items"]})
    for (_, item), n in pieces.items():
        left[item] += n
    for (_, item), n in due.items():
        left[item] -= n
    for (_, item), n in coming.items():
        left[item] += n
    low = {i["id"]: {"left": left[i["id"]], "reorder_level": int(i["reorder_level"]), "on_hand": sum(n for (_, x), n in pieces.items() if x == i["id"]),
                     "to_deliver": sum(n for (_, x), n in due.items() if x == i["id"]), "arriving": sum(n for (_, x), n in coming.items() if x == i["id"])}
           for i in month["items"] if left[i["id"]] <= Decimal(i["reorder_level"])}
    assert shown["inventory.low_stock_items"] == len(low) and low_rows(out) == low
    assert by_metric(out["reports"]["results"]["stock_on_hand"]["rows"]) == {k: shown[k] for k in ("inventory.stock_value", "inventory.items_in_stock")}
    assert {*(r[c] for r in rows for c in ("warehouse", "item")), *low} <= set(out["names"])   # each name once, beside the tables
    return out, pieces


@pytest.mark.parametrize("branches", [1, 2, 3, 5, 50])
@pytest.mark.parametrize("country,currency,vat", COMPANIES)
def test_the_stock_is_the_sum_of_its_moves(country, currency, vat, branches):
    bp = plan(country=country, currency=currency, branches=branches, **(VAT if vat else {}))
    month = sample_month(bp)
    _, first = check(bp, month, [])
    _, last = check(bp, month, held(bp, month))
    assert first == last   # with the usual limits no delivered order waits, so goods have moved before anyone approves an invoice


@pytest.mark.parametrize("branches", [1, 2, 50])
@pytest.mark.parametrize("country,currency", [("ae", "AED"), ("sa", "SAR"), ("eg", "EGP")])
def test_stock_is_valued_without_vat_when_the_prices_include_it(country, currency, branches):
    bp = changed({}, country, currency, inside=True, branches=branches, **VAT)
    month = sample_month(bp)
    assert month["prices_include_vat"] is True and Decimal(month["tax"]["rate"]) > 0
    for ids in ([], held(bp, month)):
        check(bp, month, ids)


@pytest.mark.parametrize("limit", ["50000000000", "100000000000", "999999999999999"])
def test_a_very_large_order_limit_keeps_the_company(limit):
    """One made-up order stands just below the owner's limit and one just above it, so quantities and credit limits are as large."""
    bp = plan(limit=limit, branches=2, **VAT)
    month = sample_month(bp)
    check(bp, month, [])
    check(bp, month, held(bp, month))
    customers = company_records(bp, month, approved_digest=digest_of(bp))["rows"]["customer"]
    assert max(Decimal(c["credit_limit"]["value"]) for c in customers) > Decimal(limit)


@pytest.mark.parametrize("inside", [False, True])
@pytest.mark.parametrize("limit", ["50000000000", "100000000000", "999999999999999"])
def test_a_very_large_purchase_limit_keeps_the_company(limit, inside):
    """The same for the purchase orders: the one just below the limit waits for nobody, so its goods are on the way at once."""
    bp = changed({"q_po_threshold": limit}, branches=2, inside=inside, **VAT)
    month = sample_month(bp)
    check(bp, month, [])
    check(bp, month, held(bp, month))
    orders = company_records(bp, month, approved_digest=digest_of(bp))["rows"]["purchase_order"]
    assert max(Decimal(o["total_amount"]["value"]) for o in orders) > Decimal(limit)


def low_items(bp, month, ids=()):
    return by_metric(figures(bp, month, ids)["departments"]["homes"]["inventory"]["figures"])["inventory.low_stock_items"]


def pieces_of(item, *parts):
    return [sum(n for (_, i), n in part.items() if i == item) for part in parts]


def test_an_item_is_low_at_its_reorder_level_less_what_is_promised_plus_what_is_ordered():
    bp = plan(branches=2, **VAT)
    month = sample_month(bp)
    waiting = held(bp, month)
    on_hand, promised, coming = pieces_of("ITEM-008", *by_hand(month, waiting), on_the_way(month, waiting))
    item = next(i for i in month["items"] if i["id"] == "ITEM-008")

    def low(level):
        item["reorder_level"] = str(level)
        return low_items(bp, month)
    assert promised > on_hand and coming > promised   # low without the order, as it stood before
    assert [low(on_hand - promised + coming + n) - low(0) for n in (-1, 0, 1)] == [0, 1, 1]


SIZES = [(1, {}), (2, {}), (50, {}), (1, {"q_sales_order_threshold": "2000", "q_po_threshold": "900"}),
         (2, {"q_sales_order_threshold": "10000", "q_po_threshold": "20000"}),
         (50, {"q_sales_order_threshold": "1000000", "q_po_threshold": "1000000"})]


@pytest.mark.parametrize("branches,limits", SIZES)
@pytest.mark.parametrize("country,currency", [("sa", "SAR"), ("ae", "AED"), ("eg", "EGP"), ("qa", "QAR")])
def test_the_items_of_a_waiting_purchase_order_are_low_until_it_is_approved(country, currency, branches, limits):
    """What a judge sees: low stock, an order for it that waits, and after the approval the goods are ordered and nothing of it is low."""
    bp = changed(limits, country, currency, branches=branches, **({} if country == "qa" else VAT))
    month = sample_month(bp)
    waiting = held(bp, month)
    bought = {o["id"]: {ln["item"]: int(ln["quantity"]) for ln in o["lines"]} for o in month["documents"]["purchase_order"] if o["id"] in waiting}
    before = low_rows(check(bp, month, [])[0])
    assert bought and set(before) == {item for lines in bought.values() for item in lines}
    for order, lines in bought.items():
        after = low_rows(check(bp, month, [order])[0])
        assert set(after) == set(before) - set(lines), order   # its own items are no longer low, and no other changes
    assert low_rows(check(bp, month, list(bought))[0]) == {}
    if not limits:   # with the usual limits also once every sales order is approved
        assert low_rows(check(bp, month, waiting)[0]) == {}

    # the level is a value of the item like any other: its record shows the one the rule uses
    records = {r["id"]: int(r["reorder_level"]) for r in company_records(bp, month, approved_digest=digest_of(bp))["rows"]["item"]}
    assert all(records[i] == r["reorder_level"] >= r["left"] for i, r in before.items()) and set(records.values()) >= {20}
    if not limits:   # a round number just above what is left, as a person would choose it; what is left itself where all approvals add 5 pieces or less
        for item, r in before.items():
            on_hand, promised, coming = pieces_of(item, *by_hand(month, []), on_the_way(month, []))
            more, above = on_hand - promised + coming - r["left"], r["reorder_level"] - r["left"]
            assert r["reorder_level"] % 5 == 0 and 0 < above <= max(5, r["left"] // 10) or above == 0 and more <= 5, item


def test_an_item_promised_far_beyond_what_is_there_and_ordered_stays_low():
    """A company that lets sales orders of 500,000 pass but asks from 100,000 for a purchase: one approval does not bring enough, and the
    table says how much is missing. No level is below zero."""
    bp = changed({"q_sales_order_threshold": "500000"}, branches=2, **VAT)
    month = sample_month(bp)
    before, after = low_rows(check(bp, month, [])[0]), low_rows(check(bp, month, ["PO-0001"])[0])
    assert set(before) == set(after) == {"ITEM-008", "ITEM-010", "ITEM-012"}
    assert all(before[i]["left"] < after[i]["left"] < 0 and after[i]["reorder_level"] == 20 for i in after)


@pytest.mark.parametrize("limit,before,after", [("100000", 3, 0), ("10000", 3, 0), ("5000", 3, 1)])
def test_an_order_that_waits_for_a_person_does_not_keep_an_item_from_being_low(limit, before, after):
    """PO-0001 stands just above the purchase limit and waits, PO-0002 just below it and does not. The lower the limit, the less they bring."""
    bp = changed({"q_po_threshold": limit}, branches=2, **VAT)
    month = sample_month(bp)
    level = next(int(i["reorder_level"]) for i in month["items"] if i["id"] == "ITEM-008")

    def is_low(waiting):
        on_hand, promised, coming = pieces_of("ITEM-008", *by_hand(month, waiting), on_the_way(month, waiting))
        return on_hand - promised + coming <= level
    waiting = held(bp, month)
    assert [i for i in waiting if i.startswith("PO-")] == ["PO-0001"]
    assert (low_items(bp, month), low_items(bp, month, ["PO-0001"])) == (before, after)
    assert (is_low(waiting), is_low(set(waiting) - {"PO-0001"})) == (True, after == 1)   # so the one that stays low is ITEM-008
    check(bp, month, ["PO-0001"])


@pytest.mark.parametrize("gone", [(), ("purchase_receipt",)])
def test_goods_are_either_on_the_way_or_on_hand_never_both(gone):
    """BILL-0001 brings 20 of ITEM-002. Its order waits at first; without the document of receipt they come in with the approved invoice."""
    bp = cut(changed({"q_po_threshold": "900"}, branches=2, **VAT), *gone)
    month = sample_month(bp)
    order = month["documents"]["purchase_invoice"][0]["against"]
    assert [ln["quantity"] for o in month["documents"]["purchase_order"] if o["id"] == order for ln in o["lines"] if ln["item"] == "ITEM-002"] == ["20"]

    def cells(ids):
        check(bp, month, ids, receipt_alone=not gone)
        rows = [r for r in table(figures(bp, month, ids))[1] if r["item"] == "ITEM-002"]
        return [sum(r[c] for r in rows) for c in ("on_hand", "arriving")]
    start, ordered, received = cells([]), cells([order]), cells([order, "BILL-0001"])
    assert [n - start[0] for n in (ordered[0], received[0])] == ([0, 20] if gone else [20, 20])
    assert [n - start[1] for n in (ordered[1], received[1])] == ([20, 0] if gone else [0, 0])


def test_the_stock_follows_each_approval_and_a_delivery_waits_with_its_order():
    bp = plan(limit="2000", branches=2, **VAT)
    month = sample_month(bp)
    waiting = held(bp, month)
    late = {m["id"]: m["order"] for m in month["stock"]["moves"] if m.get("order") in waiting}
    assert late == {"DN-0003": "SO-0003", "DN-0004": "SO-0004", "DN-0005": "SO-0005"}
    approved, seen = [], [by_hand(month, waiting)[0]]
    for ident in sorted(waiting, key=lambda i: i.startswith("PAY")):   # an invoice before its payment
        approved.append(ident)
        _, now = check(bp, month, approved)
        assert (now != seen[-1]) is (ident in late.values()), ident
        seen.append(now)
    assert seen[0]["wh_main", "ITEM-002"] - seen[-1]["wh_main", "ITEM-002"] == 21 and seen[0]["wh_2", "ITEM-005"] - seen[-1]["wh_2", "ITEM-005"] == 24

    notes = {r["id"]: r for r in company_records(bp, month, ["SO-0003"], approved_digest=digest_of(bp))["rows"]["delivery_note"]}
    assert {i for i, r in notes.items() if r["state"] == "draft"} == {"DN-0004", "DN-0005"}
    assert notes["DN-0003"]["state"] == "recorded" and not any("waiting" in r for r in notes.values())


def test_the_sample_company_of_the_emirates():
    bp = plan(branches=2, **VAT)
    out = figures(bp, sample_month(bp))
    assert by_metric(out["departments"]["homes"]["inventory"]["figures"]) == {
        "inventory.stock_value": "224534.13", "inventory.items_in_stock": 13, "inventory.low_stock_items": 3}   # ITEM-008, 010 and 012: PO-0001 waits
    assert low_rows(out)["ITEM-012"] == {"left": 91, "reorder_level": 95, "on_hand": 61, "to_deliver": 41, "arriving": 71}   # 61 - 41 + 71
    found, rows = table(out)
    assert [c["id"] + ":" + c["unit"] for c in found["columns"]] == ["warehouse:name", "item:name", "on_hand:count", "to_deliver:count", "arriving:count", "value:money"]
    assert len(rows) == 26 and found["alone"] == {"delivery": True, "receipt": True} and found["madeUp"] is True
    assert rows[7] == {"warehouse": "wh_main", "item": "ITEM-008", "on_hand": 371, "to_deliver": 1613, "arriving": 0, "value": "686.35"}
    assert [r["arriving"] for r in rows if r["item"] == "ITEM-008"] == [0, 3186]   # PO-0002 goes to the second warehouse
    assert out["names"]["ITEM-008"]["en"] == "Corrugated box M" and out["names"]["wh_2"]["en"] == "Branch 2 warehouse"


def test_the_records_show_the_same_stock():
    bp = plan(branches=3, **VAT)
    month = sample_month(bp)
    rows = company_records(bp, month, approved_digest=digest_of(bp))["rows"]
    pieces, _ = by_hand(month, held(bp, month))
    assert {r["id"]: int(r["total_stock"]) for r in rows["item"]} == {i["id"]: sum(n for (_, x), n in pieces.items() if x == i["id"]) for i in month["items"]}
    orders, notes = {r["id"]: r for r in rows["sales_order"]}, rows["delivery_note"]
    assert len(notes) == 7 and all(n["lines"] and n["warehouse"] == orders[n["sales_order"]]["warehouse"] for n in notes)
    assert all(orders[n["sales_order"]]["customer"] == n["customer"] for n in notes)


@pytest.mark.parametrize("without_note", [False, True])   # without delivery notes the goods move with the approved invoice
def test_an_order_has_a_delivery_date_once_its_goods_have_moved(without_note):
    bp = changed({"q_sales_order_threshold": "2000", "q_po_threshold": "900"}, "ae", "AED", branches=2, **VAT)   # SO-0003 waits
    bp = cut(bp, "delivery_note") if without_note else bp
    month = sample_month(bp)
    waiting = held(bp, month)
    sent = {m["order"]: (m["date"], m["invoice"]) for m in month["stock"]["moves"] if m["kind"] == "delivery"}
    for released in ([], ["SO-0003", "INV-0003"], waiting):
        still = set(waiting) - set(released)
        orders = {r["id"]: r for r in company_records(bp, month, released, approved_digest=digest_of(bp))["rows"]["sales_order"]}
        moved = {i: day for i, (day, invoice) in sent.items() if (invoice if without_note else i) not in still}
        assert {i: r["delivery_date"] for i, r in orders.items() if "delivery_date" in r} == moved
        assert ("SO-0003" in moved) is bool(released)


@pytest.mark.parametrize("gone,alone", [("delivery_note", {"delivery_alone": False}), ("purchase_receipt", {"receipt_alone": False})])
def test_without_the_document_goods_move_with_the_approved_invoice(gone, alone):
    bp = cut(plan(branches=2, **VAT), gone)
    month = sample_month(bp)
    waiting = held(bp, month)
    out, first = check(bp, month, [], **alone)
    assert table(out)[0]["alone"] == {"delivery": gone != "delivery_note", "receipt": gone != "purchase_receipt"}
    invoice, cell = ("INV-0001", ("wh_main", "ITEM-001")) if gone == "delivery_note" else ("BILL-0001", ("wh_main", "ITEM-002"))
    _, now = check(bp, month, [invoice], **alone)
    assert now[cell] - first[cell] == (-10 if gone == "delivery_note" else 20)
    check(bp, month, waiting, **alone)
    rows = company_records(bp, month, approved_digest=digest_of(bp))["rows"]
    assert ("delivery_note" in rows) is (gone != "delivery_note")


def test_whether_goods_need_a_person_is_read_off_the_tool_list(monkeypatch):
    bp = plan(branches=2, **VAT)
    month, real = sample_month(bp), build.make_tools

    def stricter(p):
        tools = real(p)
        return {**tools, "tools": [{**t, "risk_class": "R3"} if t["name"] == "delivery_note.submit" else t for t in tools["tools"]]}
    monkeypatch.setattr(figures_mod, "make_tools", stricter)
    check(bp, month, [], delivery_alone=False)


def test_a_plan_without_stock_shows_none():
    bp = cut(plan(branches=2, **VAT), "stock_transfer", "delivery_note", "purchase_receipt")
    month = sample_month(bp)
    out = figures(bp, month)
    assert "inventory" not in out["departments"]["homes"] and "stock_on_hand" not in {**out["reports"]["tables"], **out["reports"]["results"]}
    assert "Stock on hand by warehouse" in [w["en"] for w in out["reports"]["without"]] and "inventory." not in json.dumps(out)
    assert not any("total_stock" in r for r in company_records(bp, month, approved_digest=digest_of(bp))["rows"]["item"])


@pytest.mark.parametrize("field,gone", [("cost_price", "inventory.stock_value"), ("reorder_level", "inventory.low_stock_items")])
def test_a_figure_the_plans_items_cannot_give_is_absent_never_zero(field, gone):
    bp = plan(branches=2, **VAT)
    _drop_field("item", field)(bp)
    out = figures(bp, sample_month(bp))
    shown = by_metric(out["departments"]["homes"]["inventory"]["figures"])
    assert gone not in shown and len(shown) == 2
    assert ("value" in [c["id"] for c in table(out)[0]["columns"]]) is (field != "cost_price")


@pytest.mark.parametrize("kind,column,other", [("sales_order", "to_deliver", "arriving"), ("purchase_order", "arriving", "to_deliver")])
def test_without_a_warehouse_on_its_orders_the_plan_cannot_say_what_is_left(kind, column, other):
    bp = plan(branches=2, **VAT)
    _drop_field(kind, "warehouse")(bp)
    for step in (t for w in bp["workflows"] if w["entity"] == kind for t in w["transitions"]):
        step["guards"] = [g for g in step.get("guards", []) if g.get("field") != "warehouse"]
    out = figures(bp, sample_month(bp))
    assert set(by_metric(out["departments"]["homes"]["inventory"]["figures"])) == {"inventory.stock_value", "inventory.items_in_stock"}
    columns = [c["id"] for c in table(out)[0]["columns"]]
    assert column not in columns and other in columns


@pytest.mark.parametrize("gone,column,low", [("sales_order", "to_deliver", 3), ("purchase_order", "arriving", 3)])
def test_without_orders_of_one_side_nothing_is_still_to_come_or_to_go(gone, column, low):
    bp = without(plan(branches=2, **VAT), gone)
    out = figures(bp, sample_month(bp))
    assert by_metric(out["departments"]["homes"]["inventory"]["figures"])["inventory.low_stock_items"] == low
    assert len(low_rows(out)) == low and not any(column in r for r in low_rows(out).values())
    assert column not in [c["id"] for c in table(out)[0]["columns"]]


@pytest.mark.parametrize("country,currency,vat", COMPANIES)
def test_nothing_else_changes(country, currency, vat):
    """The same month without its stock gives every other figure, record and waiting item as it is. Only how far an order is reads the
    goods that moved, so there it goes by its invoice alone (test_practice_progress.py)."""
    def undone(out):
        for home in out["departments"]["homes"].values():
            for r in home["recent"]:
                if r["entity"].endswith("_order") and r["state"] in FAR:
                    r.update(state="far", state_key="far")
        for table in (t for found in out["reports"]["tables"].values() for t in found if t["id"] == "orders"):
            n = [c["id"] for c in table["columns"]].index("state")
            table["rows"] = [[("far" if k == n and v in FAR else v) for k, v in enumerate(row)] for row in table["rows"]]
        return out
    FAR = {"delivered", "part_delivered", "received", "part_received", "invoiced", "part_invoiced", "no_approval"}   # none waits, none was approved
    bp, month = made(country, currency, vat)
    bare = {k: v for k, v in month.items() if k != "stock"}
    for ids in ([], held(bp, month)):
        assert release(bp, month, ids) == release(bp, bare, ids)
        now, before = undone(figures(bp, month, ids)), undone(figures(bp, bare, ids))
        assert now["departments"]["homes"]["inventory"].pop("figures") and before["departments"]["homes"]["inventory"].pop("figures") == []
        assert now["reports"]["results"].pop("stock_on_hand") and now["reports"]["tables"].pop("stock_on_hand")
        now["departments"]["tables"].pop("inventory", None)
        now["reports"]["reports"] = [r for r in now["reports"]["reports"] if r["id"] != "stock_on_hand"]
        before["reports"]["without"] = [w for w in before["reports"]["without"] if w["en"] != "Stock on hand by warehouse"]
        assert set(before.pop("names")) < set(now.pop("names")) and now == before


@pytest.mark.parametrize("change,where", [
    (lambda s: s["opening"].__setitem__(0, {**s["opening"][0], "quantity": "1"}), "stock below zero"),
    (lambda s: s["opening"].__setitem__(0, {**s["opening"][0], "quantity": "1.5"}), "opening stock"),
    (lambda s: s["opening"].__setitem__(0, {**s["opening"][0], "warehouse": "wh_9"}), "opening stock"),
    (lambda s: s["moves"][0].update(lines=[{"item": "ITEM-999", "quantity": "1"}]), "DN-0001"),
    (lambda s: s["moves"][0].update(invoice="INV-9999"), "stock move"),
    (lambda s: s["moves"][0].update(kind="loss"), "stock move"),
    (lambda s: s["moves"][0].update(invoice="BILL-0001"), "stock move"),   # a delivery goes with a sales invoice
    (lambda s: s["moves"][0].update(order="INV-0001"), "stock move"),
    (lambda s: s["moves"][0].update(id="DN \u202e"), "stock move"),
    (lambda s: s["moves"][1].update(id="DN-0001"), "stock move"),
    (lambda s: s["moves"][0].update(date="soon"), "DN-0001 date"),
    (lambda s: s["moves"].append({**s["moves"][0], "id": "DN-0099"}), "stock below zero")])   # more delivered than ordered
def test_a_stock_that_cannot_be_is_refused_not_shown(change, where):
    bp = plan(branches=2, **VAT)
    month = sample_month(bp)
    change(month["stock"])
    for read in (figures, lambda *a: company_records(*a, approved_digest=digest_of(bp))):
        with pytest.raises(PracticeError) as stopped:
            read(bp, month)
        assert (stopped.value.code, stopped.value.where) == ("PRACTICE-MONTH", "month: " + where)


def pages_fixture_text() -> str:
    """To write web/app/src/home/practiceParts.fixture.json again: one line for each company, or each step of its approvals."""
    def out(bp, released=None):
        month = sample_month(bp)
        return figures(bp, month, held(bp, month) if released is None else released)

    two = plan(branches=2, **VAT)
    parts = {"before": out(two, []), "ordered": out(two, ["PO-0001"]), "after": out(two), "novat": out(plan(branches=2)),
             "one": out(plan(branches=1, **VAT)), "fifty": out(plan(branches=50, **VAT)),
             "late": out(made("ae", "AED", True, (("q_customer_terms", 7), ("q_supplier_terms", 7)))[0])}   # 7 days to pay: late at the month's end
    return "{\n" + ",\n".join(f"{json.dumps(name)}: {json.dumps(part, ensure_ascii=False, separators=(',', ':'))}" for name, part in parts.items()) + "\n}\n"
