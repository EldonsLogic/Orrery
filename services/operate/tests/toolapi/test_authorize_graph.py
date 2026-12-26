"""OPR-004 (ADR-0153 item 14): what is hidden from a person is one answer over all records, rows and links of the plan, and
every place uses it. Compared with a slow second reading of the same rules (`hidden_reference.py`). Made-up data."""
import copy
import itertools
import json
import random

import pytest
from authz_world import World, args_for, code
from hidden_reference import Slow, classes, field, made_of, random_plan, table
from test_authorize_table import PLANS, names, plan

from privacy.fields import filter_result
from toolapi.check import check_tool_api
from toolapi.generate import generate_tool_api
from toolapi.made_of import Hidden

ROLES = ("owner", "sales_rep", "warehouse_keeper")


def entity(bp, eid):
    return next(e for e in bp["entities"] if e["id"] == eid)


def role(bp, rid):
    return next(r for r in bp["roles"] if r["id"] == rid)


def narrow(bp, held, document):
    """ADR-0153 item 11: as on the item itself; for a person who may not read items, by the scope on the document."""
    slow = Slow(bp)
    readers = [r for r in held if slow.reads(r, "item")] or [r for r in held if slow.reads(r, document)]
    return not any(role(bp, r)["scope"]["type"] == "company" for r in readers)


def filled(schema):
    """A value of the right form for every field, one row in each table."""
    if schema.get("type") == "object":
        return {"currency": "SAR", "value": "12"} if "currency" in schema["properties"] else {
            k: filled(s) for k, s in schema["properties"].items()}
    return [filled(schema["items"])] if schema.get("type") == "array" else "x"


def everywhere(w, tools, held, eid, expect):
    """What each way to this record shows is what `expect` leaves: get, list, order, filter, export, chat and search."""
    user = "-".join(held)
    w.member(user, *held)
    granted = [r for r in held if r in tools[f"{eid}.get"]["requires"]["roles"]]
    if len({json.dumps(role(w.bp, r)["scope"], sort_keys=True) for r in granted}) != 1:
        return 0  # roles with two scopes on one record: refused as a whole (RM-015)
    w.data.records.clear()
    w.data.put(eid, "R", owner=user, assignees=(user,), places=("main_warehouse",))
    record = {**filled(tools[f"{eid}.get"]["output_schema"]), "id": "R", "version": 1}
    left = names(record) - expect
    w.data.result = record
    got = w.call(user, f"{eid}.get", {"id": "R"})
    assert code(got) == "ok" and names(got["result"]) == left, (held, eid)
    w.data.result = {"rows": [record]}
    got = w.call(user, f"{eid}.list", {})
    assert code(got) == "ok" and names(got["result"]["rows"][0]) == left, (held, eid)
    props = tools[f"{eid}.list"]["input_schema"]["properties"]
    w.data.result = {"rows": []}
    for f in props["order_by"]["properties"]["field"]["enum"] if "order_by" in props else ():
        want = "invalid_arguments" if f in expect else "ok"
        assert code(w.call(user, f"{eid}.list", {"order_by": {"field": f}})) == want, (held, eid, f)
    w.data.result = None
    if f"{eid}.export" in tools and set(granted) & set(tools[f"{eid}.export"]["requires"]["roles"]):
        company = role(w.bp, granted[0])["scope"]["type"] == "company"
        got = code(w.call(user, f"{eid}.export", args_for(tools[f"{eid}.export"])))
        assert (got == "ok") is (company and not expect), (held, eid)
    every = Hidden(tools.values())
    left = {n for n in left if n.rpartition(".")[2] not in expect}  # this filter drops a hidden name in the rows as well
    assert names(filter_result(tools[f"{eid}.get"], held, record, every)) == left, (held, eid)
    assert names(filter_result(tools[f"{eid}.list"], held, {"rows": [record]}, every)["rows"][0]) == left, (held, eid)
    return 1


