"""OPR-004 (ADR-0153 items 11 and 14): the rows of a document are an entity of their own that links to the item, as in the
sample plan since engine adapter contract 0.4.2. What is hidden on the item does not come back through such rows. Every way is
asked: get, list, order, filter, export, chat, search, the live feed, reports and figures. Made-up data."""
import copy
import json

import pytest
from authz_world import World, args_for, code
from hidden_reference import classes, field, made_of, table
from test_authorize_fields import PRICE, entity, role, why
from test_authorize_graph import everywhere
from test_authorize_made_of import SUMS, TOTALS
from test_authorize_other_ways import COUNT, figures, no_figure, search_and_feed, with_report

from toolapi.check import check_tool_api
from toolapi.generate import generate_tool_api

EVERYBODY = ("owner", "accountant", "sales_rep", "warehouse_keeper")


def sold(mini, item=(), line=(), hides=True):
    """The sample, whose subtotal names what it is made of as in the trading plan: a discount. No input can name the rows.
    `hides`: with the sample's own rules, which keep the selling price from the keeper and a customer's limit from the rep."""
    order = entity(mini, "sales_order")
    order["fields"] += [field("discount_percent", "percent"), field("found_by", "string")]
    next(f for f in order["fields"] if f["id"] == "subtotal")["computed"] = {"function": "sample.sub", "inputs": ["discount_percent"]}
    entity(mini, "item")["fields"] += item
    entity(mini, "sales_order_line")["fields"] += line
    for p in (p for r in mini["roles"] for p in r["permissions"] if not hides):
        p.pop("hiddenFields", None)
    return with_report(mini, COUNT)


def link(fid, to, many=False):
    """A link that is a relation, as a plan may write it, to one record or to a list of them."""
    return {"id": fid, "target": to, "cardinality": "many" if many else "one", "kind": "reference", "labels": {"ar": "رابط", "en": fid}}


def ask(bp, folder, kept):
    """Every way to an order, for each role in `kept`: all of it but those fields. The stored set passes its own check."""
    w = World(bp, folder, classes(bp))
    tools = {t["name"]: t for t in w.tools}
    assert check_tool_api(json.loads(json.dumps(generate_tool_api(bp, classes(bp)).definition_set())), classes(bp)) == []
    for who, less in kept.items():
        assert everywhere(w, tools, (who,), "sales_order", less), who
        search_and_feed(w, tools, (who,), "sales_order", less)
        if less:
            no_figure(w, (who,))
    w.data.result = None
    w.data.records.clear()
    return w


# ---- the sample as it is ------------------------------------------------------------------------------------------------
def test_the_sample_shows_an_id_and_a_quantity_and_no_price(mini, tmp_path):
    """The totals stay with whom they stayed, and an engine that sends the item's own fields in a row shows none of them."""
    entity(mini, "sales_order")["fields"].append(field("found_by", "string"))
    w = ask(with_report(mini, COUNT), tmp_path, {"owner": set(), "accountant": set(), "sales_rep": TOTALS, "warehouse_keeper": TOTALS})
    for who in EVERYBODY:
        w.data.put("sales_order", "SO", owner=who, places=("main_warehouse",),
                   lines=[{"item": "PEN", "quantity": "2", "selling_price": PRICE, "item_name": "Pen"}])
        for tool, args in (("sales_order.get", {"id": "SO"}), ("sales_order.list", {})):
            got = w.call(who, tool, args)["result"]
            assert (got["rows"][0] if "rows" in got else got)["lines"] == [{"item": "PEN", "quantity": "2"}], (who, tool)


# ---- a total over the rows ----------------------------------------------------------------------------------------------
PRICED = [field("unit_price"), made_of("line_total", ["unit_price", "quantity"])]
UNSAID = {  # rows that do not state their own price times a quantity, and which of their fields nobody can explain either
    "no amount": ([], set()),
    "a price and no amount": ([field("unit_price")], set()),
    "an unexplained amount": ([made_of("line_total", None)], {"line_total"}),
    "an amount made of a number": ([made_of("line_total", ["quantity"])], {"line_total"}),
    "the tax on a deposit": ([field("deposit"), made_of("deposit_vat", ["deposit"])], set()),
    "a discount": ([field("discount_amount"), made_of("net_discount", ["discount_amount", "quantity"])], set()),
    "a fee read from a record": ([field("surcharge", "link", target="customer"), made_of("handling_fee", ["surcharge", "quantity"])],
                                 {"handling_fee"}),
    "a price without a quantity": ([field("unit_price"), made_of("price_vat", ["unit_price"])], set()),
    "a price of long ago": ([field("old_price"), made_of("saving", ["old_price", "quantity"])], set()),
    "an amount made of itself": ([field("unit_price"), made_of("line_total", ["line_total", "quantity", "unit_price"])], {"line_total"}),
    "an amount with a riddle in it": ([*PRICED[:1], made_of("extra", None), made_of("line_total", ["extra", "quantity", "unit_price"])],
                                      {"extra", "line_total"}),
    "a price that is a text": ([field("unit_price", "string"), field("deposit"),
                                made_of("line_total", ["deposit", "quantity", "unit_price"])], set()),
    "a text that names the price": ([field("unit_price"), made_of("line_note", ["quantity", "unit_price"], "string")], set())}


