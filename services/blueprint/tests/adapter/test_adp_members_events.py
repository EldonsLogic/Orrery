"""ADP-C-061 to ADP-C-070: members, events, health, determinism."""
import json
import re

import pytest

from adapter import testkit as t
from adapter.harness import FakeHarness
from conftest import CheckedHarness, event_types, optional, states_member_rules

A, B, C = "m_aaaaaaaa", "m_bbbbbbbb", "m_cccccccc"


def member(ref, roles=("owner",), status="active"):
    return {"memberRef": ref, "status": status, "roleIds": list(roles)}


def sync(h, members, mode="full", version=1, key=None, tenant="t_alpha"):
    return h.call("sync_members", t.ctx(tenant, who={"kind": "system", "id": "assignments"}),
                  {"idempotencyKey": key or t.key(), "mode": mode, "syncVersion": version, "members": members})


def test_adp_c_061_full_sync(h):
    t.site_at_rev1(h)
    first = sync(h, [member(A), member(B, ["owner", "accountant"])])["result"]
    assert first == {"syncVersion": 1, "created": 2, "updated": 0, "disabled": 0, "unchanged": 0}
    assert optional(h.action_probe, A)["allowed"] and h.action_probe(B)["allowed"]
    second = sync(h, [member(A), member(C, ["owner"])], version=2)["result"]
    assert second == {"syncVersion": 2, "created": 1, "updated": 0, "disabled": 1, "unchanged": 1}
    assert not h.action_probe(B)["allowed"] and h.action_probe(C)["allowed"] and h.action_probe(A)["allowed"]


def test_adp_c_062_delta_touches_only_listed(h):
    t.site_at_rev1(h)
    sync(h, [member(A), member(B)])
    out = sync(h, [member(B, status="disabled")], mode="delta", version=2)["result"]
    assert out["disabled"] == 1 and out["created"] == 0 and out["unchanged"] == 0
    assert h.action_probe(A)["allowed"] and not h.action_probe(B)["allowed"]


def test_adp_c_063_stale_version_and_replay(h):
    t.site_at_rev1(h)
    key = t.key()
    first = sync(h, [member(A)], version=5, key=key)
    for version in (5, 4):
        resp = sync(h, [member(A), member(B)], version=version)
        assert t.code_of(resp) == "stale_sync_version"
    assert not optional(h.action_probe, B)["allowed"]
    again = sync(h, [member(A)], version=5, key=key)
    assert again["replayed"] is True and again["result"] == first["result"]


def test_adp_c_064_unknown_role_changes_nothing(h):
    t.site_at_rev1(h)
    sync(h, [member(A)])
    resp = sync(h, [member(A), member(B, ["owner", "ghost_role"])], version=2)
    assert t.code_of(resp) == "unknown_role"
    assert not optional(h.action_probe, B)["allowed"] and h.action_probe(A)["allowed"]
    assert sync(h, [member(A)], version=2)["ok"], "the refused version number was not consumed"


def test_adp_c_064_inactive_role_and_role_in_use(h):
    t.site_at_rev1(h)
    sync(h, [member(A, ["accountant"])])
    disable = t.variant([t.role_step("role.disable", "accountant")])
    plan = t.plan(h, disable)["result"]
    assert plan["steps"][0]["reasonCode"] == "subject_in_use" and plan["verdict"] == "rejected"
    sync(h, [member(A, ["owner"])], version=2)  # accountant no longer used
    plan = t.plan(h, disable)["result"]
    assert plan["verdict"] == "needs_gate_approval"
    assert t.apply_artifact(h, disable)["result"]["status"] == "applied"
    assert t.code_of(sync(h, [member(A, ["accountant"])], version=3)) == "unknown_role"


def _ranges(h, entities=("customer", "customer"), **scopes):
    """Give each of two roles a range and a read right on one entity only, in one applied change."""
    second = {**t.blueprint()["locations"][-1], "id": "second_warehouse"}
    steps = [t.make_step("location.upsert", "/locations/second_warehouse", "location", "second_warehouse", {"definition": second})]
    for (role, scope), entity in zip(scopes.items(), entities):
        step = t.role_step("role.upsert", role)
        step["params"]["definition"].update(scope=scope, permissions=[{"entity": entity, "actions": ["read"]}])
        steps.append(step)
    assert t.apply_artifact(h, t.variant(steps))["result"]["status"] == "applied"


WH, OTHER = ({"type": "warehouse", "values": [v]} for v in ("main_warehouse", "second_warehouse"))
BOTH, TURNED = ({"type": "warehouse", "values": v} for v in (["main_warehouse", "second_warehouse"], ["second_warehouse", "main_warehouse"]))
COMPANY, OWN = {"type": "company"}, {"type": "own_records"}


