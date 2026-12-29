"""OPR-004: which fields a caller sees and writes: on the record, on the rows inside it, with several roles, and in the
item list that everybody shares. Made-up data."""
import copy

import pytest
from authz_world import World, args_for, code

from toolapi.made_of import paid
from toolapi.check import check_tool_api
from toolapi.generate import generate_tool_api

LINE = "sales_order_line"
PRICE = {"currency": "SAR", "value": "12"}
HIDE = ["hiddenFields", "visibleToRoles"]
JED = ("branch_jeddah", "wh_jeddah")


def role(bp, rid):
    return next(r for r in bp["roles"] if r["id"] == rid)


def entity(bp, eid):
    return next(e for e in bp["entities"] if e["id"] == eid)


def item_rows(mini):
    """The minimal plan with order lines made of the item itself, as the sample was before engine adapter contract 0.4.2. The
    plan format still has such rows; rows that link to the item instead: `test_authorize_linked_rows.py`."""
    entity(mini, "sales_order")["relations"][0]["target"] = "item"
    return mini


def mark(bp, how, field, who="sales_rep", eid=LINE):
    """Hide or lock one field for one role, in one of the ways a plan can say it."""
    if how == "visibleToRoles":
        next(f for f in entity(bp, eid)["fields"] if f["id"] == field)[how] = [r["id"] for r in bp["roles"] if r["id"] != who]
        return
    rows = role(bp, who)["permissions"]
    row = next((p for p in rows if p["entity"] == eid), None)
    if row is None:
        rows.append(row := {"entity": eid, "actions": ["read"]})
    row[how] = [*row.get(how, []), field]


def world(bp, folder, **kw):
    w = World(bp, folder, **kw)
    w.member("rep", "sales_rep")
    w.member("boss", "owner")
    for eid in ("customer", "item"):
        w.data.put(eid, "X", owner="rep")
    w.data.put("sales_order", "SO", owner="rep", places=JED, notes="n",
               lines=[{"item": "X", "quantity": "1", "unit_price": PRICE, "line_total": PRICE, "description": "d"}] * 2)
    return w


def order(w, tool="sales_order.create", **line):
    args = args_for(w.tool(tool), JED, lambda e: "X", "SO")
    if tool.endswith("create") or line:
        args["lines"] = [{"item": "X", "quantity": "1", "unit_price": PRICE, **line}]
    return args


def why(w):
    return w.audit.records[-1]["denied_by"]


# ---- the rows inside a record -------------------------------------------------------------------------------------------
@pytest.mark.parametrize("how", HIDE)
def test_a_hidden_field_of_a_row_is_never_shown(bp, tmp_path, how):
    mark(bp, how, "unit_price")
    w = world(bp, tmp_path)
    seen = [w.call("rep", "sales_order.get", {"id": "SO"})["result"],
            w.call("rep", "sales_order.list", {})["result"]["rows"][0],
            w.call("rep", "sales_order.update", order(w, "sales_order.update"))["result"]]
    for record in seen:
        assert len(record["lines"]) == 2 and all(set(x) == {"item", "quantity", "description"} for x in record["lines"])
    assert w.call("boss", "sales_order.get", {"id": "SO"})["result"]["lines"][1]["unit_price"] == PRICE


@pytest.mark.parametrize("how", HIDE)
def test_a_hidden_field_of_a_row_is_not_written_and_not_named(bp, tmp_path, how):
    mark(bp, how, "unit_price")
    w = world(bp, tmp_path)
    r = w.call("rep", "sales_order.create", order(w))
    assert code(r) == "invalid_arguments" and r["error"]["details"] == {"fields": ["/lines/0"]} and why(w) == "field_hidden"
    assert w.data.calls == [] and code(w.call("boss", "sales_order.create", order(w))) == "ok"


