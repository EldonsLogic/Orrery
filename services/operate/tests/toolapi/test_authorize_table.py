"""OPR-004: every tool and every move of every sample plan, for every role, at every place a record can be.

The expected answer is worked out here from the Blueprint itself (role permissions, `allowedRoles`, role scope), not from
the generated tools, so a mistake in the generator and one in the authorizer both show. Made-up data."""
import json
from collections import Counter

import pytest
from authz_world import OPERATE, World, args_for, code

REPO = OPERATE.parents[1]
MODULES = REPO / "contracts/examples/blueprint-modules-minimal.json"
VERB_ACTION = {"get": "read", "list": "read", "export": "export", "create": "create", "update": "update", "submit": "submit",
               "cancel": "cancel", "approve": "approve", "update_contact_details": "update", "update_bank_details": "update"}


def template_plan():
    import sys
    sys.path.insert(0, str(REPO / "services/discovery/templates"))
    from instantiate import instantiate
    return instantiate(REPO / "services/discovery/templates/trading-distribution/blueprint.template.json",
                       {"country": "sa", "name_ar": "شركة اختبار للتجارة", "name_en": "Sample Trading Co.", "branches": 2,
                        "vat_registered": True, "vat_number": "300000000000003", "languages": ["ar", "en"]})


def plan(name):
    if name == "template":
        return template_plan(), None
    path = {"trading": REPO / "services/blueprint/fixtures/trading-distribution.blueprint.json",
            "minimal": REPO / "contracts/examples/blueprint-trading-minimal.json", "modules": MODULES}[name]
    bp = json.loads(path.read_text(encoding="utf-8"))
    if name != "modules":
        return bp, None
    # this sample has no reviewed class for its new entities; the plain class is enough to ask who may call what
    from toolapi.generate import generate_tool_api
    missing = [i.pointer.rpartition("/")[2] for i in generate_tool_api(bp).errors if i.code == "TAPI-CLASS-001"]
    return bp, {"source": "l0:test", "entity_classes": {e: "plain" for e in missing}}


PLANS = ["trading", "minimal", "modules", "template"]


def moves(bp):
    return {(w["entity"], t["id"]): t for w in bp.get("workflows") or [] for t in w["transitions"]}


def may(bp, role, tool, args):
    """Does the Blueprint give this role this tool (this move)?"""
    r = next(x for x in bp["roles"] if x["id"] == role)
    if r.get("canUseChatActions", True) is False:
        return False
    can = {(p["entity"], a) for p in r["permissions"] for a in p["actions"]}
    entity, verb = tool["entity"], tool["name"].rpartition(".")[2]
    if entity is None:
        return None  # platform tools: test_platform_tools
    if (entity, "read") not in can:
        return False
    if "transition_id" in args:
        return role in moves(bp)[(entity, args["transition_id"])]["allowedRoles"]
    return (entity, VERB_ACTION[verb]) in can


def rules(bp, role, entity, key):
    out = set()
    for p in next(x for x in bp["roles"] if x["id"] == role)["permissions"]:
        if p["entity"] == entity:
            out |= set(p.get(key) or [])
    if key == "hiddenFields":
        fields = next(e for e in bp["entities"] if e["id"] == entity).get("fields") or []
        out |= {f["id"] for f in fields if f.get("visibleToRoles") and role not in f["visibleToRoles"]}
    return out


def lineage(bp, loc):
    by = {x["id"]: x for x in bp["locations"]}
    while loc:
        yield loc, by[loc]["kind"]
        loc = by[loc].get("parent")


def places(bp, scope):
    """(places inside the scope, places outside it) as location ids."""
    inside, outside = [], []
    for loc in bp["locations"]:
        hit = next((i for i, kind in lineage(bp, loc["id"]) if kind == scope["type"]), None)
        if hit is not None:
            (inside if hit in scope["values"] else outside).append(loc["id"])
    return inside, outside


def spread(world, bp, user, scope):
    """One record of every entity at each position."""
    inside, outside = places(bp, scope) if scope.get("values") else ([], [])
    data = world.data
    for e in bp["entities"]:
        eid = e["id"]
        data.put(eid, "IN", owner=user, assignees=(user,), places=inside[:1])
        data.put(eid, "OUT", owner="someone", assignees=("someone",), places=outside[:1])
        data.put(eid, "THEIRS", tenant="t-b", owner=user, assignees=(user,), places=inside[:1])
    return inside


def cases(world):
    for tool in world.tools:
        base = args_for(tool)
        if "transitions" in tool:
            for m in tool["transitions"]:
                yield tool, m, m["id"]
        elif tool["entity"] is not None:
            yield tool, tool, None
        assert isinstance(base, dict)


def needs_approval(tool, judged):
    a = judged["approval"]
    return judged["risk_class"] in ("R3", "R4") or a["required"] or a["conditional"] or a["rules"] != []


def call(world, tool, move, role, rid, inside, named=None, **kw):
    """`named` collects the entities of the records that the form itself needs (the customer of an order)."""
    args = args_for(tool, inside, lambda entity: (named.add(entity) if named is not None else None) or "IN", rid)
    if move:
        args["transition_id"] = move
    return args, world.call(f"u-{role}", tool["name"], args, **kw)


# The sample trading plan lets a warehouse keeper create these two, but not see the customer or supplier the form needs.
# Refused until the founders answer (ADR-0153, question 2); a plan that mends it turns this red.
UNSEEN = {("warehouse_keeper", "delivery_note.create"), ("warehouse_keeper", "purchase_receipt.create")}


