"""OPR-004: ways around the authorizer, tried one by one through the call service. Made-up data.

Each guard in `authorize.py` and `controlplane.py` has a test that fails without it: here, in `test_authorize_fields.py`,
`test_authorize_agents.py` or in the table test."""
import ast
import copy
import dataclasses
import re

import pytest
from authz_world import OPERATE, World, args_for, code

from identity import TenantState
from identity.models import TenantStatus
from toolapi.authorize import CODES, AppliedPlan, Denied, RecordFacts
from toolapi.calls import ToolCallService
from toolapi.errors import _FORBIDDEN, refusal_text

JED = ("branch_jeddah",)


@pytest.fixture
def w(bp, tmp_path):
    world = World(bp, tmp_path)
    world.member("rep", "sales_rep")
    world.member("rep2", "sales_rep")
    world.member("boss", "owner")
    world.member("branch", "branch_sales_manager")
    world.member("keeper", "warehouse_keeper")
    for entity in ("customer", "item", "price_list", "sales_quote", "sales_order"):
        world.data.put(entity, "MINE", owner="rep", places=JED)
        world.data.put(entity, "HERS", owner="rep2", places=JED)
        world.data.put(entity, "RIYADH", owner="rep2", places=("hq_riyadh",))
        world.data.put(entity, "FOREIGN", tenant="t-b", owner="rep", places=JED)
    return world


def why(world):
    return world.audit.records[-1]["denied_by"]


def order(world, link="MINE", **more):
    return {**args_for(world.tool("sales_order.create"), JED + ("wh_jeddah",), lambda e: link), **more}


def move(rid, tid="cancel_draft"):
    return {"id": rid, "transition_id": tid, "expected_version": 1}


# ---- who is asking: never from the request ---------------------------------------------------------------------------
def test_a_role_written_into_the_request_gives_nothing(w):
    r = w.call("rep", "purchase_order.list", {}, role_ids=("owner", "general_manager"))
    assert code(r) == "permission_denied" and w.data.calls == []
    rec = w.audit.records[-1]
    assert (rec["roles_loaded"], rec["role_ids"], rec["claimed_role_ids"]) == (True, ["sales_rep"], ["owner", "general_manager"])
    ok = w.call("rep", "customer.get", {"id": "MINE"}, role_ids=("owner",))
    assert code(ok) == "ok" and "credit_limit" not in ok["result"]
    rec = w.audit.records[-1]
    assert (rec["roles_loaded"], rec["role_ids"], rec["claimed_role_ids"]) == (True, ["sales_rep"], ["owner"])


def test_the_audit_record_holds_every_role_that_was_loaded(w):
    """Also for a denial after the roles were read, and also the roles that did not give the tool (contract section 8)."""
    def loaded():
        return w.audit.records[-1]["roles_loaded"], w.audit.records[-1]["role_ids"], why(w)
    w.call("rep", "purchase_order.list", {})
    assert loaded() == (True, ["sales_rep"], "role")
    w.call("rep", "customer.get", {"id": "HERS"})
    assert loaded() == (True, ["sales_rep"], "record")
    w.member("two", "auditor", "owner")
    assert code(w.call("two", "customer.get", {"id": "MINE"})) == "ok" and loaded() == (True, ["auditor", "owner"], None)
    w.data.down = True
    w.call("rep", "customer.get", {"id": "MINE"})
    assert loaded() == (True, ["sales_rep"], "check_failed")
    w.data.down = False
    w.member("rep")
    w.call("rep", "customer.get", {"id": "MINE"})
    assert loaded() == (True, [], "role")  # asked, and there are none
    w.resolver.roles[("t-a", "rep")] = OSError("down")
    w.call("rep", "customer.get", {"id": "MINE"})
    assert loaded() == (False, [], "caller")


def test_another_persons_user_id_is_refused(w):
    assert code(w.call("rep", "customer.get", {"id": "MINE"}, user_id="boss")) == "unauthenticated" and w.data.calls == []


@pytest.mark.parametrize("claims", [None, "rep", {"subject": "rep", "tenant_id": "t-a"}, object()])
def test_claims_that_identity_did_not_seal_are_refused(w, claims):
    assert code(w.call("rep", "customer.get", {"id": "MINE"}, claims=claims)) in ("unauthenticated", "permission_denied")
    assert w.data.calls == []


