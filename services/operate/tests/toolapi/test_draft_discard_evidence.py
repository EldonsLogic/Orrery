"""OPR-028 (Q-107, partner decision 2026-12-06): a draft discard that can post is R3 by default; it is R1 only where
the L0 registry carries reviewed evidence that discarding a draft of that entity posts nothing to the ledger or stock."""
import pytest

import toolapi.classify as C
from toolapi import check_tool_api, generate_tool_api
from toolapi import policy as P
from toolapi.result import hash_tools

L0 = "l0:platform-policy-test"
EVIDENCE = {"posts_nothing": True, "basis": "review:opr-028-sales-invoice-draft"}


def codes(res):
    return {e.code for e in res.errors}


def discard(defs, tool="sales_invoice.transition", tid="cancel_invoice_draft"):
    t = next(t for t in defs["tools"] if t["name"] == tool)
    return next(x for x in t["transitions"] if x["id"] == tid)


def reg_with(evidence, **extra):
    return {"source": L0, "draft_discard_evidence": evidence, **extra}


# ---- the rule ------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("cls", ["stock", "ledger"])
def test_posting_class_draft_discard_is_r3_without_evidence(cls):
    assert P.RISK[cls]["cancel_draft"] == "R3"
    assert C.transition_risk(cls, "cancel_draft", True, "cancel", "cancelled") == "R3"


@pytest.mark.parametrize("cls", ["stock", "ledger"])
def test_evidence_makes_a_pure_discard_r1(cls):
    assert C.transition_risk(cls, "cancel_draft", True, "cancel", "cancelled", discard_evidence=True) == "R1"


def test_plain_with_registry_ledger_flag_is_r3_without_evidence_r1_with():
    assert C.transition_risk("plain", "cancel_draft", True, "cancel", "cancelled") == "R3"
    assert C.transition_risk("plain", "cancel_draft", True, "cancel", "cancelled", discard_evidence=True) == "R1"


def test_plain_without_ledger_effect_stays_r1():
    assert C.transition_risk("plain", "cancel_draft", False, "cancel", "cancelled") == "R1"


@pytest.mark.parametrize("cls", ["stock", "ledger"])
@pytest.mark.parametrize("tid,to", [("refund", "refunded"), ("pay", "cancelled"), ("write_off", "cancelled")])
def test_evidence_never_rescues_a_named_posting_or_reversal(cls, tid, to):
    assert C.transition_risk(cls, "cancel_draft", True, tid, to, discard_evidence=True) == "R4"


@pytest.mark.parametrize("kind", ["advance", "approve", "reject", "cancel", "reversal"])
def test_evidence_does_not_touch_other_kinds(kind):
    for cls in ("stock", "ledger"):
        assert C.transition_risk(cls, kind, True, "go", "open", discard_evidence=True) == \
            C.transition_risk(cls, kind, True, "go", "open")


# ---- generator and checker -----------------------------------------------------------------------------------------
def test_default_set_rates_invoice_draft_discard_r3_and_checks_clean(bp):
    d = generate_tool_api(bp).definition_set()
    x = discard(d)
    assert x["kind"] == "cancel_draft" and x["risk_class"] == "R3"
    assert x["approval"]["agent_required"] is True
    assert check_tool_api(d) == []


def test_registry_evidence_gives_r1_and_checks_clean_with_same_registry(bp):
    reg = reg_with({"sales_invoice": dict(EVIDENCE)})
    res = generate_tool_api(bp, reg)
    assert res.ok, res.errors
    d = res.definition_set()
    assert discard(d)["risk_class"] == "R1"
    assert discard(d)["approval"]["agent_required"] is True  # effects (ledger, tax) still gate agent calls
    assert check_tool_api(d, reg) == []
    assert "TAPI-REGISTRY-003" in {i.code for i in check_tool_api(d)}  # evidence stripped at check time


def test_evidence_for_one_entity_does_not_cover_another(bp):
    reg = reg_with({"purchase_invoice": dict(EVIDENCE)})
    d = generate_tool_api(bp, reg).definition_set()
    assert discard(d)["risk_class"] == "R3"


def test_checker_refuses_a_stored_r1_discard_without_evidence(bp):
    d = generate_tool_api(bp).definition_set()
    discard(d)["risk_class"] = "R1"
    d["contentHash"] = hash_tools(d["tools"])
    assert "TAPI-RISK-003" in {i.code for i in check_tool_api(d)}


def test_checker_refuses_a_stored_r3_discard_built_with_evidence_relabelled(bp):
    reg = reg_with({"sales_invoice": dict(EVIDENCE)})
    d = generate_tool_api(bp, reg).definition_set()
    discard(d)["risk_class"] = "R3"
    d["contentHash"] = hash_tools(d["tools"])
    assert "TAPI-RISK-003" in {i.code for i in check_tool_api(d, reg)}