def test_a_locked_field_of_a_row_is_not_written(bp, tmp_path):
    mark(bp, "readOnlyFields", "discount_percent")
    w = world(bp, tmp_path)
    args = order(w)
    args["lines"].append({**args["lines"][0], "discount_percent": "99"})
    r = w.call("rep", "sales_order.create", args)
    assert code(r) == "permission_denied" and r["error"]["details"]["fields"] == ["/lines/1/discount_percent"]
    assert w.data.calls == [] and code(w.call("rep", "sales_order.create", order(w))) == "ok"
    assert w.call("rep", "sales_order.get", {"id": "SO"})["result"]["lines"][0]["unit_price"] == PRICE  # still read


@pytest.mark.parametrize("how", HIDE + ["readOnlyFields"])
def test_rows_are_not_replaced_by_someone_who_cannot_write_all_of_them(bp, tmp_path, how):
    """Rows have no id, so a change sends them all again: a value the person may not send would be lost."""
    mark(bp, how, "discount_percent")
    w = world(bp, tmp_path)
    r = w.call("rep", "sales_order.update", order(w, "sales_order.update", quantity="2"))
    assert code(r) == "permission_denied" and why(w) == "rows_incomplete" and w.data.calls == []
    assert code(w.call("rep", "sales_order.update", {**order(w, "sales_order.update"), "notes": "new"})) == "ok"
    assert code(w.call("boss", "sales_order.update", order(w, "sales_order.update", quantity="2"))) == "ok"


def test_a_computed_field_of_a_row_does_not_stop_a_change(bp, tmp_path):
    mark(bp, "hiddenFields", "line_total")
    w = world(bp, tmp_path)
    r = w.call("rep", "sales_order.update", order(w, "sales_order.update", quantity="2"))
    assert code(r) == "ok" and all("line_total" not in x for x in r["result"]["lines"])


@pytest.mark.parametrize("how", ["hiddenFields", "readOnlyFields"])
def test_all_rows_can_be_hidden_or_locked_at_once(bp, tmp_path, how):
    mark(bp, how, "lines", eid="sales_order")
    w = world(bp, tmp_path)
    assert code(w.call("rep", "sales_order.create", order(w))) != "ok" and w.data.calls == []
    assert why(w) == ("field_hidden" if how == "hiddenFields" else "field_read_only")
    assert ("lines" in w.call("rep", "sales_order.get", {"id": "SO"})["result"]) is (how == "readOnlyFields")


def test_a_hidden_field_of_a_row_holds_back_exports_and_reports(bp, tmp_path):
    mark(bp, "hiddenFields", "unit_price", "accountant")
    w = world(bp, tmp_path)
    w.member("books", "accountant")
    report = next(r["id"] for r in bp["reports"] if "accountant" in r["visibleToRoles"])
    assert code(w.call("books", "sales_order.export", args_for(w.tool("sales_order.export")))) == "permission_denied"
    assert code(w.call("books", "report.run", {"report_id": report})) == "permission_denied" and w.data.calls == []


def test_rows_made_of_the_item_hide_its_price_from_the_keeper(mini, tmp_path):
    """The keeper may not see the selling price of an item. This plan has no field for the place of an order, so the test puts
    it in the keeper's warehouse."""
    w = World(item_rows(mini), tmp_path)
    w.member("keeper", "warehouse_keeper")
    w.data.put("sales_order", "SO", places=("main_warehouse",), lines=[{"item_name": "Pen", "selling_price": PRICE}])
    assert w.call("keeper", "sales_order.get", {"id": "SO"})["result"]["lines"] == [{"item_name": "Pen"}]


PAYS = {"buying_price": ("money", PRICE), "margin_rate": ("percent", "40"), "supplier_name": ("string", "Pens Ltd")}


