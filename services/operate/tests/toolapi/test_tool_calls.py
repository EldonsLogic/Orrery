"""OPR-021 (Q-613, Q-557): durable deduplication, quantity precision and the call service. Synthetic data."""
import threading

import pytest

from toolapi.calls import CallRequest, ToolCallService
from toolapi.dedup import DedupStore
from toolapi.quantity import quantity_violations

KEY = "01JQK000010000000000000000"
KEY2 = "01JQK000020000000000000000"


def tool(name="stock_entry.create", kind="write", risk="R1", props=None, required=()):
    props = props or {"item": {"type": "string", "pattern": "^[A-Z0-9-]{1,20}$"},
                      "qty": {"type": "string", "pattern": "^-?[0-9]{1,18}(\\.[0-9]{1,6})?$"}}
    return {"name": name, "version": 3, "kind": kind, "risk_class": risk, "idempotency": "required" if kind != "read" else "none",
            "agent_creatable": True, "source": {"blueprint_revision": 7},
            "input_schema": {"type": "object", "additionalProperties": False, "properties": props, "required": list(required)}}


class Engine:
    def __init__(self, fail=None):
        self.calls, self.fail = [], fail

    def execute(self, tenant_id, user_id, tool, arguments):
        self.calls.append((tenant_id, user_id, tool["name"], arguments))
        if self.fail:
            raise self.fail
        return {"id": f"SE-{len(self.calls)}"}


class Auth:
    def __init__(self, allow=True, replay=True):
        self.allow, self.replay, self.seen = allow, replay, []

    def authorize_call(self, req, tool):
        self.seen.append(("call", req.user_id))
        if isinstance(self.allow, Exception):
            raise self.allow
        return self.allow

    def authorize_replay(self, req, tool, result):
        self.seen.append(("replay", req.user_id))
        return self.replay


class Audit:
    def __init__(self, fail=False):
        self.records, self.fail = [], fail

    def write(self, rec):
        if self.fail:
            raise OSError("down")
        self.records.append(rec)


class Clock:
    def __init__(self):
        self.t = 1_000.0

    def __call__(self):
        return self.t


def req(**kw):
    d = dict(tool="stock_entry.create", arguments={"item": "ITEM-1", "qty": "5.25"}, idempotency_key=KEY, tenant_id="t1",
             user_id="u1", role_ids=("sales_rep",), session_id="s1", agent_class=False, tainted=False)
    d.update(kw)
    return CallRequest(**d)


@pytest.fixture
def parts(tmp_path):
    clock = Clock()
    store = DedupStore(str(tmp_path / "dedup.sqlite"), clock=clock)
    eng, auth, audit = Engine(), Auth(), Audit()
    svc = ToolCallService([tool(), tool("item.get", "read", "R0"), tool("payment.create", "write", "R3")],
                          store=store, engine=eng, authorizer=auth, audit=audit, clock=clock)
    return svc, eng, auth, audit, store, clock, tmp_path


def code(resp):
    return resp["error"]["code"] if resp["status"] == "error" else None


# quantity precision (Q-557)
@pytest.mark.parametrize("v,bad", [("5", 0), ("5.25", 0), ("5.250", 0), ("5.251", 1), ("0.001", 1), ("1e-3", 1), (5.25, 1), (1.5, 1)])
def test_quantity_two_decimals(v, bad):
    t = tool()
    assert len(quantity_violations(t, {"item": "I", "qty": v})) == bad


def test_quantity_in_child_rows_and_marker():
    t = tool(props={"lines": {"type": "array", "items": {"type": "object", "properties": {
        "quantity": {"type": "string"}, "weight": {"type": "string", "x-quantity": True}}}}})
    assert quantity_violations(t, {"lines": [{"quantity": "1.5"}, {"quantity": "2.123"}, {"weight": "1.001"}]}) == [
        "/lines/1/quantity", "/lines/2/weight"]


def test_call_refuses_three_decimals_before_authorize_or_engine(parts):
    svc, eng, auth, audit, *_ = parts
    r = svc.call(req(arguments={"item": "I", "qty": "5.251"}))
    assert code(r) == "invalid_arguments" and r["error"]["details"]["fields"] == ["/qty"]
    assert eng.calls == [] and audit.records[-1]["status"] == "error"


# fail closed
@pytest.mark.parametrize("kw", [dict(tenant_id=""), dict(user_id=""), dict(tenant_id=None)])
def test_unauthenticated(parts, kw):
    svc, eng, *_ = parts
    assert code(svc.call(req(**kw))) == "unauthenticated" and eng.calls == []


def test_unknown_tool_and_bad_keys(parts):
    svc, eng, *_ = parts
    assert code(svc.call(req(tool="nope.create"))) == "unknown_tool"
    assert code(svc.call(req(idempotency_key="abc"))) == "invalid_arguments"
    assert code(svc.call(req(idempotency_key=None))) == "invalid_arguments"
    assert code(svc.call(req(arguments={"item": "I", "qty": "1", "x": 1}))) == "invalid_arguments"
    assert code(svc.call(req(arguments={"item": "bad id", "qty": "1"}))) == "invalid_arguments"
    assert code(svc.call(req(arguments="x"))) == "invalid_arguments"
    assert eng.calls == []