def test_another_tenant_in_the_request_is_refused(w):
    w.plans["t-b"] = dataclasses.replace(w.plans["t-a"], tenant_id="t-b")
    w.resolver.roles[("t-b", "rep")] = ("sales_rep",)
    r = w.service.call(dataclasses.replace(w.req("rep", "customer.get", {"id": "FOREIGN"}), tenant_id="t-b"))
    assert code(r) in ("unauthenticated", "permission_denied") and w.data.calls == []


def test_a_record_id_of_another_tenant_is_not_found(w):
    foreign, gone = (w.call("rep", "customer.get", {"id": i}) for i in ("FOREIGN", "NOPE"))
    assert foreign["error"] == gone["error"] and code(gone) == "not_found" and w.data.calls == []


def test_ended_session_closed_membership_and_suspended_tenant(w):
    w.clock.t += 24 * 3600
    assert code(w.call("rep", "customer.get", {"id": "MINE"})) == "unauthenticated"
    w.clock.t -= 24 * 3600
    assert code(w.call("rep", "customer.get", {"id": "MINE"})) == "ok"
    w.repo.put_tenant(TenantState("t-a", TenantStatus.SUSPENDED))
    assert code(w.call("rep", "customer.get", {"id": "MINE"})) in ("unauthenticated", "permission_denied")


@pytest.mark.parametrize("held", [(), OSError("assignment store down"), ("ghost_role",), ("auditor",)])
def test_no_roles_unknown_roles_and_a_dead_store_deny(w, held):
    w.resolver.roles[("t-a", "rep")] = held
    assert code(w.call("rep", "customer.get", {"id": "MINE"})) == "permission_denied" and w.data.calls == []


def test_roles_with_different_scopes_deny(w):
    w.member("rep", "sales_rep", "accountant")
    assert code(w.call("rep", "customer.get", {"id": "MINE"})) == "permission_denied" and why(w) == "scope_conflict"
    assert code(w.call("rep", "payment.list", {})) == "ok"  # only the accountant role gives this one


# ---- a right removed while the call runs ------------------------------------------------------------------------------
def test_a_right_removed_before_the_write_stops_it(w):
    asked = []
    real = w.access.role_ids

    def role_ids(req):
        asked.append(1)
        if len(asked) == 2:
            w.resolver.roles[("t-a", "rep")] = ()
        return real(req)

    w.access.role_ids = role_ids
    r = w.call("rep", "sales_quote.update", {**args_for(w.tool("sales_quote.update"), rid="MINE")})
    assert code(r) == "permission_denied" and len(asked) == 2 and w.data.calls == []


def test_a_right_removed_during_a_read_shows_nothing(w):
    w.data.during = lambda: w.resolver.roles.__setitem__(("t-a", "rep"), ())
    r = w.call("rep", "customer.get", {"id": "MINE"})
    assert len(w.data.calls) == 1 and code(r) == "permission_denied" and "result" not in r


def test_a_record_moved_away_during_a_read_is_not_shown(w):
    w.data.during = lambda: w.data.put("customer", "MINE", owner="rep2")
    assert code(w.call("rep", "customer.get", {"id": "MINE"})) == "not_found"


def test_a_replay_needs_the_right_again(w):
    req = w.req("rep", "customer.create", args_for(w.tool("customer.create")))
    first = w.service.call(req)
    assert code(first) == "ok" and w.service.call(req)["replayed"] is True
    rid = first["result"]["id"]
    w.data.put("customer", rid, owner="rep2")
    assert code(w.service.call(req)) == "not_found"  # the record it created is no longer the caller's
    w.data.put("customer", rid, owner="rep")
    w.resolver.roles[("t-a", "rep")] = ()
    assert code(w.service.call(req)) == "permission_denied" and len(w.data.calls) == 1


def test_a_replay_shows_only_what_the_person_may_see_now(w):
    w.data.result = {"id": "C-1", "version": 1, "credit_limit": {"currency": "SAR", "value": "9000"}}
    req = w.req("boss", "customer.create", args_for(w.tool("customer.create")))
    assert "credit_limit" in w.service.call(req)["result"]
    w.data.put("customer", "C-1", owner="boss")
    w.resolver.roles[("t-a", "boss")] = ("sales_rep",)
    again = w.service.call(req)
    assert again["replayed"] is True and again["result"]["id"] == "C-1" and "credit_limit" not in again["result"]


