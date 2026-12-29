"""OPR-004 (ADR-0153 items 11 and 14): the rows of a document are an entity of their own that links to the item, as in the
sample plan since engine adapter contract 0.4.2. What is hidden on the item does not come back through such rows. Every way is
asked: get, list, order, filter, export, chat, search, the live feed, reports and figures. Made-up data."""
import json

import pytest
from authz_world import World, args_for, code
from hidden_reference import classes, field, made_of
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
UNSAID = {"no amount": [], "a price and no amount": [field("unit_price")], "an unexplained amount": [made_of("line_total", None)],
          "an amount made of a number": [made_of("line_total", ["quantity"])]}


@pytest.mark.parametrize("rows", UNSAID)
def test_a_total_tells_the_price_of_the_item_that_the_rows_link_to(mini, tmp_path, rows):
    """With one line the subtotal is the selling price, which the plan hides from the keeper. The rows do not say what a line
    comes to, so the amount can only come from the item. The sales rep may see that price. The accountant may not read items,
    holds no rule, and gets the whole order from the plan."""
    dark = {"lines.line_total"} if rows == "an unexplained amount" else set()  # `*`: hidden from whom anything is hidden
    ask(sold(mini, line=UNSAID[rows]), tmp_path, {
        "owner": set(), "accountant": set(), "sales_rep": dark | (TOTALS if dark else set()), "warehouse_keeper": dark | TOTALS})


def test_rows_that_say_what_a_line_comes_to_are_believed(mini, tmp_path):
    """As in the trading plan: a typed price times a quantity. The plan does not hide that price from the keeper."""
    bp = sold(mini, line=[field("unit_price"), made_of("net", ["unit_price", "quantity"]), made_of("line_total", ["net"])])
    w = ask(bp, tmp_path, dict.fromkeys(EVERYBODY, set()))
    assert figures(bp, ["owner"]) == [1]
    w.data.put("sales_order", "SO", places=("main_warehouse",), **SUMS)
    assert code(w.call("warehouse_keeper", "sales_order.list", {"order_by": {"field": "subtotal"}})) == "ok"


def test_an_amount_that_names_the_link_follows_the_item(mini, tmp_path):
    line = {"lines.line_total"} | TOTALS
    ask(sold(mini, line=[made_of("line_total", ["item", "quantity"])]), tmp_path, {
        "owner": set(), "accountant": line, "sales_rep": set(), "warehouse_keeper": line})


def test_what_the_company_pays_for_the_item_stays_out_of_the_total(mini, tmp_path):
    """Item 11: the plan hides nothing, and a narrower scope than the company gets no buying price."""
    ask(sold(mini, item=[field("buying_price")], hides=False), tmp_path, {
        "owner": set(), "accountant": set(), "sales_rep": TOTALS, "warehouse_keeper": TOTALS})


# ---- a value of the item under its own name in the rows -----------------------------------------------------------------
def test_a_row_repeats_nothing_that_is_hidden_on_the_item(mini, tmp_path):
    ask(sold(mini, line=[field("selling_price")]), tmp_path, {
        "owner": set(), "accountant": set(), "sales_rep": set(), "warehouse_keeper": {"lines.selling_price"} | TOTALS})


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
    narrow = less if how == "visibleToRoles" else set()
    ask(sold(mini), tmp_path, {"owner": set(), "accountant": less, "sales_rep": narrow, "warehouse_keeper": narrow | TOTALS})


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
    """The item holds what its last order came to, and that order is counted from the item."""
    sold(mini, item=[field("last_order", "link", target="sales_order"), made_of("last_value", ["last_order"])])
    ask(mini, tmp_path, {"owner": set(), "warehouse_keeper": TOTALS})
    get = next(t for t in generate_tool_api(mini).tools if t["name"] == "sales_order.get")["output_schema"]["properties"]
    assert "*" in get["subtotal"]["x-made-of"]
