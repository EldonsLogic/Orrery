"""OPR-021 (ADR-0132, Q-900): Tool API 0.6.0 sections 4.1 and 10 state the taint rule that `toolapi/calls.py` enforces.

A tainted human call runs only on R0 and R1 tools with no ledger, tax, external-send or export effect; it is refused
on effect and export tools, at R2 to R4 and on `approval.decide`. A tainted agent-class call at R1 or above is refused.
Run: python3 -m pytest contracts/tests -q
"""
import importlib
import importlib.util
import re
import sys
from pathlib import Path

import pytest

C = Path(__file__).resolve().parent.parent
ROOT = C.parent
DOC = (C / "tool-api.md").read_text(encoding="utf-8")


def _load_calls():
    """Load `services/operate/toolapi` by file path under a private package name, so the contracts session's
    `sys.path` is untouched and no other test can pick up this copy as `toolapi`."""
    pkg_dir = ROOT / "services/operate/toolapi"
    name = "_contracts_pin_toolapi"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, pkg_dir / "__init__.py",
                                                      submodule_search_locations=[str(pkg_dir)])
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
    return importlib.import_module(name + ".calls")


_calls = _load_calls()
CallRequest, _gate = _calls.CallRequest, _calls._gate


def _section(start, end):
    i, j = DOC.index(start), DOC.index(end)
    return DOC[i:j]


S41 = _section("### 4.1 Request fields", "## 5. Approval-required flag")
S10 = _section("## 10. Safety rules for tool inputs", "## 11. Generator risk rules")


def test_version_and_adr():
    assert re.search(r"^Version: 0\.10\.1$", DOC, re.M)
    assert "ADR-0132" in S41 and "Q-900" in S41
    assert (ROOT / "docs/decisions/ADR-0132-tainted-human-calls-by-risk-class.md").is_file()


def test_old_conflicting_wording_is_gone():
    assert "For a human caller `tainted` is ignored" not in DOC
    assert "a tainted call at R1 or above always requires a recorded approval" not in S10


def test_contract_text_names_every_refusal_and_the_carve_out():
    assert "`tainted` defaults to `true` for every caller" in S41 and "exactly `false`" in S41
    lines = [line.strip() for line in S41.splitlines()]

    def bullet(prefix):
        return next(line for line in lines if line.startswith(prefix))

    human = bullet("- A `tainted` human call on a tool")
    for term in ("`ledger`", "`tax`", "`external_send`", "export tool", "at R2 is refused with `approval_required`",
                 "unless a recorded approval for that exact call", "action is `export`", "`.export`",
                 "`effects.export`"):
        assert term in human, term
    assert "R3" not in human and "R4" not in human  # no recorded approval lifts a tainted human R3 or R4 call
    high = bullet("- A `tainted` human call at R3 or R4")
    assert "refused outright with `approval_required`, and no recorded approval lifts that" in high
    decide = bullet("- For every caller, a tainted `approval.decide`")
    assert "refused outright with `approval_required`, and no recorded approval lifts that" in decide
    assert "further rule 1" in decide
    carve = bullet("- Taint on a human call is ignored")
    assert "only on R0 and R1" in carve and "section 4.5" in carve
    assert "any `tainted` agent-class call at R1 or above" in S41
    assert "For an agent-class caller only the runtime's signed run context lowers it" in S41
    assert "a tainted human call at R3 or R4 and a tainted `approval.decide` are refused outright" in S10
    assert "section 4.1" in S10 and "every agent-class call at R1 or above" in S10 and "export" in S10


def test_human_false_comes_only_from_server_side_thread_state():
    assert "only from the authenticated runtime's server-side taint state for the session thread" in S41
    assert "never from a browser, client or request-body field" in S41
    assert ("The gateway honours `tainted: false` on a human call only when the request carries the chat runtime's authenticated service identity (mutual TLS or a signed service token) together with the forwarded user session; a human call without that identity, or whose service identity fails to verify, is treated as `tainted: true`.") in S41
    assert "Thread taint does not clear on a later turn" in S41 and "PI-009" in S41


def test_propose_never_parks_an_outright_refusal_and_keeps_taint():
    prop = next(line.strip() for line in S41.splitlines() if line.strip().startswith("- `propose: true` parks"))
    assert "`propose: true` never parks a call that this section refuses outright" in prop
    for term in ("a tainted human call at R3 or R4", "a tainted `approval.decide` from any caller",
                 "no pending approval is created from them",
                 "stores and shows the taint", "further rule 2"):
        assert term in prop, term


def _tool(risk="R1", **over):
    """A tool that clears every check before the taint rule, so only taint and caller class decide."""
    t = {"name": "customer.update", "kind": "write", "risk_class": risk,
         "approval": {"required": False, "conditional": False, "agent_required": False, "rules": []},
         "effects": {"ledger": False, "tax": False, "external_send": False},
         "requires": {"permission": {"entity": "customer", "action": "update"}}}
    t.update(over)
    return t


def _req(agent, tainted):
    return CallRequest(tool="x", arguments={}, idempotency_key=None, tenant_id="t", user_id="u",
                       agent_class=agent, tainted=tainted)


def _eff(k):
    return {"ledger": False, "tax": False, "external_send": False, k: True}


ALLOWED_HUMAN_TAINTED = [_tool("R0", kind="read"), _tool("R1")]
REFUSED_HUMAN_TAINTED = [
    _tool(effects=_eff("ledger")), _tool(effects=_eff("tax")), _tool(effects=_eff("external_send")),
    _tool(effects=_eff("export")),
    _tool(name="customer.export"),
    _tool(requires={"permission": {"entity": "customer", "action": "export"}}),
    _tool("R2"), _tool("R3"), _tool("R4"),
    _tool(name="approval.decide"),
    _tool(effects={"ledger": False, "tax": False, "external_send": False, "export": None}),
    _tool(effects={"ledger": False, "tax": False, "external_send": False, "export": "no"}),
    _tool(name="Customer.EXPORT"),
]


@pytest.mark.parametrize("t", ALLOWED_HUMAN_TAINTED, ids=lambda t: t["risk_class"])
def test_human_taint_ignored_only_on_r0_r1_without_effect(t):
    assert _gate(_req(False, True), t) is False
    assert _gate(_req(False, False), t) is False


@pytest.mark.parametrize("t", REFUSED_HUMAN_TAINTED,
                         ids=["ledger", "tax", "external_send", "effects_export", "name_export", "action_export",
                              "R2", "R3", "R4", "approval_decide", "export_none", "export_non_bool",
                              "name_export_mixed_case"])
def test_human_tainted_refused_on_effect_export_r2_up_and_decide(t):
    assert _gate(_req(False, True), t) is True


def test_human_clean_r2_without_effect_is_not_refused_by_taint_rule():
    assert _gate(_req(False, False), _tool("R2")) is False  # the R2 refusal above is the taint rule, nothing else


def test_agent_tainted_r1_refused_and_clean_r1_runs():
    assert _gate(_req(True, True), _tool("R1")) is True
    assert _gate(_req(True, False), _tool("R1")) is False


def test_request_default_is_tainted_for_every_caller():
    assert CallRequest(tool="x", arguments={}, idempotency_key=None, tenant_id="t", user_id="u").tainted is True


@pytest.mark.parametrize("tainted", [True, False])
def test_agent_approval_decide_refused(tainted):
    assert _gate(_req(True, tainted), _tool(name="approval.decide")) is True