def shared(one="sales_rep", other="accountant"):
    """The entities on which both roles of the fixture have a permission."""
    has = {r["id"]: {p["entity"] for p in r["permissions"]} for r in t.blueprint()["roles"]}
    return sorted(has[one] & has[other])


@pytest.mark.usefixtures("member_rules")
def test_adp_c_082_two_ranges_on_one_entity_change_no_member(h):
    t.site_at_rev1(h)
    sync(h, [member(A)])
    mixed = member(B, ["sales_rep", "accountant"])  # own records and the whole company, both on customer
    key = t.key()
    resp = sync(h, [member(A, ["accountant"]), member(C), mixed], version=2, key=key)
    assert t.code_of(resp) == "scope_conflict"
    assert resp["error"]["retryable"] is False and resp["error"].get("stage", "validate") == "validate"
    assert resp["error"]["details"] == {"fields": ["/members/roleIds"], "conflicts": [{"memberRef": B, "entities": shared()}]}
    assert not optional(h.action_probe, B)["allowed"] and not h.action_probe(C)["allowed"], "nobody was changed"
    out = sync(h, [member(A), member(C)], version=2, key=key)  # and neither the version number nor the key was used up
    assert out["ok"] and not out["replayed"] and out["result"]["unchanged"] == 1
    # a removal or a pause is never blocked, and one role alone never conflicts
    assert sync(h, [{**mixed, "status": "disabled"}, member(A, []), member(C, ["sales_rep"])], version=3)["ok"]
    assert t.code_of(sync(h, [mixed], mode="delta", version=4)) == "scope_conflict"


@pytest.mark.parametrize("one,other", [(COMPANY, COMPANY), (OWN, OWN), (WH, WH), (BOTH, TURNED)])
def test_adp_c_082_the_same_range_on_both_roles_passes(h, one, other):
    t.site_at_rev1(h)
    _ranges(h, sales_rep=one, accountant=other)
    assert sync(h, [member(B, ["sales_rep", "accountant"])])["ok"]


@pytest.mark.usefixtures("member_rules")
@pytest.mark.parametrize("one,other", [(OWN, COMPANY), (WH, COMPANY), (WH, OWN), (WH, OTHER), (WH, BOTH)])
def test_adp_c_082_two_different_ranges_are_refused(h, one, other):
    t.site_at_rev1(h)
    _ranges(h, sales_rep=one, accountant=other)
    assert t.code_of(sync(h, [member(B, ["sales_rep", "accountant"])])) == "scope_conflict"


MIXED = ["sales_rep", "accountant"]


@pytest.mark.usefixtures("member_rules")
@pytest.mark.parametrize("mode,members", [("delta", [member(A, status="disabled"), member(B, MIXED)]), ("full", [member(B, MIXED)])])
def test_adp_c_082_a_removal_in_the_same_call_waits_with_it_and_goes_through_in_a_call_of_its_own(h, mode, members):
    """5.9: a call is all or nothing. How a removal gets through when the refusal stays is open (Q-1036)."""
    t.site_at_rev1(h)
    sync(h, [member(A), member(B, ["accountant"])])
    assert t.code_of(sync(h, members, mode=mode, version=2)) == "scope_conflict"
    assert optional(h.action_probe, A)["allowed"], "A was removed although the call was refused"
    assert sync(h, [member(A, status="disabled")], mode="delta", version=2)["result"]["disabled"] == 1
    assert not h.action_probe(A)["allowed"]
    # a later call that is refused does not undo it
    assert t.code_of(sync(h, members, mode=mode, version=3)) == "scope_conflict"
    assert not h.action_probe(A)["allowed"] and h.action_probe(B)["allowed"]
    # and with the named member as before, the rest of it goes through
    assert sync(h, [member(B, ["accountant"]), member(C)], version=3)["ok"] and h.action_probe(C)["allowed"]


@pytest.mark.usefixtures("member_rules")
def test_adp_c_082_an_apply_can_create_the_conflict_and_the_member_is_held_until_it_is_solved(h):
    t.site_at_rev1(h)
    two = ["accountant", "owner"]  # both for the whole company
    assert sync(h, [member(A), member(B, two)])["ok"]
    _ranges(h, accountant=OWN)  # applied: neither plan nor apply judges the members
    refusal = sync(h, [member(B, two)], version=2)  # A is removed in the same call
    assert t.code_of(refusal) == "scope_conflict" and optional(h.action_probe, A)["allowed"]
    named = refusal["error"]["details"]["conflicts"]
    assert named == [{"memberRef": B, "entities": ["customer"]}]
    # a call that names no role for B passes: A goes, and B has no right
    first = [member(A, status="disabled"), *(member(c["memberRef"], []) for c in named)]
    assert sync(h, first, mode="delta", version=2)["ok"]
    assert not h.action_probe(A)["allowed"] and not h.action_probe(B)["allowed"]
    assert sync(h, [member(B, []), member(C)], version=3)["ok"] and not h.action_probe(B)["allowed"]
    assert sync(h, [member(B, ["owner"]), member(C)], version=4)["ok"] and h.action_probe(B)["allowed"]  # solved


