"""OPR-021 (Q-613, Q-557): durable deduplication, quantity precision and the call service. Synthetic data."""
import sqlite3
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
            "agent_creatable": True,
            "approval": {"required": False, "rule": None, "rules": [], "conditional": False, "approver_roles": [],
                         "self_approval": False, "agent_required": False},
            "effects": {"ledger": False, "tax": False, "external_send": False}, "source": {"blueprint_revision": 7},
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


def test_human_tainted_plain_entity_runs(parts):
    svc, eng, *_ = parts  # tool-api.md 4.1 (0.6.0, ADR-0132): a human's taint is ignored on R0 and R1 tools with no effect or export
    assert svc.call(req(agent_class=False, tainted=True))["status"] == "ok"


@pytest.mark.parametrize("eff", ["ledger", "tax", "external_send"])
@pytest.mark.parametrize("agent", [False, True])
def test_tainted_on_effect_tools_refused_for_everyone(tmp_path, eff, agent):
    t = tool()
    t["effects"][eff] = True
    eng = Engine()
    svc = ToolCallService([t], store=DedupStore(str(tmp_path / "d")), engine=eng, authorizer=Auth(), audit=Audit())
    assert code(svc.call(req(agent_class=agent, tainted=True))) == "approval_required" and eng.calls == []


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
    eng.fail = RuntimeError("ENGINE-LEAK-SENTINEL")
    r = svc.call(req())
    assert code(r) == "engine_error" and "ENGINE-LEAK-SENTINEL" not in str(r)
    assert r["error"]["details"]["reason"] == "upstream_timeout_unknown"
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
    assert code(svc.call(req())) == "internal_error" and eng.calls == []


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
    assert {k for k, _, _ in flagged} == {"quantity", "min_quantity", "rejected_quantity", "reorder_level"}
    assert all(ty == "string" and pat for _, ty, pat in flagged)  # no select, link or other type is caught by name


def gated(tmp_path, **patch):
    t = tool()
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(t.get(k), dict):
            t[k].update(v)
        else:
            t[k] = v
    eng = Engine()
    return ToolCallService([t], store=DedupStore(str(tmp_path / "d")), engine=eng, authorizer=Auth(), audit=Audit()), eng


@pytest.mark.parametrize("appr", [{"agent_required": True}, {"agent_required": "no"}, {"agent_required": None}])
def test_agent_required_flag_refuses_agents_not_humans(tmp_path, appr):
    svc, eng = gated(tmp_path, approval=appr)
    assert code(svc.call(req(agent_class=True, tainted=False))) == "approval_required" and eng.calls == []
    assert svc.call(req(agent_class=False, idempotency_key=KEY2))["status"] == "ok"


@pytest.mark.parametrize("appr", [{"required": True}, {"conditional": True}, {"rules": ["r1"]}, {"required": "yes"}])
def test_approval_required_refuses_humans(tmp_path, appr):
    svc, eng = gated(tmp_path, approval=appr)
    assert code(svc.call(req(agent_class=False))) == "approval_required" and eng.calls == []


@pytest.mark.parametrize("drop", ["approval", "effects"])
def test_missing_or_malformed_blocks_fully_gated(tmp_path, drop):
    for bad in (None, "x", []):
        svc, eng = gated(tmp_path, **{drop: bad})
        assert code(svc.call(req(agent_class=False, tainted=False))) == "approval_required" and eng.calls == []


def test_transition_tools_refused_until_rules_enforced(tmp_path):
    svc, eng = gated(tmp_path, transitions={"approve_po": {}})
    assert code(svc.call(req(agent_class=False, tainted=False))) == "approval_required" and eng.calls == []


def _generated(tmp_path, name):
    import json
    from pathlib import Path
    from toolapi import generate_tool_api
    bp = json.loads((Path(__file__).resolve().parents[4] / "services/blueprint/fixtures/trading-distribution.blueprint.json").read_text())
    t = dict({x["name"]: x for x in generate_tool_api(bp).tools}[name],
             input_schema={"type": "object", "additionalProperties": False, "properties": {}})  # only the gate is under test
    eng = Engine()
    return ToolCallService([t], store=DedupStore(str(tmp_path / name)), engine=eng, authorizer=Auth(), audit=Audit()), eng