def bought(mini, folder):
    """The minimal plan with order lines made of the item, and with what the company pays added to the item."""
    item = entity(item_rows(mini), "item")
    item["fields"] += [{"id": f, "type": t, "labels": item["labels"]} for f, (t, _) in PAYS.items()]
    item["relations"] = [{"id": "sources", "kind": "reference", "cardinality": "many", "target": "customer"}]
    w = World(mini, folder)
    for who, *held in (("rep", "sales_rep"), ("keeper", "warehouse_keeper"), ("boss", "owner"), ("books", "accountant")):
        w.member(who, *held)
    paid = {**{f: v for f, (_, v) in PAYS.items()}, "sources": ["X"]}
    w.data.put("customer", "X", owner="rep")
    w.data.put("item", "PEN", item_name="Pen", selling_price=PRICE, **paid)
    w.data.put("sales_order", "SO", owner="rep", places=("main_warehouse",),
               lines=[{"item_name": "Pen", "selling_price": PRICE, **paid}] * 2)
    return w, {"item_name", "selling_price"}, {"item_name", "selling_price", *paid}


def test_what_the_company_pays_stays_out_of_rows_made_of_the_item(mini, tmp_path):
    """As on `item.get` and `item.list`: a narrow scope never gets it, also when the plan has no rule for it."""
    w, plain, everything = bought(mini, tmp_path)

    def lines(who, tool, args):
        r = w.call(who, tool, args)
        assert code(r) == "ok", (who, tool, r)
        return [set(x) for x in (r["result"]["rows"][0] if tool.endswith("list") else r["result"])["lines"]]
    change = args_for(w.tool("sales_order.update"), rid="SO")
    for tool, args in (("sales_order.get", {"id": "SO"}), ("sales_order.list", {}), ("sales_order.update", change)):
        assert lines("rep", tool, args) == [plain] * 2 and lines("boss", tool, args) == [everything] * 2, tool
    assert lines("keeper", "sales_order.get", {"id": "SO"}) == [plain - {"selling_price"}] * 2
    assert set(w.call("rep", "item.get", {"id": "PEN"})["result"]) == {"id", "version", *plain}
    assert lines("books", "sales_order.get", {"id": "SO"}) == [everything] * 2


def test_who_reads_items_with_a_narrow_scope_gets_no_buying_price_on_an_order_either(mini, tmp_path):
    """The accountant reads orders of the whole company and no items; a second role gives the items, for one's own only."""
    mini["roles"].append({**copy.deepcopy(role(mini, "sales_rep")), "id": "item_reader",
                          "permissions": [{"entity": "item", "actions": ["read"]}]})
    w, plain, everything = bought(mini, tmp_path)
    w.member("both", "accountant", "item_reader")
    assert not set(PAYS) & set(w.call("both", "item.get", {"id": "PEN"})["result"])
    assert set(w.call("both", "sales_order.get", {"id": "SO"})["result"]["lines"][0]) == plain
    assert code(w.call("both", "sales_order.export", args_for(w.tool("sales_order.export")))) == "permission_denied"
    assert set(w.call("books", "sales_order.get", {"id": "SO"})["result"]["lines"][0]) == everything


@pytest.mark.parametrize("field", ["selling_price", "buying_price"])
@pytest.mark.parametrize("how", HIDE)
def test_what_a_second_role_hides_on_the_item_is_hidden_in_rows_made_of_it(mini, tmp_path, how, field):
    """The accountant reads orders of the whole company and no items; the other role reads all items but not this field."""
    mini["roles"].append({**copy.deepcopy(role(mini, "accountant")), "id": "item_reader",
                          "permissions": [{"entity": "item", "actions": ["read"]}]})
    item = entity(mini, "item")
    item["fields"].append({"id": "buying_price", "type": "money", "labels": item["labels"]})
    mark(item_rows(mini), how, field, "item_reader", "item")
    w = World(mini, tmp_path)
    w.member("both", "accountant", "item_reader")
    w.member("books", "accountant")
    row = {"item_name": "Pen", "selling_price": PRICE, "buying_price": PRICE}
    w.data.put("item", "PEN", **row)
    w.data.put("sales_order", "SO", lines=[row] * 2)
    assert set(w.call("both", "item.get", {"id": "PEN"})["result"]) == {"id", "version", *row} - {field}
    for tool, args in (("sales_order.get", {"id": "SO"}), ("sales_order.list", {})):
        def lines(who):
            result = w.call(who, tool, args)["result"]
            return [set(x) for x in (result["rows"][0] if "rows" in result else result)["lines"]]
        assert lines("both") == [set(row) - {field}] * 2 and lines("books") == [set(row)] * 2, tool
    export = args_for(w.tool("sales_order.export"))
    assert code(w.call("both", "sales_order.export", export)) == "permission_denied"
    assert code(w.call("books", "sales_order.export", export)) == "ok"


