"""OPR-004 (ADR-0153 item 14): what is hidden from a person is one answer over all records, rows and links of the plan, and
every place uses it. Compared with a slow second reading of the same rules (`hidden_reference.py`). Made-up data."""
import copy
import gc
import itertools
import json
import random
import weakref
from collections import Counter

import pytest
from authz_world import World, args_for, code
from hidden_reference import Slow, classes, field, made_of, random_plan, table, with_silent_roles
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
    readers = [r for r in held if slow.opens(r, "item")] or [r for r in held if slow.opens(r, document)]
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


# ---- a role that the chat may not act for ------------------------------------------------------------------------------------
def with_visits(bp, chat, link=False, kind="master"):
    """Only one role reads the reports of visits, without the amount. A customer has a balance that the plan does not explain
    and, with `link`, a worth that code reads from the last report."""
    bp["entities"].append({**copy.deepcopy(entity(bp, "customer")), "id": "visit_report", "components": [], "kind": kind,
                           "fields": [field("amount"), field("note", "string")]})
    entity(bp, "customer")["fields"] += [made_of("balance", None)] + (
        [field("last_report", "link", target="visit_report"), made_of("worth", ["last_report"])] if link else [])
    bp["roles"].append({**copy.deepcopy(role(bp, "accountant")), "id": "auditor_ui", "canUseChatActions": chat, "permissions": [
        {"entity": "visit_report", "actions": ["read"], "hiddenFields": ["amount"]}]})
    return bp


@pytest.mark.parametrize("chat", [True, False])
@pytest.mark.parametrize("link", [True, False])
@pytest.mark.parametrize("kind", ["master", "child"])
def test_a_rule_on_a_record_that_only_such_a_role_reads(mini, tmp_path, chat, link, kind):
    """Without the chat no tool reads the report, so none of its own can carry the rule; a kind of record that is only there
    for rows never has a tool. Through the link the worth tells the amount to everybody who may not read the report."""
    w = World(with_visits(mini, chat, link, kind), tmp_path, classes(mini))
    tools = {t["name"]: t for t in w.tools}
    assert ("visit_report.get" in tools) is (chat and kind == "master")
    assert everywhere(w, tools, ("owner",), "customer", {"worth", "balance"} if link else set())
    assert everywhere(w, tools, ("owner", "auditor_ui"), "customer", {"worth", "balance"} if link else {"balance"})


@pytest.mark.parametrize("chat", [True, False])
def test_a_list_of_who_sees_a_field_of_a_row_counts_for_such_a_role(mini, tmp_path, chat):
    """The rows of a visit are made of a record of their own. The role reads that record and is not on the list."""
    like = {**copy.deepcopy(entity(mini, "customer")), "components": []}
    mini["entities"].append({**like, "id": "visit_cost", "fields": [
        field("typed", "string"), {**field("amount"), "visibleToRoles": ["owner"]}]})
    entity(mini, "customer")["relations"] = [table("visits", "visit_cost")]
    mini["roles"].append({**copy.deepcopy(role(mini, "accountant")), "id": "auditor_ui", "canUseChatActions": chat,
                          "permissions": [{"entity": "visit_cost", "actions": ["read"]}]})
    w = World(mini, tmp_path, classes(mini))
    tools = {t["name"]: t for t in w.tools}
    assert everywhere(w, tools, ("owner",), "customer", set())
    assert everywhere(w, tools, ("owner", "auditor_ui"), "customer", {"visits.amount"})


