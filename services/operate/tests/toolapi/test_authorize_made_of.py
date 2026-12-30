"""OPR-004 (ADR-0153 item 14, Q-1007): a value that code makes out of something hidden is hidden too, one test per kind of
value; and what a plan without hidden fields shows stays as it was. Made-up data."""
import copy
import json

import pytest
from authz_world import World, args_for, code
from test_authorize_fields import HIDE, PRICE, entity, item_rows, mark, order, role, why, world
from test_authorize_table import PLANS, names, plan

from privacy.fields import WITHHELD, filter_result
from toolapi.check import check_tool_api
from toolapi.generate import generate_tool_api
from toolapi.made_of import Hidden, paid

TOTALS = {"subtotal", "vat_amount", "total_amount"}
SUMS = {f: PRICE for f in TOTALS}


def add(bp, eid, fid, kind="money", **more):
    """One more field in the plan; `made=[...]` are its declared inputs, `made=None` says nothing of where it comes from."""
    made = more.pop("made", ())
    say = {"readOnly": True} if made is None else {"readOnly": True, "computed": {"function": "sample.made", "inputs": made}}
    entity(bp, eid)["fields"].append({"id": fid, "type": kind, "labels": {"ar": "حقل", "en": fid}, **({} if made == () else say), **more})


def seen(w, who, tool, rid):
    r = w.call(who, tool, {"id": rid} if tool.endswith("get") else args_for(w.tool(tool), rid=rid) if tool.endswith("update") else {})
    assert code(r) == "ok", (who, tool, r)
    return r["result"]["rows"][0] if tool.endswith("list") else r["result"]


# ---- totals of a document, also in a list and in the answer to a change -------------------------------------------------
def test_the_totals_of_an_order_do_not_tell_a_hidden_price(mini, tmp_path):
    """Rows made of the item: with one line the subtotal is the selling price that the keeper may not see."""
    w = World(item_rows(mini), tmp_path)
    w.member("keeper", "warehouse_keeper")
    w.member("boss", "owner")
    w.data.put("sales_order", "SO", places=("main_warehouse",), order_date="2030-01-15", **SUMS,
               lines=[{"item_name": "Pen", "selling_price": PRICE}])
    for tool in ("sales_order.get", "sales_order.list"):
        got = seen(w, "keeper", tool, "SO")
        assert not TOTALS & set(got) and got["lines"] == [{"item_name": "Pen"}] and got["order_date"] == "2030-01-15"
        assert TOTALS <= set(seen(w, "boss", tool, "SO"))
    w.data.calls.clear()
    for args in ({"order_by": {"field": "total_amount"}}, {"order_by": {"field": "total_amounts"}}):
        r = w.call("keeper", "sales_order.list", args)
        assert code(r) == "invalid_arguments" and r["error"]["details"] == {"fields": ["/order_by/field"]}
    assert w.data.calls == [] and code(w.call("boss", "sales_order.list", {"order_by": {"field": "total_amount"}})) == "ok"


@pytest.mark.parametrize("how", HIDE)
def test_a_hidden_price_on_a_line_hides_what_is_counted_with_it(bp, tmp_path, how):
    """Quantity times price on the line, a margin, and every sum over the lines, down to the total and the change answer."""
    add(bp, "sales_order_line", "margin", "percent", made=["unit_price"])
    add(bp, "sales_order_line", "weight", "decimal", made=["quantity"])
    mark(bp, how, "unit_price")
    w = world(bp, tmp_path)
    line = {"quantity": "2", "unit_price": PRICE, "line_total": PRICE, "margin": "40", "weight": "8"}
    w.data.put("sales_order", "SO", owner="rep", places=("branch_jeddah",), notes="n", **SUMS, lines=[line])
    for tool in ("sales_order.get", "sales_order.list", "sales_order.update"):
        got = seen(w, "rep", tool, "SO")
        assert not TOTALS & set(got) and got["lines"] == [{"quantity": "2", "weight": "8"}] and got["notes"] == "n", tool
        got = seen(w, "boss", tool, "SO")
        assert TOTALS <= set(got) and got["lines"] == [line], tool


