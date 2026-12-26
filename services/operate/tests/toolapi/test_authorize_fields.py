"""OPR-004: which fields a caller sees and writes: on the record, on the rows inside it, with several roles, and in the
item list that everybody shares. Made-up data."""
import copy

import pytest
from authz_world import World, args_for, code

from toolapi.authorize import _paid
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
        assert len(record["lines"]) == 2 and all(set(x) == {"item", "quantity", "line_total", "description"} for x in record["lines"])
    assert w.call("boss", "sales_order.get", {"id": "SO"})["result"]["lines"][1]["unit_price"] == PRICE


@pytest.mark.parametrize("how", HIDE)
def test_a_hidden_field_of_a_row_is_not_written_and_not_named(bp, tmp_path, how):
    mark(bp, how, "unit_price")
    w = world(bp, tmp_path)
    r = w.call("rep", "sales_order.create", order(w))
    assert code(r) == "permission_denied" and r["error"]["details"] == {} and why(w) == "field_hidden"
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
    assert code(w.call("rep", "sales_order.create", order(w))) == "permission_denied" and w.data.calls == []
    assert ("lines" in w.call("rep", "sales_order.get", {"id": "SO"})["result"]) is (how == "readOnlyFields")


def test_a_hidden_field_of_a_row_holds_back_exports_and_reports(bp, tmp_path):
    mark(bp, "hiddenFields", "unit_price", "accountant")
    w = world(bp, tmp_path)
    w.member("books", "accountant")
    report = next(r["id"] for r in bp["reports"] if "accountant" in r["visibleToRoles"])
    assert code(w.call("books", "sales_order.export", args_for(w.tool("sales_order.export")))) == "permission_denied"
    assert code(w.call("books", "report.run", {"report_id": report})) == "permission_denied" and w.data.calls == []


def test_the_minimal_sample_hides_the_price_on_an_order_line_from_the_keeper(mini, tmp_path):
    """Its order lines are made of the item itself, whose selling price the keeper may not see. This plan has no field for
    the place of an order, so the test puts it in the keeper's warehouse."""
    w = World(mini, tmp_path)
    w.member("keeper", "warehouse_keeper")
    w.data.put("sales_order", "SO", places=("main_warehouse",), lines=[{"item_name": "Pen", "selling_price": PRICE}])
    assert w.call("keeper", "sales_order.get", {"id": "SO"})["result"]["lines"] == [{"item_name": "Pen"}]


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
def test_a_field_one_role_hides_stays_hidden_in_every_answer(bp, tmp_path):
    """The accountant may change a customer. The auditor may only read, and here does not see the VAT number."""
    role(bp, "auditor")["canUseChatActions"] = True  # a role that may not use the chat gives no tool and no rule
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
    assert code(w.call("both", "customer.update", {**args, "vat_number": "1"})) == "permission_denied" and w.data.calls == []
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
        assert code(r) == "permission_denied" and r["error"]["details"] == {}, args  # neither a filter nor an order tells it
    assert len(w.data.calls) == len(asked) and code(w.call("rep", "item.list", {"order_by": {"field": "colour"}})) == "ok"


@pytest.mark.parametrize("shape", [
    {"type": "object", "properties": {"currency": {}, "value": {}}}, {"type": "integer"}, {"type": "number"}, {"type": "array"},
    {"type": ["string", "null"]}, {}])
def test_a_shape_that_is_not_plain_stays_out_of_a_shared_record(shape):
    """Also under a listed number's name: the value of the stock is not the stock."""
    props = {"id": {"type": "string", "pattern": "x"}, "total_stock": shape, "colour": shape, "unit": {"type": "string"}}
    assert _paid({"output_schema": {"properties": props}}) == {"total_stock", "colour"}


def test_two_roles_with_different_scopes_share_the_item_list(bp, tmp_path):
    w = world(bp, tmp_path)
    w.member("two", "branch_sales_manager", "warehouse_keeper")
    w.data.put("item", "PEN", item_name="Pen", selling_price=PRICE)
    r = w.call("two", "item.get", {"id": "PEN"})
    assert code(r) == "ok" and set(r["result"]) == {"id", "version", "item_name"}  # the price is hidden from one of them
    assert code(w.call("two", "sales_order.get", {"id": "SO"})) == "permission_denied"