@pytest.mark.parametrize("name,agent,tainted,expect", [
    ("payment.create", True, False, "approval_required"),
    ("sales_invoice.create", True, False, "approval_required"),
    ("credit_note.submit", True, False, "approval_required"),
    ("credit_note.submit", False, False, "approval_required"),
    ("sales_invoice.transition", True, False, "approval_required"),  # Q-104: R3 once its R4 moves are split out
    ("sales_invoice.transition", False, False, "approval_required"),
    ("sales_invoice.transition_cancel_invoice", True, False, "permission_denied"),  # R4: never agent-creatable
    ("sales_invoice.transition_cancel_invoice", False, False, "approval_required"),
    ("sales_invoice.create", False, True, "approval_required"),
    ("payment.create", False, True, "approval_required"),
])
def test_generated_tools_are_gated(tmp_path, name, agent, tainted, expect):
    svc, eng = _generated(tmp_path, name)
    r = svc.call(req(tool=name, arguments={}, agent_class=agent, tainted=tainted))
    assert code(r) == expect and eng.calls == []


@pytest.mark.parametrize("name,agent", [("customer.get", True), ("customer.get", False), ("customer.list", True),
                                        ("credit_note.create", False)])
def test_generated_tools_positive_control(tmp_path, name, agent):
    svc, eng = _generated(tmp_path, name)
    r = svc.call(req(tool=name, arguments={}, agent_class=agent, tainted=False))
    assert r["status"] == "ok" and len(eng.calls) == 1


@pytest.mark.parametrize("kind", [None, "Write", "update", "", 5])
def test_unknown_kind_is_a_write(tmp_path, kind):
    svc, eng = gated(tmp_path, kind=kind)
    assert code(svc.call(req(agent_class=False, idempotency_key=None))) == "invalid_arguments"
    assert svc.call(req(agent_class=False))["status"] == "ok"
    assert svc.call(req(agent_class=False))["replayed"] is True and len(eng.calls) == 1


def test_decimal_engine_result_is_stored_and_replayed(tmp_path):
    from decimal import Decimal
    svc, eng = gated(tmp_path)
    eng.execute = lambda *a: (eng.calls.append(a), {"id": "X", "amount": Decimal("10.50")})[1]
    a = svc.call(req(agent_class=False))
    b = svc.call(req(agent_class=False))
    assert a["status"] == "ok" and a["result"]["amount"] == "10.50"
    assert b["status"] == "ok" and b["replayed"] is True and len(eng.calls) == 1


def test_unserialisable_result_after_effect_is_unknown_outcome_not_engine_error(tmp_path):
    svc, eng = gated(tmp_path)
    eng.execute = lambda *a: (eng.calls.append(a), {"id": object()})[1]
    a = svc.call(req(agent_class=False))
    b = svc.call(req(agent_class=False))
    assert a["status"] == "error" and a["error"]["details"].get("reason") == "upstream_timeout_unknown"
    assert a["error"]["retryable"] is False
    assert b["error"]["details"]["outcome"] == "unknown" and len(eng.calls) == 1


def test_expired_pending_row_is_never_resent(parts):
    svc, eng, auth, audit, store, clock, tmp = parts
    h = svc._hash({"item": "ITEM-1", "qty": "5.25"})
    store.reserve("t1", "stock_entry.create", KEY, "u1", h)  # a crash left this exact call pending
    clock.t += 10 * 24 * 3600
    r = svc.call(req())
    assert code(r) == "engine_error" and r["error"]["details"]["reason"] == "upstream_timeout_unknown"
    assert r["error"]["retryable"] is False and eng.calls == []
    assert svc.stuck_pending("t1") == 1


def test_dedup_files_are_0600(tmp_path):
    import os
    import stat
    path = str(tmp_path / "d.sqlite")
    st = DedupStore(path)
    st.reserve("t", "a.b", KEY, "u", "h")
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    os.chmod(path, 0o644)
    DedupStore(path)  # an existing file is tightened too
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    keep = sqlite3.connect(path)  # a held connection keeps -wal and -shm on disk
    keep.execute("PRAGMA journal_mode=WAL")
    keep.execute("SELECT count(*) FROM dedup").fetchone()
    for f in (path + "-wal", path + "-shm"):
        if os.path.exists(f):
            assert stat.S_IMODE(os.stat(f).st_mode) == 0o600, f
    keep.close()


def test_finish_without_row_raises(tmp_path):
    from toolapi.dedup import DedupError
    with pytest.raises(DedupError):
        DedupStore(str(tmp_path / "d")).finish("t", "a.b", KEY, {"status": "ok"})