# ---- the tool ---------------------------------------------------------------------------------------------------------
def test_a_renamed_or_edited_tool_is_refused(w):
    renamed, edited, extra = (copy.deepcopy(w.tools) for _ in range(3))
    next(t for t in renamed if t["name"] == "payment.list")["name"] = "customer.list_all"
    next(t for t in edited if t["name"] == "payment.list")["requires"]["roles"].append("sales_rep")
    extra.append({**copy.deepcopy(w.tool("payment.list")), "name": "payment.peek"})
    for tools, name in ((renamed, "customer.list_all"), (edited, "payment.list"), (extra, "payment.peek")):
        assert code(w.make_service(tools).call(w.req("rep", name, {}))) == "permission_denied"
    assert w.data.calls == [] and why(w) == "tool_not_in_plan"


def test_a_tool_changed_after_the_service_was_built_is_refused(w):
    live = next(t for t in w.plans["t-a"].tools if t["name"] == "customer.get")
    live["requires"]["roles"].remove("accountant")
    assert code(w.call("rep", "customer.get", {"id": "MINE"})) == "permission_denied" and why(w) == "tool_changed"


def test_a_tool_that_is_twice_in_the_plan_is_refused(w):
    w.plans["t-a"].tools.append(copy.deepcopy(w.tool("customer.get")))
    assert code(w.call("rep", "customer.get", {"id": "MINE"})) == "permission_denied"


def test_the_plan_of_another_tenant_or_none_is_refused(w):
    w.plans["t-a"] = dataclasses.replace(w.plans["t-a"], tenant_id="t-b")
    assert code(w.call("rep", "customer.get", {"id": "MINE"})) == "permission_denied" and why(w) == "plan_unreadable"
    del w.plans["t-a"]
    assert code(w.call("rep", "customer.get", {"id": "MINE"})) == "permission_denied" and w.data.calls == []


def test_a_role_that_may_not_read_the_entity_gets_none_of_its_tools(bp, tmp_path):
    p = next(p for r in bp["roles"] if r["id"] == "sales_rep" for p in r["permissions"] if p["entity"] == "customer")
    p["actions"].remove("read")
    world = World(bp, tmp_path)
    world.member("rep", "sales_rep")
    assert "sales_rep" in world.tool("customer.create")["requires"]["roles"]
    r = world.call("rep", "customer.create", args_for(world.tool("customer.create")))
    assert code(r) == "permission_denied" and why(world) == "role" and world.data.calls == []


# ---- records ----------------------------------------------------------------------------------------------------------
def test_hidden_and_missing_records_look_the_same(w):
    for tool in ("sales_order.get", "sales_order.transition"):
        got = []
        for rid in ("HERS", "NOPE"):
            r = w.call("rep", tool, {"id": rid} if tool.endswith("get") else move(rid))
            r.pop("audit_id")
            got.append(r)
        assert got[0] == got[1] and code(got[0]) == "not_found" and got[0]["error"]["details"] == {}
    assert w.data.calls == []


def test_a_customer_named_on_an_order_must_be_the_callers_too(w):
    hidden, gone, foreign = (w.call("rep", "sales_order.create", order(w, i)) for i in ("HERS", "NOPE", "FOREIGN"))
    assert code(hidden) == "not_found" and hidden["error"] == gone["error"] == foreign["error"]
    assert "/customer" in hidden["error"]["details"]["fields"] and w.data.calls == []
    assert code(w.call("rep", "sales_order.create", order(w))) == "ok"


def test_a_record_named_in_a_line_is_checked(w):
    args = order(w)
    args["lines"][0] = {**args["lines"][0], "item": "FOREIGN"}
    r = w.call("rep", "sales_order.create", args)
    assert code(r) == "not_found" and r["error"]["details"]["fields"] == ["/lines/0/item"] and w.data.calls == []


def test_only_who_holds_the_move_for_that_record_cancels(w):
    tool = w.tool("sales_order.transition")
    holders = next(t for t in tool["transitions"] if t["id"] == "cancel_draft")["allowed_roles"]
    assert "sales_rep" in holders and "branch_sales_manager" in holders
    assert code(w.call("rep", "sales_order.transition", move("HERS"))) == "not_found"
    assert code(w.call("keeper", "sales_order.transition", move("HERS"))) == "permission_denied" and w.data.calls == []
    r = w.call("branch", "sales_order.transition", move("HERS"))  # wider scope, holds the move
    assert code(r) == "ok"
    rec = w.audit.records[-1]
    assert (rec["user_id"], rec["role_ids"], rec["transition_id"]) == ("branch", ["branch_sales_manager"], "cancel_draft")
    assert code(w.call("branch", "sales_order.transition", move("RIYADH"))) == "not_found"