# ---- a chain of any length ----------------------------------------------------------------------------------------------
def test_the_value_of_a_customer_who_likes_a_hidden_price(mini, tmp_path):
    """Item, customer, invoice: two links lie between the price and the last value."""
    entity(mini, "customer")["fields"] += [field("fav_item", "link", target="item"), made_of("fav_price", ["fav_item"]),
                                           made_of("balance", None)]
    entity(mini, "sales_invoice")["fields"] += [made_of("cust_value", ["customer"])]
    role(mini, "warehouse_keeper")["permissions"] += [{"entity": e, "actions": ["read"]} for e in ("customer", "sales_invoice")]
    w = World(mini, tmp_path, classes(mini))
    tools = {t["name"]: t for t in w.tools}
    assert everywhere(w, tools, ("warehouse_keeper",), "customer", {"fav_price", "balance"})
    assert everywhere(w, tools, ("warehouse_keeper",), "sales_invoice", {"cust_value", "total_amount"})
    assert everywhere(w, tools, ("owner",), "sales_invoice", set())


@pytest.mark.parametrize("way", ["fields", "links", "rows and links"])
@pytest.mark.parametrize("steps", [1, 2, 3, 4, 5])
def test_a_chain_of_steps(mini, tmp_path, way, steps):
    """The price of the item is hidden from the keeper. `steps` lie between it and the last value, in the last record."""
    like, last, shown = copy.deepcopy(entity(mini, "customer")), "item", "selling_price"
    if way == "fields":
        entity(mini, "item")["fields"] += [made_of(f"v{i}", ["selling_price" if i == 1 else f"v{i - 1}"]) for i in range(steps, 0, -1)]
        shown = {"selling_price", *(f"v{i}" for i in range(1, steps + 1))}
    else:
        for i in range(1, steps + 1):
            eid = f"c{i}"
            new = {**copy.deepcopy(like), "id": eid, "components": [], "fields": [field("typed", "string")]}
            if way == "links" or i % 2 == 0:
                new["fields"] += [field("to_last", "link", target=last), made_of("value", ["to_last"])]
                shown = {"value"}
            else:
                mini["entities"].append({**copy.deepcopy(new), "id": f"row{i}", "fields": [
                    field("typed", "string"), field("to_last", "link", target=last), made_of("value", ["to_last"])]})
                new["fields"].append(made_of("value", ["typed"], "string"))
                new["relations"] = [table("parts", f"row{i}")]
                shown = {"value", "parts.value"}
            mini["entities"].append(new)
            for r in ROLES:
                role(mini, r)["permissions"].append({"entity": eid, "actions": ["read"]})
            last = eid
    w = World(mini, tmp_path, classes(mini))
    tools = {t["name"]: t for t in w.tools}
    assert everywhere(w, tools, ("warehouse_keeper",), last, shown) and everywhere(w, tools, ("owner",), last, set())


def test_two_definitions_of_one_record_hold_back_every_call(mini, tmp_path):
    """Which of them says what is hidden there would be a guess, also for a record that only links to it."""
    w = World(mini, tmp_path)
    w.member("boss", "owner")
    w.data.put("sales_order", "SO", owner="boss")
    assert code(w.call("boss", "sales_order.get", {"id": "SO"})) == "ok"
    twin = copy.deepcopy(w.tool("customer.get"))
    twin["field_access"]["hidden_by_role"] = {}
    w.plans["t-a"].tools.append(twin)
    assert code(w.call("boss", "sales_order.get", {"id": "SO"})) == "permission_denied"


