"""SEC-026 (ADR-0047 F2): turning "MFA for all" on or off spends a single-use
step-up ticket bound to this session, the action `tenant.mfa_for_all`, the tenant
id and the digest of the new setting. A fresh sign-in alone changes nothing."""

import hashlib

import pytest

from identity import IdentityError
from identity.service import MFA_FOR_ALL_ACTION, tenant_mfa_digest


def code(fn):
    with pytest.raises(IdentityError) as exc:
        fn()
    return exc.value.code


@pytest.fixture
def s(w):
    w.enable_step_up()
    return w


def mfa_ticket(w, claims, enabled, tenant="t-a", action=MFA_FOR_ALL_ACTION):
    return w.ticket(claims, tenant, action=action, digest=tenant_mfa_digest(tenant, enabled))


def flag(w, tenant="t-a"):
    return w.repo.get_tenant(tenant).mfa_for_all


def test_action_name():
    assert MFA_FOR_ALL_ACTION == "tenant.mfa_for_all"


def test_owner_turns_mfa_for_all_on_and_off_with_bound_tickets(s):
    owner = s.claims("p-owner")
    s.idn.set_tenant_mfa_for_all(owner, "t-a", True, mfa_ticket(s, owner, True))
    assert flag(s) is True
    owner = s.claims("p-owner")  # turning it on ended the earlier session
    s.idn.set_tenant_mfa_for_all(owner, "t-a", False, mfa_ticket(s, owner, False))
    assert flag(s) is False


def test_fresh_sign_in_alone_changes_nothing(s):
    owner = s.claims("p-owner")
    for bad in (None, "", 7, "x" * 5000, "not-a-ticket"):
        assert code(lambda: s.idn.set_tenant_mfa_for_all(owner, "t-a", True, bad)) == "IDN-065"
    assert flag(s) is False


def test_no_redeemer_fails_closed(w):
    owner = w.claims("p-owner")
    assert w.idn.step_up_redeemer is None
    assert code(lambda: w.idn.set_tenant_mfa_for_all(owner, "t-a", True, "t")) == "IDN-064"
    assert flag(w) is False


@pytest.mark.parametrize("answer", [False, 0, "ok", object()])
def test_redeemer_returning_anything_but_none_fails_closed(s, answer):
    owner = s.claims("p-owner")
    s.idn.step_up_redeemer = lambda *a: answer
    assert code(lambda: s.idn.set_tenant_mfa_for_all(owner, "t-a", True, "t")) == "IDN-064"
    assert flag(s) is False


def test_redeemer_that_raises_refuses(s):
    owner = s.claims("p-owner")

    def boom(*a):
        raise RuntimeError("store down")
    s.idn.step_up_redeemer = boom
    with pytest.raises(Exception):
        s.idn.set_tenant_mfa_for_all(owner, "t-a", True, "t")
    assert flag(s) is False


def test_ticket_is_single_use(s):
    owner = s.claims("p-owner")
    t = mfa_ticket(s, owner, False)
    s.idn.set_tenant_mfa_for_all(owner, "t-a", False, t)
    assert code(lambda: s.idn.set_tenant_mfa_for_all(owner, "t-a", False, t)) == "IDN-065"


def test_ticket_to_turn_off_cannot_turn_on(s):
    owner = s.claims("p-owner")
    t = mfa_ticket(s, owner, False)
    assert code(lambda: s.idn.set_tenant_mfa_for_all(owner, "t-a", True, t)) == "IDN-065"
    assert flag(s) is False
    # the mismatch burned it: the matching call cannot use it either
    assert code(lambda: s.idn.set_tenant_mfa_for_all(owner, "t-a", False, t)) == "IDN-065"


def test_ticket_for_another_action_refused(s):
    owner = s.claims("p-owner")
    t = mfa_ticket(s, owner, True, action="support.approve")
    assert code(lambda: s.idn.set_tenant_mfa_for_all(owner, "t-a", True, t)) == "IDN-065"
    assert flag(s) is False