def test_a_new_record_stays_inside_the_callers_places(w):
    assert code(w.call("branch", "sales_order.create", order(w))) == "ok"
    away = w.call("branch", "sales_order.create", order(w, branch="hq_riyadh"))
    assert code(away) == "permission_denied" and away["error"]["details"]["fields"] == ["/branch"]
    # the warehouse of another branch counts as that branch
    assert code(w.call("branch", "sales_order.create", order(w, warehouse="wh_riyadh"))) == "permission_denied"
    args = {**args_for(w.tool("sales_order.update"), rid="MINE"), "branch": "hq_riyadh"}
    assert code(w.call("branch", "sales_order.update", args)) == "permission_denied" and len(w.data.calls) == 1
    assert code(w.call("branch", "customer.create", args_for(w.tool("customer.create")))) == "permission_denied"


def test_a_place_that_belongs_to_no_branch_is_outside_every_branch(bp, tmp_path):
    bp["locations"].append({"id": "yard", "kind": "warehouse", "labels": {"ar": "ساحة", "en": "Yard"}})
    order_fields = next(e for e in bp["entities"] if e["id"] == "sales_order")["fields"]
    options = next(f for f in order_fields if f["id"] == "warehouse")["options"]
    options += [{**copy.deepcopy(options[0]), "value": v} for v in ("yard", "supplier_ships")]
    world = World(bp, tmp_path)
    world.member("branch", "branch_sales_manager")
    for entity in ("customer", "item", "price_list", "sales_quote", "sales_order"):
        world.data.put(entity, "MINE", places=JED)
    world.data.put("sales_order", "MIXED", places=("branch_jeddah", "yard"))
    assert code(world.call("branch", "sales_order.get", {"id": "MIXED"})) == "not_found"
    for warehouse in ("yard", "supplier_ships", "wh_riyadh"):  # one option of the field is no location at all
        assert code(world.call("branch", "sales_order.create", order(world, warehouse=warehouse))) == "permission_denied"
        args = {**args_for(world.tool("sales_order.update"), rid="MINE"), "warehouse": warehouse}
        assert code(world.call("branch", "sales_order.update", args)) == "permission_denied"
    assert world.data.calls == []
    assert code(world.call("branch", "sales_order.create", order(world, warehouse="wh_jeddah"))) == "ok"


def test_every_place_of_a_record_has_to_fit(bp, tmp_path):
    """An order names a branch and a warehouse. The keeper of a warehouse sees it only with the branch above that one."""
    next(r for r in bp["roles"] if r["id"] == "warehouse_keeper")["scope"]["values"] = ["wh_jeddah"]
    bp["locations"].append({"id": "desk", "kind": "department", "parent": "branch_jeddah", "labels": {"ar": "قسم", "en": "Desk"}})
    world = World(bp, tmp_path)
    world.member("keeper", "warehouse_keeper")
    for i, (places, answer) in enumerate((
            (("wh_jeddah",), "ok"), (("wh_jeddah", "branch_jeddah"), "ok"), (("wh_jeddah", "hq_riyadh"), "not_found"),
            (("wh_jeddah", "branch_jeddah", "hq_riyadh"), "not_found"), (("wh_jeddah", "desk"), "not_found"),
            (("branch_jeddah",), "not_found"), ((), "not_found"))):
        world.data.put("sales_order", f"SO-{i}", places=places)
        assert code(world.call("keeper", "sales_order.get", {"id": f"SO-{i}"})) == answer, places


