"""SEC-026: the open invites a person sent end when they lose the right to invite, when their second factor changes and
when one of their refresh tokens is used twice (Eldon, 2027-01-01), and for good when they are paused. ADR-0159, "When an
invite ends"."""
import dataclasses

import pytest
from conftest import ADMIN, SALES
from test_plt034 import code
from test_sec026_admin_rule import answer
from test_sec026_caller_checks import s  # noqa: F401  (a fixture)
from test_sec026_invites import accept, before_the_write, invite, why
from test_sec026_reasons_and_roles import change
from test_sec026_stopped_halfway import NEW, OTHER, fails, in_t_a, log_of, two_places  # noqa: F401  (a fixture)
from test_sec026_suspended_company_invites import ANYWHERE, is_member

from identity import MembershipStatus, Realm, TenantStatus
from identity.bindings import ROLE_REMOVE, role_change_digest
from identity.errors import MESSAGES, PUBLIC_TEXT, PUBLIC_TEXT_AR
from identity.service import secret_hash


def stored(w, secret):
    return w.repo.get_invite(secret_hash(secret))


def used_twice(w, pair, tenant="t-a"):
    w.idn.refresh(pair.refresh_token, tenant)
    assert code(lambda: w.idn.refresh(pair.refresh_token, tenant)) == "IDN-021"


def both_ended(w):
    return [code(lambda: w.invites.accept(w.sent[t], "p-new")) for t in ("t-a", "t-b")] == ["IDN-031"] * 2


# --- a new second factor ----------------------------------------------------------------------------------------------
def enrol(w, who="p-acct"):
    c = w.claims(who)
    start = w.mfa.svc.begin_totp_enrolment(c)
    w.mfa.svc.confirm_totp_enrolment(Realm.CUSTOMER, who, start.factor_id, w.mfa.code(start.factor_id), claims=c)
    return start.factor_id


def test_a_second_factor_that_is_set_up_ends_the_invites_in_every_company(two_places):  # noqa: F811
    w = two_places
    enrol(w)
    assert both_ended(w) and not is_member(w)
    assert w.repo.get_person("p-acct").signed_out_at is None  # it is no signing out everywhere
    w.clock.advance(60)
    w.invites.accept(w.invites.create(w.claims("p-acct"), "t-a", NEW), "p-new")


@pytest.mark.parametrize("name, when", [("_cas_membership", in_t_a), ("end_invites", lambda *a: True),
                                        ("memberships_for_person", lambda *a: True)])
def test_they_end_also_where_a_step_of_that_change_fails(two_places, name, when):  # noqa: F811
    w = two_places
    fails(w, name, when)
    answer(lambda: w.idn._end_person_sessions("p-acct") if name == "end_invites" else pytest.raises(
        ConnectionError, w.idn._end_person_sessions, "p-acct"))
    del w.repo.__dict__[name]
    assert both_ended(w)


def test_what_is_left_after_such_a_failure_is_named(two_places):  # noqa: F811
    w = two_places
    fails(w, "_cas_membership", in_t_a)
    fails(w, "end_invites")
    with pytest.raises(ConnectionError):
        w.idn._end_person_sessions("p-acct")
    assert [x[4] for x in log_of(w, "t-a") if x[0] == "session.revoke_all"] == ["reason=mfa_change left=access,invites"]


# --- a refresh token that is used twice -------------------------------------------------------------------------------
def test_a_refresh_token_used_twice_ends_the_invites_in_every_company(two_places):  # noqa: F811
    w = two_places
    stays, other = invite(w), w.login("p-acct")
    used_twice(w, w.pair)
    assert both_ended(w) and not is_member(w)
    w.idn.refresh(other.refresh_token, "t-a")  # the other sessions go on
    for tenant, c in (("t-a", w.stolen), ("t-b", w.mine)):  # and send no invite until a new sign-in
        assert code(lambda: w.invites.create(c, tenant, OTHER)) == "IDN-009"
    w.clock.advance(60)
    w.invites.accept(w.invites.create(w.claims("p-acct"), "t-a", OTHER), "p-other")
    accept(w, stays)  # of somebody else
    w.idn.end_own_sessions(w.stolen)  # an earlier sign-in can still end everything


