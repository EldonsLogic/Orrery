"""SEC-026 (ADR-0047 section 4 and F2): revoking a support grant spends a single-use
step-up ticket bound to this session, the action `support.revoke`, the grant id and
the digest of the stored grant, like approval. The time window alone no longer revokes."""

import dataclasses

import pytest

from identity import GrantStatus, IdentityError, SupportGrantService
from identity.support import APPROVE_ACTION, REVOKE_ACTION

SCOPE = frozenset({"read:invoices"})


def code(fn):
    with pytest.raises(IdentityError) as exc:
        fn()
    return exc.value.code


@pytest.fixture
def s(w):
    w.enable_step_up()
    return w


def approved(w):
    gid = w.support.request(w.staff_claims(), "t-a", "Customer ticket 12", SCOPE, 3600)
    owner = w.claims("p-owner")
    w.support.approve(owner, gid, w.ticket(owner, gid))
    return gid, owner


def revoke_ticket(w, claims, gid, **kw):
    return w.ticket(claims, gid, action=REVOKE_ACTION, **kw)


def test_revoke_action_name():
    assert REVOKE_ACTION == "support.revoke" and REVOKE_ACTION != APPROVE_ACTION


def test_revoke_with_bound_ticket(s):
    gid, owner = approved(s)
    s.support.revoke(owner, gid, revoke_ticket(s, owner, gid))
    assert s.repo.get_grant(gid).status is GrantStatus.REVOKED


def test_revoke_pending_grant_with_bound_ticket(s):
    gid = s.support.request(s.staff_claims(), "t-a", "x", SCOPE, 3600)
    owner = s.claims("p-owner")
    s.support.revoke(owner, gid, revoke_ticket(s, owner, gid))
    assert s.repo.get_grant(gid).status is GrantStatus.REVOKED


def test_fresh_sign_in_alone_no_longer_revokes(s):
    gid, owner = approved(s)
    for bad in (None, "", 7, "x" * 5000, "not-a-ticket"):
        assert code(lambda: s.support.revoke(owner, gid, bad)) == "IDN-065"
    assert s.repo.get_grant(gid).status is GrantStatus.APPROVED


def test_approve_ticket_does_not_revoke(s):
    gid = s.support.request(s.staff_claims(), "t-a", "x", SCOPE, 3600)
    owner = s.claims("p-owner")
    t = s.ticket(owner, gid)  # bound to support.approve
    assert code(lambda: s.support.revoke(owner, gid, t)) == "IDN-065"
    assert s.repo.get_grant(gid).status is GrantStatus.PENDING


def test_revoke_ticket_does_not_approve(s):
    gid = s.support.request(s.staff_claims(), "t-a", "x", SCOPE, 3600)
    owner = s.claims("p-owner")
    t = revoke_ticket(s, owner, gid)
    assert code(lambda: s.support.approve(owner, gid, t)) == "IDN-065"
    assert s.repo.get_grant(gid).status is GrantStatus.PENDING


def test_revoke_ticket_for_another_grant_refused_and_burned(s):
    gid_a, owner = approved(s)
    gid_b, _ = approved(s)
    owner = s.claims("p-owner")
    t = revoke_ticket(s, owner, gid_a)
    assert code(lambda: s.support.revoke(owner, gid_b, t)) == "IDN-065"
    assert code(lambda: s.support.revoke(owner, gid_a, t)) == "IDN-065"
    assert s.repo.get_grant(gid_a).status is GrantStatus.APPROVED


def test_revoke_ticket_with_wrong_digest_refused(s):
    gid, owner = approved(s)
    t = revoke_ticket(s, owner, gid, digest="0" * 64)
    assert code(lambda: s.support.revoke(owner, gid, t)) == "IDN-065"
    assert s.repo.get_grant(gid).status is GrantStatus.APPROVED


def test_revoke_ticket_from_another_session_refused(s):
    gid, owner = approved(s)
    t = revoke_ticket(s, owner, gid)
    assert code(lambda: s.support.revoke(s.claims("p-owner"), gid, t)) == "IDN-065"