def test_who_may_not_read_items_is_judged_by_the_scope_on_the_order(mini, tmp_path):
    rep = role(mini, "sales_rep")
    rep["permissions"] = [p for p in rep["permissions"] if p["entity"] != "item"]
    w, plain, _ = bought(mini, tmp_path)
    assert code(w.call("rep", "item.get", {"id": "PEN"})) == "permission_denied"
    assert set(w.call("rep", "sales_order.get", {"id": "SO"})["result"]["lines"][0]) == plain


def test_a_required_buying_price_keeps_a_narrow_scope_from_making_the_document(mini, tmp_path):
    item = entity(item_rows(mini), "item")
    item["fields"].append({"id": "buying_price", "type": "money", "labels": item["labels"], "required": True})
    w = World(mini, tmp_path)
    w.member("rep", "sales_rep")
    w.member("boss", "owner")
    w.data.put("customer", "X", owner="rep")
    schema = w.tool("sales_order.create")["input_schema"]["properties"]["lines"]
    line = args_for({"input_schema": schema["items"]})
    args = {**args_for(w.tool("sales_order.create"), links=lambda e: "X"), "lines": [line]}
    assert code(w.call("rep", "sales_order.create", args)) == "invalid_arguments" and why(w) == "field_hidden"
    del line["buying_price"]
    assert code(w.call("rep", "sales_order.create", args)) == "invalid_arguments" and w.data.calls == []
    assert code(w.call("boss", "sales_order.create", {**args, "lines": [{**line, "buying_price": PRICE}]})) == "ok"


def test_what_the_company_pays_is_not_written_into_such_rows(mini, tmp_path):
    w, _, _ = bought(mini, tmp_path)
    line = {"item_code": "P", "item_name": "Pen", "unit": w.tool("sales_order.create")["input_schema"]["properties"]["lines"][
        "items"]["properties"]["unit"]["enum"][0]}
    args = {**args_for(w.tool("sales_order.create"), links=lambda e: "X"), "lines": [line]}
    assert code(w.call("rep", "sales_order.create", args)) == "ok"
    change = {**args_for(w.tool("sales_order.update"), rid="SO"), "lines": [line]}
    w.data.calls.clear()
    assert code(w.call("rep", "sales_order.create", {**args, "lines": [{**line, "buying_price": PRICE}]})) != "ok"
    assert why(w) == "field_hidden" and w.data.calls == []
    assert code(w.call("rep", "sales_order.update", change)) == "permission_denied" and why(w) == "rows_incomplete"
    assert w.data.calls == [] and code(w.call("boss", "sales_order.update", change)) == "ok"


def test_the_answer_to_a_change_of_ones_own_item_shows_no_more_than_reading_it(mini, tmp_path):
    held = role(mini, "sales_rep")["permissions"]
    next(p for p in held if p["entity"] == "item")["actions"] = ["read", "create", "update"]
    w, _, _ = bought(mini, tmp_path)
    w.data.put("item", "OWN", owner="rep", item_name="Pen", buying_price=PRICE, sources=["X"])
    change = args_for(w.tool("item.update"), rid="OWN")
    for tool, args in (("item.get", {"id": "OWN"}), ("item.update", change), ("item.update", {**change, "buying_price": PRICE})):
        r = w.call("rep", tool, args)
        assert code(r) == "ok" and set(r["result"]) == {"id", "version", "item_name"}, tool
    w.data.put("item", "OWN", owner="boss", item_name="Pen", buying_price=PRICE)
    assert "buying_price" in w.call("boss", "item.update", change)["result"]