def test_the_check_of_a_stored_set_reads_the_rules_on_records_that_no_tool_reads(mini):
    defs = json.loads(json.dumps(generate_tool_api(with_visits(mini, False), classes(mini)).definition_set()))
    gets = [t["field_access"] for t in defs["tools"] if t["name"].endswith(".get")]
    assert gets and all(g["unread_by_role"] == {"auditor_ui": ["visit_report"]} for g in gets)
    assert not any("unread_by_role" in t.get("field_access", {}) for t in defs["tools"] if not t["name"].endswith(".get"))
    assert check_tool_api(defs, classes(mini)) == []
    for bad in (None, [], "auditor_ui", {"auditor_ui": []}, {"auditor_ui": "visit_report"}, {"auditor_ui": ["b", "a"]},
                {"Auditor UI": ["visit_report"]}, {"auditor_ui": ["visit_report.amount"]}, {"auditor_ui": [1]}):
        broken = copy.deepcopy(defs)
        next(t for t in broken["tools"] if t["name"] == "customer.get")["field_access"]["unread_by_role"] = bad
        assert "TAPI-SHAPE-005" in {i.code for i in check_tool_api(broken, classes(mini))}, bad
    broken = copy.deepcopy(defs)
    next(t for t in broken["tools"] if t["name"] == "customer.list")["field_access"]["unread_by_role"] = {"auditor_ui": ["visit_report"]}
    assert "TAPI-SHAPE-004" in {i.code for i in check_tool_api(broken, classes(mini))}


@pytest.mark.parametrize("name", PLANS)
def test_every_get_says_what_no_tool_reads_and_a_set_that_leaves_it_out_is_refused(name):
    """Also when there is nothing to say, as in the sample plans. Silence could come from a set that was made before the rule."""
    bp, registry = plan(name)
    defs = json.loads(json.dumps(generate_tool_api(bp, registry).definition_set()))
    gets = [i for i, t in enumerate(defs["tools"]) if t["name"].endswith(".get")]
    assert gets and all(defs["tools"][i]["field_access"]["unread_by_role"] == {} for i in gets)
    assert check_tool_api(defs, registry) == []
    for i in gets:
        broken = copy.deepcopy(defs)
        del broken["tools"][i]["field_access"]["unread_by_role"]
        said = [x for x in check_tool_api(broken, registry) if x.code == "TAPI-SHAPE-004"]
        assert len(said) == 1 and "unread_by_role" in said[0].fact, broken["tools"][i]["name"]


@pytest.mark.parametrize("bad", [None, [], "auditor_ui", {"auditor_ui": "visit_report"}, {"auditor_ui": [1]}, {"auditor_ui": None}, "missing"])
def test_such_a_rule_that_cannot_be_read_shows_nothing(mini, tmp_path, bad):
    w = World(with_visits(mini, False), tmp_path, classes(mini))
    w.member("boss", "owner")
    w.data.put("customer", "C", owner="boss")
    assert code(w.call("boss", "customer.get", {"id": "C"})) == "ok"
    rules = next(t for t in w.plans["t-a"].tools if t["name"] == "item.get")["field_access"]
    rules["unread_by_role"] = bad
    if bad == "missing":
        del rules["unread_by_role"]
    assert code(w.call("boss", "customer.get", {"id": "C"})) == "permission_denied"
    with pytest.raises((KeyError, ValueError, AttributeError, TypeError)):
        Hidden(w.plans["t-a"].tools).of(("owner",))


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
    ids = [r["id"] for r in bp["roles"]]
    return [(r,) for r in ids] + list(itertools.combinations(ids, 2))


def compare(bp, tools, held):
    slow, fast, rounds = Slow(bp), Hidden(tools.values()), 0
    for eid in slow.records:
        if not any(slow.opens(r, eid) for r in held):
            continue
        less = narrow(bp, held, eid)
        want, n = slow.hidden(held, less)
        tool = tools[f"{eid}.get"]
        got = fast.of(held, fast.narrow(held, tool, [r for r in held if r in tool["requires"]["roles"]]))
        assert {e: set(v) for e, v in got.items() if e in want} == want, (held, eid)
        assert any(got.values()) == (any(want.values()) or any(slow.unread(r) for r in held)), (held, eid)
        rounds = max(rounds, n)
    return rounds


def test_a_slow_reading_and_its_answers_go_when_nobody_holds_it(mini):
    slow = Slow(mini)
    assert slow.near(frozenset(slow.records)) is slow.near(frozenset(slow.records))  # asked once
    gone = weakref.ref(slow)
    del slow
    gc.collect()
    assert gone() is None


