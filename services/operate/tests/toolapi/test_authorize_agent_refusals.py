"""OPR-004 port duty (d), refusals: every no that an agent hears is the one that its person, or somebody with the
agent's one role alone, hears for the same call. Both are asked the same questions in the same order, and the first no is the
answer. Made-up data."""
import copy
import dataclasses
import itertools

import pytest
from authz_world import args_for
from test_authorize_agent_role import AGENT, TASK
from test_authorize_agent_view import PLACES, answer, bare, first_no, world

from toolapi.authorize import Denied

RECORDS = ("R-1", "FAR", "NOPE")  # inside every scope, outside the narrow ones, and not there


def ruled(bp):
    """The bare plan, with a rule on two fields for every role: one it may not see, and one it sees and may not write. Which
    is which changes from role to role."""
    bp = bare(bp)
    for i, role in enumerate(bp["roles"]):
        for p in role["permissions"]:
            p.pop("readOnlyFields", None)
            entity = next(e for e in bp["entities"] if e["id"] == p["entity"])
            pair = [f["id"] for f in entity["fields"] if f["id"] in ("credit_limit", "phone", "notes", "discount_percent", "reason")][:2]
            if len(pair) == 2:
                p["hiddenFields"], p["readOnlyFields"] = [pair[i % 2]], [pair[1 - i % 2]]
    return bp


def place(w):
    for e in w.bp["entities"]:
        w.data.put(e["id"], "FAR", owner="rep2", places=("hq_riyadh",))


def says(w, tool, args, **kw):
    found = answer(w, tool, args, **kw)
    return (found.reason, found.code, found.fields) if isinstance(found, Denied) else None


def three(w, mine, other, tool, args):
    """The same call by somebody with the one role alone, by the person with both, and by the person's agent."""
    w.access._agent_task = lambda *a: dataclasses.replace(TASK, role=mine)
    w.member("rep", mine)
    alone = says(w, tool, args)
    w.member("rep", mine, other)
    return alone, says(w, tool, args), says(w, tool, args, **AGENT)


def variants(tool):
    """One call as it is, one with every field that has a rule, and one for each link, named `at`, with the record to fill in."""
    base, props = args_for(tool, PLACES), tool["input_schema"]["properties"]
    by_role = tool["field_access"]
    named = sorted({f for rule in ("hidden_by_role", "read_only_by_role") for fs in by_role[rule].values() for f in fs} & set(props))
    values = {f: {"currency": "SAR", "value": "1"} if props[f].get("type") == "object" else "1" for f in named}
    yield base, "id" if "id" in props else None
    for f in named:
        yield {**base, f: values[f]}, "id" if "id" in props else None
    for f, s in props.items():
        if tool["kind"] != "read" and "x-entity-ref" in s:
            yield {**base, f: "LINK"}, f


def ours(bp, folder, plan):
    w = world(plan(bp), folder / "w")
    place(w)
    return w


@pytest.mark.parametrize("mine", ["owner", "general_manager", "accountant", "sales_rep", "branch_sales_manager",
                                  "purchasing_officer", "warehouse_keeper"])
@pytest.mark.parametrize("plan", [copy.deepcopy, ruled])
def test_an_agent_learns_nothing_that_its_person_does_not_hear(bp, tmp_path, plan, mine):
    w, seen = ours(bp, tmp_path, plan), set()
    tools = [t for t in w.tools if t["entity"] is not None and mine in t["requires"]["roles"]
             and t["name"].rpartition(".")[2] not in ("list", "export") and "transitions" not in t]
    for other in [r["id"] for r in w.bp["roles"] if r["id"] != mine]:
        for tool in tools:
            for args, at in variants(tool):
                heard = {rid: three(w, mine, other, tool, {**args, at: rid} if at else args) for rid in (RECORDS if at else RECORDS[:1])}
                for rid, (alone, person, agent) in heard.items():
                    where = (mine, other, tool["name"], sorted(args), at, rid, alone, person, agent)
                    assert (agent is None) == (alone is None and person is None), where
                    assert agent in (alone, person), where
                    if agent is not None:
                        assert agent[0] == (alone, person)[first_no(alone and alone[0], person and person[0])][0], where
                    if person and person[0] == "field_hidden":  # its person hears of no such field
                        assert agent[0] == "field_hidden" or not agent[2], where
                    if alone and alone[0] == "field_hidden":
                        assert agent[0] == "field_hidden" or not agent[2], where
                    seen |= {(alone and alone[0], person and person[0])}
                for a, b in itertools.combinations(heard.values(), 2):  # two records that read alike for one of the two
                    if a[0] == b[0] or a[1] == b[1]:
                        assert a[2] == b[2], (mine, other, tool["name"], sorted(args), at, a, b)
    assert (None, None) in seen and len(seen) > 2
    if plan is ruled and mine in ("owner", "general_manager"):
        assert ("field_read_only", "field_hidden") in seen
    if mine in ("sales_rep", "branch_sales_manager"):
        assert {(None, "scope_conflict"), ("record", "scope_conflict")} <= seen


