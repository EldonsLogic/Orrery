"""OPR-021 (Q-613, Q-557): durable deduplication, quantity precision and the call service. Synthetic data."""
import re
import sqlite3
import threading

import pytest

from toolapi.authorize import Allowed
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
        self.calls, self.fail, self.tools = [], fail, []

    def execute(self, tenant_id, user_id, tool, arguments):
        self.calls.append((tenant_id, user_id, tool["name"], arguments))
        self.tools.append(tool)
        if self.fail:
            raise self.fail
        return {"id": f"SE-{len(self.calls)}"}


def granted(tool, role_ids=("sales_rep",)):
    return Allowed(tool, role_ids, lambda result: result)


class Auth:
    def __init__(self, allow=True, replay=True):
        self.allow, self.replay, self.seen = allow, replay, []

    def authorize_call(self, req, tool):
        self.seen.append(("call", req.user_id))
        if isinstance(self.allow, Exception):
            raise self.allow
        return granted(tool) if self.allow is True else self.allow

    def authorize_replay(self, req, tool, result):
        self.seen.append(("replay", req.user_id))
        return granted(tool) if self.replay is True else self.replay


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


@pytest.mark.parametrize("allow", [False, None, OSError("store down"), "yes", 1])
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


def test_transition_tool_without_a_move_list_stays_gated(tmp_path):
    svc, eng = gated(tmp_path, transitions={"approve_po": {}})
    assert code(svc.call(req(agent_class=False, tainted=False, arguments={"item": "I", "qty": "1"}))) == "invalid_arguments"
    t = tool(props={"transition_id": {"type": "string"}})
    t["transitions"] = {"approve_po": {}}
    eng = Engine()
    svc = ToolCallService([t], store=DedupStore(str(tmp_path / "d2")), engine=eng, authorizer=Auth(), audit=Audit())
    assert code(svc.call(req(arguments={"transition_id": "approve_po"}))) == "approval_required" and eng.calls == []


# per-transition rules (OPR-021): a workflow call is judged on the one move it names
def move(tid="deliver", **kw):
    m = {"id": tid, "from": "open", "to": "done", "kind": "advance", "labels": {}, "risk_class": "R1",
         "agent_creatable": True, "allowed_roles": ["sales_rep"], "guards": [], "from_state_kind": "normal",
         "to_state_kind": "final", "approval_step": False, "declared_kind": None,
         "approval": {"required": False, "rule": None, "rules": [], "conditional": False, "approver_roles": [],
                      "self_approval": False, "agent_required": False}}
    m.update(kw)
    return m


def wf_tool(moves, risk="R2", **kw):
    ids = sorted({m["id"] for m in moves if isinstance(m, dict) and isinstance(m.get("id"), str)} | {"deliver", "ship"})
    t = tool("sales_order.transition", risk=risk, props={"id": {"type": "string"},
                                                         "transition_id": {"type": "string", "enum": ids},
                                                         "expected_version": {"type": "integer"}})
    t["approval"].update(per_transition=True, agent_required=True)
    t["requires"] = {"permission": {"entity": "sales_order", "action": "transition"}, "roles": ["owner", "sales_rep"],
                     "scopes_by_role": {"owner": None, "sales_rep": {"type": "own_records"}}}
    t["transitions"] = moves
    t.update(kw)
    return t


class SeeAuth(Auth):
    def authorize_call(self, req, tool):
        self.seen.append(("tool", tool))
        return super().authorize_call(req, tool)

    def authorize_replay(self, req, tool, result):
        self.seen.append(("replay_tool", tool))
        return super().authorize_replay(req, tool, result)


def wf(tmp_path, moves, **kw):
    eng, auth = Engine(), SeeAuth()
    svc = ToolCallService([wf_tool(moves, **kw)], store=DedupStore(str(tmp_path / "w")), engine=eng, authorizer=auth,
                          audit=Audit())
    return svc, eng, auth


def wreq(tid="deliver", **kw):
    return req(tool="sales_order.transition", arguments={"id": "SO-1", "transition_id": tid, "expected_version": 1}, **kw)


def test_clean_human_runs_one_low_risk_move_narrowed(tmp_path):
    svc, eng, auth = wf(tmp_path, [move(), move("ship", risk_class="R2", allowed_roles=["owner"])])
    r = svc.call(wreq())
    assert r["status"] == "ok" and len(eng.calls) == 1
    sent = eng.tools[0]
    assert [m["id"] for m in sent["transitions"]] == ["deliver"] and sent["risk_class"] == "R1"
    assert sent["input_schema"]["properties"]["transition_id"]["enum"] == ["deliver"]
    seen = [x[1] for x in auth.seen if x[0] == "tool"][0]
    assert seen["requires"]["roles"] == ["sales_rep"] and list(seen["requires"]["scopes_by_role"]) == ["sales_rep"]
    assert [m["id"] for m in seen["transitions"]] == ["deliver"]
    assert svc.call(wreq())["replayed"] is True  # the replay is authorised on the narrowed tool too
    replay = [x[1] for x in auth.seen if x[0] == "replay_tool"][0]
    assert replay["requires"]["roles"] == ["sales_rep"] and len(eng.calls) == 1


def test_r2_move_runs_clean_and_refuses_tainted(tmp_path):
    svc, eng, _ = wf(tmp_path, [move(risk_class="R2")])
    assert code(svc.call(wreq(tainted=True))) == "approval_required" and eng.calls == []
    assert svc.call(wreq(idempotency_key=KEY2))["status"] == "ok"


def test_tainted_human_r1_move_without_effect_runs(tmp_path):
    svc, eng, _ = wf(tmp_path, [move()], risk="R1")  # tool-api.md 4.1: taint on a human call is ignored on R0 and R1 tools
    assert svc.call(wreq(tainted=True))["status"] == "ok"


@pytest.mark.parametrize("tool_risk", ["R2", "R3"])
def test_tainted_r1_move_on_a_riskier_tool_refused(tmp_path, tool_risk):
    # Q-919 interim: contract 4.1 ignores taint only on R0 and R1 tools, so taint is judged on the riskier of move and tool
    svc, eng, _ = wf(tmp_path, [move()], risk=tool_risk)
    assert code(svc.call(wreq(tainted=True))) == "approval_required" and eng.calls == []
    assert svc.call(wreq(idempotency_key=KEY2))["status"] == "ok"  # the same move runs clean


def test_tainted_human_move_on_ledger_entity_refused(tmp_path):
    svc, eng, _ = wf(tmp_path, [move()], effects={"ledger": True, "tax": False, "external_send": False})
    assert code(svc.call(wreq(tainted=True))) == "approval_required" and eng.calls == []