def own_place_rules(services):
    """The product modules under `services` that decide about the places of a record without the rule of the tool calls.
    A module that holds the live feed's rights (`FeedRights`) calls `reads` of `toolapi.authorize` and does nothing else
    with places: it hands them over (`RecordFacts(places=...)`). In `operate` nobody else reads or keeps places at all,
    also not by name in a text (`getattr`, a key of a dict). Found by what is in the file, so a move changes nothing."""
    out, kinds = [], {"branch", "warehouse", "department", "parent"}
    for path in sorted(services.rglob("*.py")):
        text, inside = path.read_text(encoding="utf-8"), path.relative_to(services).parts
        if "tests" in inside or inside[-2:] == ("toolapi", "authorize.py") or not re.search(r"\bplaces\b|FeedRights", text):
            continue
        nodes = list(ast.walk(ast.parse(text)))
        feed = any(isinstance(n, ast.ClassDef) and n.name == "FeedRights" for n in nodes)
        if not feed and inside[0] != "operate":  # `places` elsewhere are the digits after a decimal point
            continue
        shared = {a.asname or a.name for n in nodes if isinstance(n, ast.ImportFrom) and n.module == "toolapi.authorize"
                  for a in n.names if a.name in ("reads", "RecordFacts")}
        calls = [n for n in nodes if isinstance(n, ast.Call) and getattr(n.func, "id", None) in shared]
        handed = {id(k.value) for n in calls for k in n.keywords if k.arg == "places"}
        asks = any(n.func.id not in ("RecordFacts",) for n in calls)
        touches = any(isinstance(n, ast.Attribute) and n.attr == "places" and id(n) not in handed
                      or isinstance(n, ast.AnnAssign) and getattr(n.target, "id", None) == "places"
                      or isinstance(n, ast.Constant) and n.value == "places" for n in nodes)
        decides = feed and any(isinstance(n, ast.Constant) and n.value in kinds or isinstance(n, (ast.Name, ast.alias))
                               and "LOCATION" in (getattr(n, "id", None) or getattr(n, "name", "")).upper() for n in nodes)
        if touches or decides or feed and not asks:
            out.append("/".join(inside))
    return out


def test_the_live_feed_has_no_place_rule_of_its_own():
    """ADR-0153 item 12: one rule for places. Red as soon as the feed's rights (#1013) are in one tree with this authorizer
    and still decide by themselves. The pull request that merges second makes them ask `toolapi.authorize.reads`; the
    change is written out in #1013."""
    assert own_place_rules(OPERATE.parent) == []


ASKS = ("from toolapi.authorize import RecordFacts, reads\n\nclass FeedRights:\n"
        "    def authorize(self, plan, r, scope, person):\n")


@pytest.mark.parametrize("name", ["agui/rights.py", "agui/feed/who.py"])
@pytest.mark.parametrize("text,own", [
    ("class Record:\n    places: tuple = ()\n\nclass FeedRights:\n    pass", True),
    ("def inside(scope, record):\n    return set(record.places) <= set(scope.values)", True),
    ("from toolapi.authorize import AppliedPlan\n\nclass FeedRights:\n    pass", True),
    ("from toolapi.authorize import reads\n\nclass FeedRights:\n    pass", True),  # imported and not asked
    ("from toolapi.authorize import RecordFacts, reads\n\nclass Record(RecordFacts):\n    title: str = ''\n\nclass FeedRights:\n"
     "    def authorize(self, plan, r, scope, person):\n        return reads(plan, RecordFacts(places=r.places), scope, person)", False),
    # asks the shared rule and decides by itself too, or reads the places in another way
    (ASKS + "        return r.places == () or reads(plan, RecordFacts(places=r.places), scope, person)", True),
    (ASKS + "        return scope.type == 'branch' or reads(plan, RecordFacts(places=r.places), scope, person)", True),
    (ASKS + "        return scope.type in _LOCATION_SCOPES or reads(plan, RecordFacts(places=r.places), scope, person)", True),
    (ASKS + "        return reads(plan, RecordFacts(places=()), scope, person) or bool(getattr(r, 'places'))", True),
    ("def inside(scope, record):\n    return set(record['places']) <= set(scope.values)", True)])
def test_a_place_rule_beside_this_one_is_found_wherever_it_sits(tmp_path, name, text, own):
    path = tmp_path / "operate" / name
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")
    assert own_place_rules(tmp_path) == (["operate/" + name] if own else [])


def test_a_transfer_needs_both_warehouses(bp, tmp_path):
    keeper = next(r for r in bp["roles"] if r["id"] == "warehouse_keeper")
    keeper["scope"]["values"] = ["wh_jeddah"]
    world = World(bp, tmp_path)
    world.member("keeper", "warehouse_keeper")
    world.data.put("stock_transfer", "ST-1", places=("wh_jeddah", "wh_riyadh"))
    world.data.put("stock_transfer", "ST-2", places=("wh_jeddah",))
    world.data.put("stock_transfer", "ST-3")
    got = [code(world.call("keeper", "stock_transfer.get", {"id": f"ST-{i}"})) for i in (1, 2, 3)]
    assert got == ["not_found", "ok", "not_found"]


