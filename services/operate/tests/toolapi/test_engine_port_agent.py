"""OPR-004, duties (b) and (d) together: an agent's write goes through the real authorizer to the engine port with the one
role the agent was given. Made-up data."""
import pytest
from authz_world import code
from live_records import LiveRecords
from test_authorize_agent_role import AGENT, last, world

from toolapi.authorize import ToolAuthorizer
from toolapi.calls import ToolCallService
from toolapi.engine_port import EnginePort

JED = ("branch_jeddah",)


@pytest.fixture
def w(bp, tmp_path):
    w = world(bp, tmp_path)
    w.live, w.handed = LiveRecords(), []
    port = EnginePort(w.live, w.plans.__getitem__)

    class Seen:
        def execute(self, tenant_id, user_id, tool, arguments):
            w.handed.append(tool)
            return port.execute(tenant_id, user_id, tool, arguments)
    door = ToolAuthorizer(access=w.access, plans=w.plans.__getitem__, records=w.live)
    w.service = ToolCallService(w.tools, store=w.store, engine=Seen(), authorizer=door, audit=w.audit, clock=w.clock)
    w.live.put("sales_quote", "Q-1", owner="rep", places=JED, version=3)
    w.live.put("customer", "MINE", owner="rep", places=JED, state=None)
    w.live.put("customer", "HERS", owner="rep2", places=JED, state=None)
    return w


def edit(w, customer="MINE", version=3):
    return code(w.call("rep", "sales_quote.update", {"id": "Q-1", "expected_version": version, "customer": customer}, **AGENT))


def test_an_agents_write_and_the_records_it_names_are_held_to_its_one_role(w):
    assert edit(w) == "ok"
    order, = w.live.written
    requires = w.handed[0]["requires"]
    assert (order.member_id, [f.id for f in order.named]) == ("rep", ["MINE"])
    assert requires["scopes_by_role"] == {"sales_rep": {"type": "own_records"}}
    assert requires["linked_scopes"] == {"customer": {"type": "own_records"}}


def test_an_agent_cannot_name_a_record_outside_that_role(w):
    assert edit(w, "HERS") == "not_found" and last(w)[0] == "linked_record" and w.live.orders == []


def test_a_wider_role_of_the_person_does_not_widen_what_the_agent_may_name(w):
    """This role reads every customer and edits no quote."""
    wider = next(r for r in w.tool("customer.get")["requires"]["roles"]
                 if r not in w.tool("sales_quote.update")["requires"]["roles"]
                 and w.tool("customer.get")["requires"]["scopes_by_role"][r]["type"] == "company")
    w.member("rep", "sales_rep", wider)
    assert edit(w, "HERS") == "not_found" and last(w)[0] == "linked_record" and w.live.orders == []


def test_a_named_record_that_moves_away_before_the_agents_write_stops_it(w):
    w.live.before_write = lambda: w.live.change("customer", "MINE", facts={"owner": "rep2"})
    assert edit(w) == "not_found" and last(w)[0] == "linked_record" and w.live.written == []


def test_the_state_and_the_version_hold_for_an_agent_too(w):
    assert edit(w, version=2) == "conflict" and last(w)[0] == "version"
    w.live.change("sales_quote", "Q-1", state="submitted")
    assert edit(w, version=4) == "guard_failed" and last(w)[0] == "state" and w.live.orders == []


def test_a_role_lost_before_the_write_writes_nothing(w):
    assert edit(w) == "ok"
    w.member("rep", "owner")
    assert edit(w, version=4) == "permission_denied"
    assert last(w)[0] == "agent_role_lost" and len(w.live.written) == 1
