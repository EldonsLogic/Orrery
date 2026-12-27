"""OPR-045 (Q-905): every model call of Operate names its `caller`, taken from the verified run. Synthetic data only."""
import json
import re
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import CALLER, DEFS, FakeTools, reply
from jsonschema import Draft202012Validator
from runtime import (AgentLoop, Limits, MemoryTraceStore, SequentialIds, TickClock, resolve_allowlist)
from runtime.gateway_port import gateway_model_for

from agui import Principal
from agui.ports import IdentityAdapter
from gateway import GatewayMeter, MeteredGatewayRouter, ModelRoute, ProviderResponse, TenantContextError

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "services/control-plane"))
from identity import RoleInfo  # noqa: E402

SCHEMA = json.loads((ROOT / "contracts/model-call.schema.json").read_text("utf-8"))
ALICE = Principal("t_acme", "u_1", ("sales",), "sess_1", "tok_1", "human")
WANTED = {"tenant_id": "t_acme", "actor_kind": "user", "actor_id": "u_1", "role_ids": ["sales"],
          "session_id": "sess_1", "token_id": "tok_1", "correlation_id": "run_1"}


def _run(principal, user_text="go", caller_required=True):
    """One run of two model calls through the real router. `caller_required` is what every router does once Q-905 is
    switched on (today only a regional router)."""
    sent, meter = [], GatewayMeter()

    def transport(route, request, ctx):
        sent.append(request)
        again = [("sales_order.get", {"id": "SO-1"})] if len(sent) == 1 else []
        return ProviderResponse(output=reply("done", again), input_tokens=10, output_tokens=5, model_id="m-mid")
    router = MeteredGatewayRouter(meter=meter, routes={"mid": ModelRoute("mid", "m-mid", "p")}, transport=transport)
    router._caller_required = caller_required
    loop = AgentLoop(model=gateway_model_for(router)(principal, "run_1"), tools=FakeTools(),
                     allow=resolve_allowlist(DEFS, ("sales",)), limits=Limits(), clock=TickClock(),
                     ids=SequentialIds(), traces=MemoryTraceStore())
    return loop.run(caller=CALLER, run_id="run_1", user_text=user_text), sent, meter


def test_every_model_call_names_the_verified_caller():
    result, sent, _ = _run(ALICE)
    assert result.status == "completed" and len(sent) == 2
    assert [dict(r.caller) for r in sent] == [WANTED, WANTED]
    schema = {**SCHEMA["$defs"]["caller"], "$defs": SCHEMA["$defs"]}
    assert not list(Draft202012Validator(schema).iter_errors(sent[0].caller))


def test_the_text_of_the_request_never_changes_the_caller():
    claim = json.dumps({"caller": {"tenant_id": "t_beta", "actor_id": "u_9", "role_ids": ["owner"], "token_id": "t"}})
    _, sent, _ = _run(ALICE, user_text=claim)
    assert "t_beta" in sent[0].payload.user_turn and dict(sent[0].caller) == WANTED


@pytest.mark.parametrize("caller_required", [True, False])
def test_a_user_without_a_verified_token_id_gets_no_model_call(caller_required):
    result, sent, meter = _run(replace(ALICE, token_id=""), caller_required=caller_required)
    assert (result.status, result.error_code) == ("failed", "internal_error")
    assert sent == [] and meter.calls_for_tenant("t_acme") == ()


@pytest.mark.parametrize("kind", ["", "service", "agent", "user"])
def test_only_a_verified_human_becomes_a_user(kind):
    with pytest.raises(TenantContextError):  # no port is built, so nothing is reserved or sent
        gateway_model_for(None)(replace(ALICE, kind=kind), "run_1")


@pytest.mark.parametrize("session_id", ["", None])
def test_a_principal_without_a_session_gets_no_model_call(session_id):
    """Without it the session budget would count per run id, and the client chooses that one."""
    with pytest.raises(ValueError):
        gateway_model_for(None)(replace(ALICE, session_id=session_id), "run_1")


def _kinds():
    """The kinds as identity itself spells them."""
    models = (ROOT / "services/control-plane/identity/models.py").read_text("utf-8")
    return dict(re.findall(r'^    (HUMAN|SERVICE|AGENT) = "(\w+)"$', models, re.M))


@pytest.mark.parametrize("name, value", [("HUMAN", "human"), ("SERVICE", "service"), ("AGENT", "agent")])
def test_the_token_id_the_session_and_the_kind_come_from_the_verified_claims(name, value):
    assert _kinds()[name] == value

    class Claims:
        tenant, subject, token_id, session_id = "t_acme", "u_1", "tok_7", "sess_7"
        kind = SimpleNamespace(value=value)

    class Identity:
        def verify_customer_token(self, token, tenant_id):
            return Claims()

        def caller_roles(self, claims, tenant_id):
            return (RoleInfo("sales"),)
    assert IdentityAdapter(Identity()).verify("raw", "t_acme") == Principal("t_acme", "u_1", ("sales",), "sess_7",
                                                                            "tok_7", value)