def test_revoke_ticket_is_single_use(s, monkeypatch):
    """The ticket is spent by the revoke that loses the race (IDN-042); reusing it
    on the same still-approved grant must reach redemption and be refused."""
    gid, owner = approved(s)
    t = revoke_ticket(s, owner, gid)
    real = s.repo.transition_grant
    monkeypatch.setattr(s.repo, "transition_grant", lambda *a, **k: None)
    assert code(lambda: s.support.revoke(owner, gid, t)) == "IDN-042"
    monkeypatch.setattr(s.repo, "transition_grant", real)
    assert code(lambda: s.support.revoke(owner, gid, t)) == "IDN-065"
    assert s.repo.get_grant(gid).status is GrantStatus.APPROVED
    s.support.revoke(owner, gid, revoke_ticket(s, owner, gid))
    assert s.repo.get_grant(gid).status is GrantStatus.REVOKED


def test_refused_revoke_writes_the_audit_denial(s):
    gid, owner = approved(s)
    assert code(lambda: s.support.revoke(owner, gid, "not-a-ticket")) == "IDN-065"
    ev = [e for e in s.audit.events() if e.action == "support.revoke"][-1]
    assert ev.decision == "deny" and ev.code == "IDN-065"
    assert "not-a-ticket" not in repr(ev)


def test_concurrent_double_revoke_with_one_ticket(s):
    import threading
    gid, owner = approved(s)
    t = revoke_ticket(s, owner, gid)
    gate, out = threading.Barrier(2), []

    def go():
        gate.wait()
        try:
            s.support.revoke(owner, gid, t)
            out.append("ok")
        except IdentityError as e:
            out.append(e.code)

    ts = [threading.Thread(target=go) for _ in range(2)]
    for th in ts:
        th.start()
    for th in ts:
        th.join()
    assert out.count("ok") == 1 and len(out) == 2
    assert [c for c in out if c != "ok"][0] in {"IDN-065", "IDN-042"}
    assert s.repo.get_grant(gid).status is GrantStatus.REVOKED


def test_expired_revoke_ticket_refused(s):
    gid, owner = approved(s)
    t = revoke_ticket(s, owner, gid)
    s.clock.advance(s.mfa.svc.cfg.step_up_grant_ttl)
    assert code(lambda: s.support.revoke(owner, gid, t)) == "IDN-065"


def test_revoke_role_checked_before_ticket_spent(s):
    gid, owner = approved(s)
    t = revoke_ticket(s, owner, gid)
    clerk = s.claims("p-clerk", mfa=False)
    assert code(lambda: s.support.revoke(clerk, gid, t)) == "IDN-040"
    s.support.revoke(owner, gid, t)
    assert s.repo.get_grant(gid).status is GrantStatus.REVOKED


def test_revoke_digest_is_recomputed_from_the_stored_grant(s):
    """The owner saw one grant; the stored request fields differ when revoking."""
    gid, owner = approved(s)
    t = revoke_ticket(s, owner, gid)
    g = s.repo.get_grant(gid)
    s.repo.put_grant(dataclasses.replace(g, reason="changed"))
    assert code(lambda: s.support.revoke(owner, gid, t)) == "IDN-065"
    assert s.repo.get_grant(gid).status is GrantStatus.APPROVED


def test_revoke_without_redeemer_fails_closed(s):
    gid, owner = approved(s)
    t = revoke_ticket(s, owner, gid)
    assert code(lambda: SupportGrantService(s.idn).revoke(owner, gid, t)) == "IDN-064"
    for result in (False, True, 0, "ok"):
        svc = SupportGrantService(s.idn, step_up=lambda *a, r=result: r)
        assert code(lambda: svc.revoke(owner, gid, t)) == "IDN-064"
    assert s.repo.get_grant(gid).status is GrantStatus.APPROVED


def test_revoke_redeem_audit_names_the_grant(s):
    gid, owner = approved(s)
    s.support.revoke(owner, gid, revoke_ticket(s, owner, gid))
    ev = [e for e in s.audit.events() if e.action == "mfa.step_up_redeem"][-1]
    assert ev.decision == "allow" and ev.detail == f"{REVOKE_ACTION} {gid}"