def test_plain_entity_with_registry_ledger_flag_end_to_end(bp):
    """The partner-decision case through generator and checker: plain sales_order, registry ledger flag true."""
    reg = {"source": L0, "entity_effects": {"sales_order": {"ledger": True}}}
    d = generate_tool_api(bp, reg).definition_set()
    x = discard(d, "sales_order.transition", "cancel_draft")
    assert x["kind"] == "cancel_draft" and x["risk_class"] == "R3"
    assert check_tool_api(d, reg) == []
    x["risk_class"] = "R1"
    d["contentHash"] = hash_tools(d["tools"])
    assert "TAPI-RISK-003" in {i.code for i in check_tool_api(d, reg)}

    reg_ev = dict(reg, draft_discard_evidence={"sales_order": dict(EVIDENCE)})
    d = generate_tool_api(bp, reg_ev).definition_set()
    assert discard(d, "sales_order.transition", "cancel_draft")["risk_class"] == "R1"
    assert check_tool_api(d, reg_ev) == []


def test_plain_entity_without_ledger_effect_keeps_r1_end_to_end(bp):
    d = generate_tool_api(bp).definition_set()
    assert discard(d, "sales_order.transition", "cancel_draft")["risk_class"] == "R1"
    assert check_tool_api(d) == []


# ---- the evidence field fails closed -------------------------------------------------------------------------------
@pytest.mark.parametrize("evidence", [
    True, [], "yes",
    {"sales_invoice": True},
    {"sales_invoice": {"posts_nothing": True}},                                   # no basis
    {"sales_invoice": {"posts_nothing": "true", "basis": "review:x"}},           # not a boolean
    {"sales_invoice": {"posts_nothing": False, "basis": "review:x"}},            # states nothing
    {"sales_invoice": {"posts_nothing": True, "basis": ""}},
    {"sales_invoice": {"posts_nothing": True, "basis": "Review X!"}},             # not a reference
    {"sales_invoice": {"posts_nothing": True, "basis": "review:x", "extra": 1}},  # unknown key
    {"": {"posts_nothing": True, "basis": "review:x"}},
    {"sales_invoice": {"posts_nothing": True, "basis": "review:x\n"}},            # #634 item 1: trailing newline
    {"Sales_Invoice": {"posts_nothing": True, "basis": "review:x"}},              # #634 item 7: not an entity id
    {" sales_invoice": {"posts_nothing": True, "basis": "review:x"}},
    {"sales_invoice\n": {"posts_nothing": True, "basis": "review:x"}},
])
def test_malformed_evidence_refuses_the_set(bp, evidence):
    res = generate_tool_api(bp, reg_with(evidence))
    assert "TAPI-REGISTRY-001" in codes(res) and res.tools == []


def test_evidence_needs_a_registry_source(bp):
    res = generate_tool_api(bp, {"draft_discard_evidence": {"sales_invoice": dict(EVIDENCE)}})
    assert "TAPI-REGISTRY-001" in codes(res) and res.tools == []


@pytest.mark.parametrize("source", ["l0:x\n", "\nl0:x", "l0:x ", "l0:x\r\n"])
def test_source_with_newline_or_space_refuses_and_evidence_is_not_honoured(bp, source):
    """#634 item 2: the registry can now lower, so its source must match exactly, not up to a trailing newline."""
    res = generate_tool_api(bp, {"source": source, "draft_discard_evidence": {"sales_invoice": dict(EVIDENCE)}})
    assert "TAPI-REGISTRY-001" in codes(res) and res.tools == []


@pytest.mark.parametrize("section", ["entity_classes", "entity_effects"])
@pytest.mark.parametrize("bad", [[], 0, None, "", False])
def test_malformed_section_refuses_and_evidence_is_not_honoured(bp, section, bad):
    """#634 item 3: only a missing section reads as empty; anything else that is not a mapping refuses the set."""
    res = generate_tool_api(bp, reg_with({"sales_invoice": dict(EVIDENCE)}, **{section: bad}))
    assert "TAPI-REGISTRY-001" in codes(res) and res.tools == []


def test_evidence_is_recorded_in_the_registry_hash(bp):
    a = generate_tool_api(bp, reg_with({"sales_invoice": dict(EVIDENCE)})).definition_set()["registry"]
    b = generate_tool_api(bp, reg_with({"sales_invoice": dict(EVIDENCE, basis="review:other")})).definition_set()["registry"]
    assert a["sha256"] != b["sha256"]