def test_a_keeper_does_not_put_a_record_at_another_branch(bp, tmp_path):
    """A stock note with a warehouse and a branch: the branch is the one above the keeper's own warehouse."""
    next(r for r in bp["roles"] if r["id"] == "warehouse_keeper")["scope"]["values"] = ["wh_riyadh"]
    fields = next(e for e in bp["entities"] if e["id"] == "stock_transfer")["fields"]
    source = next(f for f in fields if f["id"] == "source_warehouse")
    option = source["options"][0]
    source["options"] = [*source["options"], {**option, "value": "hq_riyadh"}]
    fields.append({**copy.deepcopy(source), "id": "branch", "required": False,
                   "options": [{**option, "value": v} for v in ("hq_riyadh", "branch_jeddah")]})
    world = World(bp, tmp_path)
    world.member("keeper", "warehouse_keeper")
    world.data.put("item", "PEN")
    world.data.put("stock_transfer", "ST", places=("wh_riyadh",))
    new = args_for(world.tool("stock_transfer.create"), ("wh_riyadh",), lambda e: "PEN")
    change = args_for(world.tool("stock_transfer.update"), rid="ST")
    for name, base in (("create", new), ("update", change)):
        away = world.call("keeper", f"stock_transfer.{name}", {**base, "branch": "branch_jeddah"})
        assert code(away) == "permission_denied" and away["error"]["details"]["fields"] == ["/branch"]
        # a field for a warehouse that names the whole branch would take the record out of every keeper's hands
        high = world.call("keeper", f"stock_transfer.{name}", {**base, "source_warehouse": "hq_riyadh"})
        assert code(high) == "permission_denied" and high["error"]["details"]["fields"] == ["/source_warehouse"]
        assert world.data.calls == []
    for name, base in (("create", new), ("update", change)):
        assert code(world.call("keeper", f"stock_transfer.{name}", {**base, "branch": "hq_riyadh"})) == "ok"


def test_assigned_records(bp, tmp_path):
    next(r for r in bp["roles"] if r["id"] == "sales_rep")["scope"] = {"type": "assigned_records"}
    world = World(bp, tmp_path)
    world.member("rep", "sales_rep")
    world.data.put("customer", "A", owner="boss", assignees=("rep",))
    world.data.put("customer", "B", owner="rep")
    world.data.put("customer", "C")
    facts, fields = world.data.records[("t-a", "customer", "C")]
    world.data.records[("t-a", "customer", "C")] = (dataclasses.replace(facts, assignees="rep and others"), fields)
    assert [code(world.call("rep", "customer.get", {"id": i})) for i in "ABC"] == ["ok", "not_found", "not_found"]
    assert code(world.call("rep", "customer.create", args_for(world.tool("customer.create")))) == "permission_denied"


@pytest.mark.parametrize("facts", [
    None, {"owner": "rep"}, RecordFacts("t-b", "customer", "MINE", "rep"), RecordFacts("t-a", "supplier", "MINE", "rep"),
    RecordFacts("t-a", "customer", "OTHER", "rep")])
def test_a_wrong_answer_of_the_record_reader_is_not_found(w, facts):
    w.data.records[("t-a", "customer", "MINE")] = (facts, {})
    assert code(w.call("rep", "customer.get", {"id": "MINE"})) == "not_found" and w.data.calls == []


def test_a_record_at_an_unknown_place_is_not_found_like_any_other(w):
    w.data.put("customer", "ODD", places=("closed_branch",))
    odd, gone = (w.call("branch", "customer.get", {"id": i}) for i in ("ODD", "NOPE"))
    assert odd["error"] == gone["error"]


def test_a_dead_record_store_denies(w):
    w.data.down = True
    assert code(w.call("rep", "customer.get", {"id": "MINE"})) == "permission_denied" and w.data.calls == []


# ---- fields and results -------------------------------------------------------------------------------------------------
def test_hidden_fields_are_neither_written_nor_shown(w):
    w.data.put("customer", "MINE", owner="rep", customer_name="Sample", credit_limit={"currency": "SAR", "value": "9000"})
    r = w.call("rep", "customer.get", {"id": "MINE"})
    assert code(r) == "ok" and not {"credit_limit", "engine_secret"} & set(r["result"]) and r["result"]["version"] == 1
    args = {**args_for(w.tool("customer.update"), rid="MINE"), "credit_limit": {"currency": "SAR", "value": "1"}}
    if "credit_limit" in w.tool("customer.update")["input_schema"]["properties"]:
        w.data.calls.clear()
        refused = w.call("rep", "customer.update", args)
        assert code(refused) == "invalid_arguments" and refused["error"]["details"] == {"fields": [""]} and w.data.calls == []