@pytest.mark.parametrize("patch", [
    {"guards": [{"field": "total_amount", "op": "lt", "value": 50000}]}, {"guards": None}, {"guards": "x"},
    {"kind": "approve"}, {"kind": "reject"}, {"kind": None}, {"kind": "Advance"}, {"approval_step": True},
    {"approval_step": None}, {"risk_class": "R3"}, {"risk_class": "R4"}, {"risk_class": "R9"}, {"risk_class": None},
    {"approval": None}, {"approval": {"required": True}}, {"approval": {"rules": ["big"]}},
    {"approval": {"conditional": True}}, {"declared_kind": "approve"}, {"declared_kind": "reject"},
    {"risk_class": ["R1"]}, {"risk_class": {"R1": 1}}, {"from": None}, {"from": ""},
    {"id": "reject_request", "kind": "cancel"}, {"id": "approve_cancellation", "kind": "cancel"},
    {"id": "decline_order", "kind": "cancel"}, {"id": "sign_off_and_close", "kind": "advance"},
    {"id": "confirmCancel", "kind": "cancel"},
    # #882 item 26: third-person and -ing forms decide an approval too
    {"id": "approves_po"}, {"id": "approving"}, {"id": "authorises_payment"}, {"id": "authorizing_payment"},
    {"id": "accepts_quote"}, {"id": "confirms_order"}, {"id": "confirming_order"}, {"id": "releases_hold"},
    {"id": "rejects_claim"}, {"id": "rejecting"}, {"id": "declines_order"}, {"id": "denies_claim"},
    {"id": "denying"}, {"id": "signs_off"}, {"id": "signsOff"}, {"id": "signing_off"},
    {"id": "approvals_complete"},  # #882 fix 4: the -s form of approval
])
def test_move_refusals(tmp_path, patch):
    m = move(**{k: v for k, v in patch.items() if k != "approval"})
    if "approval" in patch:
        m["approval"] = None if patch["approval"] is None else {**m["approval"], **patch["approval"]}
    svc, eng, _ = wf(tmp_path, [m], risk="R4")
    assert code(svc.call(wreq(m["id"]))) == "approval_required" and eng.calls == []


@pytest.mark.parametrize("tid", ["advance_approved", "reopen_rejected", "close_confirmed"])
def test_past_tense_names_the_state_not_a_decision(tmp_path, tid):
    # the stated limit of the name rule: a past-tense word names the state the move leaves
    svc, eng, _ = wf(tmp_path, [move(tid)])
    assert svc.call(wreq(tid))["status"] == "ok"


@pytest.mark.parametrize("tid", ["cancel_approved", "cancel_po_ordered", "cancel"])
@pytest.mark.parametrize("agent", [False, True])
def test_cancel_after_approval_refused_until_approval_store(tmp_path, tid, agent):
    # #882 M3, Eldon 2026-12-20: a cancel out of an approved or ordered state needs approval; no store yet, so refused
    svc, eng, auth = wf(tmp_path, [move(tid, kind="cancel", risk_class="R2", from_state_kind="normal", to="cancelled")])
    assert code(svc.call(wreq(tid, agent_class=agent))) == "approval_required" and eng.calls == []
    assert ("call", "u1") in auth.seen  # the authorizer still decides before the refusal is disclosed


@pytest.mark.parametrize("tid,kind", [("cancel_draft", "cancel_draft"), ("deliver", "advance")])
def test_other_moves_still_run_next_to_a_refused_cancel(tmp_path, tid, kind):
    # the generator gives cancel_draft only to a move out of the initial state
    first = "initial" if kind == "cancel_draft" else "normal"
    svc, eng, _ = wf(tmp_path, [move(tid, kind=kind, from_state_kind=first),
                                move("cancel_approved", kind="cancel", risk_class="R2")])
    assert svc.call(wreq(tid))["status"] == "ok" and len(eng.calls) == 1


@pytest.mark.parametrize("name,tid", [("sales_order.transition", "cancel_approved"),
                                      ("purchase_order.transition", "cancel_po_ordered")])
@pytest.mark.parametrize("agent", [False, True])
def test_generated_order_cancels_refused(tmp_path, name, tid, agent):
    # the real template: a clean caller holding the move's role is refused
    svc, eng = _generated(tmp_path, name)
    (m,) = [x for x in svc._tools[name]["transitions"] if x["id"] == tid]
    assert m["kind"] == "cancel" and m["risk_class"] == "R2"  # rated R2 by the generator; the call service refuses
    r = svc.call(req(tool=name, arguments={"id": "SO-1", "transition_id": tid, "expected_version": 1},
                     role_ids=tuple(m["allowed_roles"]), agent_class=agent))
    assert code(r) in (("approval_required", "permission_denied") if agent else ("approval_required",))
    assert eng.calls == []


@pytest.mark.parametrize("name,tid", [("sales_order.transition", "cancel_draft"),
                                      ("purchase_order.transition", "cancel_po_draft"),
                                      ("purchase_order.transition", "close_po")])
def test_generated_other_moves_unchanged(tmp_path, name, tid):
    svc, eng = _generated(tmp_path, name)
    r = svc.call(req(tool=name, arguments={"id": "SO-1", "transition_id": tid, "expected_version": 1}))
    assert r["status"] == "ok" and len(eng.calls) == 1


# #882 fix 2 (partner "3. A" and Eldon 2026-12-20: a cancel needs its own approval): the other cancel paths
def _cancel_verb(name="sales_order.cancel", action="cancel", risk="R2"):
    t = tool(name, risk=risk, props={})
    t["requires"] = {"permission": {"entity": "sales_order", "action": action}, "roles": ["sales_rep"],
                     "scopes_by_role": {"sales_rep": None}}
    return t


@pytest.mark.parametrize("name,action", [("sales_order.cancel", "cancel"), ("purchase_order.cancel", "cancel"),
                                         ("sales_quote.cancel", "cancel"), ("sales_order.Cancel ", "submit"),
                                         ("sales_order.withdraw", " CANCEL"), ("sales_order.cancel", None)])
@pytest.mark.parametrize("risk", ["R1", "R2"])
@pytest.mark.parametrize("agent", [False, True])
def test_cancel_verb_tool_refused_until_approval_store(tmp_path, name, action, risk, agent):
    eng, auth = Engine(), Auth()
    t = _cancel_verb(name, action, risk)
    svc = ToolCallService([t], store=DedupStore(str(tmp_path / "c")), engine=eng, authorizer=auth, audit=Audit())
    assert code(svc.call(req(tool=name, arguments={}, agent_class=agent))) == "approval_required" and eng.calls == []
    assert ("call", "u1") in auth.seen  # the authorizer decides before the refusal is disclosed


