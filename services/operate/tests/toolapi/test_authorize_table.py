"""OPR-004: every tool and every move of every sample plan, for every role, at every place a record can be.

The expected answer is worked out here from the Blueprint itself (role permissions, `allowedRoles`, role scope), not from
the generated tools, so a mistake in the generator and one in the authorizer both show. Made-up data."""
import json
from collections import Counter

import pytest
from authz_world import OPERATE, World, args_for, code, value_for

from runtime.kill_switch import FakeKillSwitch
from toolapi.controlplane import AgentTask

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
    if name == "item rows":  # the minimal plan with order lines made of the item itself, as it was
        bp, registry = plan("minimal")
        next(e for e in bp["entities"] if e["id"] == "sales_order")["relations"][0]["target"] = "item"
        return bp, registry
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
SHARED = {"item"}  # read whole by everybody whose role may read it (ADR-0153, question 1)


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


def rows_of(bp, entity):
    """{relation: entity of its rows} of the tables inside a record."""
    e = next(e for e in bp["entities"] if e["id"] == entity)
    return {r["id"]: r["target"] for r in e.get("relations") or [] if r["kind"] == "child_table"}


def rules(bp, role, entity, key, rows=True):
    """The fields the plan hides or locks for a role; `lines.unit_price` is a field of the rows in `lines`."""
    out = set()
    for p in next(x for x in bp["roles"] if x["id"] == role)["permissions"]:
        if p["entity"] == entity:
            out |= set(p.get(key) or [])
    if key == "hiddenFields":
        fields = next(e for e in bp["entities"] if e["id"] == entity).get("fields") or []
        out |= {f["id"] for f in fields if f.get("visibleToRoles") and role not in f["visibleToRoles"]}
    for relation, target in rows_of(bp, entity).items() if rows else ():
        out |= {f"{relation}.{f}" for f in rules(bp, role, target, key, rows=False)}
    return out


def with_made(bp, role, entity, hide):
    """`hide`, and what the plan's words make out of it, read from the Blueprint: a field that is only read or computed is
    made of its inputs and, on a record with rows, of the rows. Without inputs, or as a number made of texts only, it may
    be made of anything the plan hides from this role."""
    kinds = {e["id"]: {f["id"]: f for f in e.get("fields") or []} for e in bp["entities"]}
    tables, hide = rows_of(bp, entity), set(hide)
    anything = any(rules(bp, role, e, "hiddenFields") for e in kinds if may_read(bp, role, e))
    parts = [("", kinds[entity], tables)] + [(f"{r}.", kinds[t], {}) for r, t in tables.items()]
    for _ in range(sum(len(fields) for _, fields, _ in parts)):
        for at, fields, rows in parts:
            for f, s in fields.items():
                inputs = s.get("computed", {}).get("inputs", []) if s.get("computed") or s.get("readOnly") else None
                if inputs is None or f == "total_stock":  # ADR-0153 item 11
                    continue
                number = s["type"] in ("money", "decimal", "percent", "integer")
                dark = not inputs or number and all(fields[i]["type"] in ("string", "text", "select", "boolean") for i in inputs)
                if dark and (anything or hide) or any(at + i in hide for i in inputs) \
                        or any(h == r or h.startswith(f"{r}.") for r in rows for h in hide):
                    hide.add(at + f)
    return hide


def may_read(bp, role, entity):
    return any(p["entity"] == entity and "read" in p["actions"]
               for p in next(x for x in bp["roles"] if x["id"] == role)["permissions"])


def names(record):
    """`customer`, `lines`, `lines.unit_price`: every field name in arguments or in a record."""
    rows = {k: v for k, v in record.items() if isinstance(v, list)}
    return set(record) | {f"{k}.{f}" for k, v in rows.items() for row in v if isinstance(row, dict) for f in row}


def placed(bp, entity):
    """Has the entity a field that says where a record is? Customers, items and price lists have none."""
    known = {x["id"] for x in bp["locations"]}
    fields = next(e for e in bp["entities"] if e["id"] == entity).get("fields") or []
    return any(known & {o["value"] for o in f.get("options") or []} for f in fields)


