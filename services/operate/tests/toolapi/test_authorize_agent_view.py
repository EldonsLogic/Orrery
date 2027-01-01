"""OPR-004 port duty (d): what an agent sees and writes comes from its one role, whatever else its person holds. Made-up data.

The rule: an agent gets what its one role gives somebody who holds nothing else, less whatever its person does not get."""
import copy
import dataclasses
import itertools

import pytest
from authz_world import World, args_for, code
from test_authorize_agent_role import AGENT, TASK
from test_authorize_agents import switch

from toolapi.authorize import Denied
from toolapi.transition_call import narrow_transition

PLACES = ("branch_jeddah",)
# the questions in the order in which they are put, by the word that the audit keeps of a no
ORDER = ("role", "scope_conflict", "scope_not_provable", "field_hidden", "field_read_only", "rows_incomplete",
         "export_not_provable", "record", "file_unproven", "linked_record", "place")


def first_no(*reasons):
    """Of the refusals of the role alone and of the person, in this order: which one the agent has to hear."""
    return min((ORDER.index(r), i) for i, r in enumerate(reasons) if r is not None)[1]


def bare(bp):
    """The same plan without a word on fields: then only the scope of a role keeps something back."""
    bp = copy.deepcopy(bp)
    for role in bp["roles"]:
        for p in role["permissions"]:
            p.pop("hiddenFields", None)
    for e in bp["entities"]:
        for f in e.get("fields", []):
            f.pop("visibleToRoles", None)
    return bp


def world(bp, folder, *roles, agent="sales_rep"):
    folder.mkdir(exist_ok=True)
    w = World(bp, folder, kill_switch=switch(), agent_may=lambda *a: True,
              agent_task=lambda *a: dataclasses.replace(TASK, role=agent))
    w.member("rep", *roles)
    for e in bp["entities"]:
        for rid in ("R-1", "LINK"):
            w.data.put(e["id"], rid, owner="rep", assignees=("rep",), places=PLACES)
    return w


def full(schema):
    """An answer that holds every field the output schema has, rows too."""
    if isinstance(schema.get("properties"), dict):
        return {k: full(s) for k, s in schema["properties"].items()}
    if isinstance(schema.get("items"), dict):
        return [full(schema["items"])]
    return None


def names(value, at=""):
    if isinstance(value, dict):
        return {n for k, v in value.items() for n in {at + k, *names(v, f"{at}{k}.")}}
    return {n for v in value for n in names(v, at)} if isinstance(value, list) else set()


def moves(tool, args):
    ids = [m["id"] for m in tool.get("transitions", ())]
    return [{**args, "transition_id": i} for i in ids] or [args]


def answer(w, tool, args, stored=None, **kw):
    """What the authorizer gives: the fields shown and the tool for the engine, or the refusal."""
    handed = narrow_transition(w.tool(tool["name"]), args)[0] or w.tool(tool["name"])
    req = w.req("rep", tool["name"], args, **kw)
    allowed = None
    try:
        allowed = w.authorizer.authorize_call(req, handed) if stored is None else \
            w.authorizer.authorize_replay(req, handed, stored)
        result = full(tool["output_schema"]) or {}
        if "id" in result:
            result["id"] = args.get("id", "R-1")
        for row in result.get("rows") or ():
            if row and "id" in row:
                row["id"] = "R-1"
        return names(allowed.disclose(result)), allowed.tool["requires"]
    except Denied as d:
        d.before = allowed is None  # refused before anything was read
        return d


def one_rule(bp):
    """The bare plan with one hidden field, for one role: what is made of it and what leads to it goes too."""
    bp = bare(bp)
    next(p for r in bp["roles"] if r["id"] == "owner" for p in r["permissions"] if p["entity"] == "customer")[
        "hiddenFields"] = ["credit_limit"]
    return bp


@pytest.mark.parametrize("plan,replay", [(dict, False), (bare, False), (bare, True), (one_rule, False)])
def test_for_every_tool_and_every_pair_of_roles(bp, tmp_path, plan, replay):
    bp = plan(bp)
    ids = [r["id"] for r in bp["roles"]]
    w = world(bp, tmp_path / "w", *ids)
    compared = narrower = 0
    for mine, other in itertools.permutations(ids, 2):
        w.access._agent_task = lambda *a, role=mine: dataclasses.replace(TASK, role=role)
        for tool in w.tools:
            for args in moves(tool, args_for(tool, PLACES)):
                stored = {"status": "ok", "result": {"id": "R-1"}} if replay else None
                w.member("rep", mine)
                alone = answer(w, tool, args, stored)
                w.member("rep", mine, other)
                person, agent = answer(w, tool, args, stored), answer(w, tool, args, stored, **AGENT)
                where = (mine, other, tool["name"], args.get("transition_id"))
                if isinstance(alone, Denied) or isinstance(person, Denied):
                    assert isinstance(agent, Denied), where
                    early = [d.reason if isinstance(d, Denied) and d.before else None for d in (alone, person)]
                    if any(early):  # the refusal says what it says to whoever of the two is refused first
                        said = (alone, person)[first_no(*early)]
                        assert agent.before and (agent.reason, agent.code, agent.fields) == (said.reason, said.code, said.fields), where
                    continue
                assert agent[0] == alone[0] & person[0], where
                assert agent[1] == alone[1], where  # roles, scopes and named records for the engine
                compared += 1
                narrower += alone[0] < person[0]
    assert compared > 50
    if plan is not dict:
        assert narrower  # the other role would have opened something