@pytest.mark.parametrize("rows", UNSAID)
def test_a_total_over_rows_without_a_price_is_hidden_from_whom_anything_is_hidden(mini, tmp_path, rows):
    """With one line the subtotal is the selling price, which the plan hides from the keeper; from the sales rep it hides a
    customer's limit. The rows do not state their price, so nobody can say what the total tells. The accountant may not read
    items, holds no rule, and gets the whole order from the plan (open for the founders, Q-1007)."""
    fields, dark = UNSAID[rows]
    kept = {f"lines.{f}" for f in dark} | TOTALS
    ask(sold(mini, line=fields), tmp_path, {"owner": set(), "accountant": set(), "sales_rep": kept, "warehouse_keeper": kept})


@pytest.mark.parametrize("rows", UNSAID)
def test_nobody_loses_a_total_over_such_rows_who_has_nothing_hidden(mini, tmp_path, rows):
    ask(sold(mini, line=UNSAID[rows][0], hides=False), tmp_path, dict.fromkeys(EVERYBODY, set()))


@pytest.mark.parametrize("rows", UNSAID)
def test_what_the_company_pays_does_not_come_back_through_such_rows(mini, tmp_path, rows):
    """Item 11 alone: the plan hides nothing, and a narrower scope than the company gets no buying price."""
    fields, dark = UNSAID[rows]
    kept = {f"lines.{f}" for f in dark} | TOTALS
    ask(sold(mini, item=[field("buying_price")], line=fields, hides=False), tmp_path, {
        "owner": set(), "accountant": set(), "sales_rep": kept, "warehouse_keeper": kept})


# ---- a link through a link ----------------------------------------------------------------------------------------------
def packed(bp, line=(), pack=(), rows=False):
    """A line names a pack, and the pack (`rows`: each of its rows) the item. All who read orders may read packs."""
    row, item = entity(bp, "sales_order_line"), field("item", "link", target="item")
    row["fields"] = [field("pack", "link", target="pack"), *(f for f in row["fields"] if f["id"] != "item"), *line]
    like = {**copy.deepcopy(entity(bp, "customer")), "components": []}
    bp["entities"].append({**like, "id": "pack", "fields": [field("pack_name", "string"), *pack, *([] if rows else [item])]})
    if rows:
        bp["entities"].append({**like, "id": "pack_part", "kind": "child", "fields": [item]})
        entity(bp, "pack")["relations"] = [table("parts", "pack_part")]
    for who in EVERYBODY:
        role(bp, who)["permissions"].append({"entity": "pack", "actions": ["read"]})
    return bp


@pytest.mark.parametrize("rows", [False, True])
def test_a_link_through_a_link_tells_nothing(mini, tmp_path, rows):
    """The price is two links away: in the totals, in an amount that names the pack, and under its own name in the line. The
    accountant may not read items, so what is read through the pack is kept from them as well."""
    line = {"lines.line_total"} | TOTALS
    bp = packed(mini, [field("selling_price"), made_of("line_total", ["pack", "quantity"])], rows=rows)
    ask(sold(bp), tmp_path, {
        "owner": set(), "accountant": line, "sales_rep": line, "warehouse_keeper": {"lines.selling_price"} | line})


def test_a_link_through_a_link_and_no_amount(mini, tmp_path):
    ask(sold(packed(mini)), tmp_path, {"owner": set(), "accountant": set(), "sales_rep": TOTALS, "warehouse_keeper": TOTALS})


def test_a_link_through_a_link_does_not_tell_what_the_company_pays(mini, tmp_path):
    kept = {"lines.buying_price"} | TOTALS
    ask(sold(packed(mini, [field("buying_price")]), item=[field("buying_price")], hides=False), tmp_path, {
        "owner": set(), "accountant": set(), "sales_rep": kept, "warehouse_keeper": kept})