@pytest.mark.parametrize("name", PLANS)
def test_role_scope_and_approval_for_every_tool(tmp_path, name):
    bp, registry = plan(name)
    seen, unseen = Counter(), set()
    for role in bp["roles"]:
        readable = {p["entity"] for p in role["permissions"] if "read" in p["actions"]}
        rid, scope, user = role["id"], role["scope"], f"u-{role['id']}"
        (tmp_path / rid).mkdir()
        world = World(bp, tmp_path / rid, registry)
        world.member(user, rid)
        inside = spread(world, bp, user, scope)
        for tool, judged, move in cases(world):
            named, verb = "id" in tool["input_schema"]["properties"], tool["name"].rpartition(".")[2]
            for at in ("IN", "OUT", "GONE", "THEIRS") if named else ("IN",):
                before, links = len(world.data.calls), set()
                args, resp = call(world, tool, move, rid, at, inside, links)
                sent, entity = set(args), tool["entity"]
                if not may(bp, rid, tool, args) or sent & rules(bp, rid, entity, "hiddenFields") or \
                        sent & rules(bp, rid, entity, "readOnlyFields"):
                    want = "permission_denied"
                elif verb == "export" and (scope["type"] != "company" or rules(bp, rid, entity, "hiddenFields")):
                    want = "permission_denied"
                elif at in ("GONE", "THEIRS") or (at == "OUT" and scope["type"] != "company"):
                    want = "not_found"
                elif links - readable:
                    want = "not_found"
                    unseen.add((rid, tool["name"]))
                elif needs_approval(tool, judged):
                    want = "approval_required"
                elif verb == "create" and scope.get("values") and not any(
                        s.get("enum") and args.get(k) in inside for k, s in tool["input_schema"]["properties"].items()):
                    want = "permission_denied"  # nothing in the call says where the new record belongs
                elif verb == "list" and scope["type"] != "company":
                    want = "not_found"  # the engine of this test also returns the rows outside the scope
                else:
                    want = "ok"
                got = code(resp)
                # a cancel, and a move the call service cannot judge (its guards need the record), wait for the approval store
                if want == "ok" and (move or verb == "cancel") and got == "approval_required":
                    want = got
                if want == "approval_required" and verb == "create" and got == "permission_denied" and scope.get("values"):
                    want = got  # placement is checked before the approval rule
                assert got == want, (name, rid, tool["name"], move, at, resp)
                reached = len(world.data.calls) > before
                assert reached == (want == "ok" or (want == "not_found" and verb == "list")), (rid, tool["name"], move, at)
                if want == "not_found" and named and not links:
                    assert resp["error"]["details"] == {}
                seen[want] += 1
    assert unseen == (UNSEEN if name in ("trading", "template") else set())
    assert min(seen[k] for k in ("ok", "permission_denied", "not_found")) > 20, seen
    if name != "modules":
        assert seen["approval_required"] > 5, seen


@pytest.mark.parametrize("name", PLANS)
def test_risk_and_approval_for_agents(tmp_path, name):
    """Agent calls on the caller's own record, clean and tainted: at most R1, never where the plan wants a person."""
    class Released:
        def engaged(self, tenant_id, agent_id):
            return False

    bp, registry = plan(name)
    ran = 0
    for role in bp["roles"]:
        rid, user = role["id"], f"u-{role['id']}"
        (tmp_path / rid).mkdir()
        world = World(bp, tmp_path / rid, registry, kill_switch=Released(), agent_may=lambda *a: True)
        world.member(user, rid)
        inside = spread(world, bp, user, role["scope"])
        for tool, judged, move in cases(world):
            for tainted in (False, True):
                args, human = call(world, tool, move, rid, "IN", inside)
                before = len(world.data.calls)
                _, agent = call(world, tool, move, rid, "IN", inside, agent_class=True, agent_id="agent-1", tainted=tainted)
                reached = len(world.data.calls) > before
                rank = int(tool["risk_class"][1]) if move else int(judged["risk_class"][1])
                blocked = rank >= 2 or judged["approval"]["agent_required"] or tool["approval"]["agent_required"] or \
                    tool["agent_creatable"] is not True or judged["agent_creatable"] is not True or (tainted and rank >= 1)
                where = (name, rid, tool["name"], move, tainted, agent)
                if code(human) != "ok":
                    assert code(agent) != "ok", where  # an agent never does more than its person
                elif blocked:
                    assert code(agent) in ("permission_denied", "approval_required") and not reached, where
                else:
                    assert code(agent) == "ok", where
                    ran += 1
    assert ran > 10


@pytest.mark.parametrize("name", ["trading", "minimal", "template"])
def test_platform_tools(tmp_path, name):
    """Reports: the roles the plan names for each, and only with the scope of the whole company."""
    bp, registry = plan(name)
    world = World(bp, tmp_path, registry)
    for role in bp["roles"]:
        user = f"u-{role['id']}"
        world.member(user, role["id"])
        for report in bp["reports"]:
            if report["id"] not in world.tool("report.run")["input_schema"]["properties"]["report_id"]["enum"]:
                continue
            ok = role["id"] in report["visibleToRoles"] and role["scope"]["type"] == "company" \
                and role.get("canUseChatActions", True)
            got = code(world.call(user, "report.run", {"report_id": report["id"]}))
            assert got == ("ok" if ok else "permission_denied"), (role["id"], report["id"])