def test_a_field_the_role_may_only_read_is_refused_by_name(bp, tmp_path):
    p = next(p for r in bp["roles"] if r["id"] == "sales_rep" for p in r["permissions"] if p["entity"] == "sales_quote")
    p["readOnlyFields"] = ["notes"]
    world = World(bp, tmp_path)
    world.member("rep", "sales_rep")
    world.data.put("sales_quote", "MINE", owner="rep")
    base = args_for(world.tool("sales_quote.update"), rid="MINE")
    r = world.call("rep", "sales_quote.update", {**base, "notes": "x"})
    assert code(r) == "permission_denied" and r["error"]["details"]["fields"] == ["/notes"] and world.data.calls == []
    assert code(world.call("rep", "sales_quote.update", base)) == "ok"


def test_the_result_must_be_the_record_that_was_asked_for(w):
    w.data.result = {"id": "HERS", "version": 1}
    assert code(w.call("rep", "customer.get", {"id": "MINE"})) == "not_found"
    w.data.put("customer", "MINE2", owner="rep")
    w.data.result = {"id": "MINE2", "version": 1}
    assert code(w.call("rep", "customer.get", {"id": "MINE"})) == "not_found"
    # a write that answers with another record happened, so its outcome is unknown and the answer is not shown
    r = w.call("rep", "sales_quote.update", args_for(w.tool("sales_quote.update"), rid="MINE"))
    assert r["error"]["details"]["outcome"] == "unknown" and "MINE2" not in str(r)


WRONG = ["secret 12.50", 12, True, [], ["secret 12.50"], [{"id": "MINE", "notes": "secret 12.50"}]]


@pytest.mark.parametrize("answer", WRONG)
@pytest.mark.parametrize("tool", ["customer.create", "customer.update", "customer.export", "sales_order.transition"])
def test_a_write_that_answers_something_else_than_a_record_tells_nothing_of_it(w, tool, answer):
    """The write has reached the engine, so its outcome is unknown, now and for every repeat of the call."""
    who, args = ("rep", move("MINE")) if tool == "sales_order.transition" else ("boss", args_for(w.tool(tool), rid="MINE"))
    assert code(w.call(who, tool, args)) == "ok"
    w.data.result = answer
    req = w.req(who, tool, args)
    for r in (w.service.call(req), w.service.call(req)):
        assert code(r) == "engine_error" and r["error"]["details"]["outcome"] == "unknown" and "secret" not in str(r)
        assert "result" not in r
    assert len(w.data.calls) == 2 and "result_unreadable" in [x.get("denied_by") for x in w.audit.records]


@pytest.mark.parametrize("answer", WRONG)
@pytest.mark.parametrize("tool,args", [("customer.get", {"id": "MINE"}), ("customer.list", {})])
def test_a_read_that_answers_something_else_than_a_record_shows_nothing(w, tool, args, answer):
    w.data.result = answer
    r = w.call("boss", tool, args)
    assert r["status"] == "error" and "result" not in r and "secret" not in str(r) and why(w) == "result_unreadable"


@pytest.mark.parametrize("field,value", [("lines", "Pen 12.50"), ("lines", ["Pen 12.50"]), ("total_amount", "12.50"),
                                         ("notes", {"unit_price": "12.50"}), ("notes", ["12.50"])])
@pytest.mark.parametrize("tool", ["sales_order.get", "sales_order.list", "sales_order.update"])
def test_text_where_the_record_has_rows_or_an_amount_is_not_shown(w, tool, field, value):
    """What stands in such a text no field rule can tell, so the whole answer is refused. An empty field is no such thing."""
    args = {} if tool.endswith("list") else args_for(w.tool(tool), JED, lambda e: "MINE", "MINE")
    for given, ok in ((None, True), (value, False)):
        record = {"id": "MINE", "version": 1, field: given}
        w.data.result = {"rows": [record]} if tool.endswith("list") else record
        r = w.call("rep", tool, args)
        assert (code(r) == "ok") is ok and "12.50" not in str(r), r
    assert why(w) == "result_unreadable"


