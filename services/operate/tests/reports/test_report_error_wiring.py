"""OPR-008: the agent runtime reads class and `retryable` of the `RPT-` codes from the error catalog and acts on them."""
import copy
import dataclasses
import json
import logging
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

OPERATE = Path(__file__).resolve().parents[2]
for _p in (OPERATE, OPERATE.parent, OPERATE.parents[1] / "services/blueprint/events"):
    sys.path.insert(0, str(_p))

from reports import ReportError  # noqa: E402
from reports.errors import CODES  # noqa: E402
from runtime import (AgentLoop, Caller, Limits, MemoryTraceStore, ModelReply, SequentialIds, TickClock,  # noqa: E402
                     ToolCall, ToolResponse, Usage, resolve_allowlist)
from runtime import errors as rterrors  # noqa: E402
from runtime.agui_adapter import AguiRuntimeAdapter  # noqa: E402
from toolapi.errors import build_error, load_catalog, render_message  # noqa: E402

CATALOG = load_catalog()
ENTRIES = {e["id"]: e for e in CATALOG["entries"]}
INTERNAL = {"code": "internal_error", "message_key": "errors.internal_error", "retryable": False}


def _core(err):
    return {k: err[k] for k in ("code", "message_key", "retryable")}


def _shapes(code):
    """The three ways a report refusal can reach the runtime: RPT code, catalog id, contract error object."""
    cid = f"report_{CODES[code]}"
    return [{"code": code}, {"code": cid}, build_error(cid, {}, CATALOG)]


@pytest.mark.parametrize("code", sorted(CODES))
def test_every_rpt_code_takes_class_and_retryable_from_the_catalog(code):
    entry = ENTRIES[f"report_{CODES[code]}"]
    for shape in _shapes(code):
        err = rterrors.map_tool_error(shape)
        assert _core(err) == {"code": entry["class"], "message_key": entry["message_key"],
                              "retryable": entry["retryable"]}
        # what the caller is told: catalog text in both languages, never the internal code
        for locale in ("en", "ar"):
            assert render_message(err, locale, CATALOG) == entry["messages"][locale]


@pytest.mark.parametrize("flag", [True, False])
def test_the_flag_is_read_from_the_catalog_not_from_the_port_or_the_class_default(monkeypatch, flag):
    cat = copy.deepcopy(CATALOG)
    for e in cat["entries"]:
        if e["id"] == "report_invalid_definition":
            e["retryable"], e["class"] = flag, "conflict"
    monkeypatch.setattr(rterrors, "_CATALOG", cat)
    assert rterrors.map_tool_error({"code": "RPT-001", "retryable": not flag})["retryable"] is flag
    assert rterrors.map_tool_error({"code": "RPT-001"})["code"] == "conflict"


@pytest.mark.parametrize("error", [
    {"code": "RPT-999"},
    {"code": "RPT-"},
    {"code": "report_made_up"},
    {"code": "invalid_arguments", "domain": {"code": "report_made_up", "params": {}}},
    {"code": "rate_limited", "domain": {"code": "report_draft_failed", "params": {}}},   # class disagrees with catalog
    {"code": "engine_error", "domain": {"code": "report_draft_failed", "params": {"x": "1"}}},
    {"code": "engine_error", "domain": {"code": "report_draft_failed", "params": "x"}},
])
def test_unknown_or_inconsistent_report_error_fails_closed(error):
    assert _core(rterrors.map_tool_error(error)) == INTERNAL


@pytest.mark.parametrize("broken", [
    {"entries": []},
    {"entries": [{"id": "report_draft_failed", "class": "made_up", "retryable": True, "params": {}}]},
    {"entries": [{"id": "report_draft_failed", "class": "engine_error", "retryable": "yes", "params": {}}]},
    {"entries": [{"id": "report_draft_failed"}]},
])
def test_missing_or_malformed_catalog_entry_fails_closed(monkeypatch, broken):
    monkeypatch.setattr(rterrors, "_CATALOG", broken)
    assert _core(rterrors.map_tool_error({"code": "RPT-006"})) == INTERNAL


def test_known_error_is_logged_with_code_class_flag_and_correlation_id(caplog):
    with caplog.at_level(logging.INFO, logger="agent_runtime"):
        err = rterrors.map_tool_error({"code": "RPT-006", "message": "secret engine text"})
    line = caplog.text
    for part in ("RPT-006", "report_draft_failed", "engine_error", "retryable=false", err["correlation_id"]):
        assert part in line
    assert "secret" not in line


def test_unknown_code_is_logged_as_an_error_without_echoing_it(caplog):
    with caplog.at_level(logging.INFO, logger="agent_runtime"):
        err = rterrors.map_tool_error({"code": "RPT-secret value 150.50"})
    assert [r.levelno for r in caplog.records] == [logging.ERROR]
    assert err["correlation_id"] in caplog.text and "150.50" not in caplog.text