def test_rows_hold_no_further_rows_and_a_link_shows_only_an_id(mini):
    """So one level is enough: the plan format has no other way to put fields of an item into a document."""
    offers = [{"id": "offers", "kind": "child_table", "cardinality": "many", "target": "customer"}]
    for bp, rows in ((copy.deepcopy(mini), LINE), (item_rows(copy.deepcopy(mini)), "item")):
        entity(bp, rows)["relations"] = offers
        assert {i.code for i in generate_tool_api(bp).errors} == {"TAPI-REF-002"}, rows
    entity(mini, "sales_invoice")["relations"] = [{"id": "sold", "kind": "reference", "cardinality": "many", "target": "item"}]
    get = next(t for t in generate_tool_api(mini).tools if t["name"] == "sales_invoice.get")
    sold = get["output_schema"]["properties"]["sold"]
    assert sold["items"]["type"] == "string" and "properties" not in sold["items"] and "x-rows-of" not in sold


@pytest.mark.parametrize("name", [None, "", "Item", ["item"]])
def test_rows_that_do_not_say_what_they_are_made_of_are_refused(mini, tmp_path, name):
    w = World(mini, tmp_path)
    w.member("boss", "owner")
    w.data.put("sales_order", "SO")
    defs = generate_tool_api(mini).definition_set()
    assert check_tool_api(defs) == []
    for tools in (defs["tools"], w.plans["t-a"].tools):
        for t in tools:
            record = t["output_schema"]["properties"].get("rows", {}).get("items") or t["output_schema"]
            if t["entity"] == "sales_order" and "lines" in record["properties"]:
                record["properties"]["lines"]["x-rows-of"] = name
                if name is None:
                    del record["properties"]["lines"]["x-rows-of"]
    assert "TAPI-SHAPE-005" in {i.code for i in check_tool_api(defs)}
    if name == "Item":
        return  # text that is no entity id: only the check of the stored set can tell
    w.service = w.make_service(w.plans["t-a"].tools)
    assert code(w.call("boss", "sales_order.get", {"id": "SO"})) == "permission_denied" and why(w) == "tool_unreadable"
    assert w.data.calls == []


@pytest.mark.parametrize("how", ["hiddenFields", "readOnlyFields"])
@pytest.mark.parametrize("eid", [LINE, "customer"])
def test_a_rule_for_a_field_that_is_not_there_gives_no_tools(bp, how, eid):
    mark(bp, how, "unit_prize", eid=eid)
    made = generate_tool_api(bp)
    assert not made.ok and [i.code for i in made.errors] == ["TAPI-REF-001"] and "unit_prize" in made.errors[0].fact


def test_the_checker_reads_rules_for_rows_and_refuses_sets_from_before_them(bp):
    mark(bp, "hiddenFields", "unit_price")
    defs = generate_tool_api(bp).definition_set()
    get = next(t for t in defs["tools"] if t["name"] == "sales_order.get")
    assert get["field_access"]["hidden_by_role"]["sales_rep"] == ["lines.unit_price"]
    assert check_tool_api(defs) == []
    assert "TAPI-SHAPE-003" in {i.code for i in check_tool_api({**defs, "toolApiVersion": "0.2.0"})}
    for bad in ("lines.", ".unit_price", "lines.unit_price.value", "lines unit_price", "Lines.unit_price"):
        broken = copy.deepcopy(defs)
        next(t for t in broken["tools"] if t["name"] == "sales_order.get")["field_access"]["hidden_by_role"]["sales_rep"] = [bad]
        assert "TAPI-SHAPE-005" in {i.code for i in check_tool_api(broken)}


