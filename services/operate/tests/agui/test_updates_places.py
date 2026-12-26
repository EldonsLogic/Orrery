"""OPR-027 and OPR-004: a person sees a record in the live feed exactly when a tool call may read it. Both are asked
here through their own front door, for each kind of scope and every pair of places.

The two still have a rule of their own each (`agui/rights.py`, `toolapi/authorize.py`). The feed's is the stricter one: it
knows nothing of a branch above a warehouse. Until both are on one tree this is skipped; then it is red until the feed
asks the rule of the tool calls. The change is written out in PR #1013 and in its log."""
from itertools import combinations
from types import SimpleNamespace

import pytest

from agui.rights import Record
from test_updates_rights import BLUEPRINT, notice, person, rights_for, role
from toolapi import generate_tool_api

authorize = pytest.importorskip("toolapi.authorize", reason="the check of tool calls (OPR-004) is not on this tree yet")

LOCATIONS = [{"id": i, "kind": kind, **({"parent": parent} if parent else {})} for i, kind, parent in (
    ("riyadh", "branch", None), ("jeddah", "branch", None), ("riyadh_store", "warehouse", "riyadh"),
    ("riyadh_shelf", "warehouse", "riyadh_store"), ("jeddah_store", "warehouse", "jeddah"),
    ("lone_store", "warehouse", None), ("sales_team", "department", "riyadh"), ("hr_team", "department", None))]
PLACES = sorted([loc["id"] for loc in LOCATIONS] + ["closed_store"])  # one the plan no longer has
SCOPES = {"company": {"type": "company"}, "own": {"type": "own_records"},
          "branch": {"type": "branch", "values": ["riyadh"]},
          "branches": {"type": "branch", "values": ["jeddah", "riyadh"]},
          "store": {"type": "warehouse", "values": ["riyadh_store"]},
          "team": {"type": "department", "values": ["sales_team"]}}


@pytest.fixture(scope="module")
def tools():
    roles = [role(r, scope, {"entity": "leave_request"}) for r, scope in SCOPES.items()]
    made = generate_tool_api({**BLUEPRINT, "roles": roles, "approvals": [], "locations": LOCATIONS}, registry={
        "source": "test", "entity_classes": {"leave_request": "plain", "employee": "plain"}})
    assert made.ok, made.errors
    return made.tools


def feed_shows(tools, held, places) -> bool:
    record = Record("t_acme", "leave_request", "rec_1", owner="u_1", places=places)
    rights = rights_for(tools, record, locations=LOCATIONS)
    return rights.authorize(person(held), notice(rights)) is not None


def tool_reads(tools, held, places) -> bool:
    facts = authorize.RecordFacts("t_acme", "leave_request", "rec_1", owner="u_1", places=places)
    door = authorize.ToolAuthorizer(access=SimpleNamespace(role_ids=lambda req: (held,)),
                                    plans=lambda tenant_id: authorize.AppliedPlan(tenant_id, tools, LOCATIONS),
                                    records=SimpleNamespace(facts=lambda tenant_id, entity, ids: {"rec_1": facts}))
    call = SimpleNamespace(tenant_id="t_acme", user_id="u_1", tool="leave_request.get", arguments={"id": "rec_1"})
    try:
        door.authorize_call(call, next(t for t in tools if t["name"] == call.tool))
    except authorize.Denied as no:
        assert no.reason == "record"  # refused for the place, not because this test asks wrongly
        return False
    return True


@pytest.mark.parametrize("held", SCOPES)
def test_the_feed_shows_a_record_exactly_where_a_tool_call_may_read_it(tools, held):
    every = [p for n in range(3) for p in combinations(PLACES, n)]
    calls = {p: tool_reads(tools, held, p) for p in every}
    assert any(calls.values()) and (held in ("company", "own") or not all(calls.values()))
    assert {p for p in every if feed_shows(tools, held, p)} == {p for p in every if calls[p]}