def test_cancel_verb_refusal_hidden_from_a_caller_the_authorizer_denies(tmp_path):
    eng = Engine()
    svc = ToolCallService([_cancel_verb()], store=DedupStore(str(tmp_path / "c")), engine=eng,
                          authorizer=Auth(allow=False), audit=Audit())
    assert code(svc.call(req(tool="sales_order.cancel", arguments={}))) == "permission_denied" and eng.calls == []


@pytest.mark.parametrize("name,action", [("sales_order.submit", "submit"), ("sales_order.update", "update"),
                                         ("sales_order.cancellation_note", "update")])
def test_other_verb_tools_still_run(tmp_path, name, action):
    eng = Engine()
    svc = ToolCallService([_cancel_verb(name, action, "R1")], store=DedupStore(str(tmp_path / "c")), engine=eng,
                          authorizer=Auth(), audit=Audit())
    assert svc.call(req(tool=name, arguments={}))["status"] == "ok" and len(eng.calls) == 1


def _variant_tools(edit):
    import json
    from pathlib import Path
    from toolapi import generate_tool_api
    bp = json.loads((Path(__file__).resolve().parents[4] / "services/blueprint/fixtures/trading-distribution.blueprint.json").read_text())
    edit(bp)
    res = generate_tool_api(bp)
    assert res.ok, res.errors
    return {t["name"]: t for t in res.tools}


@pytest.mark.parametrize("agent", [False, True])
def test_generated_cancel_verbs_refused_without_workflow(tmp_path, agent):
    # an order with no workflow gets `<entity>.cancel` (R2); the quote has one on the shipped fixture
    def drop(bp):
        bp["workflows"] = [w for w in bp["workflows"] if w["entity"] not in ("sales_order", "purchase_order")]
    tools = _variant_tools(drop)
    for name in ("sales_order.cancel", "purchase_order.cancel", "sales_quote.cancel"):
        t = dict(tools[name], input_schema={"type": "object", "additionalProperties": False, "properties": {}})
        eng = Engine()
        svc = ToolCallService([t], store=DedupStore(str(tmp_path / name)), engine=eng, authorizer=Auth(), audit=Audit())
        r = svc.call(req(tool=name, arguments={}, role_ids=tuple(t["requires"]["roles"]), agent_class=agent))
        assert code(r) in (("approval_required", "permission_denied") if agent else ("approval_required",)), name
        assert eng.calls == [], name


@pytest.mark.parametrize("tid,to", [("revoke_order", "done"), ("abort_order", "done"), ("terminate_order", "done"),
                                    ("close_lost", "done"), ("finish", "revoked"), ("finish", "closed_lost"),
                                    ("finish", "terminated"), ("RevokeOrder", "done"), ("lose_deal", "done"),
                                    ("revocation", "done"), ("finish", None),
                                    # #882 item 27: every form of cancel, and -s and -ing forms of the other words
                                    ("cancels_order", "stopped"), ("cancelling_order", "stopped"),
                                    ("canceling_order", "stopped"), ("order_cancellation", "stopped"),
                                    ("cancel_order", "stopped"), ("finish", "cancels"), ("finish", "cancellation"),
                                    ("finish", "cancellations"), ("finish", "cancelled"), ("revokes_order", "done"),
                                    ("aborts_order", "done"), ("terminates_order", "done"), ("loses_deal", "done"),
                                    ("mark_losing", "done"),
                                    # #882 fix 4: the one-l spelling of cancelation and the -s noun forms
                                    ("cancelation_order", "stopped"), ("order_cancelations", "stopped"),
                                    ("finish", "cancelation"), ("revocations", "done"), ("order_terminations", "done")])
@pytest.mark.parametrize("agent", [False, True])
def test_moves_that_end_a_document_refused(tmp_path, tid, to, agent):
    svc, eng, auth = wf(tmp_path, [move(tid, to=to)])
    assert code(svc.call(wreq(tid, agent_class=agent))) == "approval_required" and eng.calls == []
    assert ("call", "u1") in auth.seen


@pytest.mark.parametrize("tid,to", [("abort_draft", "aborted"), ("close_lost", "closed_lost")])
def test_ending_a_draft_still_runs(tmp_path, tid, to):
    # out of the initial state it is a draft discard, the same as cancel_draft
    svc, eng, _ = wf(tmp_path, [move(tid, to=to, from_state_kind="initial")])
    assert svc.call(wreq(tid))["status"] == "ok" and len(eng.calls) == 1


@pytest.mark.parametrize("tid", ["close_po", "deliver", "terminal_check", "closeout"])
def test_normal_completion_moves_still_run(tmp_path, tid):
    svc, eng, _ = wf(tmp_path, [move(tid, to="closed")])
    assert svc.call(wreq(tid))["status"] == "ok" and len(eng.calls) == 1


@pytest.mark.parametrize("new_id", ["revoke_order", "abort_order", "terminate_order", "close_lost"])
def test_generated_renamed_cancel_refused(tmp_path, new_id):
    # the reviewer's probe: `cancelled` renamed `revoked` and the move renamed; the generator classes it an advance (R1)
    def rename(bp):
        w = next(x for x in bp["workflows"] if x["entity"] == "sales_order")
        for s in w["states"]:
            if s["id"] == "cancelled":
                s["id"] = "revoked"
        for t in w["transitions"]:
            t["to"] = "revoked" if t["to"] == "cancelled" else t["to"]
            t["id"] = new_id if t["id"] == "cancel_approved" else t["id"]
    t = _variant_tools(rename)["sales_order.transition"]
    (m,) = [x for x in t["transitions"] if x["id"] == new_id]
    eng = Engine()
    svc = ToolCallService([t], store=DedupStore(str(tmp_path / new_id)), engine=eng, authorizer=Auth(), audit=Audit())
    r = svc.call(req(tool=t["name"], arguments={"id": "SO-1", "transition_id": new_id, "expected_version": 1},
                     role_ids=tuple(m["allowed_roles"])))
    assert code(r) == "approval_required" and eng.calls == []


@pytest.mark.parametrize("bad", [["R2"], {"R2": 1}, None, 2])
def test_malformed_tool_risk_fails_closed_with_its_code(tmp_path, bad):
    svc, eng, _ = wf(tmp_path, [move()], risk=bad)
    assert code(svc.call(wreq())) == "approval_required" and eng.calls == []
    t = tool(risk=bad)
    svc = ToolCallService([t], store=DedupStore(str(tmp_path / "p")), engine=eng, authorizer=Auth(), audit=Audit())
    assert code(svc.call(req())) == "approval_required" and eng.calls == []


