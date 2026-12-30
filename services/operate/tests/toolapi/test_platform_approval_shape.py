"""OPR-021 (ADR-0116 finding 2): the checker recomputes the platform tools' approval block and the limits, and refuses
a stored set whose other fields, the ones it cannot recompute, do not have the generator's shape."""
import copy

import pytest

from toolapi import check_tool_api, generate_tool_api
from toolapi import policy as P
from toolapi.result import SET_VERSION, hash_tools

PLATFORM = ("approval.decide", "approval.list_mine", "blueprint.propose_change", "metric.query", "report.run")


@pytest.fixture
def defs(bp):
    res = generate_tool_api(bp)
    assert res.ok, res.errors
    return copy.deepcopy(res.definition_set())


def tool(defs, name):
    return next(t for t in defs["tools"] if t["name"] == name)


def entity_tool(defs, verb):
    return next(t for t in defs["tools"] if t["entity"] is not None and t["name"].endswith(f".{verb}"))


def rechecked(defs):
    """Re-hash after tampering, so only the recompute or the shape check can catch the change."""
    defs["contentHash"] = hash_tools(defs["tools"])
    return {i.code for i in check_tool_api(defs)}


def test_generated_set_passes(defs):
    assert check_tool_api(defs) == []
    assert {t["name"] for t in defs["tools"] if t["entity"] is None} == set(PLATFORM)


# ---- platform approval block: whatever the set says is ignored; the checker's own block decides ---------------------
@pytest.mark.parametrize("name", PLATFORM)
def test_platform_approval_matches_policy(defs, name):
    assert tool(defs, name)["approval"] == P.platform_approval(name)


@pytest.mark.parametrize("name,change", [
    ("approval.decide", {"agent_required": False}),
    ("blueprint.propose_change", {"required": False}),
    ("blueprint.propose_change", {"agent_required": False}),
    ("report.run", {"self_approval": True}),
    ("metric.query", {"approver_roles": ["owner"]}),
    ("approval.list_mine", {"rule": "x", "rules": ["x"], "required": True}),
    ("approval.decide", {"extra": True}),
])
def test_tampered_platform_approval_refused(defs, name, change):
    tool(defs, name)["approval"].update(change)
    assert "TAPI-APPROVAL-003" in rechecked(defs)


@pytest.mark.parametrize("bad", [None, [], "yes", {}])
def test_platform_approval_not_a_block_refused(defs, bad):
    tool(defs, "approval.decide")["approval"] = bad
    assert "TAPI-APPROVAL-003" in rechecked(defs)


def test_unknown_platform_tool_has_no_approval_to_borrow():
    assert P.platform_approval("approval.approve_all") is None


# ---- limits and idempotency are recomputed ---------------------------------------------------------------------------
@pytest.mark.parametrize("name,change", [
    ("approval.decide", {"rate_per_minute": 100000}),
    ("report.run", {"max_rows": 10 ** 9}),
    ("metric.query", {"token_budget_class": "large"}),
    ("blueprint.propose_change", {"extra": 1}),
])
def test_tampered_platform_limits_refused(defs, name, change):
    tool(defs, name)["limits"].update(change)
    assert "TAPI-LIMITS-001" in rechecked(defs)


@pytest.mark.parametrize("verb", ["get", "list", "export", "create", "transition"])
def test_tampered_entity_limits_refused(defs, verb):
    t = entity_tool(defs, verb)
    t["limits"] = dict(t["limits"], rate_per_minute=t["limits"]["rate_per_minute"] + 1)
    assert "TAPI-LIMITS-001" in rechecked(defs)


def test_export_keeps_its_own_limits(defs):
    assert entity_tool(defs, "export")["limits"]["max_rows"] == P.LIMITS["export"]["max_rows"]


def test_read_tool_idempotency_recomputed(defs):
    tool(defs, "approval.list_mine")["idempotency"] = "optional"
    assert "TAPI-IDEM-001" in rechecked(defs)


# ---- toolApiVersion and tool keys ------------------------------------------------------------------------------------
@pytest.mark.parametrize("v", [None, "0.1.0", "9.9.9", 2])
def test_set_version_must_be_current(defs, v):
    defs["toolApiVersion"] = v
    assert "TAPI-SHAPE-003" in rechecked(defs)


def test_set_version_is_the_writers(defs):
    assert defs["toolApiVersion"] == SET_VERSION


@pytest.mark.parametrize("key", ["bypass_approval", "trusted", "caller_roles"])
def test_unknown_tool_key_refused(defs, key):
    tool(defs, "approval.decide")[key] = True
    assert "TAPI-SHAPE-004" in rechecked(defs)