@pytest.mark.parametrize("rings", [True, False])
def test_random_plans_against_the_slow_reading(mini, rings):
    """Which fields, for every role and every two roles together. The plans must hold long chains, with rings and without, and
    totals over rows that state their price and over rows that do not, both shown and hidden, or this says nothing."""
    deep = found = 0
    totals = Counter()  # (do all rows state their price, is the total hidden)
    for seed in range(80):
        bp = random_plan(mini, random.Random(seed), rings)
        made = generate_tool_api(bp, classes(bp))
        assert made.ok, (seed, made.errors)
        tools = {t["name"]: t for t in made.tools}
        slow = Slow(bp)
        found += any(slow.own_origin(p) for p in slow.places)
        deep += max(compare(bp, tools, held) for held in held_by(bp)) >= 4
        for held in held_by(bp):
            kept = slow.hidden(held, True)[0]
            if any(kept.values()):
                totals.update((slow.priced(rows), "subtotal" in kept[e]) for e in slow.records for rows in slow.tables[e].values()
                              if "subtotal" in slow.fields[e] and "discount_percent" in slow.fields[e])
    assert deep >= 10 and (found >= 60 if rings else found == 0), (deep, found)
    assert totals[False, True] >= 100 and totals[False, False] == 0 and min(totals[True, True], totals[True, False]) >= 20, totals


@pytest.mark.parametrize("rings", [True, False])
@pytest.mark.parametrize("seed", range(6))
def test_random_plans_in_every_place(mini, tmp_path, seed, rings):
    bp = random_plan(mini, random.Random(1000 + seed), rings)
    w = World(bp, tmp_path, classes(bp))
    tools, slow, asked = {t["name"]: t for t in w.tools}, Slow(bp), 0
    for held in held_by(bp):
        for eid in slow.records:
            if any(slow.opens(r, eid) for r in held):
                asked += everywhere(w, tools, held, eid, slow.hidden(held, narrow(bp, held, eid))[0][eid])
    assert asked >= 8


def test_random_plans_with_roles_that_the_chat_may_not_act_for(mini):
    """Their rules count like those of every other role, also on a record that no tool reads. And whoever holds such a rule
    sees no field with the switch off that the rule keeps from them with it on. Plans in which rows lead to a record that no
    tool reads are left out of that: the names of what is hidden there are not known (ADR-0153 item 14, limits)."""
    counted = only_unread = switched = 0
    for seed in range(80):
        rng = random.Random(seed)
        bp = with_silent_roles(random_plan(mini, rng, rings=seed % 2 == 0), rng)
        made = generate_tool_api(bp, classes(bp))
        assert made.ok, (seed, made.errors)
        tools, slow = {t["name"]: t for t in made.tools}, Slow(bp)
        loud = copy.deepcopy(bp)
        for r in loud["roles"]:
            r["canUseChatActions"] = True
        rows = [slow.near(frozenset(slow.links(r))) for e in slow.records for r in slow.tables[e].values()]
        blind = any(led - set(slow.records) for led in rows)
        off, on = Hidden(made.tools), Hidden(generate_tool_api(loud, classes(loud)).tools)
        for held in held_by(bp):
            compare(bp, tools, held)
            silent = [r for r in held if r not in slow.chat]
            counted += any(slow.rule_on(r, e) for r in silent for e in slow.records)
            only_unread += any(slow.unread(r) for r in silent)
            if any(slow.rule_on(r, e) for r in silent for e in slow.entity) and not blind:
                switched += 1
                with_it, without = on.of(held), off.of(held)
                assert all(with_it[e] <= without[e] for e in slow.records), (seed, held)
    assert counted >= 60 and only_unread >= 20 and switched >= 60, (counted, only_unread, switched)


@pytest.mark.parametrize("name", PLANS)
def test_the_sample_plans_against_the_slow_reading(name):
    bp, registry = plan(name)
    tools = {t["name"]: t for t in generate_tool_api(bp, registry).tools}
    for held in held_by(bp):
        compare(bp, tools, held)
