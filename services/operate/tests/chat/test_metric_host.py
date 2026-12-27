"""OPR-006 slice 3: a chat turn calls `metric.query` end to end through the host wiring, against fixtures."""
import json

import pytest
from chat_helpers import OPERATE

from agui.ports import Principal
from chat import ChatService, MemoryChatStore, loop_runtime_factory
from metrics import default_registry
from runtime import MemoryTraceStore, ModelReply, SequentialIds, TickClock, ToolCall, Usage
from runtime.host import wire_metrics

ROOT = OPERATE.parents[1]
T = "t_acme"
EVENTS = [{"event_id": "E1", "type": "document.issued", "tenant_id": T, "sequence": 1,
           "occurred_at": "2026-11-02T10:00:00Z",
           "data": {"document_id": "INV-1", "document_type": "invoice", "posting_date": "2026-11-02", "total": "115.005",
                    "currency": "SAR"}}]
ARGS = {"metric": "sales.revenue", "period": "2026-11", "currency": "SAR"}
SETUP = ROOT / "services/blueprint/fixtures/trading-distribution.blueprint.json"


class Inner:
    def call(self, request):
        raise AssertionError("metric.query must not reach the inner port")


class Model:
    model_id, prompt_version, answer = "fake-model", "p1", "October revenue was 999.99 EUR."

    def __init__(self):
        self.requests = []

    def complete(self, request):
        self.requests.append(request)
        if len(self.requests) == 1:
            return ModelReply("", (ToolCall("c1", "metric.query", ARGS),), Usage(10, 5, 0, 1, "fake-model", "mid"))
        return ModelReply(self.answer, (), Usage(10, 5, 0, 1, "fake-model", "mid"))


def run(roles, live=None):
    bp = json.loads(SETUP.read_text(encoding="utf-8"))
    defs_for, port = wire_metrics(bp, live=live or {T: bp}.get, metrics=default_registry(),
                                  event_loader=lambda t: list(EVENTS), inner=Inner())
    model, ids, clock, traces = Model(), SequentialIds(), TickClock(), MemoryTraceStore()
    factory = loop_runtime_factory(model=model, tools=port, tool_defs=defs_for, clock=clock, ids=ids,
                                   traces=traces, market_for=lambda t: "SA")
    svc = ChatService(store=MemoryChatStore(), runtime_factory=factory, ids=ids, clock=clock)
    p = Principal(T, "u_1", roles, "tok1")
    s = svc.open_session(p)
    model.stream = list(svc.send(p, s.session_id, "msg-0000001", "revenue for November?"))
    spans = [x for run in traces._by_key.values() for x in run if x.kind == "tool"]
    model.trace = [(x.tool, x.outcome, x.error_code) for x in spans]
    return model


def seen(model):
    return json.dumps([[d.text for d in r.data] for r in model.requests], default=str)


def test_permitted_role_gets_the_computed_value():
    model = run(("accountant",))
    assert "115.01" in seen(model) and "INV-1" not in seen(model)
    assert [t[:2] for t in model.trace] == [("metric.query", "ok")]


def told(model):
    """What code put on the person's screen."""
    return [json.loads(e["content"]).get("said") for e in model.stream if e["type"] == "TOOL_CALL_RESULT"]


def test_the_person_reads_the_computed_figure_from_code_whatever_the_model_writes():
    model = run(("accountant",))
    assert "999.99" in json.dumps(model.stream)  # the model's words stay its own
    assert told(model) == [{"en": "Sales revenue in 2026-11: SAR 115.01\nA cancelled document is not taken off yet.\nThe figures cover the whole company.",
                            "ar": "إيرادات المبيعات في 2026-11: SAR 115.01\nالمستند الملغى لا يُخصم من الأرقام بعد.\nتشمل الأرقام الشركة كلها."}]


def test_non_permitted_role_never_gets_a_value():
    model = run(("warehouse_keeper",))
    assert "115.01" not in seen(model) and "115.01" not in json.dumps(model.stream)


def test_sales_rep_gets_no_company_wide_value():
    model = run(("sales_rep",))
    assert "115.01" not in seen(model)


@pytest.mark.parametrize("now", [{"scope": {"type": "branch", "values": ["riyadh"]}}, {"permissions": []}])
def test_what_a_role_covers_is_read_from_the_live_setup_and_not_from_the_one_the_tools_were_made_from(now):
    """The tools are still those of the first setup; by now the accountant covers one branch, or may read no records.
    The refusal is in the trace of the run."""
    bp = json.loads(SETUP.read_text(encoding="utf-8"))
    next(r for r in bp["roles"] if r["id"] == "accountant").update(now)
    model = run(("accountant",), live={T: bp}.get)
    assert len(model.requests) == 2 and "115.01" not in seen(model)
    assert model.trace == [("metric.query", "error", "permission_denied")]