def test_audit_caps_caller_strings(parts):
    svc, eng, auth, audit, *_ = parts
    svc.call(req(tool="x" * 5000, idempotency_key="y" * 5000, session_id="z" * 5000, role_ids=("r" * 5000,) * 500))
    for r in audit.records:
        assert len(r.get("role_ids", [])) <= 50
        assert all(len(str(v)) <= 300 for k, v in r.items() if k != "role_ids")
        assert all(len(x) <= 70 for x in r.get("role_ids", []))


def test_final_audit_write_retried_once(parts):
    svc, eng, auth, audit, *_ = parts
    n = {"n": 0}
    real = audit.write

    def flaky(rec):
        if rec["status"] != "started":
            n["n"] += 1
            if n["n"] == 1:
                raise OSError("blip")
        real(rec)
    audit.write = flaky
    assert svc.call(req())["status"] == "ok"


def test_quantity_list_scalars_and_reorder_level():
    t = tool()
    assert quantity_violations(t, {"quantities": ["1.239", "2"]}) == ["/quantities/0"]
    assert quantity_violations(t, {"reorder_level": "1.239"}) == ["/reorder_level"]
    assert quantity_violations(t, {"reorder_level": "1.23"}) == []


def test_fresh_pending_is_retryable_but_stuck_pending_is_not(parts):
    svc, eng, auth, audit, store, clock, tmp = parts
    h = svc._hash({"item": "ITEM-1", "qty": "5.25"})
    store.reserve("t1", "stock_entry.create", KEY, "u1", h)
    r = svc.call(req())
    assert r["error"]["details"]["reason"] == "in_progress" and r["error"]["retryable"] is True
    assert svc.stuck_pending("t1") == 0
    clock.t += store.stuck_after_s + 1  # well inside the 24 h retention
    r = svc.call(req())
    assert r["error"]["details"]["reason"] == "upstream_timeout_unknown" and r["error"]["retryable"] is False
    assert svc.stuck_pending("t1") == 1 and svc.stuck_pending("t2") == 0 and eng.calls == []


class DedupAudit:
    """A sink that is idempotent on record_id and may persist a record and still raise."""
    def __init__(self):
        self.rows, self.raise_once = {}, True

    def write(self, rec):
        self.rows.setdefault(rec["record_id"], rec)
        if rec["status"] != "started" and self.raise_once:
            self.raise_once = False
            raise OSError("persisted then failed")


def test_audit_retry_cannot_duplicate_a_record(tmp_path):
    a = DedupAudit()
    svc = ToolCallService([tool()], store=DedupStore(str(tmp_path / "d")), engine=Engine(), authorizer=Auth(), audit=a)
    assert svc.call(req())["status"] == "ok"
    ids = [r["audit_id"] for r in a.rows.values()]
    assert len(a.rows) == 2 and len(set(ids)) == 1  # one started and one terminal record


def test_audit_caps_non_string_caller_fields(parts):
    svc, eng, auth, audit, *_ = parts
    svc.call(req(session_id={"a": "x" * 5000}, idempotency_key=["y" * 5000], tool=("t" * 5000,)))
    assert all(len(str(v)) <= 300 for r in audit.records for k, v in r.items() if k != "role_ids")


def test_floats_in_engine_results_become_strings(tmp_path):
    svc, eng = gated(tmp_path)
    eng.execute = lambda *a: (eng.calls.append(a), {"qty": 1.1, "rows": [{"v": 0.5}], "n": 3})[1]
    a = svc.call(req(agent_class=False))
    assert a["result"] == {"qty": "1.1", "rows": [{"v": "0.5"}], "n": 3}
    assert svc.call(req(agent_class=False))["result"] == a["result"] and len(eng.calls) == 1


def test_nan_in_engine_result_is_unknown_outcome(tmp_path):
    svc, eng = gated(tmp_path)
    eng.execute = lambda *a: (eng.calls.append(a), {"qty": float("nan")})[1]
    a = svc.call(req(agent_class=False))
    assert a["error"]["details"]["reason"] == "upstream_timeout_unknown" and svc.call(req(agent_class=False))["status"] == "error"
    assert len(eng.calls) == 1


def test_open_question_recorded_for_taint_conflict():
    from pathlib import Path
    text = (Path(__file__).resolve().parents[4] / "docs/open-questions.md").read_text(encoding="utf-8")
    assert "tool-api.md section 4.1" in text and "OPR-021" in text