def test_a_hidden_table_hides_what_is_counted_over_its_rows(mini, tmp_path):
    role(mini, "accountant")["permissions"] = [{"entity": "sales_order", "actions": ["read"], "hiddenFields": ["lines"]}]
    add(mini, "sales_order", "weight", "decimal")
    add(mini, "sales_order", "freight", made=["weight"])  # the plan says of what, and the rows count too
    w = World(mini, tmp_path)
    w.member("books", "accountant")
    w.data.put("sales_order", "SO", order_date="2030-01-15", lines=[{"item_name": "Pen", "selling_price": PRICE}], weight="8", freight=PRICE, **SUMS)
    assert set(seen(w, "books", "sales_order.get", "SO")) == {"id", "version", "order_date", "weight"}


def test_the_order_of_the_fields_in_the_plan_does_not_matter(bp, tmp_path):
    """Three steps from the hidden limit, and the plan names the last one first."""
    for fid, made in (("third", "second"), ("second", "first"), ("first", "credit_limit")):
        add(bp, "customer", fid, made=[made])
    fields = entity(bp, "customer")["fields"]
    fields[:] = fields[-3:] + fields[:-3]
    w = world(bp, tmp_path)
    steps = dict.fromkeys(("third", "second", "first"), PRICE)
    w.data.put("customer", "C", owner="rep", customer_name="Sample", **steps)
    assert seen(w, "rep", "customer.get", "C") == {"id": "C", "version": 1, "customer_name": "Sample"}
    assert set(steps) <= set(seen(w, "boss", "customer.get", "C"))


def test_a_text_that_holds_the_total_is_hidden_with_it(bp, tmp_path):
    """The code on a tax invoice is a text and holds the total and the tax."""
    mark(bp, "hiddenFields", "unit_price", "accountant", "sales_invoice_line")
    w = world(bp, tmp_path)
    w.member("books", "accountant")
    w.data.put("sales_invoice", "INV", zatca_qr="AQ==", invoice_date="2030-01-15", due_date="2030-02-15", **SUMS)
    assert {"zatca_qr", *TOTALS} & set(seen(w, "books", "sales_invoice.get", "INV")) == set()
    assert {"zatca_qr", *TOTALS} <= set(seen(w, "boss", "sales_invoice.get", "INV"))


# ---- what the company pays, for a narrow scope --------------------------------------------------------------------------
def test_a_margin_and_a_total_do_not_tell_what_the_company_pays(mini, tmp_path):
    add(item_rows(mini), "item", "buying_price")
    add(mini, "item", "grade", "string", made=["buying_price"])
    w = World(mini, tmp_path)
    w.member("rep", "sales_rep")
    w.member("boss", "owner")
    row = {"item_name": "Pen", "selling_price": PRICE, "buying_price": PRICE, "grade": "A 12.00"}
    w.data.put("item", "PEN", **row)
    w.data.put("sales_order", "SO", owner="rep", lines=[row], **SUMS)
    assert set(seen(w, "rep", "item.get", "PEN")) == {"id", "version", "item_name", "selling_price"}
    got = seen(w, "rep", "sales_order.get", "SO")
    assert got["lines"] == [{"item_name": "Pen", "selling_price": PRICE}] and not TOTALS & set(got)
    assert set(seen(w, "boss", "item.get", "PEN")) == {"id", "version", *row}


# ---- through a link, and over several records ---------------------------------------------------------------------------
def test_a_value_read_through_a_link_follows_the_linked_record(bp, tmp_path):
    add(bp, "sales_order", "credit_left", made=["customer"])
    add(bp, "sales_order", "city_note", "string", made=["branch"])
    w = world(bp, tmp_path)
    w.data.put("sales_order", "SO", owner="rep", places=("branch_jeddah",), credit_left=PRICE, city_note="x")
    got = seen(w, "rep", "sales_order.get", "SO")  # the credit limit of a customer is hidden from the rep
    assert "credit_left" not in got and got["city_note"] == "x" and "credit_left" in seen(w, "boss", "sales_order.get", "SO")