def test_ticket_for_another_tenant_refused(s):
    owner = s.claims("p-owner")
    t = s.ticket(owner, "t-b", action=MFA_FOR_ALL_ACTION, digest=tenant_mfa_digest("t-b", True))
    assert code(lambda: s.idn.set_tenant_mfa_for_all(owner, "t-a", True, t)) == "IDN-065"
    assert flag(s) is False


def test_ticket_from_another_session_refused(s):
    first = s.claims("p-owner")
    t = mfa_ticket(s, first, True)
    second = s.claims("p-owner")  # same person, another session
    assert code(lambda: s.idn.set_tenant_mfa_for_all(second, "t-a", True, t)) == "IDN-065"
    assert flag(s) is False


def test_role_and_type_checks_come_before_the_ticket(s):
    acct = s.claims("p-acct")  # a finance member, not the owner
    t = mfa_ticket(s, acct, True)
    assert code(lambda: s.idn.set_tenant_mfa_for_all(acct, "t-a", True, t)) == "IDN-015"
    owner = s.claims("p-owner")
    t = mfa_ticket(s, owner, True)
    assert code(lambda: s.idn.set_tenant_mfa_for_all(owner, "t-a", 1, t)) == "IDN-034"
    # neither refusal spent the owner's ticket
    s.idn.set_tenant_mfa_for_all(owner, "t-a", True, t)
    assert flag(s) is True


def test_digest_fixed_vector():
    """Clients must reproduce this: compact JSON `["tenant.mfa_for_all/v1", tenant_id,
    enabled]`, UTF-8, SHA-256 hex."""
    canonical = '["tenant.mfa_for_all/v1","t-a",true]'
    assert tenant_mfa_digest("t-a", True) == hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    assert tenant_mfa_digest("t-a", True) == (
        "9d7fe743b71b1e9ebc33c534b120a3214c511627637656de74da2fd833fb5d08")
    assert tenant_mfa_digest("t-a", True) != tenant_mfa_digest("t-a", False)


@pytest.mark.parametrize("wait, ok", [(119, True), (120, False)])
def test_ticket_expires_at_120_seconds(s, wait, ok):
    owner = s.claims("p-owner")
    t = mfa_ticket(s, owner, True)
    s.clock.advance(wait)
    if ok:
        s.idn.set_tenant_mfa_for_all(owner, "t-a", True, t)
    else:
        assert code(lambda: s.idn.set_tenant_mfa_for_all(owner, "t-a", True, t)) == "IDN-065"
    assert flag(s) is ok


def test_ticket_minted_by_another_member_refused(s):
    acct = s.claims("p-acct")  # another member of the same tenant
    t = mfa_ticket(s, acct, True)
    owner = s.claims("p-owner")
    assert code(lambda: s.idn.set_tenant_mfa_for_all(owner, "t-a", True, t)) == "IDN-065"
    assert flag(s) is False


def test_non_human_caller_refused_before_the_ticket(s):
    """Defence in depth (PR #832 review): the gate itself refuses a service token,
    whatever redeemer is wired, and never reaches the redeemer."""
    from identity import PrincipalKind, StaffIdentity, VerifiedWorkload
    s.idn.workload_issuers = frozenset({"https://workload.example.test"})
    s.repo.put_staff(StaffIdentity("svc-1", "svc-1", kind=PrincipalKind.SERVICE, workload_id="wl-1"))
    wl = VerifiedWorkload("wl-1", "https://workload.example.test", s.clock() + 300)
    svc = s.idn.verify_service_token(
        s.idn.issue_service_token("svc-1", workload=wl, auth_time=s.clock()).access_token)
    calls = []
    s.idn.step_up_redeemer = lambda *a: calls.append(a)
    assert code(lambda: s.idn.set_tenant_mfa_for_all(svc, "t-a", True, "t")) == "IDN-070"
    assert calls == [] and flag(s) is False