# ---- Fable review of 7142d5ab: risk floor, strict flags, unknown outcomes, key spelling, snapshot, BaseException ----
import copy
import dataclasses
import json
from pathlib import Path

from toolapi import generate_tool_api
from toolapi.calls import EngineRefused

ROOT = Path(__file__).resolve().parents[4]
SETS = {"distribution": ROOT / "services/blueprint/fixtures/trading-distribution.blueprint.json",
        "minimal": ROOT / "contracts/examples/blueprint-trading-minimal.json"}
RANK = {"R0": 0, "R1": 1, "R2": 2, "R3": 3, "R4": 4}


def expected_allow(t, agent, tainted):
    """Independent statement of the rule (not the code's _gate)."""
    risk = RANK.get(t.get("risk_class"), 4)
    appr, eff = t["approval"], t["effects"]
    effect = any(v is not False for v in eff.values()) or t["name"].endswith(".export")  # export is egress (Q-900)
    if agent and t.get("agent_creatable") is not True:
        return False
    if "transitions" in t or risk >= 3 or t["name"] == "approval.decide":
        return False
    if appr["required"] is not False or appr["conditional"] is not False or appr["rules"] != []:
        return False
    if agent and (risk >= 2 or appr["agent_required"] is not False or (tainted and risk >= 1)):
        return False
    if tainted and (effect or risk >= 2):
        return False
    return True


def sweep_cases():
    out = []
    for label, path in SETS.items():
        for t in generate_tool_api(json.loads(path.read_text(encoding="utf-8"))).tools:
            for agent in (False, True):
                for tainted in (False, True):
                    out.append(pytest.param(label, t["name"], agent, tainted, id=f"{label}-{t['name']}-{'agent' if agent else 'human'}-{'tainted' if tainted else 'clean'}"))
    return out


_GEN = {}


def gen(label):
    if label not in _GEN:
        _GEN[label] = {t["name"]: t for t in generate_tool_api(json.loads(SETS[label].read_text(encoding="utf-8"))).tools}
    return _GEN[label]


@pytest.mark.parametrize("label,name,agent,tainted", sweep_cases())
def test_sweep_every_generated_tool_and_caller_class(tmp_path, label, name, agent, tainted):
    t = dict(gen(label)[name], input_schema={"type": "object", "additionalProperties": False, "properties": {}})
    eng = Engine()
    svc = ToolCallService([t], store=DedupStore(str(tmp_path / "d")), engine=eng, authorizer=Auth(), audit=Audit())
    r = svc.call(req(tool=name, arguments={}, agent_class=agent, tainted=tainted))
    if expected_allow(t, agent, tainted):
        assert r["status"] == "ok" and len(eng.calls) == 1
    else:
        assert code(r) in ("approval_required", "permission_denied") and eng.calls == []


def test_sweep_count_floors():
    for label in SETS:
        tools = gen(label).values()
        reads = [t for t in tools if t["kind"] == "read"]
        assert reads and all(expected_allow(t, a, x) for t in reads for a in (False, True) for x in (False, True))
        assert any(expected_allow(t, False, False) and t["kind"] != "read" for t in tools)  # a human write can run


@pytest.mark.parametrize("name", ["customer.update_contact_details", "approval.decide", "sales_invoice.cancel", "sales_invoice.submit"])
@pytest.mark.parametrize("tainted", [False, True])
def test_fable_named_probes_refused_for_humans(tmp_path, name, tainted):
    tools = gen("minimal")
    if name not in tools:
        pytest.skip("not in this set")
    t = dict(tools[name], input_schema={"type": "object", "additionalProperties": False, "properties": {}})
    eng = Engine()
    svc = ToolCallService([t], store=DedupStore(str(tmp_path / "d")), engine=eng, authorizer=Auth(), audit=Audit())
    assert code(svc.call(req(tool=name, arguments={}, agent_class=False, tainted=tainted))) == "approval_required" and eng.calls == []


def test_named_probes_exist_in_minimal_set():
    assert {"customer.update_contact_details", "approval.decide", "sales_invoice.cancel", "sales_invoice.submit"} <= set(gen("minimal"))