# ---- several roles ------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("chat", [True, False])
def test_a_field_one_role_hides_stays_hidden_in_every_answer(bp, tmp_path, chat):
    """The accountant may change a customer. The auditor may only read, and here does not see the VAT number. A role that the
    chat may not act for gives no tool; what it hides stays hidden."""
    role(bp, "auditor")["canUseChatActions"] = chat
    mark(bp, "hiddenFields", "vat_number", "auditor", "customer")
    w = world(bp, tmp_path)
    w.member("both", "accountant", "auditor")
    w.member("books", "accountant")
    w.data.put("customer", "C", customer_name="Sample", vat_number="300000000000003")
    args = args_for(w.tool("customer.update"), rid="C")
    for tool, a in (("customer.get", {"id": "C"}), ("customer.update", args)):
        assert "vat_number" in w.call("books", tool, a)["result"]
        assert "vat_number" not in w.call("both", tool, a)["result"]
    w.data.calls.clear()
    assert code(w.call("both", "customer.update", {**args, "vat_number": "1"})) == "invalid_arguments" and w.data.calls == []
    assert code(w.call("both", "customer.export", args_for(w.tool("customer.export")))) == "permission_denied"
    report = next(r["id"] for r in bp["reports"] if "accountant" in r["visibleToRoles"] and "auditor" not in r["visibleToRoles"])
    assert code(w.call("books", "report.run", {"report_id": report})) == "ok"
    assert code(w.call("both", "report.run", {"report_id": report})) == "permission_denied"


# ---- the shared item list -----------------------------------------------------------------------------------------------
@pytest.fixture
def shop(bp, tmp_path):
    w = world(bp, tmp_path)
    w.member("branch", "branch_sales_manager")
    w.member("keeper", "warehouse_keeper")
    for eid in ("item", "price_list", "customer", "supplier"):
        w.data.put(eid, "PEN", owner="boss", item_name="Pen", cost_price=PRICE, selling_price=PRICE)  # no place: none has one
    w.data.put("item", "FOREIGN", tenant="t-b", owner="rep")
    return w


@pytest.mark.parametrize("who", ["rep", "branch", "keeper"])
def test_everybody_who_may_read_items_reads_all_of_them(shop, who):
    got = shop.call(who, "item.get", {"id": "PEN"})
    assert code(got) == "ok" and got["result"]["item_name"] == "Pen" and "cost_price" not in got["result"]
    assert ("selling_price" in got["result"]) is (who != "keeper")  # hidden from the keeper by the plan
    rows = shop.call(who, "item.list", {})["result"]["rows"]
    assert [r["id"] for r in rows] == ["PEN", "X"] and not any("cost_price" in r for r in rows)
    sent = shop.data.tools[-1]["requires"]["scopes_by_role"]
    assert list(sent.values()) == [{"type": "company"}]  # the engine port must not cut the list down again
    foreign, gone = (shop.call(who, "item.get", {"id": i}) for i in ("FOREIGN", "NOPE"))
    assert code(foreign) == "not_found" and foreign["error"] == gone["error"]


def test_only_reading_items_is_shared(bp, tmp_path):
    item = entity(bp, "item")  # without a cost there is nothing to hide, so only the scope is left to stop an export
    item["fields"] = [f for f in item["fields"] if f["id"] != "cost_price"]
    for p in (p for r in bp["roles"] for p in r["permissions"]):
        p["hiddenFields"] = [f for f in p.get("hiddenFields", []) if f != "cost_price"]
    role(bp, "sales_rep")["permissions"] = [p for p in role(bp, "sales_rep")["permissions"] if p["entity"] != "item"]
    role(bp, "sales_rep")["permissions"].append({"entity": "item", "actions": ["read", "create", "update", "export"]})
    w = world(bp, tmp_path)
    w.data.put("item", "PEN", owner="boss")
    assert code(w.call("rep", "item.get", {"id": "PEN"})) == "ok"
    assert code(w.call("rep", "item.update", args_for(w.tool("item.update"), rid="PEN"))) == "not_found"
    assert code(w.call("rep", "item.export", args_for(w.tool("item.export")))) == "permission_denied"


