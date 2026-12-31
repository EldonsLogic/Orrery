"""OPR-045 (Q-906): the server makes the audit id of a run; the client's run id is an ordinary field. Synthetic data."""
import json
import re

import pytest
from conftest import DEFS, FakeTools, reply
from runtime import MemoryTraceStore, SequentialIds, StoreEventSink, TickClock
from runtime.agui_adapter import AguiRuntimeAdapter
from runtime.gateway_port import gateway_model_for

from agui import Dependencies, Principal
from agui.audit import Auditor
from agui.core import handle_request
from agui.ports import client_ref
from evstream import MemoryStore
from gateway import GatewayMeter, MeteredGatewayRouter, ModelRoute, ProviderResponse

AUDIT_ID = re.compile(r"aud_[0-9a-f]{32}")


class Host:
    """One host for two companies: the real endpoint, loop, port, router and meter, with one event store."""

    def __init__(self):
        self.store, self.usage, self.sent, self.traces = MemoryStore(), [], [], MemoryTraceStore()
        self.stops = []

        def transport(route, request, ctx):
            self.sent.append((request, ctx))
            calls = [("sales_order.get", {"id": "SO-1"})] if not request.payload.steps else []
            return ProviderResponse(output=reply("done", calls), input_tokens=10, output_tokens=5, model_id="m-mid")
        router = MeteredGatewayRouter(meter=GatewayMeter(event_sink=self.usage.append), transport=transport,
                                      routes={"mid": ModelRoute("mid", "m-mid", "p")})
        ids = SequentialIds()
        self.runtime = AguiRuntimeAdapter(
            tools=FakeTools(), tool_defs=lambda t: DEFS, clock=TickClock(), ids=ids, traces=self.traces,
            events=StoreEventSink(self.store, ids), model_for=gateway_model_for(router), market_for=lambda t: "SA",
            cancel_for=lambda run_id: self.stops.append(run_id))

    def post(self, run_id="r1", tenant="t_acme", user="u_1", **more):
        who = Principal(tenant, user, ("sales",), f"s_{user}", f"tok_{user}", "human")
        deps = Dependencies(verifier=self, runtime=self.runtime, approvals=self, resolve_tenant=lambda h: tenant,
                            auditor=Auditor(self.store, self.runtime))
        self.who = who
        body = {"threadId": f"th_{user}", "runId": run_id, "messages": [{"id": "1", "role": "user", "content": "hi"}],
                "state": {}, "tools": [], "context": [], "forwardedProps": {}, **more}
        body = {k: v for k, v in body.items() if v is not None}
        res = handle_request(deps, method="POST", headers={"authorization": "Bearer x"}, host="h",
                             body=json.dumps(body).encode())
        raw = b"".join(res.body).decode()
        return res.status, [json.loads(f[6:]) for f in raw.split("\n\n") if f.startswith("data: ")], raw

    def verify(self, token, tenant_id):
        return self.who

    def pending(self, p):
        return []

    def get(self, p, aid):
        return None

    def events(self, tenant):
        return [e for e in list(self.store.read(tenant)) + self.usage if e["tenant_id"] == tenant]

    def run_lines(self, tenant):
        """The correlation id of every started run of a company, with the name of the run."""
        return [(e["correlation_id"], e["data"]["run_id"]) for e in self.events(tenant) if e["type"] == "agent.run_started"]