@pytest.mark.usefixtures("member_rules")
def test_adp_c_082_every_member_with_a_conflict_is_named(h):
    t.site_at_rev1(h)
    resp = sync(h, [member(C, MIXED), member(A), member(B, MIXED)])
    assert [c["memberRef"] for c in resp["error"]["details"]["conflicts"]] == [B, C]


def test_adp_c_082_different_ranges_on_entities_that_the_roles_do_not_share_pass(h):
    t.site_at_rev1(h)
    _ranges(h, entities=("customer", "sales_order"), sales_rep=OWN, accountant=COMPANY)
    assert sync(h, [member(B, ["sales_rep", "accountant"])])["ok"]


def _one_record(*names):
    """A small mapping: these Blueprint entities stand on one engine record, every other one on its own."""
    return {"entities": [{"blueprintEntity": e["id"], "engineDocType": "Shared Record" if e["id"] in names else f"Record of {e['id']}"}
                         for e in t.blueprint()["entities"]]}


@pytest.mark.parametrize("one,entities", [
    (["customer", "sales_order"], ["customer", "sales_order"]),
    (["customer", "sales_order", "item"], ["customer", "sales_order"]),  # item: on the record, but none of the roles has it
    (["customer", "item"], None), ([], None)])
def test_adp_c_082_two_entities_on_one_engine_record_count_as_one_and_both_are_named(one, entities):
    """5.9: a person mends the role by its Blueprint entities, so the refusal has the id of each. On the test adapter only:
    no example mapping has such a pair, and a harness has no way to give one."""
    h = CheckedHarness(FakeHarness())
    t.site_at_rev1(h)
    _ranges(h, entities=("customer", "sales_order"), sales_rep=OWN, accountant=COMPANY)
    h.adapter.use_mapping(_one_record(*one))
    resp = sync(h, [member(A), member(B, MIXED)])
    if entities is None:
        assert resp["ok"]
    else:
        assert t.code_of(resp) == "scope_conflict"
        assert resp["error"]["details"] == {"fields": ["/members/roleIds"], "conflicts": [{"memberRef": B, "entities": entities}]}
        assert "Shared Record" not in json.dumps([resp, h.audit_log()])
        assert not h.action_probe(A)["allowed"] and sync(h, [member(A), member(B, ["accountant"])])["ok"]


KEEPS = member(A, ["accountant"])
TWICE = {  # what the two entries for A say
    "a removal, then active again": [member(A, status="disabled"), KEEPS],
    "no role, then a role": [member(A, []), member(A)],
    "two ranges, then one": [member(A, MIXED), KEEPS],
    "one range, then two": [KEEPS, member(A, MIXED)],
    "the same entry twice": [KEEPS, KEEPS],
    "an unknown role as well": [member(A, ["ghost_role"]), KEEPS],
}


@pytest.mark.usefixtures("member_rules")
@pytest.mark.parametrize("mode", ["delta", "full"])
@pytest.mark.parametrize("entries", TWICE.values(), ids=TWICE)
def test_adp_c_084_a_member_listed_twice_is_refused_before_anything_is_written(h, mode, entries):
    t.site_at_rev1(h)
    assert sync(h, [KEEPS, member(B)])["ok"]
    events, key = len(h.events()), t.key()
    # C is new and B is paused in the same call; the other entry stands apart from the first
    resp = sync(h, [entries[0], member(C), member(B, status="disabled"), entries[1]], mode=mode, version=2, key=key)
    assert t.code_of(resp) == "invalid_request" and resp["error"]["retryable"] is False
    assert resp["error"]["details"] == {"fields": ["/members/memberRef"]}
    assert optional(h.action_probe, A)["allowed"] and h.action_probe(B)["allowed"] and not h.action_probe(C)["allowed"]
    assert not optional(h.auth_probe, C)["exists"] and len(h.events()) == events
    # neither the version number nor the key was used up, and the roles of A are the ones from before
    out = sync(h, [KEEPS, member(B)], mode=mode, version=2, key=key)
    assert out["ok"] and not out["replayed"] and out["result"]["unchanged"] == 2


@pytest.mark.usefixtures("member_rules")
def test_adp_c_084_it_comes_before_the_version_number(h):
    t.site_at_rev1(h)
    assert sync(h, [KEEPS], version=5)["ok"]
    assert t.code_of(sync(h, [KEEPS, KEEPS], version=5)) == "invalid_request"