def test_move_never_rates_above_its_tool(tmp_path):
    svc, eng, _ = wf(tmp_path, [move(risk_class="R2")], risk="R1")
    assert code(svc.call(wreq())) == "approval_required" and eng.calls == []


@pytest.mark.parametrize("appr", [{}, {"per_transition": False}, {"per_transition": "yes"}])
def test_tool_must_say_per_transition(tmp_path, appr):
    t = wf_tool([move()])
    t["approval"].pop("per_transition")
    t["approval"].update(appr)
    eng = Engine()
    svc = ToolCallService([t], store=DedupStore(str(tmp_path / "d")), engine=eng, authorizer=Auth(), audit=Audit())
    assert code(svc.call(wreq())) == "approval_required" and eng.calls == []


@pytest.mark.parametrize("moves,tid,expect", [
    ([move(), move()], "deliver", "approval_required"),  # duplicate id
    ([move()], "ship", "approval_required"),  # not in the move list
    ([move(), "x"], "deliver", "approval_required"),  # malformed entry
    ("deliver", "deliver", "approval_required"),
])
def test_move_lookup_fails_closed(tmp_path, moves, tid, expect):
    svc, eng, _ = wf(tmp_path, moves)
    assert code(svc.call(wreq(tid))) == expect and eng.calls == []


def test_missing_transition_id_is_invalid(tmp_path):
    svc, eng, _ = wf(tmp_path, [move()])
    r = svc.call(req(tool="sales_order.transition", arguments={"id": "SO-1", "expected_version": 1}))
    assert code(r) == "invalid_arguments" and r["error"]["details"]["fields"] == ["/transition_id"] and eng.calls == []


@pytest.mark.parametrize("allowed", [["owner_x"], [], None, "sales_rep", [1]])
def test_move_roles_outside_tool_roles_denied(tmp_path, allowed):
    svc, eng, auth = wf(tmp_path, [move(allowed_roles=allowed)])
    assert code(svc.call(wreq())) == "permission_denied" and eng.calls == []
    seen = [x[1] for x in auth.seen if x[0] == "tool"]
    assert len(seen) == 1 and len(seen[0]["transitions"]) == 1  # a move that cannot be narrowed: the whole tool is asked


@pytest.mark.parametrize("requires", [None, {}, {"roles": "owner"}, {"roles": [None]}])
def test_tool_without_role_list_denied(tmp_path, requires):
    svc, eng, auth = wf(tmp_path, [move()], requires=requires)
    assert code(svc.call(wreq())) == "permission_denied" and eng.calls == []


@pytest.mark.parametrize("sbr", ["owner", ["owner"], 5, None])
def test_scope_map_that_cannot_be_filtered_denied(tmp_path, sbr):
    t = wf_tool([move()])
    t["requires"]["scopes_by_role"] = sbr
    eng = Engine()
    svc = ToolCallService([t], store=DedupStore(str(tmp_path / "s")), engine=eng, authorizer=Auth(), audit=Audit())
    assert code(svc.call(wreq())) == "permission_denied" and eng.calls == []


def test_per_transition_tool_without_moves_refused(tmp_path):
    t = tool(props={"transition_id": {"type": "string"}})
    t["approval"]["per_transition"] = True
    eng = Engine()
    svc = ToolCallService([t], store=DedupStore(str(tmp_path / "p")), engine=eng, authorizer=Auth(), audit=Audit())
    assert code(svc.call(req(arguments={"transition_id": "x"}))) == "approval_required" and eng.calls == []


@pytest.mark.parametrize("patch", [{"guards": [{"field": "total_amount", "op": "lt", "value": 1}]}, {"kind": "approve"},
                                   {"approval_step": True}, {"declared_kind": "reject"}])
def test_move_refusal_disclosed_only_after_the_authorizer(tmp_path, patch):
    # contract section 4: roles before approval. A caller the authorizer denies learns nothing about the move's class.
    svc, eng, auth = wf(tmp_path, [move(**patch)])
    auth.allow = False
    assert code(svc.call(wreq())) == "permission_denied" and eng.calls == []
    seen = [x[1] for x in auth.seen if x[0] == "tool"][0]
    assert [m["id"] for m in seen["transitions"]] == ["deliver"] and seen["requires"]["roles"] == ["sales_rep"]
    auth.allow = True
    assert code(svc.call(wreq(idempotency_key=KEY2))) == "approval_required" and eng.calls == []


class RoleAuth(Auth):
    """A role-checking authorizer (the real one is `authorize.py`): the caller's roles must meet the narrowed `requires.roles`."""

    def authorize_call(self, req, tool):
        self.seen.append(("roles", tuple(tool["requires"]["roles"])))
        return set(req.role_ids) & set(tool["requires"]["roles"]) and granted(tool)


def test_role_checking_authorizer_keeps_move_roles(tmp_path):
    t = wf_tool([move(), move("ship", kind="advance", risk_class="R2", allowed_roles=["owner"])])
    eng, auth = Engine(), RoleAuth()
    svc = ToolCallService([t], store=DedupStore(str(tmp_path / "r")), engine=eng, authorizer=auth, audit=Audit())
    assert code(svc.call(wreq("ship", role_ids=("sales_rep",)))) == "permission_denied" and eng.calls == []
    assert auth.seen[-1] == ("roles", ("owner",))  # the tool's union holds sales_rep, the narrowed move does not
    assert svc.call(wreq("ship", role_ids=("owner",), idempotency_key=KEY2))["status"] == "ok"
    assert svc.call(wreq(role_ids=("sales_rep",), idempotency_key="01JQK000030000000000000000"))["status"] == "ok"


def test_authorizer_still_decides_after_narrowing(tmp_path):
    svc, eng, auth = wf(tmp_path, [move()])
    auth.allow = False
    assert code(svc.call(wreq())) == "permission_denied" and eng.calls == []


def test_agent_moves_stay_gated(tmp_path):
    svc, eng, _ = wf(tmp_path, [move(), move("ship", agent_creatable=False)])
    assert code(svc.call(wreq(agent_class=True))) == "approval_required"  # tool-level agent_required is true
    assert code(svc.call(wreq("ship", agent_class=True, idempotency_key=KEY2))) == "permission_denied"
    t = wf_tool([move()])
    t["approval"]["agent_required"] = False
    svc = ToolCallService([t], store=DedupStore(str(tmp_path / "a")), engine=eng, authorizer=Auth(), audit=Audit())
    assert svc.call(wreq(agent_class=True))["status"] == "ok"  # both flags false: an untainted R1 agent move may run
    assert code(svc.call(wreq(agent_class=True, tainted=True, idempotency_key=KEY2))) == "approval_required"