def test_one_server_made_id_is_on_every_line_of_the_run():
    h = Host()
    status, frames, raw = h.post("client-run")
    [(cid, run)] = h.run_lines("t_acme")
    assert status == 200 and frames[-1]["type"] == "RUN_FINISHED" and run == client_ref("client-run")
    assert AUDIT_ID.fullmatch(cid)
    lines = h.events("t_acme")
    assert {"agent.run_started", "agent.run_completed", "meter.ai_usage"} <= {e["type"] for e in lines}
    assert any(e["type"].startswith("agent.") and not e["type"].startswith("agent.run_") for e in lines)  # the loop's own
    assert {e["correlation_id"] for e in lines} == {cid}
    assert [e["trace"]["audit_id"] for e in h.usage] == [cid, cid]                        # two model calls
    assert [(r.audit_id, r.caller["correlation_id"], c.correlation_id) for r, c in h.sent] == [(cid,) * 3] * 2
    spans = h.traces.spans("t_acme", "client-run")
    assert {s.kind for s in spans} >= {"model", "tool"} and {s.correlation_id for s in spans} == {cid}
    assert "aud_1" in {s.audit_id for s in spans}                                         # the tool call keeps its own
    assert {f["runId"] for f in frames if "runId" in f} == {"client-run"} and cid not in raw
    assert h.stops == ["client-run"]                                                      # a stop is still asked by run id


def test_two_run_ids_give_two_audit_ids_and_neither_holds_what_was_sent():
    h = Host()
    h.post("r_one"), h.post("r_two")
    (a, one), (b, two) = h.run_lines("t_acme")
    assert (one, two) == (client_ref("r_one"), client_ref("r_two")) and a != b
    assert AUDIT_ID.fullmatch(a) and AUDIT_ID.fullmatch(b)


def test_a_repeated_run_id_is_a_new_audit_id_each_time():
    h = Host()
    h.post("r1"), h.post("r1")
    runs = h.run_lines("t_acme")
    assert [r for _, r in runs] == [client_ref("r1")] * 2 and len({c for c, _ in runs}) == 2
    for cid, _ in runs:  # each run keeps its own start, end and two usage lines
        types = [e["type"] for e in h.events("t_acme") if e["correlation_id"] == cid]
        assert types.count("agent.run_started") == types.count("agent.run_completed") == 1
        assert types.count("meter.ai_usage") == 2


@pytest.mark.parametrize("tenant, user", [("t_acme", "u_2"), ("t_beta", "u_9")])
def test_the_run_id_or_audit_id_of_somebody_else_never_joins_their_lines(tenant, user):
    h = Host()
    h.post("r_theirs")
    [(theirs, _)] = h.run_lines("t_acme")
    before = [e["event_id"] for e in h.events("t_acme") if e["correlation_id"] == theirs]
    for sent in ("r_theirs", theirs):  # a client that read the audit id somewhere gains nothing by sending it
        h.post(sent, tenant, user, state={"correlation_id": theirs}, forwardedProps={"audit_id": theirs})
    assert [e["event_id"] for t in ("t_acme", "t_beta") for e in h.events(t) if e["correlation_id"] == theirs] == before
    mine = [c for c, r in h.run_lines(tenant) if c != theirs]
    assert len(set(mine)) == 2 and theirs not in mine


@pytest.mark.parametrize("run_id", [None, "", "a b", "r1\n", 7])
def test_without_a_usable_run_id_nothing_runs_and_nothing_is_written(run_id):
    h = Host()
    status, _, _ = h.post(run_id)
    assert status == 400 and h.events("t_acme") == [] and h.sent == []


def test_a_failed_run_keeps_its_audit_id():
    h = Host()
    h.runtime.tool_defs = lambda t: 1 / 0
    _, frames, _ = h.post("r1")
    [(cid, _)] = h.run_lines("t_acme")
    failed = [e for e in h.events("t_acme") if e["type"] == "agent.run_failed"]
    assert frames[-1]["type"] == "RUN_ERROR" and [(e["correlation_id"], e["data"]["run_id"]) for e in failed] == [(cid, client_ref("r1"))]


def test_an_event_without_an_audit_id_never_takes_the_run_id_for_one():
    store = MemoryStore()
    StoreEventSink(store, SequentialIds()).emit("t_acme", "u_1", "agent.run_started", {"run_id": "r1"},
                                                {"model_id": "m", "prompt_version": "p"})
    [event] = store.read("t_acme")
    assert AUDIT_ID.fullmatch(event["correlation_id"]) and event["data"]["run_id"] == "r1"