@pytest.mark.parametrize("who,entities", [("rep", ("customer", "price_list")), ("branch", ("customer", "price_list")),
                                          ("keeper", ())])
def test_customers_suppliers_and_price_lists_are_not_shared(shop, who, entities):
    for eid in entities:
        assert code(shop.call(who, f"{eid}.get", {"id": "PEN"})) == "not_found", eid
        assert code(shop.call(who, f"{eid}.list", {})) == "not_found", eid  # this engine returns rows it should not
    assert code(shop.call(who, "supplier.get", {"id": "PEN"})) == "permission_denied"


def test_an_item_named_in_a_form_may_be_anybodys(shop):
    args = args_for(shop.tool("stock_transfer.create"), ("wh_jeddah",), lambda e: "PEN")
    assert code(shop.call("keeper", "stock_transfer.create", args)) == "ok"
    args["lines"][0]["item"] = "FOREIGN"
    assert code(shop.call("keeper", "stock_transfer.create", args)) == "not_found"
    args = {**order(shop), "customer": "PEN"}
    assert code(shop.call("rep", "sales_order.create", args)) == "not_found"  # the customer still has to be the rep's own


# What a plan may add to an item and a caller with a narrow scope does not get: every number that is not on the short list,
# a link to another record, a file, and text whose name speaks of a price or a supplier.
UNSHOWN = {
    "import_duty": ("money", PRICE, "eq"), "margin_rate": ("percent", "40", "gt"), "buy_rate": ("decimal", "7.50", "gt"),
    "avg_rate": ("percent", "12", "gt"), "last_fils": ("integer", 750, "gt"), "made_by": ("link", "SUP", "eq"),
    "supplier_name": ("string", "Pens Ltd", "eq"), "buying_note": ("text", "7.50 each", None),
    "invoice_scan": ("attachment", "FILE-1", None)}


def test_the_shared_item_never_shows_what_the_company_pays(bp, tmp_path):
    """Also when the plan forgets to hide it: only listed numbers, plain text, choices, dates and yes or no are shown."""
    fields = entity(bp, "item")["fields"]
    cost = next(f for f in fields if f["id"] == "cost_price")
    cost.pop("visibleToRoles")
    fields += [{"id": f, "type": t, "labels": cost["labels"], **({"target": "supplier"} if t == "link" else {})}
               for f, (t, _, _) in UNSHOWN.items()]
    fields += [{"id": "colour", "type": "string", "labels": cost["labels"]}, {"id": "since", "type": "date", "labels": cost["labels"]}]
    entity(bp, "item")["relations"] = [{"id": "special", "kind": "child_table", "cardinality": "many", "target": "price_list_item"}]
    for r in bp["roles"]:
        for p in r["permissions"]:
            if p["entity"] == "item":
                p.pop("hiddenFields", None)
    w = world(bp, tmp_path)
    plain = {"item_name": "Pen", "colour": "blue", "since": "2026-01-01", "unit": "piece", "disabled": False,
             "selling_price": PRICE, "vat_rate": "15", "reorder_level": "5", "total_stock": "9"}
    w.data.put("item", "PEN", **plain, cost_price=PRICE, special=[{"item": "X"}], **{f: v for f, (_, v, _) in UNSHOWN.items()})
    shown = {"id", "version", *plain}
    assert set(w.call("rep", "item.get", {"id": "PEN"})["result"]) == shown
    assert set(w.call("rep", "item.list", {})["result"]["rows"][0]) == shown
    assert set(w.call("boss", "item.get", {"id": "PEN"})["result"]) == shown | {"cost_price", "special", *UNSHOWN}
    asked = [{"order_by": {"field": f}} for f, (_, _, op) in UNSHOWN.items() if op] + [
        {"filter": [{"field": f, "op": op, "value": v}]} for f, (t, v, op) in UNSHOWN.items() if op and t != "money"]
    w.data.calls.clear()
    for args in asked:
        assert code(w.call("boss", "item.list", args)) == "ok", args
        r = w.call("rep", "item.list", args)
        assert code(r) == "invalid_arguments" and why(w) == "field_hidden", args  # neither a filter nor an order tells it
    assert len(w.data.calls) == len(asked) and code(w.call("rep", "item.list", {"order_by": {"field": "colour"}})) == "ok"