def test_a_list_with_one_row_outside_the_scope_shows_none(w):
    w.data.result = {"rows": [{"id": "MINE", "version": 1}]}
    r = w.call("rep", "customer.list", {})
    assert code(r) == "ok" and [x["id"] for x in r["result"]["rows"]] == ["MINE"]
    w.data.result["rows"].append({"id": "HERS", "version": 1})
    r = w.call("rep", "customer.list", {})
    assert code(r) == "not_found" and "HERS" not in str(r)


def test_the_engine_gets_only_the_callers_role_and_scope(w):
    w.data.result = {"rows": []}
    assert code(w.call("rep", "customer.list", {}, role_ids=("owner",))) == "ok"
    sent = w.data.tools[-1]["requires"]
    assert sent["roles"] == ["sales_rep"] and sent["scopes_by_role"] == {"sales_rep": {"type": "own_records"}}


def test_an_export_leaves_only_with_the_whole_company_and_no_hidden_field(bp, tmp_path):
    p = next(p for r in bp["roles"] if r["id"] == "accountant" for p in r["permissions"] if p["entity"] == "item")
    p["hiddenFields"] = ["cost_price"]
    world = World(bp, tmp_path)
    for user, role in (("branch", "branch_sales_manager"), ("books", "accountant"), ("boss", "owner")):
        world.member(user, role)
    args = args_for(world.tool("item.export"))
    assert code(world.call("branch", "sales_order.export", args)) == "permission_denied"
    assert code(world.call("books", "item.export", args)) == "permission_denied"
    assert code(world.call("books", "sales_order.export", args)) == code(world.call("boss", "item.export", args)) == "ok"
    # the plan does not say what a customer's code is made of, so it is hidden from whom anything is hidden (item 14)
    assert code(world.call("books", "customer.export", args)) == "permission_denied"
    assert code(world.call("boss", "customer.export", args)) == "ok"
    # a report could show the hidden price
    report = next(r["id"] for r in bp["reports"] if "accountant" in r["visibleToRoles"])
    assert code(world.call("books", "report.run", {"report_id": report})) == "permission_denied"


def test_a_report_needs_the_scope_of_the_whole_company(bp, tmp_path):
    for role in bp["roles"]:
        for p in role["permissions"]:
            p.pop("hiddenFields", None)
    for entity in bp["entities"]:
        for f in entity.get("fields") or []:
            f.pop("visibleToRoles", None)
    world = World(bp, tmp_path)
    world.member("rep", "sales_rep")
    assert code(world.call("rep", "report.run", {"report_id": "my_orders"})) == "permission_denied"
    assert why(world) == "scope_not_provable" and world.data.calls == []


# ---- the edges of the port ----------------------------------------------------------------------------------------------
def test_unreadable_scopes_deny(w):
    for scope in ({"type": "company", "values": ["x"]}, {"type": "branch"}, {"type": "branch", "values": []}, {"type": "region"},
                  {"type": "own_records", "extra": 1}, {"type": "branch", "values": "branch_jeddah"}):
        tools = copy.deepcopy(w.tools)
        next(t for t in tools if t["name"] == "customer.get")["requires"]["scopes_by_role"]["sales_rep"] = scope
        w.plans["t-a"] = AppliedPlan("t-a", tools, w.bp["locations"])
        assert code(w.make_service(tools).call(w.req("rep", "customer.get", {"id": "MINE"}))) == "permission_denied"
    assert w.data.calls == []


def test_the_reason_stays_in_the_audit_record(w):
    r = w.call("rep", "customer.get", {"id": "HERS"})
    assert why(w) == "record" and "record" not in str(r["error"]["details"])
    assert Denied("x", code="something_new").code == "permission_denied"


def test_a_service_without_the_authorizer_runs_nothing(w):
    svc = ToolCallService(w.tools, store=w.store, engine=w.data, authorizer=None, audit=w.audit)
    assert code(svc.call(w.req("boss", "customer.get", {"id": "MINE"}))) == "permission_denied" and w.data.calls == []


def test_every_refusal_has_a_plain_sentence_in_both_languages():
    en, ar = ([refusal_text(c, x) for c in CODES] for x in ("en", "ar"))
    assert len(set(en)) == len(set(ar)) == len(CODES) and not set(en) & set(ar)
    assert all(re.search("[\u0600-\u06ff]", t) for t in ar) and not any(_FORBIDDEN.search(t) for t in en + ar)
    assert "or you do not have access" in refusal_text("not_found")  # the same sentence for hidden and missing
    assert refusal_text("no_such_code", "fr") == refusal_text("permission_denied", "en")