def test_agent_move_refused_when_the_tool_is_not_agent_creatable(tmp_path):
    t = wf_tool([move()], agent_creatable=False)  # the move says true, the tool says false: the tool wins
    t["approval"]["agent_required"] = False
    eng = Engine()
    svc = ToolCallService([t], store=DedupStore(str(tmp_path / "a")), engine=eng, authorizer=Auth(), audit=Audit())
    assert code(svc.call(wreq(agent_class=True))) == "permission_denied" and eng.calls == []


def test_audit_names_the_move_and_its_risk_class(tmp_path):
    audit, eng = Audit(), Engine()
    t = wf_tool([move(), move("ship", kind="advance", risk_class="R2")])
    svc = ToolCallService([t], store=DedupStore(str(tmp_path / "m")), engine=eng, authorizer=Auth(), audit=audit)
    assert svc.call(wreq())["status"] == "ok" and svc.call(wreq("ship", idempotency_key=KEY2))["status"] == "ok"
    done = [r for r in audit.records if r["status"] == "ok"]
    assert [(r["transition_id"], r["risk_class"]) for r in done] == [("deliver", "R1"), ("ship", "R2")]
    started = [r for r in audit.records if r["status"] == "started"]
    assert [(r["transition_id"], r["risk_class"]) for r in started] == [("deliver", "R1"), ("ship", "R2")]
    assert code(svc.call(wreq("nope", idempotency_key="01JQK000030000000000000000"))) == "invalid_arguments"
    # no match: no caller text in the audit, and the tool's class (#882 L2)
    assert audit.records[-1]["transition_id"] is None and audit.records[-1]["risk_class"] == "R2"
    raw = "Fahad 0501234567 salary 9000"
    assert code(svc.call(wreq(raw, idempotency_key="01JQK000040000000000000000"))) == "invalid_arguments"
    assert all(raw not in str(r) for r in audit.records)


def test_split_r4_tool_refused(tmp_path):
    svc, eng, _ = wf(tmp_path, [move("cancel_invoice", kind="cancel", risk_class="R4", agent_creatable=False)], risk="R4",
                     agent_creatable=False)
    assert code(svc.call(wreq("cancel_invoice"))) == "approval_required" and eng.calls == []


def _generated(tmp_path, name):
    import json
    from pathlib import Path
    from toolapi import generate_tool_api
    bp = json.loads((Path(__file__).resolve().parents[4] / "services/blueprint/fixtures/trading-distribution.blueprint.json").read_text())
    t = {x["name"]: x for x in generate_tool_api(bp).tools}[name]
    if "transitions" not in t:  # only the gate is under test; transition tools keep their real schema
        t = dict(t, input_schema={"type": "object", "additionalProperties": False, "properties": {}})
    eng = Engine()
    return ToolCallService([t], store=DedupStore(str(tmp_path / name)), engine=eng, authorizer=Auth(), audit=Audit()), eng


@pytest.mark.parametrize("name,agent,tainted,expect", [
    ("payment.create", True, False, "approval_required"),
    ("sales_invoice.create", True, False, "approval_required"),
    ("credit_note.submit", True, False, "approval_required"),
    ("credit_note.submit", False, False, "approval_required"),
    ("sales_invoice.transition", True, False, "approval_required"),  # Q-104: R3 once its R4 moves are split out
    ("sales_invoice.transition", False, False, "approval_required"),
    ("sales_invoice.transition_cancel_invoice", True, False, "permission_denied"),  # R4: no agent may ask (#882 L4)
    ("sales_invoice.transition_cancel_invoice", False, False, "approval_required"),
    ("sales_invoice.create", False, True, "approval_required"),
    ("payment.create", False, True, "approval_required"),
])
def test_generated_tools_are_gated(tmp_path, name, agent, tainted, expect):
    svc, eng = _generated(tmp_path, name)
    moves = [m["id"] for m in svc._tools[name].get("transitions", [])] or [None]
    for tid in moves:  # every move of a ledger entity stays gated
        args = {"id": "SI-1", "transition_id": tid, "expected_version": 1} if tid else {}
        r = svc.call(req(tool=name, arguments=args, agent_class=agent, tainted=tainted))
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
        assert all(len(str(v)) <= 300 for k, v in r.items() if k != "claimed_role_ids")
        assert len(r.get("claimed_role_ids", [])) <= 50 and all(len(x) <= 70 for x in r.get("claimed_role_ids", []))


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

# #882 item 33 (option C): a move out of a state where an approval is decided is itself an approval decision
@pytest.mark.parametrize("tid,to", [("finish", "approved"), ("process", "ordered"), ("move_on", "draft")])
@pytest.mark.parametrize("decider", [{"kind": "approve"}, {"kind": "reject"}, {"declared_kind": "approve"},
                                     {"declared_kind": "reject"}, {"approval_step": True}, {"approval_step": None},
                                     {"id": "accepts_quote"}])  # #882 fix 4: deciding by its word only
@pytest.mark.parametrize("agent", [False, True])
def test_neutral_move_out_of_an_approval_state_refused(tmp_path, tid, to, decider, agent):
    sibling = move(decider.get("id", "approve_po"),
                   **{"from": "pending_approval", "to": "approved", **{k: v for k, v in decider.items() if k != "id"}})
    svc, eng, auth = wf(tmp_path, [move(tid, **{"from": "pending_approval", "to": to}), sibling])
    assert code(svc.call(wreq(tid, agent_class=agent))) == "approval_required" and eng.calls == []
    assert ("call", "u1") in auth.seen  # the authorizer still decides before the refusal is disclosed


@pytest.mark.parametrize("frm", [None, ["pending_approval"], 3])
def test_decider_with_unreadable_from_refuses_every_move(tmp_path, frm):
    svc, eng, _ = wf(tmp_path, [move("finish", **{"from": "approved", "to": "closed"}),
                                move("approve_po", kind="approve", **{"from": frm, "to": "approved"})])
    assert code(svc.call(wreq("finish"))) == "approval_required" and eng.calls == []


def test_neutral_move_out_of_another_state_still_runs(tmp_path):
    sibling = move("approve_po", kind="approve", **{"from": "pending_approval", "to": "approved"})
    svc, eng, _ = wf(tmp_path, [move("finish", **{"from": "approved", "to": "closed"}), sibling])
    assert svc.call(wreq("finish"))["status"] == "ok" and len(eng.calls) == 1


# ---- #882 review at b13a8551: draft discard (M1), word forms (L1), declared kind (L2), agent eligibility first (L4) ----
def draft(tid, **kw):
    return move(tid, **{"from": "draft", "from_state_kind": "initial", **kw})


def discard(tid="cancel_draft", **kw):
    return draft(tid, **{"kind": "cancel_draft", "to": "cancelled", **kw})