def reach(bp, scope, entity):
    """Can a person with this scope be given a record of the entity at all? A branch or a warehouse needs a place."""
    return entity in SHARED or not scope.get("values") or placed(bp, entity)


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
    """One record of every entity at each position. Nobody here created the shared ones."""
    inside, outside = places(bp, scope) if scope.get("values") else ([], [])
    data = world.data
    for e in bp["entities"]:
        eid = e["id"]
        at, away = (inside[:1], outside[:1]) if placed(bp, eid) else ((), ())
        data.put(eid, "IN", owner="someone" if eid in SHARED else user, assignees=() if eid in SHARED else (user,), places=at)
        data.put(eid, "OUT", owner="someone", assignees=("someone",), places=away)
        data.put(eid, "THEIRS", tenant="t-b", owner=user, assignees=(user,), places=at)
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


# What a role is given by the plan and still cannot do, because the form names a record this person cannot see (ADR-0153):
# question 2: the keeper may not read customers and suppliers; question 4: a customer has no branch field yet.
UNSEEN = {("warehouse_keeper", "delivery_note.create"), ("warehouse_keeper", "purchase_receipt.create"),
          ("branch_sales_manager", "sales_quote.create"), ("branch_sales_manager", "sales_order.create"),
          ("branch_sales_manager", "credit_note.create")}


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
                sent, entity = names(args), tool["entity"]
                everyone = entity in SHARED and verb in ("get", "list")
                scoped = scope["type"] != "company" and not everyone
                if not may(bp, rid, tool, args) or sent & rules(bp, rid, entity, "hiddenFields") or \
                        sent & rules(bp, rid, entity, "readOnlyFields"):
                    want = "permission_denied"
                elif verb == "export" and (scope["type"] != "company" or rules(bp, rid, entity, "hiddenFields")):
                    want = "permission_denied"
                elif at in ("GONE", "THEIRS") or (named and scoped and (at == "OUT" or not reach(bp, scope, entity))):
                    want = "not_found"
                elif links - readable or not all(reach(bp, scope, e) for e in links):
                    want = "not_found"
                    unseen.add((rid, tool["name"]))
                elif needs_approval(tool, judged):
                    want = "approval_required"
                elif verb == "create" and scope.get("values") and not any(
                        s.get("enum") and args.get(k) in inside for k, s in tool["input_schema"]["properties"].items()):
                    want = "permission_denied"  # nothing in the call says where the new record belongs
                elif verb == "list" and scoped:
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


def fill(schema):
    """A value for every field, also in one row of each table."""
    if schema.get("type") == "object":
        return {k: fill(s) for k, s in schema["properties"].items()}
    return [fill(schema["items"])] if schema.get("type") == "array" else "x"


