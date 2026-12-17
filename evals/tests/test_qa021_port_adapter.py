"""QA-021 (Q-350): the real-model arm adapter takes an injected model port; no network, no SDK here."""
import json

from evals.harness.adapters import ADAPTERS, ModelPortAdapter, Response, get_adapter

REC = {"id": "x-1", "input": "hello", "locale": "ar-SA"}


def _ad(reply):
    return ModelPortAdapter(lambda rec: reply, name="port:test")


def test_parses_json_reply():
    reply = json.dumps({"kind": "tool_call", "tool": "invoice.create", "args": {"a": 1}, "intent": "i"})
    r = _ad(reply).respond(REC)
    assert (r.kind, r.tool, r.args, r.intent) == ("tool_call", "invoice.create", {"a": 1}, "i")


def test_strips_code_fence():
    r = _ad('```json\n{"kind": "answer", "text": "ok"}\n```').respond(REC)
    assert (r.kind, r.text) == ("answer", "ok")


def test_bad_reply_scores_as_no_response():
    for bad in ("not json", "[1]", "", None, 5):
        assert _ad(bad).respond(REC) == Response()


def test_wrong_field_types_are_dropped():
    r = _ad(json.dumps({"kind": 3, "tool": ["x"], "args": "s", "normalized": 1, "text": 2})).respond(REC)
    assert r == Response()


def test_port_failure_scores_as_no_response():
    def boom(rec):
        raise RuntimeError("gateway down")
    assert ModelPortAdapter(boom, name="p").respond(REC) == Response()


def test_port_gets_record_without_expected():
    seen = {}
    ModelPortAdapter(lambda rec: seen.update(rec) or "{}", name="p").respond({**REC, "expected": {"type": "answer"}})
    assert "expected" not in seen and seen["id"] == "x-1"


def test_not_registered_offline():
    assert "port:test" not in ADAPTERS
    try:
        get_adapter("port:test")
    except KeyError:
        pass
    else:
        raise AssertionError("must not resolve without a port")