def test_the_earlier_question_decides_and_on_the_same_one_the_role(bp, tmp_path):
    w = world(bare(bp), tmp_path / "w", "owner", "general_manager", agent="owner")
    for tool in (*w.tools, *w.plans["t-a"].tools):
        if tool["entity"] == "purchase_order":
            tool["field_access"]["read_only_by_role"] = {"owner": ["expected_date", "lines.unit_cost"], "general_manager": ["notes"]}
    tool = w.tool("purchase_order.update")
    lines = [{"item": "R-1", "quantity": "1"}]  # the cost is locked for this role, and rows are sent whole

    def locked(*fields, why="field_read_only"):
        return why, "permission_denied", fields
    for more, alone, person, agent in (
            ({"lines": lines}, *[locked("/lines", why="rows_incomplete")] * 3),
            ({"lines": lines, "notes": "1"}, locked("/lines", why="rows_incomplete"), *[locked("/notes")] * 2),
            ({"expected_date": "2030-01-15", "notes": "1"}, locked("/expected_date"), locked("/expected_date", "/notes"), locked("/expected_date"))):
        assert three(w, "owner", "general_manager", tool, {"id": "R-1", "expected_version": 1, **more}) == (alone, person, agent)


def test_what_cannot_be_read_is_a_no_at_its_own_place(bp, tmp_path):
    """The store is asked after the roles: what was refused before it stays that refusal."""
    w = world(bp, tmp_path / "w", "sales_rep", "owner")
    w.data.down = True
    assert says(w, w.tool("payment.get"), {"id": "R-1"}, **AGENT)[0] == "role"
    assert says(w, w.tool("credit_note.get"), {"id": "R-1"}, **AGENT)[0] == "scope_conflict"
    assert says(w, w.tool("item.get"), {"id": "R-1"}, **AGENT)[:2] == ("check_failed", "permission_denied")


# ---- one by one, through the call service ------------------------------------------------------------------------------------
def heard(w, name, args, **kw):
    r = w.call("rep", name, args, **kw)
    return r["error"]["code"], r["error"]["details"]


def test_a_field_that_another_role_of_the_person_hides_is_not_named(bp, tmp_path):
    bp = bare(bp)
    may = {r["id"]: next(p for p in r["permissions"] if p["entity"] == "customer") for r in bp["roles"] if r["id"] in ("accountant", "general_manager")}
    may["accountant"]["readOnlyFields"], may["general_manager"]["hiddenFields"] = ["credit_limit"], ["credit_limit"]
    w = world(bp, tmp_path / "w", "accountant", agent="accountant")
    call = "customer.update", {"id": "R-1", "expected_version": 1, "credit_limit": {"currency": "SAR", "value": "1"}}
    assert heard(w, *call) == heard(w, *call, **AGENT) == ("permission_denied", {"fields": ["/credit_limit"]})
    w.member("rep", "accountant", "general_manager")
    assert heard(w, *call) == heard(w, *call, **AGENT) == ("invalid_arguments", {"fields": [""]})
    assert w.data.calls == []


def test_a_call_that_is_closed_to_the_person_reads_the_same_for_every_record(bp, tmp_path):
    w = world(bp, tmp_path / "w", "sales_rep", "owner")
    place(w)
    said = {str(heard(w, "credit_note.get", {"id": rid}, **kw)) for rid in RECORDS for kw in ({}, AGENT)}
    assert said == {str(("permission_denied", {}))} and w.data.calls == []


def test_a_record_named_in_a_field_follows_the_same_order(bp, tmp_path):
    """The person reads customers with two scopes, so no customer can be named; that stands before the next link and the place."""
    w = world(bare(bp), tmp_path / "w", "sales_rep", "owner")
    place(w)
    tool = w.tool("sales_quote.update")
    for customer, prices in itertools.product(RECORDS, RECORDS):
        args = {"id": "R-1", "expected_version": 1, "customer": customer, "price_list": prices}
        assert says(w, tool, args) == says(w, tool, args, **AGENT) == ("linked_record", "not_found", ("/customer",))