@pytest.mark.parametrize("key", ["limits", "output_schema", "labels", "description", "version", "source"])
def test_missing_tool_key_refused(defs, key):
    del entity_tool(defs, "get")[key]
    assert "TAPI-SHAPE-004" in rechecked(defs)


@pytest.mark.parametrize("key", ["entity_class", "field_access", "transitions"])
def test_entity_keys_refused_on_platform_tools(defs, key):
    tool(defs, "report.run")[key] = copy.deepcopy(entity_tool(defs, "transition")[key])
    assert "TAPI-SHAPE-004" in rechecked(defs)


def test_field_access_required_on_entity_tools(defs):
    del entity_tool(defs, "list")["field_access"]
    assert "TAPI-SHAPE-004" in rechecked(defs)


def test_requires_by_value_only_where_the_generator_puts_it(defs):
    tool(defs, "approval.decide")["requires_by_value"] = copy.deepcopy(tool(defs, "report.run")["requires_by_value"])
    assert "TAPI-SHAPE-004" in rechecked(defs)


def test_unknown_transition_key_refused(defs):
    entity_tool(defs, "transition")["transitions"][0]["skip_guards"] = True
    assert "TAPI-SHAPE-004" in rechecked(defs)


@pytest.mark.parametrize("key", ["approval", "requires"])
def test_unknown_nested_key_refused(defs, key):
    entity_tool(defs, "get")[key]["bypass"] = True
    assert rechecked(defs) & {"TAPI-SHAPE-004", "TAPI-SHAPE-005"}


# ---- shape of the fields the checker cannot recompute ---------------------------------------------------------------
@pytest.mark.parametrize("bad", [
    None, [], {"hidden_by_role": {}}, {"hidden_by_role": {}, "read_only_by_role": {}, "visible": {}, "unread_by_role": {}},
    {"hidden_by_role": {"owner": "amount"}, "read_only_by_role": {}, "unread_by_role": {}},
    {"hidden_by_role": {"owner": [1]}, "read_only_by_role": {}, "unread_by_role": {}},
    {"hidden_by_role": {"owner": ["amount", "amount"]}, "read_only_by_role": {}, "unread_by_role": {}},
    {"hidden_by_role": {"owner": []}, "read_only_by_role": {}, "unread_by_role": {}},
    {"hidden_by_role": {}, "read_only_by_role": {"nobody_has_this_role": ["amount"]}, "unread_by_role": {}},
    {"hidden_by_role": {"No role id": ["amount"]}, "read_only_by_role": {}, "unread_by_role": {}},
])
def test_field_access_shape(defs, bad):
    entity_tool(defs, "get")["field_access"] = bad
    assert rechecked(defs) & {"TAPI-SHAPE-004", "TAPI-SHAPE-005"}


def test_only_get_names_the_rule_of_a_role_that_may_not_read(defs):
    rule = {"hidden_by_role": {"another_role": ["amount"]}, "read_only_by_role": {}}
    entity_tool(defs, "get")["field_access"] = {**rule, "unread_by_role": {}}
    assert not rechecked(defs) & {"TAPI-SHAPE-004", "TAPI-SHAPE-005"}
    entity_tool(defs, "list")["field_access"] = rule
    assert "TAPI-SHAPE-005" in rechecked(defs)


@pytest.mark.parametrize("bad", [None, "x", {}, {"type": "array"}, {"type": "object", "properties": []}])
def test_output_schema_shape(defs, bad):
    tool(defs, "approval.decide")["output_schema"] = bad
    assert "TAPI-SCHEMA-002" in rechecked(defs)


@pytest.mark.parametrize("field,bad", [
    ("labels", None), ("labels", {"en": 1}), ("labels", {"xx": "label"}), ("description", None), ("description", 7),
    ("version", 0), ("version", True), ("version", "1"),
])
def test_scalar_field_shape(defs, field, bad):
    entity_tool(defs, "get")[field] = bad
    assert "TAPI-SHAPE-005" in rechecked(defs)


def test_permission_names_its_own_entity_and_action(defs):
    t = entity_tool(defs, "get")
    t["requires"]["permission"] = {"entity": "some_other_entity", "action": "read"}
    assert "TAPI-SHAPE-005" in rechecked(defs)
    p = tool(defs, "approval.decide")
    p["requires"]["permission"] = {"entity": None, "action": "approval.list_mine"}
    assert "TAPI-SHAPE-005" in rechecked(defs)


def test_scopes_by_role_keys_are_the_roles(defs):
    t = entity_tool(defs, "get")
    t["requires"]["scopes_by_role"]["intruder"] = {"type": "all"}
    assert "TAPI-SHAPE-005" in rechecked(defs)


