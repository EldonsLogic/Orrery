"""SEC-026 (ADR-0047 F2): a support-grant approval spends a single-use step-up
ticket bound to this session, the action `support.approve`, the grant id and the
digest of the stored grant. Everything else is refused, against the real MfaService."""

import dataclasses

import pytest

from identity import GrantStatus, IdentityError, SupportGrantService
from identity.support import APPROVE_ACTION, support_grant_digest

SCOPE = frozenset({"read:invoices"})


def code(fn):
    with pytest.raises(IdentityError) as exc:
        fn()
    return exc.value.code


@pytest.fixture
def s(w):
    w.enable_step_up()
    return w


def request(w, reason="Customer ticket 12"):
    return w.support.request(w.staff_claims(), "t-a", reason, SCOPE, 3600)


def test_approve_with_bound_ticket(s):
    gid = request(s)
    owner = s.claims("p-owner")
    g = s.support.approve(owner, gid, s.ticket(owner, gid))
    assert g.status is GrantStatus.APPROVED and g.approved_by == "p-owner"


def test_approve_without_ticket_refused(s):
    gid = request(s)
    owner = s.claims("p-owner")
    for bad in (None, "", 7, "x" * 5000, "not-a-ticket"):
        assert code(lambda: s.support.approve(owner, gid, bad)) == "IDN-065"
    assert s.repo.get_grant(gid).status is GrantStatus.PENDING


def test_fresh_sign_in_alone_no_longer_approves(s):
    gid = request(s)
    owner = s.claims("p-owner")  # MFA sign-in a moment ago: the old time window would pass
    assert code(lambda: s.support.approve(owner, gid)) == "IDN-065"


def test_replayed_ticket_refused(s):
    gid = request(s)
    owner = s.claims("p-owner")
    t = s.ticket(owner, gid)
    s.support.approve(owner, gid, t)
    gid2 = request(s)
    assert code(lambda: s.support.approve(owner, gid2, t)) == "IDN-065"
    assert s.repo.get_grant(gid2).status is GrantStatus.PENDING


def test_ticket_for_another_action_refused(s):
    gid = request(s)
    owner = s.claims("p-owner")
    t = s.ticket(owner, gid, action="support.revoke")
    assert code(lambda: s.support.approve(owner, gid, t)) == "IDN-065"
    # a refused ticket is burned: minting for the right action needs a new code
    assert s.repo.get_grant(gid).status is GrantStatus.PENDING


def test_ticket_for_another_grant_refused(s):
    gid_a, gid_b = request(s), request(s, reason="Other ticket")
    owner = s.claims("p-owner")
    t = s.ticket(owner, gid_a)
    assert code(lambda: s.support.approve(owner, gid_b, t)) == "IDN-065"
    assert code(lambda: s.support.approve(owner, gid_a, t)) == "IDN-065"  # burned by the mismatch


def test_ticket_with_wrong_digest_refused(s):
    gid = request(s)
    owner = s.claims("p-owner")
    t = s.ticket(owner, gid, digest="0" * 64)
    assert code(lambda: s.support.approve(owner, gid, t)) == "IDN-065"


def test_ticket_minted_for_other_payload_refused(s):
    """The owner saw one grant; the stored grant differs (wider scope) when approving."""
    gid = request(s)
    owner = s.claims("p-owner")
    t = s.ticket(owner, gid)
    g = s.repo.get_grant(gid)
    s.repo.put_grant(dataclasses.replace(g, scope=frozenset({"read:invoices", "write:bank"})))
    assert code(lambda: s.support.approve(owner, gid, t)) == "IDN-065"
    assert s.repo.get_grant(gid).status is GrantStatus.PENDING


def test_ticket_from_another_session_refused(s):
    gid = request(s)
    t = s.ticket(s.claims("p-owner"), gid)
    other_session = s.claims("p-owner")
    assert code(lambda: s.support.approve(other_session, gid, t)) == "IDN-065"


def test_expired_ticket_refused(s):
    gid = request(s)
    owner = s.claims("p-owner")
    t = s.ticket(owner, gid)
    s.clock.advance(s.mfa.svc.cfg.step_up_grant_ttl)
    assert code(lambda: s.support.approve(owner, gid, t)) == "IDN-065"


def test_role_checked_before_ticket_spent(s):
    gid = request(s)
    clerk = s.claims("p-clerk", mfa=False)
    assert code(lambda: s.support.approve(clerk, gid, "anything")) == "IDN-040"


def test_no_redeemer_fails_closed(s):
    gid = request(s)
    owner = s.claims("p-owner")
    t = s.ticket(owner, gid)
    bare = SupportGrantService(s.idn)
    assert code(lambda: bare.approve(owner, gid, t)) == "IDN-064"
    assert s.repo.get_grant(gid).status is GrantStatus.PENDING


def test_digest_is_stable_and_covers_the_payload(s):
    g = s.repo.get_grant(request(s))
    d = support_grant_digest(g)
    assert len(d) == 64 and d == support_grant_digest(dataclasses.replace(g))
    for change in ({"reason": "other"}, {"scope": frozenset({"x"})}, {"duration": 60},
                   {"staff_id": "s-9"}, {"tenant_id": "t-b"}, {"requested_at": 1},
                   {"grant_id": "g-other"}):
        assert support_grant_digest(dataclasses.replace(g, **change)) != d
    assert APPROVE_ACTION == "support.approve"
