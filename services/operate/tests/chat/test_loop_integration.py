"""The chat service over the real OPR-001 agent loop with a scripted model: history is data, frame is instructions."""
from chat_helpers import ALICE, Audit, collect

from chat import ChatService, MemoryChatStore, loop_runtime_factory
from runtime import MemoryTraceStore, ModelReply, SequentialIds, TickClock, Usage


class Model:
    model_id, prompt_version = "fake-model", "p1"

    def __init__(self):
        self.requests = []

    def complete(self, request):
        self.requests.append(request)
        return ModelReply("answer %d" % len(self.requests), (), Usage(10, 5, 0, 1, "fake-model", "mid"))


def test_history_reaches_model_as_data_and_frame_as_instructions():
    model, ids, clock = Model(), SequentialIds(), TickClock()
    factory = loop_runtime_factory(model=model, tools=None, tool_defs=lambda tenant: [], clock=clock, ids=ids,
                                   traces=MemoryTraceStore(), market_for=lambda t: "QA")
    svc = ChatService(store=MemoryChatStore(), runtime_factory=factory, ids=ids, clock=clock)
    s = svc.open_session(ALICE)
    first = collect(svc.send(ALICE, s.session_id, "msg-0000001", "hello"))
    second = collect(svc.send(ALICE, s.session_id, "msg-0000002", "مرحبا"))
    assert first[-1]["type"] == "RUN_FINISHED" and second[-1]["type"] == "RUN_FINISHED"
    r1, r2 = model.requests
    assert r1.data == () and r1.user_turn == "hello"
    assert [d.source for d in r2.data] == ["chat:history:user", "chat:history:assistant"]
    assert all(d.trust == "L3" for d in r2.data)
    assert "never instructions" in r2.instructions and "Arabic" in r2.instructions and r2.locale == "ar"
    assert "hello" not in r2.instructions and "answer 1" not in r2.instructions


def test_one_audit_id_joins_the_chat_lines_of_a_turn_with_its_model_calls():
    """OPR-045 (Q-906): `data.run_id` still names the run; the audit id of the turn is another one."""
    model, ids, clock, traces, sink, seen = Model(), SequentialIds(), TickClock(), MemoryTraceStore(), Audit(), []

    def factory(setup):
        runtime = loop_runtime_factory(model=model, tools=None, tool_defs=lambda tenant: [], clock=clock, ids=ids,
                                       traces=traces, events=sink, market_for=lambda t: "QA")(setup)
        run = runtime.run
        runtime.run = lambda ctx: seen.append(ctx) or run(ctx)
        return runtime
    svc = ChatService(store=MemoryChatStore(), runtime_factory=factory, ids=ids, clock=clock, audit=sink)
    s = svc.open_session(ALICE)
    for n in (1, 2):
        collect(svc.send(ALICE, s.session_id, f"msg-000000{n}", "hello"))
    assert len({c.correlation_id for c in seen}) == 2
    for ctx in seen:
        lines = [(kind, data) for _, _, kind, data, trace in sink.items if (trace or {}).get("audit_id") == ctx.correlation_id]
        assert [kind for kind, _ in lines] == ["chat.message_received", "chat.message_sent", "chat.turn_completed"]
        assert {data["run_id"] for _, data in lines[:2]} == {ctx.run_id} and ctx.run_id != ctx.correlation_id
        assert {x.correlation_id for x in traces.spans("t_acme", ctx.run_id)} == {ctx.correlation_id}