def test_an_adapter_that_lists_0_5_states_the_member_rules(h):
    """15.1: from then on ADP-C-082 and ADP-C-084 run on the adapter itself, whatever its harness says today."""
    listed = h.call("capabilities", t.ctx("platform"), {})["result"]["contractVersions"]
    assert states_member_rules(h.inner) or not [v for v in listed if tuple(map(int, v.split(".")[:2])) >= (0, 5)]


def test_adp_c_065_shadow_users_cannot_authenticate(h):
    t.site_at_rev1(h)
    sync(h, [member(A), member(B, status="disabled")])
    for ref in (A, B):
        probe = optional(h.auth_probe, ref)
        assert probe["canAuthenticate"] is False and probe["emailSent"] is False
    bad = {"idempotencyKey": t.key(), "mode": "full", "syncVersion": 9,
           "members": [{**member(C), "password": "x"}, {**member(C), "email": "a@example.test"}]}
    resp = h.call("sync_members", t.ctx(), bad)
    assert t.code_of(resp) == "invalid_request"  # the schema has no field for any credential


def test_adp_c_066_disabled_member_cannot_act(h):
    t.site_at_rev1(h)
    sync(h, [member(A), member(B)])
    assert optional(h.action_probe, B)["allowed"]
    sync(h, [member(B, status="disabled")], mode="delta", version=2)
    assert h.action_probe(B)["allowed"] is False and h.action_probe(A)["allowed"] is True


def test_adp_c_067_events_once_per_terminal_outcome(h):
    t.site_at_rev1(h, "t_alpha")
    t.site_at_rev1(h, "t_beta")
    start = len(h.events())
    fwd = t.sample("add-field")
    out = t.apply_artifact(h, fwd)["result"]
    ev = h.events()[start:]
    assert [e["type"] for e in ev] == ["blueprint.applied"] and out["eventIds"] == [ev[0]["eventId"]]
    assert ev[0]["data"] == {"change_id": fwd["artifactId"], "revision": 2}
    rb = t.rollback(h, fwd)["result"]
    ev = h.events()[start + 1:]
    assert [e["type"] for e in ev] == ["blueprint.rolled_back"] and rb["eventIds"] == [ev[0]["eventId"]]
    h.fault("execute", step_seq=2)
    failed = t.apply_artifact(h, t.two_fields())["result"]
    last = h.events()[-1]
    assert last["type"] == "blueprint.apply_failed" and last["data"]["error_code"] == failed["error"]["code"]
    assert failed["eventIds"] == [last["eventId"]]
    count = len(h.events())
    t.apply_artifact(h, t.sample("add-field"), "t_beta")
    assert len(h.events()) == count + 1
    for e in h.events():
        text = json.dumps(e["data"])
        assert "t_alpha" not in text and "t_beta" not in text and "tenant" not in text.lower()
        assert set(e["data"]) <= {"change_id", "revision", "error_code", "action", "resource", "reason_code"}


def test_adp_c_068_health(h):
    assert h.call("health", t.ctx("platform"), {})["result"]["status"] == "ok"
    for tenant in ("t_ghost",):
        assert t.code_of(h.call("health", t.ctx(tenant), {})) in {"site_not_ready", "tenant_not_found"}
    t.site_at_rev1(h)
    result = h.call("health", t.ctx(), {})["result"]
    assert result["status"] == "ok" and result["checks"]


def test_adp_c_069_no_fault_hooks_in_production(h):
    caps = json.dumps(h.call("capabilities", t.ctx("platform"), {})["result"]).lower()
    assert not re.search(r"\b(fault|data_probe|auth_probe|action_probe|on_lock_held|advance_time|test_hooks|inject\w*)\b", caps)
    prod = optional(h.without_test_hooks)
    with pytest.raises(Exception):
        prod.fault("execute", step_seq=1)
    assert prod.call("capabilities", t.ctx("platform"), {})["ok"]


def test_adp_c_070_one_audit_record_per_call(h):
    t.site_at_rev1(h)
    log = optional(h.audit_log)
    ids = {r["auditId"] for r in log}
    art = t.sample("add-field")
    calls = [("capabilities", t.ctx("platform"), {}), ("site_status", t.ctx(), {}), ("export_config", t.ctx(), {}),
             ("plan", t.ctx(), {"artifact": art}), ("plan", t.ctx(), {"artifact": 1}),  # a failure writes one too
             ("health", t.ctx(), {}), ("site_status", t.ctx("t_ghost"), {})]
    for op, context, inp in calls:
        before = len(h.audit_log())
        resp = h.call(op, context, inp)
        log = h.audit_log()
        assert len(log) == before + 1 and log[-1]["auditId"] == resp["auditId"]
        assert resp["auditId"] not in ids
        ids.add(resp["auditId"])
    out = t.apply_artifact(h, art)
    assert out["auditId"] in {r["auditId"] for r in h.audit_log()}