@pytest.mark.parametrize("ruled", [True, False])
def test_a_value_read_through_a_link_to_a_record_the_person_may_not_read(bp, tmp_path, ruled):
    """The plan hides a field of the customer from others, and gives this role no customer at all. Without rows, which state no
    price, and without a cost of the item, which a narrow scope would not get: something would be hidden from the keeper."""
    entity(bp, "stock_transfer")["relations"] = []
    entity(bp, "item")["fields"] = [f for f in entity(bp, "item")["fields"] if ruled or f["id"] != "cost_price"]
    add(bp, "stock_transfer", "credit_left", made=["customer"])
    entity(bp, "stock_transfer")["fields"].append(
        {"id": "customer", "type": "link", "target": "customer", "labels": {"ar": "عميل", "en": "Customer"}})
    role(bp, "warehouse_keeper")["permissions"] = [
        p for p in role(bp, "warehouse_keeper")["permissions"] if p["entity"] != "customer"]
    for r in bp["roles"]:
        for p in r["permissions"]:
            if not ruled or r["id"] == "warehouse_keeper":
                p.pop("hiddenFields", None)
    for f in [f for e in bp["entities"] for f in e.get("fields") or []]:
        f.pop("visibleToRoles", None)
    w = world(bp, tmp_path)
    w.member("keeper", "warehouse_keeper")
    w.data.put("stock_transfer", "ST", places=("wh_jeddah",), owner="keeper", assignees=("keeper",), credit_left=PRICE)
    assert ("credit_left" in seen(w, "keeper", "stock_transfer.get", "ST")) is not ruled


@pytest.mark.parametrize("made", [None, [], ["customer_name"]])
def test_a_sum_over_other_records_is_hidden_from_whom_anything_is_hidden(bp, tmp_path, made):
    """What a customer owes comes from the invoices. The plan cannot name them; a number that names only a text as its
    source says as little as one that names none."""
    add(bp, "customer", "open_balance", made=made)
    mark(bp, "hiddenFields", "total_amount", "accountant", "sales_invoice")
    w = world(bp, tmp_path)
    w.member("books", "accountant")
    w.member("buyer", "general_manager")
    w.data.put("customer", "C", customer_name="Sample", open_balance=PRICE)
    assert seen(w, "books", "customer.get", "C") == {"id": "C", "version": 1, "customer_name": "Sample"}
    for who in ("boss", "buyer"):  # the plan hides nothing from them
        assert seen(w, who, "customer.get", "C")["open_balance"] == PRICE


def test_the_stock_of_an_item_stays_with_the_keeper(bp, tmp_path):
    """The short list of numbers in ADR-0153 item 11 says of these that they are not made of a price."""
    w = world(bp, tmp_path)
    w.member("keeper", "warehouse_keeper")
    w.data.put("item", "PEN", item_name="Pen", total_stock="9", selling_price=PRICE)
    assert seen(w, "keeper", "item.get", "PEN") == {"id": "PEN", "version": 1, "item_name": "Pen", "total_stock": "9"}


def test_the_tax_rate_of_an_item_stays_in_the_rows_made_of_it(mini, tmp_path):
    add(item_rows(mini), "item", "vat_rate", "percent", made=None)
    add(mini, "item", "rebate", "percent", made=None)
    w = World(mini, tmp_path)
    w.member("keeper", "warehouse_keeper")
    w.data.put("sales_order", "SO", places=("main_warehouse",), lines=[{"item_name": "Pen", "vat_rate": "15", "rebate": "5"}])
    assert seen(w, "keeper", "sales_order.get", "SO")["lines"] == [{"item_name": "Pen", "vat_rate": "15"}]


@pytest.mark.parametrize("name", ["vat_rate", "reorder_level", "total_stock"])
def test_a_number_of_another_record_with_the_name_of_an_items_number_is_hidden(mini, tmp_path, name):
    """ADR-0153 item 11 speaks of the item's own three numbers. On an order, or in rows that are made of another record, the
    plan does not say where such a number comes from, whatever it is called."""
    for of in ("sales_order", "sales_order_line"):
        add(mini, of, name, "decimal", made=None)
    w = World(mini, tmp_path)
    w.member("keeper", "warehouse_keeper")
    w.member("boss", "owner")
    w.data.put("sales_order", "SO", places=("main_warehouse",), order_date="2030-01-15", lines=[{"quantity": "2", name: "9"}], **{name: "9"})
    for tool in ("sales_order.get", "sales_order.list"):
        got, whole = seen(w, "keeper", tool, "SO"), seen(w, "boss", tool, "SO")
        assert name not in got and got["order_date"] == "2030-01-15" and got["lines"] == [{"quantity": "2"}]
        assert whole[name] == "9" and whole["lines"] == [{"quantity": "2", name: "9"}]
    r = w.call("keeper", "sales_order.list", {"order_by": {"field": name}})
    assert code(r) == "invalid_arguments" and r["error"]["details"] == {"fields": ["/order_by/field"]}


