"""OPR-045: a stop because the cost of an AI call is not confirmed yet (contracts/model-call.md section 5,
`meter_unavailable`) is not a used-up budget. It has its own code and its own sentence. Synthetic data only."""
import json

import pytest
from conftest import CALLER, DEFS, FakeTools, Script, Sink, reply
from runtime import (AgentLoop, BudgetStop, Limits, MemoryTraceStore, SequentialIds, TickClock, resolve_allowlist)
from runtime.agui_adapter import AguiRuntimeAdapter
from runtime.gateway_port import gateway_model_for

from agui import Dependencies, Principal
from agui.audit import Auditor
from agui.core import handle_request
from agui.errors import STOPS
from evstream import MemoryStore
from gateway import BudgetPolicy, BudgetRefusedError, GatewayMeter, MeteredGatewayRouter, ModelRoute, ProviderResponse

CODE = "ai_charge_unconfirmed"
ALICE = Principal("t_acme", "u_1", ("sales",), "sess_1", "tok_1", "human")


def _router(meter):
    return MeteredGatewayRouter(
        meter=meter, routes={"mid": ModelRoute("mid", "m-mid", "p")},
        transport=lambda *a: ProviderResponse(output=reply("done"), input_tokens=10, output_tokens=5, model_id="m-mid"))


def _run(model):
    sink, traces = Sink(), MemoryTraceStore()
    loop = AgentLoop(model=model, tools=FakeTools(), allow=resolve_allowlist(DEFS, ("sales",)), limits=Limits(),
                     clock=TickClock(), ids=SequentialIds(), traces=traces, events=sink)
    return loop.run(caller=CALLER, run_id="run_1", user_text="go"), sink, traces.spans("t_acme", "run_1")


def test_a_charge_that_is_not_confirmed_is_not_a_used_up_budget():
    meter = GatewayMeter(default_budget=BudgetPolicy(max_total_tokens=1_000_000))
    store, port = meter.budget_store, gateway_model_for(_router(meter))
    commit, store.commit = store.commit, lambda *a, **k: (_ for _ in ()).throw(ConnectionError("store down"))
    for _ in range(2):  # the call whose own cost was not written, then the next one, which waits for it
        result, sink, spans = _run(port(ALICE, "run_1"))
        assert (result.status, result.stop_reason, result.error_code) == ("stopped", "charge_unconfirmed", CODE)
        assert "agent.budget_exceeded" not in sink.types()
        assert spans[0].outcome == "charge_unconfirmed" and spans[0].error_code == CODE
    store.commit = commit
    assert _run(port(ALICE, "run_1"))[0].status == "completed"  # settled with the next message, as the sentence says


def test_a_used_up_budget_keeps_its_own_code():
    meter = GatewayMeter(default_budget=BudgetPolicy(max_total_tokens=1))
    result, sink, _ = _run(gateway_model_for(_router(meter))(ALICE, "run_1"))
    assert (result.stop_reason, result.error_code) == ("budget", "budget_exceeded")
    assert "agent.budget_exceeded" in sink.types()


def test_the_refusal_reason_decides_and_not_the_kind_of_limit():
    class Refusing:
        def execute(self, ctx, call):
            raise BudgetRefusedError("x", reason="meter_unavailable", scope="store", tenant_id="t_acme",
                                     limit_kind="total_tokens")
    assert _run(gateway_model_for(Refusing())(ALICE, "run_1"))[0].error_code == CODE


class _Verifier:
    def verify(self, token, tenant_id):
        return ALICE


class _Approvals:
    def pending(self, p):
        return []


def _adapter(model):
    return AguiRuntimeAdapter(model=model, tools=FakeTools(), tool_defs=lambda t: DEFS, clock=TickClock(),
                              ids=SequentialIds(), traces=MemoryTraceStore(), market_for=lambda t: "SA")


@pytest.mark.parametrize("locale,row", [("en", 1), ("ar", 2)])
def test_the_stream_ends_with_the_sentence_in_the_reader_s_language(locale, row):
    store, rt = MemoryStore(), _adapter(Script(BudgetStop("meter_unavailable")))
    deps = Dependencies(verifier=_Verifier(), runtime=rt, approvals=_Approvals(), auditor=Auditor(store, rt),
                        resolve_tenant=lambda h: "t_acme")
    body = json.dumps({"threadId": "th1", "runId": "r1", "messages": [{"id": "1", "role": "user", "content": "hi"}],
                       "state": {}, "tools": [], "context": [], "forwardedProps": {}}).encode()
    resp = handle_request(deps, method="POST", headers={"authorization": "Bearer x", "accept-language": locale},
                          host="h", body=body)
    evs = [json.loads(f[6:]) for f in b"".join(resp.body).decode().split("\n\n") if f.startswith("data: ")]
    assert (evs[-1]["type"], evs[-1]["code"], evs[-1]["message"]) == ("RUN_ERROR", CODE, STOPS[CODE][row])
    assert not [e for e in evs if e["type"].startswith("TEXT_MESSAGE")]  # never as the assistant's own words (Q-233)