def test_the_same_token_ends_nothing_a_third_time(two_places):  # noqa: F811
    w = two_places
    used_twice(w, w.pair)
    w.clock.advance(60)
    secret = w.invites.create(w.claims("p-acct"), "t-a", NEW)
    assert code(lambda: w.idn.refresh(w.pair.refresh_token, "t-a")) == "IDN-020"
    accept(w, secret)


def test_two_uses_at_once_count_as_twice(two_places):  # noqa: F811
    w = two_places
    w.repo.mark_refresh_used = lambda h: False  # the other one came first
    assert code(lambda: w.idn.refresh(w.pair.refresh_token, "t-a")) == "IDN-021" and both_ended(w)


@pytest.mark.parametrize("lost", [False, True], ids=["not done", "done, the answer lost"])
def test_the_end_of_the_sign_in_and_of_the_invites_are_one_write(two_places, lost):  # noqa: F811
    w = two_places
    first, real = w.idn.refresh(w.pair.refresh_token, "t-a"), w.repo.revoke_reused_family

    def stopped(*a):
        if lost:
            real(*a)
        raise ConnectionError
    w.repo.revoke_reused_family = stopped
    with pytest.raises(ConnectionError):
        w.idn.refresh(w.pair.refresh_token, "t-a")
    w.repo.revoke_reused_family = real
    if not lost:
        assert w.repo.invite_refused(stored(w, w.sent["t-a"])) is None
        assert code(lambda: w.idn.refresh(w.pair.refresh_token, "t-a")) == "IDN-021"  # the next time does both
    assert both_ended(w) and code(lambda: w.idn.refresh(first.refresh_token, "t-a")) == "IDN-020"


def test_an_import_does_not_bring_the_invites_back(two_places):  # noqa: F811
    w = two_places
    used_twice(w, w.pair)
    p = w.repo.get_person("p-acct")
    w.repo.put_person(dataclasses.replace(p, display_name="x", invites_ended_at=None))
    assert w.repo.get_person("p-acct") == dataclasses.replace(p, display_name="x") and both_ended(w)
    w.repo.end_invites("p-acct", 5)
    assert w.repo.get_person("p-acct").invites_ended_at == p.invites_ended_at and w.repo.end_invites("nobody", 5) is False


# --- the right to invite ----------------------------------------------------------------------------------------------
@pytest.fixture
def one(s):  # noqa: F811
    s.resolver.permissions[("t-a", "p-admin")] = ANYWHERE
    s.add_person("p-other", OTHER.address, mfa=False, member_of=())
    return s


@pytest.mark.parametrize("now", [frozenset(), frozenset({("member.invite", "branch")}), frozenset({("other", "company")})],
                         ids=["none", "for a branch only", "another"])
def test_an_invite_of_somebody_who_may_not_invite_any_more_ends_for_good(one, now):
    w = one
    secret, stays = invite(w, "p-admin"), invite(w)
    w.resolver.permissions[("t-a", "p-admin")] = now
    assert code(lambda: accept(w, secret)) == "IDN-031" and not is_member(w)
    assert why(w) == ("invite.accept", "deny", "IDN-031", "reason=sender_may_not_invite")
    w.resolver.permissions[("t-a", "p-admin")] = ANYWHERE
    assert w.repo.invite_refused(stored(w, secret)) == "sender_may_not_invite"  # the list of open invites asks this
    assert code(lambda: accept(w, secret)) == "IDN-031" and not is_member(w)
    accept(w, stays)
    w.invites.accept(w.invites.create(w.claims("p-admin"), "t-a", OTHER), "p-other")  # a new one works


def test_while_the_right_cannot_be_read_nobody_joins_and_the_invite_stays(one):
    w = one
    secret = invite(w, "p-admin")
    w.resolver.permissions[("t-a", "p-admin")] = RuntimeError("down")
    assert code(lambda: accept(w, secret)) == "IDN-012" and not is_member(w)
    w.resolver.permissions[("t-a", "p-admin")] = ANYWHERE
    accept(w, secret)