# ---- a plan that hides nothing, and a set that does not say -------------------------------------------------------------
@pytest.mark.parametrize("name", PLANS)
def test_a_plan_without_hidden_fields_shows_what_it_showed(tmp_path, name):
    """Every role, every record: all of it, but for what the company pays, which a narrow scope never got of an item, and the
    amounts that the plan does not explain, with what it leaves unsaid beside them: nobody can say they do not tell it."""
    from test_authorize_table import fill, spread
    bp, registry = plan(name)
    for r in bp["roles"]:
        for p in r["permissions"]:
            p.pop("hiddenFields", None)
    for e in bp["entities"]:
        for f in e.get("fields") or []:
            f.pop("visibleToRoles", None)
    unsaid = {"sales_invoice": {"paid_amount", "outstanding_amount", "zatca_status", "zatca_uuid"}}
    w, shown = World(bp, tmp_path, registry), 0
    for r in bp["roles"]:
        user = f"u-{r['id']}"
        w.member(user, r["id"])
        inside = spread(w, bp, user, r["scope"])
        for e in bp["entities"]:
            get = next((t for t in w.tools if t["name"] == f"{e['id']}.get"), None)
            if get is None or r["id"] not in get["requires"]["roles"]:
                continue
            w.data.put(e["id"], "IN", owner=user, assignees=(user,), places=inside[:1])
            w.data.result = {**fill(get["output_schema"]), "id": "IN", "version": 1}
            gone = set() if r["scope"]["type"] == "company" else paid(get["output_schema"]["properties"]) if e["id"] == "item" \
                else unsaid.get(e["id"], set()) if any(f["id"] == "cost_price" for f in entity(bp, "item")["fields"]) else set()
            assert names(seen(w, user, f"{e['id']}.get", "IN")) == {
                n for n in names(w.data.result) if n.partition(".")[0] not in gone}, (r["id"], e["id"])
            shown += 1
            w.data.result = None
    assert shown


@pytest.mark.parametrize("bad", [None, "subtotal", ["ghost"], ["vat_amount", "subtotal"], ["subtotal", "subtotal"], [1]])
def test_a_field_that_does_not_say_what_it_is_made_of(mini, tmp_path, bad):
    """The check of the stored set refuses it, and the gate takes it for made of anything."""
    defs = json.loads(json.dumps(generate_tool_api(mini).definition_set()))
    assert check_tool_api(defs) == []
    w = World(mini, tmp_path)
    w.member("keeper", "warehouse_keeper")
    w.member("boss", "owner")
    w.data.put("sales_order", "SO", places=("main_warehouse",), order_date="2030-01-15", customer="C")
    for tools in (defs["tools"], w.plans["t-a"].tools):
        field = next(t for t in tools if t["name"] == "sales_order.get")["output_schema"]["properties"]["order_date"]
        assert field.pop("x-made-of") == []
        if bad is not None:
            field["x-made-of"] = copy.deepcopy(bad)
    assert "TAPI-SHAPE-005" in {i.code for i in check_tool_api(defs)}
    w.service = w.make_service(w.plans["t-a"].tools)
    if bad in (None, ["ghost"]):
        assert "order_date" not in seen(w, "keeper", "sales_order.get", "SO") and "order_date" in seen(w, "boss", "sales_order.get", "SO")


def test_a_row_and_a_table_that_do_not_say_it_are_refused_and_hidden(mini, tmp_path):
    defs = json.loads(json.dumps(generate_tool_api(item_rows(mini)).definition_set()))
    lines = next(t for t in defs["tools"] if t["name"] == "sales_order.get")["output_schema"]["properties"]["lines"]
    del lines["items"]["properties"]["item_name"]["x-made-of"]
    assert "TAPI-SHAPE-005" in {i.code for i in check_tool_api(defs)}
    # a customer made of an order whose rows do not say what they are made of: they may be made of the hidden price
    entity(mini, "customer")["fields"] += [{"id": "last_order", "type": "link", "target": "sales_order", "labels": {
        "ar": "طلب", "en": "Last order"}}]
    add(mini, "customer", "last_value", made=["last_order"])
    role(mini, "warehouse_keeper")["permissions"].append({"entity": "customer", "actions": ["read"]})
    role(mini, "warehouse_keeper")["permissions"][0]["hiddenFields"] = []
    role(mini, "warehouse_keeper")["permissions"][1]["hiddenFields"] = ["order_date"]
    tools = generate_tool_api(mini).tools
    order = next(t for t in tools if t["name"] == "sales_order.get")["output_schema"]["properties"]
    whole = Hidden(tools).of(("warehouse_keeper",))["sales_order"]
    del order["lines"]["x-rows-of"]
    assert "lines.item_name" not in whole and "lines.item_name" in Hidden(tools).of(("warehouse_keeper",))["sales_order"]