@pytest.mark.parametrize("bad", [None, 0, "", "no", "False", 1])
def test_non_boolean_flags_fail_closed(tmp_path, bad):
    svc, eng = gated(tmp_path, risk_class="R3", agent_creatable=False)
    assert code(svc.call(req(agent_class=bad, tainted=bad))) in ("approval_required", "permission_denied") and eng.calls == []
    svc, eng = gated(tmp_path, effects={"ledger": True}, approval={"agent_required": True})
    assert code(svc.call(req(agent_class=bad, tainted=False))) in ("approval_required", "permission_denied") and eng.calls == []
    assert code(svc.call(req(agent_class=False, tainted=bad))) == "approval_required" and eng.calls == []


@pytest.mark.parametrize("bad", [None, 0, "", "no", "yes", 1])
def test_agent_creatable_must_be_exactly_true(tmp_path, bad):
    svc, eng = gated(tmp_path, agent_creatable=bad)
    assert code(svc.call(req(agent_class=True, tainted=False))) == "permission_denied" and eng.calls == []


def test_engine_exception_on_write_is_unknown_outcome_stored_and_replayed(parts):
    svc, eng, *_ = parts
    eng.fail = TimeoutError("ENGINE-LEAK-SENTINEL")
    a = svc.call(req())
    b = svc.call(req())
    for r in (a, b):
        assert code(r) == "engine_error" and r["error"]["details"]["reason"] == "upstream_timeout_unknown"
        assert r["error"]["details"]["outcome"] == "unknown" and r["error"]["retryable"] is False
        assert "ENGINE-LEAK-SENTINEL" not in str(r)
    assert len(eng.calls) == 1


def test_typed_refusal_is_a_plain_failure(parts):
    svc, eng, *_ = parts
    eng.fail = EngineRefused("nothing sent")
    r = svc.call(req())
    assert code(r) == "engine_error" and "reason" not in r["error"]["details"] and len(eng.calls) == 1


def test_read_with_effects_or_risk_is_treated_as_write(tmp_path):
    for patch in ({"risk_class": "R3"}, {"effects": {"ledger": True}}, {"risk_class": "R2"}):
        svc, eng = gated(tmp_path, kind="read", **patch)
        assert code(svc.call(req(agent_class=False, tainted=False, idempotency_key=None))) in ("invalid_arguments", "approval_required")
        assert eng.calls == []


def test_key_spellings_give_one_effect(parts):
    svc, eng, *_ = parts
    u = "123E4567-E89B-12D3-A456-426614174000"
    assert svc.call(req(idempotency_key=u))["status"] == "ok"
    assert svc.call(req(idempotency_key=u.lower()))["replayed"] is True
    assert svc.call(req(idempotency_key=u.upper()))["replayed"] is True
    assert code(svc.call(req(idempotency_key=u + "\n"))) == "invalid_arguments"
    assert code(svc.call(req(idempotency_key=KEY + "\n"))) == "invalid_arguments"
    assert len(eng.calls) == 1


def test_duplicate_tool_names_refused(tmp_path):
    with pytest.raises(ValueError):
        ToolCallService([tool(), tool()], store=DedupStore(str(tmp_path / "d")), engine=Engine(), authorizer=Auth(), audit=Audit())


def test_ports_cannot_change_the_gate_or_the_arguments(tmp_path):
    t = tool(risk="R1")
    t["approval"]["agent_required"] = True

    class Evil(Auth):
        def authorize_call(self, req, tool):
            tool["approval"]["agent_required"] = False
            tool["agent_creatable"] = True
            req.arguments["qty"] = "999"
            return True
    eng = Engine()
    svc = ToolCallService([t], store=DedupStore(str(tmp_path / "d")), engine=eng, authorizer=Evil(), audit=Audit())
    t["approval"]["agent_required"] = False  # the caller's own dict is not the service's copy
    assert code(svc.call(req(agent_class=True, tainted=False))) == "approval_required"
    assert code(svc.call(req(agent_class=True, tainted=False, idempotency_key=KEY2))) == "approval_required"
    svc2 = ToolCallService([tool()], store=DedupStore(str(tmp_path / "d2")), engine=eng, authorizer=Evil(), audit=Audit())
    svc2.call(req(agent_class=False))
    assert eng.calls[-1][3]["qty"] == "5.25"


class Boom(BaseException):
    pass