def test_a_price_two_links_away_in_the_rows_of_a_record(mini, tmp_path):
    """The hidden field stands in the rows of the linked record (a price list) and under the same name in the line."""
    bp = packed(mini, [field("rate")], rows=True)
    entity(bp, "pack_part")["fields"].append(field("rate"))
    role(bp, "warehouse_keeper")["permissions"].append({"entity": "pack_part", "actions": ["read"], "hiddenFields": ["rate"]})
    ask(sold(bp), tmp_path, {"owner": set(), "accountant": set(), "sales_rep": TOTALS, "warehouse_keeper": {"lines.rate"} | TOTALS})


def test_an_item_that_no_tool_reads_still_keeps_what_the_company_pays(mini, tmp_path):
    """Nobody reads items here, so the plan's tools do not say what an item holds; that something is kept back is known."""
    for r in mini["roles"]:
        r["permissions"] = [p for p in r["permissions"] if p["entity"] != "item"]
    ask(sold(mini, item=[field("buying_price")], hides=False), tmp_path, {
        "owner": set(), "accountant": set(), "sales_rep": TOTALS, "warehouse_keeper": TOTALS})


# ---- what counts as proof -----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("more", ["nothing", "words", "gifts", "a day"])
def test_a_total_over_two_tables_needs_a_price_in_each(mini, tmp_path, more):
    """A table of words and days holds no amount. One with an item and a quantity does, whatever the lines say. A day is no
    amount: rows without a price do not hide it."""
    like = {**copy.deepcopy(entity(mini, "customer")), "components": [], "kind": "child", "id": "extra"}
    fields = {"words": [field("note", "string"), field("on", "date")], "gifts": [field("gift", "link", target="item"), field("quantity", "decimal")]}
    if more in fields:
        mini["entities"].append({**like, "fields": fields[more]})
        entity(mini, "sales_order")["relations"].append(table("extras", "extra"))
    if more == "a day":
        entity(mini, "sales_order")["fields"] += [field("ordered_on", "date"), made_of("due_on", ["ordered_on"], "date")]
    kept = TOTALS if more in ("gifts", "a day") else set()
    ask(sold(mini, line=[] if more == "a day" else PRICED), tmp_path, {
        "owner": set(), "accountant": set(), "sales_rep": kept, "warehouse_keeper": kept})


@pytest.mark.parametrize("back", [False, True])
def test_a_day_read_from_a_record_follows_that_record_alone(mini, tmp_path, back):
    """`back`: the customer names the last order, and so leads on to its items. The keeper may read customers and has a price hidden elsewhere: the day is shown and a text is not, which may hold any
    amount. The sales rep has something hidden on the customer itself. The accountant may not read the items it leads to."""
    entity(mini, "sales_order")["fields"] += [made_of("due_on", ["customer"], "date"), made_of("terms", ["customer"], "string")]
    entity(mini, "customer")["fields"] += [field("last_order", "link", target="sales_order")] if back else []
    role(mini, "warehouse_keeper")["permissions"].append({"entity": "customer", "actions": ["read"]})
    ask(sold(mini, line=PRICED), tmp_path, {
        "owner": set(), "accountant": {"terms"} if back else set(), "sales_rep": {"due_on", "terms"}, "warehouse_keeper": {"terms"}})


def test_lines_that_repeat_a_name_of_other_lines_are_no_ring(mini, tmp_path):
    """The lines of an order name the invoice, and those of the invoice the order; both have a `line_total` of their own price."""
    like = {**copy.deepcopy(entity(mini, "customer")), "components": [], "kind": "child", "id": "billed_part"}
    mini["entities"].append({**like, "fields": [field("quantity", "decimal"), *PRICED, field("of_order", "link", target="sales_order")]})
    entity(mini, "sales_invoice")["relations"] = [table("lines", "billed_part")]
    ask(sold(mini, line=[*PRICED, field("billed_on", "link", target="sales_invoice")]), tmp_path, dict.fromkeys(EVERYBODY, set()))


def test_a_plan_without_items_keeps_nothing_back_for_their_cost(mini, tmp_path):
    """No tool reads items and nothing leads to one: a narrow scope alone hides no unexplained total."""
    for r in mini["roles"]:
        r["permissions"] = [p for p in r["permissions"] if p["entity"] != "item"]
    entity(mini, "sales_order_line")["fields"][:] = [field("goods", "string"), field("quantity", "decimal")]
    ask(sold(mini, hides=False), tmp_path, dict.fromkeys(EVERYBODY, set()))