def test_a_link_to_another_record_is_not_made_by_code(mini, tmp_path):
    """A relation that is no table, single or many: a person picks it, so it stays with whom something else is hidden."""
    entity(mini, "customer")["relations"] = [
        {"id": rid, "target": "item", "cardinality": many, "kind": "reference", "labels": {"ar": "صنف", "en": rid}}
        for rid, many in (("likes", "one"), ("wants", "many"))]
    w = World(mini, tmp_path)
    w.member("rep", "sales_rep")
    w.data.put("customer", "C", owner="rep", customer_name="Sample", likes="PEN", wants=["PEN"], credit_limit=PRICE)
    assert set(seen(w, "rep", "customer.get", "C")) == {"id", "version", "customer_name", "likes", "wants"}


# ---- the second filter: chat, search and the live feed ------------------------------------------------------------------
def test_the_filter_for_chat_search_and_feed_follows_the_same_marks(mini):
    tools = {t["name"]: t for t in generate_tool_api(item_rows(mini)).tools}
    record = {"id": "SO", "order_date": "2030-01-15", "lines": [{"item_name": "Pen", "selling_price": PRICE}], **SUMS}
    left = {"id": "SO", "order_date": "2030-01-15", "lines": [{"item_name": "Pen"}]}
    assert filter_result(tools["sales_order.get"], ("warehouse_keeper",), record) == left
    assert filter_result(tools["sales_order.list"], ("warehouse_keeper",), {"rows": [record]}) == {"rows": [left]}
    assert filter_result(tools["sales_order.get"], ("owner",), record) == record


def test_the_filter_knows_what_another_record_hides_when_it_gets_all_the_tools(bp):
    """Search and the like hold every definition. A balance is made of invoices, whose total this person may not see; a rule
    of a role that does not read customers counts too; and the stock of an item is not made of its price."""
    add(bp, "customer", "open_balance", made=None)
    add(bp, "sales_order", "credit_left", made=["customer"])
    mark(bp, "hiddenFields", "total_amount", "accountant", "sales_invoice")
    bp["roles"].append({**copy.deepcopy(role(bp, "general_manager")), "id": "helper", "permissions": [
        {"entity": "customer", "actions": ["create"], "hiddenFields": ["vat_number"]}]})
    every = generate_tool_api(bp).tools
    tools = {t["name"]: t for t in every}
    row = {"id": "C", "customer_name": "Sample", "vat_number": "3", "open_balance": PRICE}

    def shown(name, record, *roles):
        return filter_result(tools[name], roles, {"rows": [record]}, every)["rows"][0]
    assert shown("customer.list", row, "accountant") == {k: v for k, v in row.items() if k != "open_balance"}
    assert shown("customer.list", row, "general_manager") == row
    assert shown("customer.list", row, "general_manager", "helper") == {"id": "C", "customer_name": "Sample"}
    order = {"id": "SO", "credit_left": PRICE}
    assert shown("sales_order.list", order, "sales_rep") == {"id": "SO"} and shown("sales_order.list", order, "owner") == order
    item = {"id": "PEN", "total_stock": "9", "selling_price": PRICE}
    assert shown("item.list", item, "warehouse_keeper") == {"id": "PEN", "total_stock": "9"}


def test_the_filter_keeps_what_the_platform_says_of_its_own_work(mini):
    """The file of an export is no value of the record: it stays with a person from whom a field is hidden."""
    role(mini, "sales_rep")["permissions"][0]["actions"].append("export")
    tools = {t["name"]: t for t in generate_tool_api(mini).tools}
    done = {"file_id": "F-1", "row_count": 3}
    for plan_of_all in (None, tools.values()):
        assert filter_result(tools["customer.export"], ("sales_rep",), done, plan_of_all) == done