@pytest.mark.parametrize("field,bad", [("guards", "none"), ("guards", None), ("labels", {"en": 3})])
def test_transition_field_shape(defs, field, bad):
    entity_tool(defs, "transition")["transitions"][0][field] = bad
    assert "TAPI-SHAPE-005" in rechecked(defs)


# ---- requires_by_value: the per-value role map narrows who may call; it must match the tool's own enum and roles ----
def test_requires_by_value_roles_must_be_tool_roles(defs):
    t = tool(defs, "report.run")
    rid = next(iter(t["requires_by_value"]["roles"]))
    t["requires_by_value"]["roles"][rid] = t["requires_by_value"]["roles"][rid] + ["intruder"]
    assert "TAPI-ROLE-003" in rechecked(defs)


def test_requires_by_value_must_cover_every_enum_value(defs):
    t = tool(defs, "report.run")
    rid = next(iter(t["requires_by_value"]["roles"]))
    del t["requires_by_value"]["roles"][rid]
    assert "TAPI-ROLE-003" in rechecked(defs)


@pytest.mark.parametrize("bad", [None, {}, {"argument": "nope", "roles": {}}, {"argument": "report_id", "roles": []}])
def test_requires_by_value_shape(defs, bad):
    tool(defs, "report.run")["requires_by_value"] = bad
    assert "TAPI-ROLE-003" in rechecked(defs)


def test_requires_by_value_empty_role_list_refused(defs):
    t = tool(defs, "metric.query")
    rid = next(iter(t["requires_by_value"]["roles"]))
    t["requires_by_value"]["roles"][rid] = []
    assert "TAPI-ROLE-003" in rechecked(defs)


# ---- malformed values never crash the shape checks ------------------------------------------------------------------
@pytest.mark.parametrize("field", ["limits", "field_access", "requires_by_value", "labels", "output_schema", "approval"])
@pytest.mark.parametrize("bad", [None, 1, "x", [], [1, 2], {"a": {"b": None}}])
def test_malformed_values_give_issues_not_exceptions(defs, field, bad):
    tool(defs, "report.run")[field] = bad
    assert rechecked(defs)


# ---- security review (Sonnet) findings ------------------------------------------------------------------------------
@pytest.mark.parametrize("name,field,change", [
    ("approval.decide", "approval", {"agent_required": 1}),
    ("blueprint.propose_change", "approval", {"required": 1}),
    ("report.run", "approval", {"required": 0, "self_approval": 0.0}),
    ("report.run", "limits", {"rate_per_minute": 120.0}),
    ("blueprint.propose_change", "limits", {"max_rows": False}),
])
def test_json_type_aliases_refused(defs, name, field, change):
    """1 == True and 120.0 == 120 in Python; a consumer reading `is True` would see a different value."""
    tool(defs, name)[field].update(change)
    assert rechecked(defs) & {"TAPI-APPROVAL-003", "TAPI-LIMITS-001"}


@pytest.mark.parametrize("bad", [
    {"type": "everything"}, {"type": "company", "values": ["x1"]}, {"type": "branch"}, {"type": "branch", "values": [1]},
    {"type": "own_records", "extra": True}, "company", [],
])
def test_scope_value_shape(defs, bad):
    t = entity_tool(defs, "get")
    t["requires"]["scopes_by_role"][t["requires"]["roles"][0]] = bad
    assert "TAPI-SHAPE-005" in rechecked(defs)


@pytest.mark.parametrize("change", [
    {"required": False, "rules": ["x"], "rule": "x"},
    {"required": True},
    {"self_approval": True},
    {"conditional": True},
    {"approver_roles": ["owner"]},
])
def test_entity_approval_tied_to_its_rules(defs, change):
    t = next(t for t in defs["tools"] if t["entity"] is not None and not t["approval"]["rules"])
    t["approval"].update(change)
    assert "TAPI-SHAPE-005" in rechecked(defs)


def test_per_transition_must_be_true(defs):
    entity_tool(defs, "transition")["approval"]["per_transition"] = False
    assert "TAPI-SHAPE-005" in rechecked(defs)


@pytest.mark.parametrize("bad", [[1], [{"field": "amount"}], [{"field": "amount", "op": "like"}],
                                 [{"field": "Amount", "op": "eq", "value": 1}],
                                 [{"field": "amount", "op": "eq", "value": 1, "money": {}}],
                                 [{"field": "amount", "op": "in", "money": {"amount": "1", "currency": "SAR"}}],
                                 [{"field": "amount", "op": "eq", "skip": True}]])
def test_guard_shape(defs, bad):
    entity_tool(defs, "transition")["transitions"][0]["guards"] = bad
    assert "TAPI-SHAPE-005" in rechecked(defs)