def test_money_made_of_no_money_is_not_explained(mini, tmp_path):
    """A fee on a record without rows, counted from a percentage alone: of what?"""
    entity(mini, "customer")["fields"] += [field("share", "percent"), made_of("fee", ["share"]), made_of("points", ["share"], "decimal")]
    mini["reports"] = []
    w = World(mini, tmp_path, classes(mini))
    tools = {t["name"]: t for t in w.tools}
    assert everywhere(w, tools, ("sales_rep",), "customer", {"credit_limit", "fee"})
    assert everywhere(w, tools, ("owner",), "customer", set())


def test_rows_that_say_what_a_line_comes_to_are_believed(mini, tmp_path):
    """As in the trading plan: a typed price times a quantity. The plan does not hide that price from the keeper."""
    bp = sold(mini, line=[field("unit_price"), made_of("net", ["unit_price", "quantity"]), made_of("line_total", ["net"])])
    w = ask(bp, tmp_path, dict.fromkeys(EVERYBODY, set()))
    assert figures(bp, ["owner"]) == [1]
    w.data.put("sales_order", "SO", places=("main_warehouse",), **SUMS)
    assert code(w.call("warehouse_keeper", "sales_order.list", {"order_by": {"field": "subtotal"}})) == "ok"


def test_an_amount_that_names_the_link_follows_the_item(mini, tmp_path):
    """Nor does the sales rep get it, from whom the plan hides something else: a link does not say how far the code reads on."""
    line = {"lines.line_total"} | TOTALS
    ask(sold(mini, line=[made_of("line_total", ["item", "quantity"])]), tmp_path, {
        "owner": set(), "accountant": line, "sales_rep": line, "warehouse_keeper": line})


def test_an_amount_that_names_a_list_of_links_follows_the_items(mini, tmp_path):
    line = {"lines.line_total", "lines.selling_price"} | TOTALS
    row = entity(mini, "sales_order_line")
    row.update(fields=[f for f in row["fields"] if f["id"] != "item"], relations=[link("goods", "item", many=True)])
    ask(sold(mini, line=[field("selling_price"), made_of("line_total", ["goods", "quantity"])]), tmp_path, {
        "owner": set(), "accountant": line - {"lines.selling_price"}, "sales_rep": line - {"lines.selling_price"}, "warehouse_keeper": line})


# ---- a value of the item under its own name in the rows -----------------------------------------------------------------
def test_a_row_repeats_nothing_that_is_hidden_on_the_item(mini, tmp_path):
    ask(sold(mini, line=[field("selling_price")]), tmp_path, {
        "owner": set(), "accountant": set(), "sales_rep": TOTALS, "warehouse_keeper": {"lines.selling_price"} | TOTALS})


def test_a_row_repeats_nothing_of_what_the_company_pays(mini, tmp_path):
    """Nor is it written into a row, and rows that could hold it are not replaced by somebody who may not send it."""
    kept = {"lines.buying_price"} | TOTALS
    bp = sold(mini, item=[field("buying_price")], line=[field("buying_price")], hides=False)
    w = ask(bp, tmp_path, {"owner": set(), "accountant": set(), "sales_rep": kept, "warehouse_keeper": kept})
    for eid in ("customer", "item", "sales_order"):
        w.data.put(eid, "X", owner="sales_rep")
    new, line = args_for(w.tool("sales_order.create"), links=lambda e: "X"), {"item": "X", "quantity": "1"}
    change = args_for(w.tool("sales_order.update"), rid="X")
    w.data.calls.clear()
    for tool, args, reason in (("sales_order.create", {**new, "lines": [{**line, "buying_price": PRICE}]}, "field_hidden"),
                               ("sales_order.update", {**change, "lines": [line]}, "rows_incomplete")):
        assert code(w.call("sales_rep", tool, args)) != "ok" and why(w) == reason and w.data.calls == [], tool
        assert code(w.call("owner", tool, args)) == "ok", tool
        w.data.calls.clear()
    assert code(w.call("sales_rep", "sales_order.create", {**new, "lines": [line]})) == "ok"