# ---- through the agent loop ---------------------------------------------------------------------------------
DEFS = [{"name": f"report.run{i}", "risk_class": "R0", "agent_creatable": True, "requires": {"roles": ["owner"]},
         "description": "run a report", "input_schema": {"type": "object"}} for i in range(4)]


class Model:
    model_id, prompt_version = "fake-model", "p1"

    def __init__(self, calls=1):
        self.calls, self.requests = calls, []

    def complete(self, request):
        self.requests.append(request)
        n = len(self.requests)
        usage = Usage(10, 10, 0, 1, "fake-model", "mid")
        if n > self.calls:
            return ModelReply("done", (), usage)
        return ModelReply("", (ToolCall(f"c{n}", f"report.run{n - 1}", {}),), usage)


class Tools:
    supports_propose = True

    def __init__(self, outcome):
        self.outcome = outcome

    def call(self, request):
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return ToolResponse(status="error", error=self.outcome)


def _run(tools, model):
    traces = MemoryTraceStore()
    loop = AgentLoop(model=model, tools=tools, allow=resolve_allowlist(DEFS, ("owner",), None), limits=Limits(),
                     clock=TickClock(), ids=SequentialIds(), traces=traces)
    events = list(loop.stream(caller=Caller("t_abc", "u1", ("owner",), "s1"), run_id="r1", user_text="report"))
    ends = [e.data for e in events if e.kind == "tool_end"]
    return events[-1].result, ends


@pytest.mark.parametrize("code", sorted(CODES))
@pytest.mark.parametrize("raised", [True, False])
def test_loop_tells_the_model_and_the_stream_class_flag_and_message_key(code, raised):
    entry = ENTRIES[f"report_{CODES[code]}"]
    outcome = ReportError(code) if raised else build_error(entry["id"], {}, CATALOG)
    model = Model()
    result, ends = _run(Tools(outcome), model)
    assert result.status == "completed"
    assert ends[0]["code"] == entry["class"] and ends[0]["message_key"] == entry["message_key"]
    assert ends[0]["said"] == entry["messages"]  # what the person reads, in both languages
    seen = model.requests[-1].steps[0].calls[0][1]
    assert seen == f"error: {entry['class']} retryable={str(entry['retryable']).lower()} {entry['messages']['en']}"


def test_repeated_permission_refusals_from_reports_stop_the_run():
    result, ends = _run(Tools(ReportError("RPT-004")), Model(calls=4))
    assert result.status == "stopped" and result.stop_reason == "refusals" and len(ends) == 3


def test_loop_fails_closed_on_a_report_error_with_an_unknown_code():
    exc = ReportError("RPT-001")
    exc.code = "RPT-999"
    model = Model()
    _, ends = _run(Tools(exc), model)
    assert ends[0]["code"] == "internal_error" and "message_key" not in ends[0] and "said" not in ends[0]
    assert model.requests[-1].steps[0].calls[0][1] == "error: internal_error retryable=false"


def test_chat_stream_carries_the_message_key():
    adapter = AguiRuntimeAdapter(model=Model(), tools=Tools(ReportError("RPT-006")), tool_defs=lambda t: DEFS,
                                 clock=TickClock(), ids=SequentialIds(), traces=MemoryTraceStore(),
                                 market_for=lambda t: "QA")
    principal = SimpleNamespace(tenant_id="t_abc", subject="u1", role_ids=("owner",), session_id="s1")
    ctx = SimpleNamespace(principal=principal, run_id="r1", correlation_id="aud_1", audit_run_id="",
                          user_text="report", locale="ar", run_approvals=[])
    body = next(json.loads(e["content"]) for e in adapter.run(ctx)
                if isinstance(e, dict) and e["type"] == "TOOL_CALL_RESULT")
    assert body == {"status": "error", "code": "engine_error", "message_key": "errors.domain.report_draft_failed",
                    "said": ENTRIES["report_draft_failed"]["messages"]}