@pytest.mark.parametrize("decider", [{"kind": "approve"}, {"approval_step": True}, {"declared_kind": "approve"},
                                     {"id": "confirm_small"}, {"id": "release"}, {"id": "request_approval"}])
@pytest.mark.parametrize("to", ["cancelled", "canceled", "discarded", "deleted"])
def test_draft_discard_runs_next_to_a_decider(tmp_path, decider, to):
    svc, eng, _ = wf(tmp_path, [discard(to=to), draft(decider.get("id", "submit_small"), **{"to": "approved", **decider})])
    assert svc.call(wreq("cancel_draft"))["status"] == "ok" and len(eng.calls) == 1


@pytest.mark.parametrize("patch", [
    {"kind": "advance"}, {"kind": "reversal"}, {"from_state_kind": "normal"}, {"from_state_kind": None},
    {"id": "discard_it", "from_state_kind": "normal", "to": "discarded"}, {"to": "approved"},
    {"to": "returned"}, {"to": None}, {"to": ["cancelled"]}, {"to": {"cancelled": 1}}, {"to": ""},
    *({"to": x} for x in ("cancel_approved", "cancel_rejected", "cancellation_refused", "uncancelled", "non_cancellable",
                          "irrevocable", "cancelled_approved", "not_cancelled", "cancelled2", "Cancelled", " cancelled",
                          "cancelled\n", "undeleted", "not_discarded", "closed_lost", "revoked")),
    *({"id": x} for x in ("process_request", "close_request", "complete", "keep_order", "uncancel", "cancelling",
                          "cancel2", "cancellable", "undelete", "cancelorder")), {"to_state_kind": "normal"}, {"to_state_kind": None},
    {"declared_kind": "reject"}, {"approval_step": True}, {"guards": [{"field": "x", "op": "lt", "value": 1}]},
    {"id": "reject_draft"}, {"approval": {"required": True}}, {"risk_class": "R3"}])
def test_only_a_plain_draft_discard_skips_the_decider_rule(tmp_path, patch):
    m = discard(**{k: v for k, v in patch.items() if k != "approval"})
    m["approval"].update(patch.get("approval", {}))
    svc, eng, _ = wf(tmp_path, [m, draft("submit_small", approval_step=True, to="approved")], risk="R4")
    assert code(svc.call(wreq(m["id"]))) == "approval_required" and eng.calls == []


def test_draft_discard_refused_when_a_decider_has_no_readable_from(tmp_path):
    svc, eng, _ = wf(tmp_path, [discard(), draft("submit_small", kind="approve", **{"from": None})])
    assert code(svc.call(wreq("cancel_draft"))) == "approval_required" and eng.calls == []


@pytest.mark.parametrize("tid", ["cancel_draft", "cancel_po_draft", "cancel_invoice_draft", "cancel_request", "cancelDraft",
                                 "discard_draft", "delete", "withdraw_request"])
def test_draft_discard_with_a_withdraw_word_runs_next_to_a_decider(tmp_path, tid):
    svc, eng, _ = wf(tmp_path, [discard(tid), draft("submit_small", approval_step=True, to="approved")])
    assert svc.call(wreq(tid))["status"] == "ok" and len(eng.calls) == 1


@pytest.mark.parametrize("tid,to,runs", [
    ("process_request", "cancel_approved", False), ("keep_order", "cancel_rejected", False),
    ("cancel_draft", "cancel_approved", False), ("process_request", "cancelled", False),
    ("close_request", "discarded", False), ("complete", "cancelled", False),
    ("cancel_request", "cancelled", True), ("discard_request", "discarded", True)])
def test_generated_draft_discard_needs_an_ending_state_and_a_withdraw_word(tmp_path, tid, to, runs):
    # the independent review's probe: the real generator classes every one of these as a cancel_draft at R1
    def change(bp):
        w = next(x for x in bp["workflows"] if x["entity"] == "sales_order")
        (small,) = [x for x in w["transitions"] if x["id"] == "submit_small"]
        small["approval"] = copy.deepcopy(next(x["approval"] for v in bp["workflows"] for x in v["transitions"] if x.get("approval")))
        (drop,) = [x for x in w["transitions"] if x["id"] == "cancel_draft"]
        state = copy.deepcopy(next(x for x in w["states"] if x["id"] == "cancelled"))
        if to != "cancelled":
            w["states"].append({**state, "id": to})
        drop.update(id=tid, to=to)
    t = _variant_tools(change)["sales_order.transition"]
    (m,) = [x for x in t["transitions"] if x["id"] == tid]
    assert (m["kind"], m["risk_class"], m["to_state_kind"]) == ("cancel_draft", "R1", "final")
    eng = Engine()
    svc = ToolCallService([t], store=DedupStore(str(tmp_path / "d")), engine=eng, authorizer=Auth(), audit=Audit())
    r = svc.call(req(tool=t["name"], arguments={"id": "SO-1", "transition_id": tid, "expected_version": 1}))
    assert (r["status"] == "ok" and len(eng.calls) == 1) if runs else (code(r) == "approval_required" and eng.calls == [])


def test_every_shipped_draft_discard_is_recognised():
    from toolapi.transition_call import discards_draft
    found = [(e, discards_draft(e)) for name in SETS for t in gen(name).values() for e in t.get("transitions") or []
             if e["kind"] == "cancel_draft"]
    assert {e["id"] for e, _ in found} == {"cancel_draft", "cancel_po_draft", "cancel_invoice_draft"}
    assert all(ok for _, ok in found)


def test_generated_withdraw_named_discard_stays_refused_for_its_risk(tmp_path):
    # `withdraw` is also a money word: the generator rates the move R3, so the risk gate refuses it with no decider near
    def change(bp):
        w = next(x for x in bp["workflows"] if x["entity"] == "sales_order")
        next(x for x in w["transitions"] if x["id"] == "cancel_draft")["id"] = "withdraw_request"
    t = _variant_tools(change)["sales_order.transition"]
    assert [x["risk_class"] for x in t["transitions"] if x["id"] == "withdraw_request"] == ["R3"]
    eng = Engine()
    svc = ToolCallService([t], store=DedupStore(str(tmp_path / "d")), engine=eng, authorizer=Auth(), audit=Audit())
    r = svc.call(req(tool=t["name"], arguments={"id": "SO-1", "transition_id": "withdraw_request", "expected_version": 1}))
    assert code(r) == "approval_required" and eng.calls == []