# ---- the child entity itself: its rights, its links, its places ---------------------------------------------------------
@pytest.mark.parametrize("how", ["hiddenFields", "visibleToRoles"])
def test_a_rule_on_a_child_that_no_role_has_a_right_to_counts(mini, tmp_path, how):
    """No role of the sample names the child. A list on its field speaks to all who read the order; a rule needs its own line."""
    if how == "visibleToRoles":
        next(f for f in entity(mini, "sales_order_line")["fields"] if f["id"] == "quantity")[how] = ["owner"]
    else:
        role(mini, "accountant")["permissions"].append({"entity": "sales_order_line", "actions": ["read"], how: ["quantity"]})
    less = {"lines.quantity"} | TOTALS
    narrow = less if how == "visibleToRoles" else TOTALS
    ask(sold(mini), tmp_path, {"owner": set(), "accountant": less, "sales_rep": narrow, "warehouse_keeper": narrow})


def test_rows_that_link_to_a_record_that_no_tool_reads(mini, tmp_path):
    """Nobody can say what such a record holds: the total stays with whoever has nothing hidden from them."""
    bp = sold(mini, line=[field("rate", "link", target="rate_card")])
    bp["entities"].append({**entity(bp, "sales_order_line"), "id": "rate_card", "fields": [field("amount")]})
    ask(bp, tmp_path, {"owner": set(), "accountant": set(), "sales_rep": TOTALS, "warehouse_keeper": TOTALS})


def test_an_item_named_in_a_row_must_be_one_that_this_person_may_read(mini, tmp_path):
    rep = role(mini, "sales_rep")
    w = World(mini, tmp_path)
    for eid, tenant in (("customer", "t-a"), ("item", "t-a")):
        w.data.put(eid, "X", tenant, owner="rep")
    w.data.put("item", "FOREIGN", "t-b", owner="rep")
    w.member("rep", "sales_rep")
    args = {**args_for(w.tool("sales_order.create"), links=lambda e: "X"), "lines": [{"item": "X", "quantity": "1"}]}
    assert code(w.call("rep", "sales_order.create", args)) == "ok"
    for bad in ("FOREIGN", "NOPE"):
        r = w.call("rep", "sales_order.create", {**args, "lines": [{"item": bad, "quantity": "1"}]})
        assert code(r) == "not_found" and r["error"]["details"]["fields"] == ["/lines/0/item"], bad
    rep["permissions"] = [p for p in rep["permissions"] if p["entity"] != "item"]
    (tmp_path / "less").mkdir()
    less = World(mini, tmp_path / "less")
    less.data.records.update(w.data.records)
    less.member("rep", "sales_rep")
    assert code(less.call("rep", "sales_order.create", args)) == "not_found" and less.data.calls == []


def test_a_place_in_a_row_is_judged_like_one_on_the_document(mini, tmp_path):
    """The keeper of one warehouse may make orders here; each line names the warehouse it leaves from."""
    known = [x["id"] for x in mini["locations"]]
    away = {**next(x for x in mini["locations"] if x["id"] == "main_warehouse"), "id": "far_warehouse"}
    mini["locations"].append(away)
    options = [{"value": i, "labels": {"ar": i, "en": i}} for i in (*known, "far_warehouse")]
    entity(mini, "sales_order_line")["fields"].append(field("warehouse", "select", options=options))
    keeper = role(mini, "warehouse_keeper")
    keeper["permissions"] = [{"entity": e, "actions": ["read", "create"]} for e in ("item", "sales_order")]
    order = entity(mini, "sales_order")
    order["fields"] = [f for f in order["fields"] if f["id"] != "customer"]
    mini["reports"] = []
    w = World(mini, tmp_path)
    w.member("keeper", "warehouse_keeper")
    w.data.put("item", "X", owner="boss")
    args = args_for(w.tool("sales_order.create"), links=lambda e: "X")
    for place, want in (("main_warehouse", "ok"), ("far_warehouse", "permission_denied")):
        r = w.call("keeper", "sales_order.create", {**args, "lines": [{"item": "X", "quantity": "1", "warehouse": place}]})
        assert code(r) == want, (place, r)
    assert why(w) == "place" and r["error"]["details"]["fields"] == ["/lines/0/warehouse"]


# ---- rings through such rows --------------------------------------------------------------------------------------------
def test_a_ring_through_the_link_in_a_row_is_marked(mini, tmp_path):
    """The item holds what its last order came to, and the lines of that order are counted from the item."""
    sold(mini, item=[field("last_order", "link", target="sales_order"), made_of("last_value", ["last_order"])],
         line=[made_of("line_total", ["item", "quantity"])])
    ask(mini, tmp_path, {"owner": set(), "warehouse_keeper": {"lines.line_total"} | TOTALS})
    get = next(t for t in generate_tool_api(mini).tools if t["name"] == "sales_order.get")["output_schema"]["properties"]
    assert "*" in get["subtotal"]["x-made-of"]
