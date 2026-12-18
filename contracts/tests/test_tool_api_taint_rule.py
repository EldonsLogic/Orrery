"""OPR-021 (ADR-0132, Q-900): Tool API 0.6.0 sections 4.1 and 10 state the taint rule that `toolapi/calls.py` enforces.

A tainted human call runs only on R0 and R1 tools with no ledger, tax, external-send or export effect; it is refused
on effect and export tools, at R2 to R4 and on `approval.decide`. A tainted agent-class call at R1 or above is refused.
Run: python3 -m pytest contracts/tests -q
"""
import re
import sys
from pathlib import Path

import pytest

C = Path(__file__).resolve().parent.parent
ROOT = C.parent
DOC = (C / "tool-api.md").read_text(encoding="utf-8")
sys.path.insert(0, str(ROOT / "services/operate"))

from toolapi.calls import CallRequest, _gate  # noqa: E402


def _section(start, end):
    i, j = DOC.index(start), DOC.index(end)
    return DOC[i:j]


S41 = _section("### 4.1 Request fields", "## 5. Approval-required flag")
S10 = _section("## 10. Safety rules for tool inputs", "## 11. Generator risk rules")


def test_version_and_adr():
    assert re.search(r"^Version: 0\.6\.0$", DOC, re.M)
    assert "ADR-0132" in S41 and "Q-900" in S41
    assert (ROOT / "docs/decisions/ADR-0132-tainted-human-calls-by-risk-class.md").is_file()


def test_old_conflicting_wording_is_gone():
    assert "For a human caller `tainted` is ignored" not in DOC
    assert "a tainted call at R1 or above always requires a recorded approval" not in S10


def test_contract_text_names_every_refusal_and_the_carve_out():
    assert "`tainted` defaults to `true` for every caller" in S41 and "exactly `false`" in S41
    human = next(line for line in S41.splitlines() if line.strip().startswith("- A `tainted` human call"))
    for term in ("`ledger`", "`tax`", "`external_send`", "export tool", "R2, R3 or R4", "`approval.decide`",
                 "action is `export`", "`.export`", "`effects.export`", "only on R0 and R1", "section 4.5"):
        assert term in human, term
    assert "any `tainted` agent-class call at R1 or above" in S41
    assert "a tainted `approval.decide` is refused outright for every caller, and no recorded approval lifts that" in S41
    assert "a tainted `approval.decide` is refused outright" in S10
    assert "For an agent-class caller only the runtime's signed run context lowers it" in S41
    assert "section 4.1" in S10 and "every agent-class call at R1 or above" in S10 and "export" in S10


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
]


@pytest.mark.parametrize("t", ALLOWED_HUMAN_TAINTED, ids=lambda t: t["risk_class"])
def test_human_taint_ignored_only_on_r0_r1_without_effect(t):
    assert _gate(_req(False, True), t) is False
    assert _gate(_req(False, False), t) is False


@pytest.mark.parametrize("t", REFUSED_HUMAN_TAINTED,
                         ids=["ledger", "tax", "external_send", "effects_export", "name_export", "action_export",
                              "R2", "R3", "R4", "approval_decide"])
def test_human_tainted_refused_on_effect_export_r2_up_and_decide(t):
    assert _gate(_req(False, True), t) is True


def test_human_clean_r2_without_effect_is_not_refused_by_taint_rule():
    assert _gate(_req(False, False), _tool("R2")) is False  # the R2 refusal above is the taint rule, nothing else


def test_agent_tainted_r1_refused_and_clean_r1_runs():
    assert _gate(_req(True, True), _tool("R1")) is True
    assert _gate(_req(True, False), _tool("R1")) is False


def test_request_default_is_tainted_for_every_caller():
    assert CallRequest(tool="x", arguments={}, idempotency_key=None, tenant_id="t", user_id="u").tainted is True