def test_only_the_invited_person_has_the_right_asked(one):
    w = one
    secret = invite(w, "p-admin")
    w.resolver.permissions[("t-a", "p-admin")] = frozenset()
    assert code(lambda: accept(w, secret, "p-other")) == "IDN-033" and stored(w, secret).right_lost_at is None


def test_a_right_that_is_lost_lets_nobody_in_also_if_that_cannot_be_noted(one):
    w = one
    secret = invite(w, "p-admin")
    w.resolver.permissions[("t-a", "p-admin")] = frozenset()
    fails(w, "note_right_lost")
    with pytest.raises(ConnectionError):
        accept(w, secret)
    assert not is_member(w) and stored(w, secret).used_at is None


def test_a_used_invite_is_not_noted(one):
    w = one
    secret = invite(w)
    accept(w, secret)
    assert w.repo.note_right_lost(secret_hash(secret), 5) is False and w.repo.note_right_lost("nope", 5) is False
    assert stored(w, secret).right_lost_at is None


@pytest.mark.parametrize("role", [ADMIN, SALES], ids=["admin", "another"])
def test_taking_a_role_ends_the_invites_at_once(one, role):
    """Which role gives the right, identity cannot see. So it ends them with any, before the role store is written."""
    w = one
    w.resolver.roles[("t-a", "p-admin")] = (ADMIN, SALES)
    secret, c = invite(w, "p-admin"), w.claims("p-owner")
    change(w, ROLE_REMOVE, c, "p-admin", role, w.put_ticket(
        c, ROLE_REMOVE, "p-admin", role_change_digest(ROLE_REMOVE, "t-a", "p-admin", role)))
    assert w.repo.invite_refused(stored(w, secret)) == "sender_signed_out"
    assert code(lambda: accept(w, secret)) == "IDN-031"


# --- a pause ----------------------------------------------------------------------------------------------------------
def test_a_pause_ends_the_invites_also_if_it_is_over_one_day(one):
    w = one
    secret = invite(w, "p-admin")
    w.as_owner("suspend_membership", "p-admin")
    assert w.repo.invite_refused(stored(w, secret)) == "sender_gone"
    w.repo.bump_membership_session("p-admin", "t-a", status=MembershipStatus.ACTIVE)  # no act in identity does this yet
    assert code(lambda: accept(w, secret)) == "IDN-031" and "sender_signed_out" in why(w)[3]
    accept(w, invite(w, "p-admin"))


# --- what the write asks itself ---------------------------------------------------------------------------------------
@pytest.mark.parametrize("late, want", [
    (lambda w: w.repo._store_person(dataclasses.replace(w.repo.get_person("p-new"), active=False)), "IDN-010"),
    (lambda w: w.repo._persons.pop("p-new"), "IDN-010"),
    (lambda w: w.repo._store_person(dataclasses.replace(w.repo.get_person("p-new"), verified_channels=frozenset())), "IDN-033"),
    (lambda w: w.repo.put_tenant(dataclasses.replace(w.repo.get_tenant("t-a"), status=TenantStatus.DELETED)), "IDN-011")],
    ids=["account off", "no account", "address", "company"])
def test_the_write_asks_again_for_the_person_and_the_company(one, late, want):
    w = one
    secret = invite(w)
    before_the_write(w, lambda: late(w))
    assert code(lambda: accept(w, secret)) == want and not is_member(w) and stored(w, secret).used_at is None


def test_the_texts_name_the_new_reasons_in_both_languages():
    assert "not open any more" in MESSAGES["IDN-031"]
    assert "may not invite any more, has a new second factor" in PUBLIC_TEXT["IDN-031"]
    assert "لم يعد يحق له إرسال الدعوات أو غيّر العامل الثاني" in PUBLIC_TEXT_AR["IDN-031"]
    assert "minutes" not in PUBLIC_TEXT["IDN-094"] and "دقائق" not in PUBLIC_TEXT_AR["IDN-094"]