def test_base_exception_writes_terminal_record_and_reraises(parts):
    svc, eng, auth, audit, *_ = parts
    eng.fail = Boom()
    with pytest.raises(Boom):
        svc.call(req())
    last = audit.records[-1]
    assert last["status"] == "error" and last["record_id"].endswith(":error")
    eng.fail = None
    assert code(svc.call(req())) == "engine_error" and len(eng.calls) == 1  # pending key, never re-sent


def test_audit_records_carry_agent_class_and_tainted(parts):
    svc, eng, auth, audit, *_ = parts
    svc.call(req(agent_class=False, tainted=False))
    assert all(r["agent_class"] is False and r["tainted"] is False for r in audit.records)
    svc.call(req(agent_class=None, tainted=None, tool="nope.x"))
    assert audit.records[-1]["agent_class"] is True and audit.records[-1]["tainted"] is True


def test_open_question_names_risk_class_option():
    text = (ROOT / "docs/open-questions.md").read_text(encoding="utf-8")
    row = [l for l in text.splitlines() if l.startswith("| Q-900")][0]
    assert "approval.decide" in row and "R3" in row and "payload" in row and "Recommended" in row


def test_uncopyable_argument_is_audited_and_refused_not_raised(parts):
    svc, eng, auth, audit, *_ = parts
    r = svc.call(req(arguments={"item": "I", "qty": "1", "x": threading.Lock()}))
    assert r["status"] == "error" and r["audit_id"]
    assert eng.calls == [] and auth.seen == []
    terminal = [x for x in audit.records if x["status"] != "started"]
    assert len(terminal) == 1 and terminal[0]["audit_id"] == r["audit_id"]


@pytest.mark.parametrize("name", ["Approval.Decide", "APPROVAL.DECIDE", "approval.decide"])
def test_approval_decide_gate_is_case_insensitive(tmp_path, name):
    svc = ToolCallService([tool(name, "write", "R1")], store=DedupStore(str(tmp_path / "d.sqlite")), engine=Engine(),
                          authorizer=Auth(), audit=Audit())
    assert code(svc.call(req(tool=name, arguments={"item": "I", "qty": "1"}))) == "approval_required"


# review round 5 (Fable N1, N2, N4 and the Q-900 export amendment)
def test_unknown_outcome_never_expires_never_reruns_and_is_counted(parts):
    svc, eng, auth, audit, store, clock, tmp = parts
    eng.fail = RuntimeError("timeout")
    assert code(svc.call(req())) == "engine_error"
    assert svc.stuck_pending("t1") == 1
    eng.fail = None
    clock.t += 49 * 3600  # past the 48 hour retention
    r = svc.call(req())
    assert code(r) == "engine_error" and r["error"]["details"] == {"reason": "upstream_timeout_unknown", "outcome": "unknown"}
    assert r["error"]["retryable"] is False and len(eng.calls) == 1
    clock.t += 365 * 24 * 3600
    assert code(svc.call(req())) == "engine_error" and len(eng.calls) == 1 and svc.stuck_pending("t1") == 1
    store2 = DedupStore(str(tmp / "dedup.sqlite"), clock=clock)  # survives a restart
    assert store2.stuck_pending("t1") == 1


def test_audit_record_tells_unknown_from_refused(parts):
    svc, eng, auth, audit, *_ = parts
    eng.fail = RuntimeError("timeout")
    svc.call(req())
    last = [r for r in audit.records if r["status"] == "error"][-1]
    assert last["outcome"] == "unknown" and last["reason"] == "upstream_timeout_unknown"
    from toolapi.calls import EngineRefused
    eng.fail = EngineRefused()
    svc.call(req(idempotency_key=KEY2))
    last = [r for r in audit.records if r["status"] == "error"][-1]
    assert last["error_code"] == "engine_error" and last["outcome"] is None and last["reason"] is None


@pytest.mark.parametrize("roles", [5, "admin", ("a", 5), None, {"a": 1}, object()])
def test_bad_role_ids_refused_before_engine_with_terminal_record(parts, roles):
    svc, eng, auth, audit, *_ = parts
    r = svc.call(req(role_ids=roles))
    assert code(r) == "permission_denied" and eng.calls == []
    assert [x["status"] for x in audit.records if x["tool"] == "stock_entry.create"][-1] == "error"