def test_a_field_that_code_reads_through_a_link_follows_the_one_role(bp, tmp_path):
    """No sample plan has such a field. The agent's role reads the order and no customer; the other role reads both."""
    bp = one_rule(bp)
    order = next(e for e in bp["entities"] if e["id"] == "sales_order")
    order["fields"].append({"id": "customer_standing", "type": "text", "labels": {"ar": "حالة", "en": "Standing"},
                            "readOnly": True, "computed": {"function": "sample.standing", "inputs": ["customer"]}})
    next(r for r in bp["roles"] if r["id"] == "warehouse_keeper")["scope"] = {"type": "company"}
    w = world(bp, tmp_path / "w", "warehouse_keeper", agent="warehouse_keeper")
    tool, args = w.tool("sales_order.get"), {"id": "R-1"}
    alone = answer(w, tool, args)[0]
    w.member("rep", "warehouse_keeper", "general_manager")
    person, agent = answer(w, tool, args)[0], answer(w, tool, args, **AGENT)[0]
    assert "customer_standing" in person and "customer_standing" not in alone
    assert agent == alone & person and "id" in agent


# ---- through the call service, with values ------------------------------------------------------------------------------
@pytest.fixture
def w(bp, tmp_path):
    out = world(bare(bp), tmp_path / "w", "sales_rep", "accountant")
    out.data.put("item", "I-1", item_name="Tea", selling_price={"currency": "SAR", "value": "9.00"},
                 cost_price={"currency": "SAR", "value": "5.00"})
    return out


def test_a_record_that_the_agent_reads(w):
    assert "cost_price" in w.call("rep", "item.get", {"id": "I-1"})["result"]
    r = w.call("rep", "item.get", {"id": "I-1"}, **AGENT)
    assert code(r) == "ok" and "selling_price" in r["result"] and "cost_price" not in r["result"]


def test_a_list_that_the_agent_reads(w):
    def shown(**kw):
        return next(r for r in w.call("rep", "item.list", {}, **kw)["result"]["rows"] if r["id"] == "I-1")
    assert "cost_price" in shown() and "cost_price" not in shown(**AGENT) and "selling_price" in shown(**AGENT)


def test_a_refusal_says_no_more_than_the_role_may_know(w):
    order = {"order_by": {"field": "cost_price", "direction": "asc"}}
    assert code(w.call("rep", "item.list", order)) == "ok"  # the person may
    said = w.call("rep", "item.list", order, **AGENT)["error"]
    before = len(w.data.calls)
    w.member("rep", "sales_rep")
    assert said == w.call("rep", "item.list", order)["error"] and said["code"] == "invalid_arguments"
    assert len(w.data.calls) == before


def test_the_audit_names_every_role_of_the_person_and_no_hidden_value(w):
    w.call("rep", "item.get", {"id": "I-1"}, **AGENT)
    done = w.audit.records[-1]
    assert (done["role_ids"], done["agent_id"], done["denied_by"]) == (["accountant", "sales_rep"], "agent-1", None)
    assert "cost_price" not in str(w.audit.records) and "5.00" not in str(w.audit.records)


def test_a_role_that_comes_to_the_person_during_a_read_opens_nothing(w):
    w.member("rep", "sales_rep")
    w.data.during = lambda: w.resolver.roles.update({("t-a", "rep"): ("accountant", "sales_rep")})
    r = w.call("rep", "item.get", {"id": "I-1"}, **AGENT)
    assert code(r) == "ok" and "cost_price" not in r["result"]


def test_a_record_that_leaves_the_person_before_it_is_shown_is_not_shown(w):
    w.member("rep", "sales_rep")
    allowed = w.authorizer.authorize_call(w.req("rep", "customer.get", {"id": "R-1"}, **AGENT), w.tool("customer.get"))
    assert allowed.disclose({"id": "R-1"}) == {"id": "R-1"}
    w.data.put("customer", "R-1", owner="rep2")
    with pytest.raises(Denied) as e:
        allowed.disclose({"id": "R-1"})
    assert e.value.reason == "result_outside_scope"
