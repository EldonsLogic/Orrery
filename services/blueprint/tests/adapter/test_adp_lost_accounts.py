"""ADP-C-089 (since 0.5.0, engine-adapter.md 5.9): a `full` sync switches off an account that is on the site and missing from the
adapter's own record, and the adapter's own log says so. Asked only of an adapter that lists artifact schema 0.5.0."""
import json

import pytest

from adapter import testkit as t
from conftest import optional
from test_adp_members_events import A, B, C, member, sync

NAME = "Noura Example"
pytestmark = pytest.mark.usefixtures("module_steps")


def lose(h, *refs, tenant=None):
    """The record of the adapter loses these members. Their accounts stay on the site as they are."""
    assert "0.5.0" in h.call("capabilities", t.ctx("platform"), {})["result"]["artifactSchemaVersions"], "not asked of this adapter"
    for ref in refs:
        optional(h.lose_member, ref, tenant)


def lost_two(h):
    """A, B and C can act, and the record has lost B and C."""
    t.site_at_rev1(h)
    assert sync(h, [member(A), {**member(B), "displayName": NAME}, member(C)])["ok"]
    lose(h, B, C)
    assert h.action_probe(B)["allowed"] and h.action_probe(C)["allowed"], "a lost account can still act"
    assert optional(h.lost_accounts) == []


def test_adp_c_089_a_full_sync_switches_off_what_the_record_had_lost(h):
    lost_two(h)
    key = t.key()
    resp = sync(h, [member(A)], version=2, key=key)
    assert resp["result"] == {"syncVersion": 2, "created": 0, "updated": 0, "disabled": 0, "unchanged": 1}, "the counts fit the list"
    assert h.action_probe(A)["allowed"]
    for ref in (B, C):
        assert not h.action_probe(ref)["allowed"] and h.auth_probe(ref)["exists"], "switched off, never removed"
    lines = h.lost_accounts()
    assert len(lines) == 1 and set(lines[0]) == {"auditId", "tenant", "site", "accounts"}
    assert lines[0]["auditId"] == resp["auditId"] and lines[0]["tenant"] == "t_alpha" and lines[0]["site"] and lines[0]["accounts"] == 2
    said = json.dumps([lines, resp, h.audit_log(), h.events()], ensure_ascii=False)
    assert NAME not in said and B not in said and C not in said

    # neither a replay nor the next full call says it again
    assert sync(h, [member(A)], version=2, key=key)["replayed"] is True
    assert sync(h, [member(A)], version=3)["ok"]
    assert h.lost_accounts() == lines


def test_adp_c_089_a_delta_leaves_such_an_account_alone(h):
    lost_two(h)
    assert sync(h, [member(A, status="disabled")], mode="delta", version=2)["ok"]
    assert h.action_probe(B)["allowed"] and h.action_probe(C)["allowed"] and h.lost_accounts() == []


@pytest.mark.parametrize("mode", ["delta", "full"])
def test_adp_c_089_a_listed_one_is_in_the_record_again(h, mode):
    lost_two(h)
    out = sync(h, [member(A), member(B), member(C, status="disabled")], mode=mode, version=2)["result"]
    assert out == {"syncVersion": 2, "created": 2, "updated": 0, "disabled": 0, "unchanged": 1}
    assert h.action_probe(B)["allowed"] and not h.action_probe(C)["allowed"] and h.lost_accounts() == []
    # from now on it is a member like any other: a full call without it counts it
    assert sync(h, [member(A)], version=3)["result"]["disabled"] == 1
    assert not h.action_probe(B)["allowed"] and h.lost_accounts() == []


@pytest.mark.parametrize("members, version, code", [
    ([member(A)], 1, "stale_sync_version"), ([member(A, ["ghost_role"])], 2, "unknown_role"), ([member(A), member(A)], 2, "invalid_request")])
def test_adp_c_089_a_refused_call_switches_nothing_off(h, members, version, code):
    lost_two(h)
    assert t.code_of(sync(h, members, version=version)) == code
    assert h.action_probe(B)["allowed"] and h.lost_accounts() == []


def test_adp_c_089_an_account_that_was_off_already_is_not_counted(h):
    t.site_at_rev1(h)
    assert sync(h, [member(A), member(B, status="disabled"), member(C)])["ok"]
    lose(h, B, C)
    assert sync(h, [member(A)], version=2)["ok"]
    assert [line["accounts"] for line in h.lost_accounts()] == [1]


def test_adp_c_089_each_company_has_its_own(h):
    lost_two(h)
    t.site_at_rev1(h, "t_beta")
    assert sync(h, [member(B)], tenant="t_beta")["ok"]
    lose(h, B, tenant="t_beta")
    assert sync(h, [member(A)], version=2)["ok"]
    assert h.action_probe(B, "t_beta")["allowed"] and h.lost_accounts("t_beta") == []
    assert sync(h, [], version=2, tenant="t_beta")["ok"]
    assert not h.action_probe(B, "t_beta")["allowed"]
    (alpha,), (beta,) = h.lost_accounts(), h.lost_accounts("t_beta")
    assert beta["tenant"] == "t_beta" and beta["accounts"] == 1 and alpha["site"] != beta["site"]