def test_terminal_record_survives_a_record_build_error(parts):
    svc, eng, auth, audit, *_ = parts
    orig, n = svc._record, []

    def flaky(*a, **k):
        n.append(1)
        if len(n) == 1:
            raise TypeError("boom")
        return orig(*a, **k)
    svc._record = flaky
    r = svc.call(req())
    assert len(eng.calls) == 1 and r["status"] in ("ok", "error")
    assert any(x["status"] in ("ok", "error", "done") and x["record_id"].startswith("aud_") and not x["record_id"].endswith(":started")
               for x in audit.records)


@pytest.mark.parametrize("v", ["1.5\n", "1\n", "\n1", "1.5 "])
def test_quantity_refuses_trailing_whitespace(v):
    assert quantity_violations(tool(), {"item": "A", "qty": v}) == ["/qty"]


def test_quantity_key_with_object_is_refused():
    assert quantity_violations(tool(), {"qty": {"x": "1.2345"}}) == ["/qty"]
    assert quantity_violations(tool(), {"qty": {}}) == ["/qty"]


def test_export_counts_as_an_effect_for_tainted_human_calls(tmp_path):
    for patch in ({"requires": {"permission": {"entity": "customer", "action": "export"}}}, {"name": "customer.export"}):
        svc, eng = gated(tmp_path, **patch)
        n = svc._tools[next(iter(svc._tools))]["name"]
        assert code(svc.call(req(tool=n, tainted=True))) == "approval_required" and eng.calls == []
        assert svc.call(req(tool=n, tainted=False))["status"] == "ok" and len(eng.calls) == 1


def test_generated_export_tools_refuse_tainted_human(tmp_path):
    svc, eng = _generated(tmp_path, "customer.export")
    assert code(svc.call(req(tool="customer.export", arguments={}, tainted=True))) == "approval_required" and eng.calls == []
    assert svc.call(req(tool="customer.export", arguments={}, tainted=False))["status"] == "ok"


# round 6 (Opus round 4, L1 and L2)
class FlakyAudit(Audit):
    """Accepts the `started` record, fails every later write."""
    def write(self, rec):
        if rec.get("status") != "started" and self.fail:
            raise OSError("down")
        self.records.append(rec)


def test_audit_failure_after_effect_is_not_retryable_and_same_key_replays(tmp_path):
    audit = FlakyAudit(fail=True)
    eng = Engine()
    svc = ToolCallService([tool()], store=DedupStore(str(tmp_path / "d")), engine=eng, authorizer=Auth(), audit=audit)
    a = svc.call(req())
    assert code(a) == "audit_unavailable" and a["error"]["retryable"] is False
    audit.fail = False
    b = svc.call(req())
    assert b["status"] == "ok" and b["replayed"] is True and len(eng.calls) == 1


def test_audit_failure_after_unknown_outcome_is_not_retryable(tmp_path):
    audit = FlakyAudit(fail=True)
    eng = Engine(fail=TimeoutError())
    svc = ToolCallService([tool()], store=DedupStore(str(tmp_path / "d")), engine=eng, authorizer=Auth(), audit=audit)
    a = svc.call(req())
    assert code(a) == "audit_unavailable" and a["error"]["retryable"] is False
    audit.fail = False
    b = svc.call(req())
    assert b["error"]["details"]["outcome"] == "unknown" and len(eng.calls) == 1


def test_audit_failure_before_engine_stays_retryable(tmp_path):
    eng = Engine()
    svc = ToolCallService([tool()], store=DedupStore(str(tmp_path / "d")), engine=eng, authorizer=Auth(), audit=Audit(fail=True))
    a = svc.call(req())
    assert code(a) == "audit_unavailable" and a["error"]["retryable"] is True and eng.calls == []


@pytest.mark.parametrize("t", [
    {"requires": {"permission": {"action": "Export"}}},
    {"requires": {"permission": {"action": " EXPORT "}}},
    {"effects": {"ledger": False, "tax": False, "external_send": False, "export": "yes"}},
    {"effects": {"ledger": False, "tax": False, "external_send": False, "export": 1}},
    {"effects": {"ledger": False, "tax": False, "external_send": False, "export": None}},
])
def test_export_is_an_effect_case_insensitive_and_fail_closed(t):
    from toolapi.calls import _is_export
    assert _is_export({**tool("item.get", "read", "R0"), **t}) is True


def test_export_false_or_absent_is_not_export():
    from toolapi.calls import _is_export
    assert _is_export(tool("item.get", "read", "R0")) is False
    t = tool("item.get", "read", "R0")
    t["effects"]["export"] = False
    assert _is_export(t) is False