@pytest.mark.parametrize("how", ["as the plan is", "hiddenFields", "readOnlyFields", "visibleToRoles"])
@pytest.mark.parametrize("name", [*PLANS, "item rows"])
def test_field_rules_on_records_and_their_rows(tmp_path, name, how):
    """Every sample plan with a rule on one field of every kind of row, for every second role. Each entity with a tool, for
    each role: what is shown is what the plan leaves, and a hidden or locked field is not written."""
    bp, registry = plan(name)
    tables = {t for e in bp["entities"] for t in rows_of(bp, e["id"]).values()}
    entities = {e["id"]: e for e in bp["entities"]}
    marked = [r["id"] for r in bp["roles"] if r["id"] != "owner"][::2]
    for eid in tables if how != "as the plan is" else ():
        field = next(f for f in entities[eid]["fields"] if not f.get("computed") and f["type"] != "link")
        if how == "visibleToRoles":
            field[how] = [r["id"] for r in bp["roles"] if r["id"] not in marked]
        for role in bp["roles"] if how != "visibleToRoles" else ():
            if role["id"] in marked:
                role["permissions"].append({"entity": eid, "actions": ["read"], how: [field["id"]]})
    world, seen = World(bp, tmp_path, registry), Counter()
    for tool in world.tools:
        if tool["entity"] is not None:
            hidden = {f for r in bp["roles"] for f in rules(bp, r["id"], tool["entity"], "hiddenFields")
                      if r["id"] in tool["requires"]["roles"]}
            asked = tool["input_schema"]["properties"]
            offered = {f for a in ("filter", "order_by") if a in asked
                       for f in asked[a].get("items", asked[a])["properties"]["field"]["enum"]}
            assert not offered & hidden and not any("." in f for f in offered), tool["name"]
    for role in bp["roles"]:
        rid, user = role["id"], f"u-{role['id']}"
        world.member(user, rid)
        inside = spread(world, bp, user, role["scope"])
        for eid in entities:
            get = next((t for t in world.tools if t["name"] == f"{eid}.get"), None)
            if get is None or rid not in get["requires"]["roles"]:
                continue
            world.data.put(eid, "IN", owner=user, assignees=(user,), places=inside[:1])  # also where the plan has no place
            hide, lock = rules(bp, rid, eid, "hiddenFields"), rules(bp, rid, eid, "readOnlyFields")
            hide = with_made(bp, rid, eid, hide)
            full = {**fill(get["output_schema"]), "id": "IN", "version": 1}
            for tool, args, answer in ((f"{eid}.get", {"id": "IN"}, full), (f"{eid}.list", {}, {"rows": [full]})):
                world.data.result = answer
                resp = world.call(user, tool, args)
                assert code(resp) == "ok", (rid, tool, resp)
                got = resp["result"]["rows"][0] if tool.endswith("list") else resp["result"]
                assert names(got) == {n for n in names(full) if n not in hide and n.partition(".")[0] not in hide}, (rid, tool)
            seen["hidden in rows"] += any("." in n for n in hide)
            for t in world.tools:
                if t["name"] not in (f"{eid}.create", f"{eid}.update") or rid not in t["requires"]["roles"]:
                    continue
                for path in sorted(p for p in hide | lock if "." in p):
                    relation, _, field = path.partition(".")
                    row = t["input_schema"]["properties"].get(relation, {}).get("items")
                    if row is None or field not in row["properties"]:
                        continue
                    args = args_for(t, inside, lambda entity: "IN", "IN")
                    first = args_for({"input_schema": row}, inside, lambda entity: "IN")
                    args[relation] = [{**first, field: value_for(row["properties"][field], inside, lambda entity: "IN")}]
                    before = len(world.data.calls)
                    assert code(world.call(user, t["name"], args)) == (
                        "invalid_arguments" if path in hide else "permission_denied"), (rid, t["name"], path)
                    assert len(world.data.calls) == before
                    seen["not written in rows"] += 1
            world.data.result = None
    if name != "modules":  # the one sample without rows
        assert tables and seen["hidden in rows"] >= (how in ("hiddenFields", "visibleToRoles") or name == "item rows"), seen
        assert name == "item rows" or how == "as the plan is" or seen["not written in rows"], seen


@pytest.mark.parametrize("name", PLANS)
def test_every_table_of_rows_names_the_entity_of_the_plan(tmp_path, name):
    """`x-rows-of` against the Blueprint, on every tool: later only the signature of the set keeps the two together."""
    bp, registry = plan(name)
    checked = 0
    for t in World(bp, tmp_path, registry).tools:
        if t["entity"] is not None:
            props = t["output_schema"]["properties"]
            props = props["rows"]["items"]["properties"] if t["name"].endswith(".list") else props
            named = {f: s["x-rows-of"] for f, s in props.items() if "x-rows-of" in s}
            tables = rows_of(bp, t["entity"])
            assert named == {f: e for f, e in tables.items() if f in props}, t["name"]
            assert t["name"].rpartition(".")[2] not in ("get", "list", "create", "update") or set(named) == set(tables)
            checked += len(named)
    assert checked or name == "modules"


@pytest.mark.parametrize("name", PLANS)
def test_risk_and_approval_for_agents(tmp_path, name):
    """Agent calls on the caller's own record, clean and tainted: at most R1, never where the plan wants a person."""
    bp, registry = plan(name)
    ran = 0
    for role in bp["roles"]:
        rid, user = role["id"], f"u-{role['id']}"
        (tmp_path / rid).mkdir()
        world = World(bp, tmp_path / rid, registry, kill_switch=FakeKillSwitch(), agent_may=lambda *a: True,
                      agent_task=lambda tenant, agent, who=user, role=rid: AgentTask(tenant, agent, who, role))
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