def test_the_filter_follows_the_rule_of_the_tool_itself_too(mini):
    """A rule that stands in the list and not in `get` cannot come from the generator; it still hides."""
    tools = {t["name"]: t for t in copy.deepcopy(generate_tool_api(mini).tools)}
    tools["customer.list"]["field_access"]["hidden_by_role"]["owner"] = ["vat_number"]
    row = {"id": "C", "customer_name": "Sample", "vat_number": "3"}
    shown = filter_result(tools["customer.list"], ("owner",), {"rows": [row]}, tools.values())
    assert shown == {"rows": [{"id": "C", "customer_name": "Sample"}]}


def test_the_filter_with_one_tool_hides_what_a_link_may_tell(mini):
    """It does not know the rules on the other record, so a link tells something as soon as this record hides anything."""
    add(mini, "customer", "fav_price", made=["fav_item"])
    entity(mini, "customer")["fields"].append(
        {"id": "fav_item", "type": "link", "target": "item", "labels": {"ar": "صنف", "en": "Item"}})
    tools = {t["name"]: t for t in generate_tool_api(mini).tools}
    row = {"id": "C", "customer_name": "Sample", "fav_price": PRICE}
    assert filter_result(tools["customer.get"], ("sales_rep",), row) == {"id": "C", "customer_name": "Sample"}
    assert filter_result(tools["customer.get"], ("owner",), row) == row
    assert filter_result(tools["customer.get"], ("sales_rep",), row, [{"entity": "item", "name": "item.get"}]) == dict(WITHHELD)


# ---- one truth for a role that hides a field and may not read the record ------------------------------------------------
@pytest.mark.parametrize("eid,actions,shown", [("sales_order_line", ["read"], "sales_order"), ("customer", ["create"], "customer")])
def test_a_rule_counts_also_when_its_role_may_not_read_the_record(bp, tmp_path, eid, actions, shown):
    field = {"sales_order_line": "unit_price", "customer": "vat_number"}[eid]
    bp["roles"].append({**copy.deepcopy(role(bp, "general_manager")), "id": "helper",
                        "permissions": [{"entity": eid, "actions": actions, "hiddenFields": [field]}]})
    w = world(bp, tmp_path)
    w.member("both", "accountant", "helper")
    w.member("books", "accountant")
    w.data.put("sales_order", "R", customer="X", lines=[{"unit_price": PRICE, "quantity": "1", "line_total": PRICE}], **SUMS)
    w.data.put("customer", "R", customer_name="Sample", vat_number="300000000000003")
    all_of, less = seen(w, "books", f"{shown}.get", "R"), seen(w, "both", f"{shown}.get", "R")
    if shown == "sales_order":
        assert all_of["lines"][0]["unit_price"] == PRICE and less["lines"] == [{"quantity": "1"}] and not TOTALS & set(less)
    else:
        assert "vat_number" in all_of and set(less) == set(all_of) - {"vat_number"}
        r = w.call("both", "customer.list", {"order_by": {"field": "vat_number"}})
        assert code(r) == "invalid_arguments" and why(w) == "field_hidden"
    assert code(w.call("books", "customer.list", {"order_by": {"field": "vat_number"}})) == "ok"  # nobody else loses the filter


def test_a_list_of_who_sees_a_field_says_nothing_against_a_role_that_does_not_read(bp, tmp_path):
    """`visibleToRoles` names the accountant. A second role that has no customers at all takes nothing away."""
    for p in [p for r in bp["roles"] for p in r["permissions"]]:
        p.pop("hiddenFields", None)
    next(f for f in entity(bp, "customer")["fields"] if f["id"] == "vat_number")["visibleToRoles"] = ["accountant", "owner"]
    bp["roles"].append({**copy.deepcopy(role(bp, "general_manager")), "id": "helper",
                        "permissions": [{"entity": "price_list", "actions": ["read"]}]})
    w = world(bp, tmp_path)
    w.member("both", "accountant", "helper")
    w.member("chief", "general_manager", "accountant")
    w.data.put("customer", "C", customer_name="Sample", vat_number="300000000000003")
    assert "vat_number" in seen(w, "both", "customer.get", "C") and "vat_number" not in seen(w, "chief", "customer.get", "C")