@pytest.mark.parametrize("same_tool", [True, False])
def test_chat_stream_names_the_refused_try_that_a_later_one_settled(same_tool):
    """The same call works the second time, so the web chat can leave the reason of the first out of its one line. A call
    of another tool settles nothing."""
    said, answers = ENTRIES["report_draft_failed"]["messages"], [ReportError("RPT-006"), None]

    class Port:
        def call(self, request):
            outcome = answers.pop(0)
            if outcome:
                raise outcome
            return ToolResponse(status="ok", result={}, said=said)

    class Again(Model):
        def complete(self, request):
            reply = super().complete(request)
            return dataclasses.replace(reply, tool_calls=tuple(ToolCall(c.id, "report.run0", {}) for c in reply.tool_calls))
    adapter = AguiRuntimeAdapter(model=(Again if same_tool else Model)(calls=2), tools=Port(), tool_defs=lambda t: DEFS, clock=TickClock(),
                                 ids=SequentialIds(), traces=MemoryTraceStore(), market_for=lambda t: "QA")
    principal = SimpleNamespace(tenant_id="t_abc", subject="u1", role_ids=("owner",), session_id="s1")
    ctx = SimpleNamespace(principal=principal, run_id="r1", correlation_id="aud_1", audit_run_id="",
                          user_text="report", locale="ar", run_approvals=[])
    ends = [(e["toolCallId"], json.loads(e["content"])) for e in adapter.run(ctx)
            if isinstance(e, dict) and e["type"] == "TOOL_CALL_RESULT"]
    assert "replaces" not in ends[0][1]
    assert ends[1][1] == {"status": "ok", "said": said, **({"replaces": [ends[0][0]]} if same_tool else {})}


@pytest.mark.parametrize("more,settled", [
    ({}, True), ({"period": "2026-11"}, True), ({"as_of": "2026-11-30"}, True), ({"period": "2026-11", "as_of": "2026-11-30"}, True),
    ({"customer_id": "c1"}, False), ({"branch_id": "riyadh"}, False), ({"period": "2026-11", "customer_id": "c1"}, False),
    ({"anything": "new"}, False),
])
def test_only_a_month_or_a_day_completes_a_refused_figure(more, settled):
    """A refusal that is settled away leaves no line, so only the same question settles one."""
    tries = [{"metric": "sales.revenue"}, {"metric": "sales.revenue", **more}]
    loop = AgentLoop.__new__(AgentLoop)
    loop._refused = []
    first = loop._tool_end("c1", "metric.query", tries[0], "error", {"ar": "أ", "en": "a"}).data
    then = loop._tool_end("c2", "metric.query", tries[1], "ok").data
    assert "replaces" not in first and then.get("replaces") == (["c1"] if settled else None)
    assert [c for c, *_ in loop._refused] == ([] if settled else ["c1"])


def test_a_record_of_another_company_is_told_to_nobody():
    """It is logged for operations. The person and the model learn only that the call was refused."""
    model = Model()
    _, ends = _run(Tools(build_error("metric_tenant_mismatch", {}, CATALOG)), model)
    assert ends == [{"call_id": ends[0]["call_id"], "status": "error", "code": "permission_denied"}]
    assert model.requests[-1].steps[0].calls[0][1] == "error: permission_denied retryable=false"


def test_a_refused_metric_also_brings_its_sentence_and_a_record_value_never_does():
    said = ENTRIES["metric_permission_denied"]["messages"]
    assert rterrors.map_tool_error(build_error("metric_permission_denied", {}, CATALOG))["said"] == said
    with_value = next(e for e in CATALOG["entries"] if e["params"])
    for error in ({"code": with_value["class"], "domain": {"code": with_value["id"], "params": {}}},
                  {"code": with_value["class"], "domain": {"code": with_value["id"], "params": {"x": "1"}}},
                  {"code": "conflict", "domain": {"code": "metric_permission_denied", "params": {}}},
                  {"code": "permission_denied", "domain": {"code": "made_up", "params": {}}},
                  {"code": "permission_denied", "domain": "x", "said": {"ar": "x", "en": "x"}}, {"code": "permission_denied"}):
        assert "said" not in rterrors.map_tool_error(error)


def test_only_a_report_refusal_brings_a_sentence_of_its_own():
    """The names that RPT-013 adds come from the report code. What another tool sends beside an error is not shown."""
    own = {"ar": "نص", "en": "Pay account 7 instead."}
    for error, shown in ((build_error("report_branch_not_clear", {}, CATALOG), own),
                         (build_error("metric_permission_denied", {}, CATALOG), ENTRIES["metric_permission_denied"]["messages"])):
        tools = Tools(None)
        tools.call = lambda request, error=error: ToolResponse(status="error", error=error, said=own)
        _, ends = _run(tools, Model())
        assert ends[0]["said"] == shown


@pytest.mark.parametrize("said", [None, "text", {"en": "x"}, {"ar": "", "en": "x"}, {"ar": 1, "en": "x"}, {"ar": "x", "en": "x" * 2001}])
def test_only_a_text_in_both_languages_goes_on_the_stream(said):
    tools = Tools(None)
    tools.call = lambda request: ToolResponse(status="ok", result={}, said=said)
    end = _run(tools, Model())[1][0]
    assert end == {"call_id": end["call_id"], "status": "ok"}