@pytest.mark.parametrize("allow", [False, None, OSError("store down"), "yes"])
def test_authorizer_deny_or_failure_denies(parts, allow):
    svc, eng, auth, audit, *_ = parts
    auth.allow = allow
    assert code(svc.call(req())) == "permission_denied" and eng.calls == []
    assert audit.records[-1]["error_code"] == "permission_denied"


def test_no_authorizer_denies(tmp_path):
    svc = ToolCallService([tool()], store=DedupStore(str(tmp_path / "d")), engine=Engine(), authorizer=None, audit=Audit())
    assert code(svc.call(req())) == "permission_denied"


def test_agent_r3_and_tainted_refused_not_executed(parts):
    svc, eng, *_ = parts
    assert code(svc.call(req(tool="payment.create", agent_class=True, arguments={"item": "I", "qty": "1"}))) == "approval_required"
    assert code(svc.call(req(agent_class=True, tainted=True, idempotency_key=KEY2))) == "approval_required"
    assert eng.calls == []
    assert svc.call(req(agent_class=True, idempotency_key=KEY2))["status"] == "ok"  # untainted agent R1 may run


def test_human_caller_ignores_tainted(parts):
    svc, eng, *_ = parts
    assert svc.call(req(agent_class=False, tainted=True))["status"] == "ok"


def test_request_defaults_are_agent_and_tainted():
    r = CallRequest(tool="a.b", arguments={}, idempotency_key=None, tenant_id="t", user_id="u")
    assert r.agent_class is True and r.tainted is True


def test_agent_r2_refused(tmp_path):
    eng = Engine()
    svc = ToolCallService([tool(risk="R2")], store=DedupStore(str(tmp_path / "d")), engine=eng, authorizer=Auth(), audit=Audit())
    assert code(svc.call(req(agent_class=True))) == "approval_required" and eng.calls == []
    assert svc.call(req(agent_class=False))["status"] == "ok"


def test_runs_as_calling_user_only(parts):
    svc, eng, *_ = parts
    assert svc.call(req(user_id="u9"))["status"] == "ok"
    assert eng.calls[0][:3] == ("t1", "u9", "stock_entry.create")


def test_audit_unavailable_blocks_execution(tmp_path):
    eng = Engine()
    svc = ToolCallService([tool()], store=DedupStore(str(tmp_path / "d")), engine=eng, authorizer=Auth(), audit=Audit(fail=True))
    assert code(svc.call(req())) == "audit_unavailable" and eng.calls == []


# deduplication (Q-613)
def test_replay_returns_stored_result_without_second_effect(parts):
    svc, eng, auth, audit, *_ = parts
    a = svc.call(req())
    b = svc.call(req())
    assert a["status"] == b["status"] == "ok" and b["replayed"] is True and b["result"] == a["result"]
    assert len(eng.calls) == 1 and ("replay", "u1") in auth.seen


def test_same_key_other_arguments_is_conflict(parts):
    svc, eng, *_ = parts
    svc.call(req())
    r = svc.call(req(arguments={"item": "ITEM-1", "qty": "6"}))
    assert code(r) == "idempotency_conflict" and "result" not in r and len(eng.calls) == 1


def test_other_subject_same_key_conflict_and_no_content(parts):
    svc, eng, *_ = parts
    svc.call(req())
    r = svc.call(req(user_id="u2"))
    assert code(r) == "idempotency_conflict" and "SE-1" not in str(r) and len(eng.calls) == 1


def test_other_tenant_same_key_is_independent(parts):
    svc, eng, *_ = parts
    svc.call(req())
    assert svc.call(req(tenant_id="t2"))["status"] == "ok" and len(eng.calls) == 2


def test_replay_reauthorised_before_disclosure(parts):
    svc, eng, auth, *_ = parts
    svc.call(req())
    auth.allow = False
    assert code(svc.call(req())) == "permission_denied"
    auth.allow, auth.replay = True, False
    r = svc.call(req())
    assert code(r) == "permission_denied" and "SE-1" not in str(r)
    auth.replay = OSError("x")
    assert code(svc.call(req())) == "permission_denied"


def test_engine_failure_stored_never_resent(parts):
    svc, eng, *_ = parts
    eng.fail = RuntimeError("timeout")
    r = svc.call(req())
    assert code(r) == "engine_error" and "timeout" not in str(r)
    eng.fail = None
    r2 = svc.call(req())
    assert code(r2) == "engine_error" and len(eng.calls) == 1


def test_survives_restart(parts):
    svc, eng, auth, audit, store, clock, tmp = parts
    svc.call(req())
    store2 = DedupStore(str(tmp / "dedup.sqlite"), clock=clock)
    eng2 = Engine()
    svc2 = ToolCallService([tool()], store=store2, engine=eng2, authorizer=Auth(), audit=Audit(), clock=clock)
    r = svc2.call(req())
    assert r["replayed"] is True and eng2.calls == []