@pytest.mark.parametrize("edit", ["approval", "rename"])
def test_generated_draft_discard_runs_next_to_an_approval_move(tmp_path, edit):
    # the reviewer's probe: `submit_small` gets an approval block, or is renamed `confirm_small`
    def change(bp):
        w = next(x for x in bp["workflows"] if x["entity"] == "sales_order")
        (small,) = [x for x in w["transitions"] if x["id"] == "submit_small"]
        if edit == "rename":
            small["id"] = "confirm_small"
        else:
            small["approval"] = copy.deepcopy(next(x["approval"] for v in bp["workflows"] for x in v["transitions"] if x.get("approval")))
    t = _variant_tools(change)["sales_order.transition"]
    for tid, want in (("cancel_draft", None), ("confirm_small" if edit == "rename" else "submit_small", "approval_required")):
        eng = Engine()
        svc = ToolCallService([t], store=DedupStore(str(tmp_path / tid)), engine=eng, authorizer=Auth(), audit=Audit())
        r = svc.call(req(tool=t["name"], arguments={"id": "SO-1", "transition_id": tid, "expected_version": 1}))
        assert (r["status"] == "ok" and len(eng.calls) == 1) if want is None else (code(r) == want and eng.calls == [])


@pytest.mark.parametrize("tid,to", [
    ("cancel2", "stopped"), ("revoke2", "stopped"), ("cancelorder", "stopped"), ("record_loss", "stopped"),
    ("record_losses", "stopped"), ("finish", "loss"), ("finish", "loss2"), ("rescind", "stopped"), ("annul", "stopped"),
    ("finish", "rescinded"), ("finish", "annulled"), ("finish", "closedlost"), ("abortorder", "stopped"),
    ("terminateorder", "stopped"),
    ("approve2", "done"), ("approveorder", "done"), ("process_rejection", "done"), ("give_authorization", "done"),
    ("give_authorisation", "done"), ("record_acceptance", "done"), ("signsoff", "done"), ("sign_offs", "done"),
    ("signoffs", "done"), ("sign_off2", "done"), ("approvedraft", "done"), ("releasedelivery", "done"),
    ("record_denial", "done"), ("disapprove", "done")])
def test_more_ending_and_deciding_forms_refused(tmp_path, tid, to):
    svc, eng, auth = wf(tmp_path, [move(tid, to=to)])
    assert code(svc.call(wreq(tid))) == "approval_required" and eng.calls == []
    assert ("call", "u1") in auth.seen


@pytest.mark.parametrize("tid", ["close_po", "closes", "finish_annual_count", "complete_determination", "advance_approved2",
                                 "reopen_denied", "assign_approver", "assign_signal", "send_glossary", "authority_check"])
def test_words_that_only_look_alike_still_run(tmp_path, tid):
    svc, eng, _ = wf(tmp_path, [move(tid, to="closed")])
    assert svc.call(wreq(tid))["status"] == "ok" and len(eng.calls) == 1


@pytest.mark.parametrize("bad", ["Approve", " approve", ["approve"], {"approve": 1}, "", False, 0, "cancel_draft", "x"])
def test_unknown_declared_kind_refused_and_marks_its_state(tmp_path, bad):
    svc, eng, _ = wf(tmp_path, [move(declared_kind=bad)])
    assert code(svc.call(wreq())) == "approval_required" and eng.calls == []
    svc, eng, _ = wf(tmp_path, [move(), move("ship", declared_kind=bad)])
    assert code(svc.call(wreq(idempotency_key=KEY2))) == "approval_required" and eng.calls == []


@pytest.mark.parametrize("bad", ["Approve", ["approve"], None, "x"])
def test_unknown_kind_of_a_sibling_marks_its_state(tmp_path, bad):
    svc, eng, _ = wf(tmp_path, [move(), move("ship", kind=bad)])
    assert code(svc.call(wreq())) == "approval_required" and eng.calls == []


@pytest.mark.parametrize("declared", [None, "advance", "reversal"])
def test_known_declared_kinds_still_run(tmp_path, declared):
    svc, eng, _ = wf(tmp_path, [move(declared_kind=declared)])
    assert svc.call(wreq())["status"] == "ok" and len(eng.calls) == 1


@pytest.mark.parametrize("name,tid", [("sales_invoice.transition_cancel_invoice", "cancel_invoice"), ("sales_invoice.cancel", None)])
def test_agent_forbidden_call_is_denied_before_the_approval_refusal(tmp_path, name, tid):
    tools = {**gen("minimal"), **gen("distribution")}
    t = tools[name]
    assert t["agent_creatable"] is False
    args = {"id": "SI-1", "transition_id": tid, "expected_version": 1} if tid else {}
    if not tid:
        t = dict(t, input_schema={"type": "object", "additionalProperties": False, "properties": {}})
    for agent, want in ((True, "permission_denied"), (False, "approval_required")):
        eng = Engine()
        svc = ToolCallService([t], store=DedupStore(str(tmp_path / str(agent))), engine=eng, authorizer=Auth(), audit=Audit())
        assert code(svc.call(req(tool=name, arguments=args, agent_class=agent))) == want and eng.calls == []


def test_agent_forbidden_move_is_denied_before_the_approval_refusal(tmp_path):
    svc, eng, _ = wf(tmp_path, [move("cancel_approved", kind="cancel", agent_creatable=False)])
    assert code(svc.call(wreq("cancel_approved", agent_class=True))) == "permission_denied"
    assert code(svc.call(wreq("cancel_approved", idempotency_key=KEY2))) == "approval_required" and eng.calls == []


def test_transition_tool_not_narrowed_stays_gated(tmp_path, monkeypatch):
    # #882 item 24: the gate counts a transition tool as narrowed only when narrowing returned a move
    import toolapi.calls as calls
    monkeypatch.setattr(calls, "narrow_transition", lambda tool, arguments: (None, None))
    svc, eng, _ = wf(tmp_path, [move()], risk="R1")
    assert code(svc.call(wreq())) == "approval_required" and eng.calls == []


ROOT = Path(__file__).resolve().parents[4]
SETS = {"distribution": ROOT / "services/blueprint/fixtures/trading-distribution.blueprint.json",
        "minimal": ROOT / "contracts/examples/blueprint-trading-minimal.json"}
RANK = {"R0": 0, "R1": 1, "R2": 2, "R3": 3, "R4": 4}
DECIDING = re.compile(r"(^|_)(approv(e|es|ing)|approvals?|authori[sz](e|es|ing|ations?)|accept(s|ing|ance)?|confirm(s|ing|ations?)?"
                      r"|releas(e|es|ing)|sign(s|ing)?_?offs?|reject(s|ing|ions?)?|declin(e|es|ing)|den(y|ies|ying|ials?))(_|$)")
ENDING = re.compile(r"(^|_)(cancel\w*|revok\w*|revocations?|abort\w*|terminat\w*|rescind\w*|annul\w*|lost|loss(es)?|los(e|es|ing))(_|$)")