@pytest.mark.parametrize("shape", [
    {"type": "object", "properties": {"currency": {}, "value": {}}}, {"type": "integer"}, {"type": "number"}, {"type": "array"},
    {"type": ["string", "null"]}, {}])
def test_a_shape_that_is_not_plain_stays_out_of_a_shared_record(shape):
    """Also under a listed number's name: the value of the stock is not the stock."""
    props = {"id": {"type": "string", "pattern": "x"}, "total_stock": shape, "colour": shape, "unit": {"type": "string"}}
    assert paid(props) == {"total_stock", "colour"}


def test_two_roles_with_different_scopes_share_the_item_list(bp, tmp_path):
    w = world(bp, tmp_path)
    w.member("two", "branch_sales_manager", "warehouse_keeper")
    w.data.put("item", "PEN", item_name="Pen", selling_price=PRICE)
    r = w.call("two", "item.get", {"id": "PEN"})
    assert code(r) == "ok" and set(r["result"]) == {"id", "version", "item_name"}  # the price is hidden from one of them
    assert code(w.call("two", "sales_order.get", {"id": "SO"})) == "permission_denied"


# ---- a field one may not know, and a field that is not there ------------------------------------------------------------
def test_a_hidden_field_is_refused_like_one_that_does_not_exist(bp, tmp_path):
    mark(bp, "hiddenFields", "unit_price")
    w = world(bp, tmp_path)
    customer = args_for(w.tool("customer.update"), rid="X")
    line = {"item": "X", "quantity": "1"}
    for tool, hidden, unknown, field in (
            ("customer.update", {**customer, "credit_limit": PRICE}, {**customer, "credit_limits": PRICE}, ""),
            ("sales_order.create", {**order(w), "lines": [{**line, "unit_price": PRICE}]},
             {**order(w), "lines": [{**line, "unit_prices": PRICE}]}, "/lines/0"),
            ("item.list", {"order_by": {"field": "cost_price"}}, {"order_by": {"field": "cost_prices"}}, "/order_by/field"),
            ("item.list", {"filter": [{"field": "cost_price", "op": "eq", "value": "1"}]},
             {"filter": [{"field": "cost_prices", "op": "eq", "value": "1"}]}, "/filter/0/field")):
        one, other = (w.call("rep", tool, a) for a in (hidden, unknown))
        assert one["error"] == other["error"] and one["error"]["details"] == {"fields": [field]}, tool
    assert w.data.calls == []


def test_a_platform_answer_keeps_only_what_the_tool_declares(bp, tmp_path):
    w = world(bp, tmp_path)
    w.member("books", "accountant")
    report = next(r["id"] for r in bp["reports"] if "accountant" in r["visibleToRoles"])
    w.data.result = {"report_id": report, "rows": [{"total": "1"}], "engine_secret": "x", "_debug": {"sql": "select"}}
    assert w.call("books", "report.run", {"report_id": report})["result"] == {"report_id": report, "rows": [{"total": "1"}]}
    w.data.result = [{"total": "1"}]
    assert code(w.call("books", "report.run", {"report_id": report})) == "permission_denied" and why(w) == "result_unreadable"