def test_retention_at_least_24h_then_expires(parts):
    svc, eng, auth, audit, store, clock, tmp = parts
    svc.call(req())
    clock.t += 24 * 3600 - 1
    assert svc.call(req())["replayed"] is True
    clock.t += 2 * 24 * 3600
    assert svc.call(req())["status"] == "ok" and len(eng.calls) == 2


def test_ttl_below_24h_refused(tmp_path):
    with pytest.raises(ValueError):
        DedupStore(str(tmp_path / "d"), ttl_s=3600)


def test_concurrent_same_key_one_effect(parts):
    svc, eng, *_ = parts
    out = []
    ts = [threading.Thread(target=lambda: out.append(svc.call(req()))) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(eng.calls) == 1 and sum(1 for r in out if r["status"] == "ok" and not r.get("replayed")) == 1


def test_store_error_fails_closed(parts):
    svc, eng, auth, audit, store, *_ = parts
    store.close()
    store._path = "/nonexistent-dir/x/db"
    assert code(svc.call(req())) in ("internal_error", "engine_error") and eng.calls == []


def test_read_tool_needs_no_key_and_is_not_stored(parts):
    svc, eng, *_ = parts
    r = svc.call(req(tool="item.get", arguments={}, idempotency_key=None))
    assert r["status"] == "ok"
    svc.call(req(tool="item.get", arguments={}, idempotency_key=None))
    assert len(eng.calls) == 2


def test_every_call_audited_without_raw_arguments(parts):
    svc, eng, auth, audit, *_ = parts
    svc.call(req())
    svc.call(req())
    svc.call(req(arguments={"item": "I", "qty": "1.234"}))
    svc.call(req(tool="nope.x"))
    outcomes = [r["status"] for r in audit.records if r["status"] != "started"]
    assert len(outcomes) == 4
    for r in audit.records:
        assert r["tenant_id"] == "t1" and r["user_id"] == "u1" and r["audit_id"] and "arguments" not in r
    assert "ITEM-1" not in str(audit.records)


def test_read_runs_only_after_audit_record(tmp_path):
    eng = Engine()
    svc = ToolCallService([tool("item.get", "read", "R0")], store=DedupStore(str(tmp_path / "d")), engine=eng,
                          authorizer=Auth(), audit=Audit(fail=True))
    assert code(svc.call(req(tool="item.get", arguments={}, idempotency_key=None))) == "audit_unavailable" and eng.calls == []


@pytest.mark.parametrize("args", [{"lines": "junk"}, {"lines": [{"qty": "1", "extra": 1}]}, {"lines": [1]},
                                  {"price": {"currency": "SAR"}}, {"price": {"currency": "SAR", "value": "1", "x": 1}},
                                  {"lines": [{"qty": 5}]}])
def test_nested_shapes_refused(tmp_path, args):
    props = {"lines": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                                  "properties": {"qty": {"type": "string"}}}},
             "price": {"type": "object", "additionalProperties": False, "required": ["currency", "value"],
                       "properties": {"currency": {"type": "string"}, "value": {"type": "string"}}}}
    eng = Engine()
    svc = ToolCallService([tool(props=props)], store=DedupStore(str(tmp_path / "d")), engine=eng, authorizer=Auth(), audit=Audit())
    assert code(svc.call(req(arguments=args))) == "invalid_arguments" and eng.calls == []


def test_missing_or_broken_schema_refuses(tmp_path):
    for bad in (None, {"type": "nonsense"}):
        t = tool()
        t["input_schema"] = bad
        eng = Engine()
        svc = ToolCallService([t], store=DedupStore(str(tmp_path / "d")), engine=eng, authorizer=Auth(), audit=Audit())
        assert code(svc.call(req())) == "invalid_arguments" and eng.calls == []


def test_two_stores_on_one_file_give_one_effect(tmp_path):
    path = str(tmp_path / "shared.sqlite")
    engs = [Engine(), Engine()]
    svcs = [ToolCallService([tool()], store=DedupStore(path), engine=e, authorizer=Auth(), audit=Audit()) for e in engs]
    ts = [threading.Thread(target=svcs[i % 2].call, args=(req(),)) for i in range(10)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(engs[0].calls) + len(engs[1].calls) == 1


def test_generated_quantity_fields_are_flagged_and_only_quantities():
    import json
    from pathlib import Path
    from toolapi import generate_tool_api
    from toolapi.quantity import is_quantity_name
    bp = json.loads((Path(__file__).resolve().parents[4] / "services/blueprint/fixtures/trading-distribution.blueprint.json").read_text())
    flagged = set()

    def walk(s):
        if isinstance(s, dict):
            for k, v in (s.get("properties") or {}).items():
                if is_quantity_name(k, v):
                    flagged.add((k, v.get("type"), "pattern" in v))
                walk(v)
            walk(s.get("items"))
    for t in generate_tool_api(bp).tools:
        walk(t["input_schema"])
    assert {k for k, _, _ in flagged} == {"quantity", "min_quantity", "rejected_quantity"}
    assert all(ty == "string" and pat for _, ty, pat in flagged)  # no select, link or other type is caught by name