def expected_allow(t, agent, tainted, tid=None):
    """Independent statement of the rule (not the code's _gate). A transition call is judged on its own move: no guard,
    an advance, reversal or cancel_draft (a cancel after approval waits for the approval store, #882 M3) that is no
    approval step, not declared or named as an approve or reject, not named or headed to revoke, abort, terminate or
    lost (any form, cancel included) out of a non-initial state, and no move out of a state an approve, reject or
    approval-step move of the same tool leaves (#882 item 33) unless it discards a draft (#882 M1); a cancel verb tool never runs (#882 fix 2);
    its own risk and approval, and the stricter agent flags of tool and move. Taint is judged on the riskier of the move
    and its tool (Q-919 interim)."""
    risk = RANK.get(t.get("risk_class"), 4)
    taint_risk = risk
    appr, eff = t["approval"], t["effects"]
    creatable = t.get("agent_creatable") is True
    if "transitions" in t:
        (m,) = [x for x in t["transitions"] if x["id"] == tid]
        if (appr.get("per_transition") is not True or m["guards"] or m["approval_step"]
                or m["kind"] not in ("advance", "reversal", "cancel_draft")
                or m["declared_kind"] in ("approve", "reject") or DECIDING.search(tid.lower())
                or (m["from_state_kind"] != "initial" and ENDING.search(f"{tid}_{m['to']}".lower()))
                or (not (m["kind"] == "cancel_draft" and m["from_state_kind"] == "initial" and m["to_state_kind"] == "final"
                         and m["to"] in ("cancelled", "canceled", "discarded", "deleted")
                         and re.search(r"(^|_)(cancel|discard|delete|withdraw)(_|$)", tid)) and any(
                    x["from"] == m["from"] and (x["kind"] in ("approve", "reject") or x["approval_step"]
                                                or x["declared_kind"] in ("approve", "reject")
                                                or DECIDING.search(x["id"].lower())) for x in t["transitions"]))):
            return False
        risk, creatable = RANK[m["risk_class"]], creatable and m["agent_creatable"] is True
        taint_risk = max(risk, taint_risk)
        appr = dict(m["approval"], agent_required=appr["agent_required"] or m["approval"]["agent_required"])
    elif t["name"].endswith(".cancel") or t["requires"]["permission"]["action"] == "cancel":
        return False  # a cancel verb needs a person's approval (#882 fix 2)
    effect = any(v is not False for v in eff.values()) or t["name"].endswith(".export")  # export is egress (Q-900)
    if agent and not creatable:
        return False
    if risk >= 3 or t["name"] == "approval.decide":
        return False
    if appr["required"] is not False or appr["conditional"] is not False or appr["rules"] != []:
        return False
    if agent and (risk >= 2 or appr["agent_required"] is not False or (tainted and taint_risk >= 1)):
        return False
    if tainted and (effect or taint_risk >= 2):
        return False
    return True


def sweep_cases():
    out = []
    for label, path in SETS.items():
        for t in generate_tool_api(json.loads(path.read_text(encoding="utf-8"))).tools:
            for tid in [x["id"] for x in t.get("transitions", [])] or [None]:
                for agent in (False, True):
                    for tainted in (False, True):
                        out.append(pytest.param(label, t["name"], tid, agent, tainted, id=f"{label}-{t['name']}{'-' + tid if tid else ''}-{'agent' if agent else 'human'}-{'tainted' if tainted else 'clean'}"))
    return out


_GEN = {}


def gen(label):
    if label not in _GEN:
        _GEN[label] = {t["name"]: t for t in generate_tool_api(json.loads(SETS[label].read_text(encoding="utf-8"))).tools}
    return _GEN[label]


@pytest.mark.parametrize("label,name,tid,agent,tainted", sweep_cases())
def test_sweep_every_generated_tool_and_caller_class(tmp_path, label, name, tid, agent, tainted):
    t = gen(label)[name]
    args = {"id": "SO-1", "transition_id": tid, "expected_version": 1} if tid else {}
    if not tid:  # only the gate is under test; transition tools keep their real schema
        t = dict(t, input_schema={"type": "object", "additionalProperties": False, "properties": {}})
    eng = Engine()
    svc = ToolCallService([t], store=DedupStore(str(tmp_path / "d")), engine=eng, authorizer=Auth(), audit=Audit())
    r = svc.call(req(tool=name, arguments=args, agent_class=agent, tainted=tainted))
    if expected_allow(t, agent, tainted, tid):
        assert r["status"] == "ok" and len(eng.calls) == 1
        if tid:  # the engine gets exactly the one move, with the tool's roles narrowed to the move's
            (m,) = [x for x in t["transitions"] if x["id"] == tid]
            assert [x["id"] for x in eng.tools[0]["transitions"]] == [tid]
            assert eng.tools[0]["requires"]["roles"] == sorted(set(t["requires"]["roles"]) & set(m["allowed_roles"]))
    else:
        assert code(r) in ("approval_required", "permission_denied") and eng.calls == []


def test_sweep_count_floors():
    for label in SETS:
        tools = gen(label).values()
        reads = [t for t in tools if t["kind"] == "read"]
        assert reads and all(expected_allow(t, a, x) for t in reads for a in (False, True) for x in (False, True))
        assert any(expected_allow(t, False, False) and t["kind"] != "read" for t in tools)  # a human write can run
        assert any(expected_allow(t, False, False, m["id"]) for t in tools for m in t.get("transitions", []))  # and a move


@pytest.mark.parametrize("label", list(SETS))
def test_guarded_deciding_and_high_risk_moves_refused_on_real_calls(tmp_path, label):
    """Runs the service, not the rule statement: every guarded, approve or reject, approval-step or R3 and R4 move of the
    generated sets is refused for a clean human, and at least one such move exists of each sort checked."""
    hit = {"guard": 0, "decide": 0, "risk": 0}
    for i, t in enumerate(gen(label).values()):
        for m in t.get("transitions", []):
            sorts = {"guard": bool(m["guards"]), "risk": m["risk_class"] in ("R3", "R4"),
                     "decide": m["kind"] in ("approve", "reject") or m["approval_step"]}
            if not any(sorts.values()):
                continue
            for k, v in sorts.items():
                hit[k] += v
            eng = Engine()
            svc = ToolCallService([t], store=DedupStore(str(tmp_path / f"{i}-{m['id']}")), engine=eng, authorizer=Auth(),
                                  audit=Audit())
            r = svc.call(req(tool=t["name"], arguments={"id": "SO-1", "transition_id": m["id"], "expected_version": 1}))
            assert code(r) == "approval_required" and eng.calls == [], (t["name"], m["id"])
    assert all(hit.values()), hit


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
            return granted(tool)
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