# ---- values that name themselves ----------------------------------------------------------------------------------------
@pytest.mark.parametrize("ring", ["itself", "two", "three", "rows", "links"])
def test_a_ring_says_nothing_of_where_a_value_comes_from(mini, tmp_path, ring):
    """Such a value counts as one that the plan does not explain, and a stored set that leaves the `*` out is refused."""
    fields, eid, at = entity(mini, "customer")["fields"], "customer", ""
    if ring == "itself":
        fields.append(made_of("r1", ["r1"]))
    elif ring in ("two", "three"):
        n = 2 if ring == "two" else 3
        fields += [made_of(f"r{i}", [f"r{i % n + 1}"]) for i in range(1, n + 1)]
    elif ring == "links":
        fields += [field("last_invoice", "link", target="sales_invoice"), made_of("r1", ["last_invoice"])]
        entity(mini, "sales_invoice")["fields"].append(made_of("r2", ["customer"]))
    else:
        mini["entities"].append({**copy.deepcopy(entity(mini, "customer")), "id": "visit", "components": [], "fields": [
            field("typed", "string"), made_of("r1", ["r2"]), made_of("r2", ["r1"])]})
        entity(mini, "customer")["relations"] = [table("visits", "visit")]
        at = "visits."
    role(mini, "warehouse_keeper")["permissions"] += [{"entity": e, "actions": ["read"]} for e in ("customer", "sales_invoice")]
    w = World(mini, tmp_path, classes(mini))
    tools = {t["name"]: t for t in w.tools}
    gone = {at + f for f in ("r1", "r2", "r3")} & names(filled(tools["customer.get"]["output_schema"]))
    assert gone and everywhere(w, tools, ("warehouse_keeper",), eid, gone) and everywhere(w, tools, ("owner",), eid, set())
    defs = json.loads(json.dumps(generate_tool_api(mini, classes(mini)).definition_set()))
    assert check_tool_api(defs, classes(mini)) == []
    get = next(t for t in defs["tools"] if t["name"] == "customer.get")["output_schema"]["properties"]
    (get["visits"]["items"]["properties"] if at else get)["r1"]["x-made-of"].remove("*")
    assert "TAPI-SHAPE-005" in {i.code for i in check_tool_api(defs, classes(mini))}


# ---- against the slow reading -------------------------------------------------------------------------------------------
def held_by(bp):
    ids = [r["id"] for r in bp["roles"] if r.get("canUseChatActions", True)]
    return [(r,) for r in ids] + list(itertools.combinations(ids, 2))


def compare(bp, tools, held):
    slow, fast, rounds = Slow(bp), Hidden(tools.values()), 0
    for eid in slow.records:
        if not any(slow.reads(r, eid) for r in held):
            continue
        less = narrow(bp, held, eid)
        want, n = slow.hidden(held, less)
        tool = tools[f"{eid}.get"]
        got = fast.of(held, fast.narrow(held, tool, [r for r in held if r in tool["requires"]["roles"]]))
        assert {e: set(v) for e, v in got.items()} == want, (held, eid)
        rounds = max(rounds, n)
    return rounds


@pytest.mark.parametrize("rings", [True, False])
def test_random_plans_against_the_slow_reading(mini, rings):
    """Which fields, for every role and every two roles together. The plans must hold long chains, with rings and without,
    or this says nothing."""
    deep = found = 0
    for seed in range(80):
        bp = random_plan(mini, random.Random(seed), rings)
        made = generate_tool_api(bp, classes(bp))
        assert made.ok, (seed, made.errors)
        tools = {t["name"]: t for t in made.tools}
        slow = Slow(bp)
        found += any(slow.own_origin(p) for p in slow.places)
        deep += max(compare(bp, tools, held) for held in held_by(bp)) >= 5
    assert (deep >= 5 and found >= 60) if rings else (deep >= 20 and found == 0), (deep, found)


@pytest.mark.parametrize("rings", [True, False])
@pytest.mark.parametrize("seed", range(6))
def test_random_plans_in_every_place(mini, tmp_path, seed, rings):
    bp = random_plan(mini, random.Random(1000 + seed), rings)
    w = World(bp, tmp_path, classes(bp))
    tools, slow, asked = {t["name"]: t for t in w.tools}, Slow(bp), 0
    for held in held_by(bp):
        for eid in slow.records:
            if any(slow.reads(r, eid) for r in held):
                asked += everywhere(w, tools, held, eid, slow.hidden(held, narrow(bp, held, eid))[0][eid])
    assert asked >= 8


@pytest.mark.parametrize("name", PLANS)
def test_the_sample_plans_against_the_slow_reading(name):
    bp, registry = plan(name)
    tools = {t["name"]: t for t in generate_tool_api(bp, registry).tools}
    for held in held_by(bp):
        compare(bp, tools, held)
