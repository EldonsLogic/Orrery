"""SEC-026: who may invite and withdraw an invite, and which open invites end when somebody leaves (ADR-0118 "Answers of
2026-12-29", ADR-0159 open question 4)."""
import threading

import pytest
from conftest import ADMIN, OWNER, SALES
from test_plt034 import code
from test_sec026_caller_checks import pay, run, s  # noqa: F401  (s is a fixture)
from test_sec026_role_scope import NOT_COMPANY, hold

from identity import Channel, Membership, MembershipStatus
from identity.errors import MESSAGES, PUBLIC_TEXT, PUBLIC_TEXT_AR
from identity.revocation import REVOKE_REASONS
from identity.service import secret_hash

NEW = Channel("email", "new@example.test")
OTHER = Channel("email", "other@example.test")
ANYWHERE = frozenset({("member.invite", "company")})


@pytest.fixture
def w(s):  # noqa: F811
    s.resolver.permissions[("t-a", "p-admin")] = ANYWHERE
    return s


def invite(w, by="p-owner", channel=NEW, **k):
    return w.invites.create(w.claims(by), "t-a", channel, **k)


def accept(w, secret, who="p-new"):
    return w.invites.accept(secret, who)


def withdraw(w, secret, by="p-owner", tenant="t-a"):
    w.invites.withdraw(w.claims(by), tenant, secret_hash(secret))


def remove(w, who, by="p-owner"):
    c = w.claims(by)
    run(w, "remove", c, who, pay(w, "remove", c, who))


def before_the_write(w, act):
    """`act` lands after every read of `accept`, once, when the store is asked to write."""
    write = w.repo.accept_invite

    def late(*a):
        w.repo.accept_invite = write
        act()
        return write(*a)
    w.repo.accept_invite = late


def why(w):
    e = w.audit.events()[-1]
    return e.action, e.decision, e.code, e.detail


# --- who may invite ---------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("scope", NOT_COMPANY)
def test_only_a_role_for_the_whole_company_may_invite(w, scope):
    hold(w, "p-acct", SALES)
    w.resolver.permissions[("t-a", "p-acct")] = frozenset({("member.invite", scope), ("other.thing", "company")})
    assert code(lambda: invite(w, "p-acct")) == "IDN-030"
    w.resolver.permissions[("t-a", "p-acct")] = frozenset({("member.invite", scope), ("member.invite", "company")})
    accept(w, invite(w, "p-acct"))


@pytest.mark.parametrize("answer", [frozenset({"member.invite"}), frozenset({("member.invite",)}), {("member.invite", "company")},
                                    frozenset({("member.invite", 1)}), frozenset({("", "company")}), None,
                                    frozenset({("member.invite", "company", "x")}), RuntimeError("down")], ids=str)
def test_a_store_that_does_not_say_what_the_permission_holds_for_is_refused(w, answer):
    w.resolver.permissions[("t-a", "p-owner")] = answer
    assert code(lambda: invite(w)) == "IDN-012"


def test_an_invite_is_not_stored_for_somebody_who_was_signed_out_meanwhile(w):
    c, put = w.claims("p-owner"), w.repo.put_invite

    def late(*a):
        w.repo.bump_membership_session("p-owner", "t-a")
        return put(*a)
    w.repo.put_invite = late
    assert code(lambda: w.invites.create(c, "t-a", NEW)) == "IDN-009"
    assert not w.repo._invites


# --- withdrawing ------------------------------------------------------------------------------------------------------
def test_a_withdrawn_invite_lets_nobody_in(w):
    secret = invite(w)
    withdraw(w, secret, by="p-admin")  # not only the one who sent it
    assert why(w) == ("invite.withdraw", "allow", "OK", f"from=p-owner invite={secret_hash(secret)[:12]}")
    assert code(lambda: accept(w, secret)) == "IDN-031"
    assert "withdrawn" in why(w)[3] and w.repo.get_membership("p-new", "t-a") is None
    assert code(lambda: withdraw(w, secret)) == "IDN-031"
    accept(w, invite(w))  # a new one works


def test_who_may_withdraw(w):
    secret = invite(w)
    for who in ("p-acct", "p-clerk"):
        assert code(lambda: w.invites.withdraw(w.claims(who, mfa=who == "p-acct"), "t-a", secret_hash(secret))) == "IDN-030"
    assert code(lambda: w.invites.withdraw(w.staff_claims(), "t-a", secret_hash(secret))) == "IDN-006"
    w.resolver.permissions[("t-a", "p-acct")] = frozenset({("member.invite", "branch")})
    assert code(lambda: withdraw(w, secret, "p-acct")) == "IDN-030"
    w.resolver.permissions[("t-a", "p-acct")] = ANYWHERE
    withdraw(w, secret, "p-acct")  # may invite
    w.resolver.permissions[("t-a", "p-admin")] = frozenset()
    withdraw(w, invite(w), "p-admin")  # an admin of the whole company, without the permission


def test_what_cannot_be_read_withdraws_nothing(w):
    secret = invite(w)
    c = w.claims("p-admin")
    for table in (w.resolver.roles, w.resolver.permissions):
        was = table[("t-a", "p-admin")]
        table[("t-a", "p-admin")] = RuntimeError("down")
        assert code(lambda: w.invites.withdraw(c, "t-a", secret_hash(secret))) == "IDN-012"
        table[("t-a", "p-admin")] = was
    accept(w, secret)


def test_nobody_withdraws_the_invite_of_another_company(w):
    secret = invite(w)
    w.resolver.roles[("t-b", "p-acct")] = (OWNER,)
    c = w.claims("p-acct", "t-b")
    assert code(lambda: w.invites.withdraw(c, "t-b", secret_hash(secret))) == "IDN-031"
    assert w.audit.events()[-1].tenant == "t-b" and "p-owner" not in why(w)[3]
    assert code(lambda: w.invites.withdraw(c, "t-a", secret_hash(secret))) == "IDN-006"
    accept(w, secret)


def test_a_used_or_unknown_invite_cannot_be_withdrawn(w):
    secret = invite(w)
    accept(w, secret)
    for h in (secret_hash(secret), "nope", None, 7):
        assert code(lambda: w.invites.withdraw(w.claims("p-owner"), "t-a", h)) == "IDN-031"
    assert w.repo.get_membership("p-new", "t-a") is not None


def test_withdrawn_in_the_last_moment_still_counts(w):
    secret = invite(w)
    before_the_write(w, lambda: withdraw(w, secret, "p-admin"))
    assert code(lambda: accept(w, secret)) == "IDN-031" and w.repo.get_membership("p-new", "t-a") is None


def test_somebody_signed_out_meanwhile_withdraws_nothing(w):
    secret, write = invite(w), w.repo.withdraw_invite

    def late(*a):
        w.repo.bump_membership_session("p-admin", "t-a")
        return write(*a)
    w.repo.withdraw_invite = late
    assert code(lambda: withdraw(w, secret, "p-admin")) == "IDN-009"
    accept(w, secret)


# --- the invites that somebody who leaves has sent --------------------------------------------------------------------
@pytest.mark.parametrize("end", ["remove", "suspend", "account"])
def test_the_open_invites_of_somebody_who_is_out_let_nobody_in(w, end):
    secret, stays = invite(w, "p-admin"), invite(w, "p-owner", OTHER)
    c = w.claims("p-owner")
    if end == "account":
        w.repo._persons["p-admin"] = w.repo.get_person("p-admin").__class__("p-admin", "x", active=False)
    else:
        run(w, end, c, "p-admin", pay(w, end, c, "p-admin"))
    assert code(lambda: accept(w, secret)) == "IDN-031" and "sender" in why(w)[3]
    w.add_person("p-other", OTHER.address, mfa=False, member_of=())
    accept(w, stays, "p-other")


def test_old_invites_do_not_come_back_with_the_one_who_sent_them(w):
    secret = invite(w, "p-admin")
    remove(w, "p-admin")
    w.clock.advance(1)
    hold(w, "p-admin")
    accept(w, invite(w, channel=Channel("email", "admin@example.test")), "p-admin")
    assert code(lambda: accept(w, secret)) == "IDN-031"
    accept(w, invite(w, "p-admin"))


def test_a_sender_who_is_removed_in_the_last_moment(w):
    secret = invite(w, "p-admin")
    before_the_write(w, lambda: remove(w, "p-admin"))
    assert code(lambda: accept(w, secret)) == "IDN-031"


# --- an old invite is no way back in ----------------------------------------------------------------------------------
def test_somebody_who_was_removed_does_not_come_back_on_an_older_invite(w):
    first, second, third = invite(w), invite(w), invite(w, channel=OTHER)
    accept(w, first)
    hold(w, "p-new", SALES)
    w.clock.advance(60)
    remove(w, "p-new")
    hold(w, "p-new")  # the role store has taken the role away
    assert code(lambda: accept(w, second)) == "IDN-031" and "left" in why(w)[3]
    p = w.repo.get_person("p-new")  # another address of theirs, verified only after they were removed
    w.repo._persons["p-new"] = p.__class__(p.person_id, p.display_name, p.verified_channels | {OTHER})
    assert code(lambda: accept(w, third)) == "IDN-031"
    assert w.repo.get_invite(secret_hash(third)).used_at is None  # the one it is meant for can still use it
    assert code(lambda: accept(w, invite(w))) == "IDN-031"  # the same second: not known which came first
    w.clock.advance(1)
    accept(w, invite(w))


def test_the_store_asks_again_whether_the_person_left_since(w):
    m = Membership("p-new", "t-a", session_version=9)
    w.repo.insert_membership(Membership("p-new", "t-a", session_version=1))
    w.repo.remove_membership_recording_version("p-new", "t-a", at=100)
    assert w.repo.insert_membership(m, invited_at=100) is False
    assert w.repo.insert_membership(m, invited_at=101) is True


def test_somebody_who_joins_and_is_removed_while_an_older_invite_is_used_stays_out(w):
    secret = invite(w)

    def join_and_go():
        w.repo.insert_membership(Membership("p-new", "t-a", session_version=1))
        w.repo.remove_membership_recording_version("p-new", "t-a", at=w.clock())
    before_the_write(w, join_and_go)
    w.idn.next_session_version = lambda *a: 9  # so that only the time of leaving can refuse it
    assert code(lambda: accept(w, secret)) == "IDN-034" and w.repo.get_membership("p-new", "t-a") is None


def test_the_store_too_withdraws_only_in_the_company_that_asks(w):
    secret = invite(w)
    c = w.claims("p-acct", "t-b")
    assert w.repo.withdraw_invite(secret_hash(secret), "t-b", w.clock(), c) is False
    accept(w, secret)


def test_leaving_another_company_changes_nothing_here(w):
    w.repo.put_membership(Membership("p-new", "t-b"))
    secret = invite(w)
    w.repo.remove_membership_recording_version("p-new", "t-b", at=w.clock())
    accept(w, secret)


def test_a_later_time_of_leaving_is_never_forgotten(w):
    for version, at, want in ((1, 100, 100), (2, 50, 100), (3, 101, 101)):
        w.repo.insert_membership(Membership("p-new", "t-a", session_version=version))
        assert w.repo.remove_membership_recording_version("p-new", "t-a", at=at)
        assert w.repo.left_at("p-new", "t-a") == want


# --- a new invite waits for the old roles to be gone (both founders) --------------------------------------------------
@pytest.mark.parametrize("old", [OWNER, ADMIN, SALES], ids=["owner", "admin", "sales"])
def test_a_new_invite_waits_until_the_old_roles_are_gone(w, old):
    accept(w, invite(w))
    hold(w, "p-new", old)
    w.repo.remove_membership_recording_version("p-new", "t-a", at=w.clock())
    w.clock.advance(60)
    secret = invite(w)
    assert code(lambda: accept(w, secret)) == "IDN-093" and w.repo.get_membership("p-new", "t-a") is None
    e = w.audit.events()[-1]  # the company sees that somebody waits, and for which invite
    assert (e.subject, e.tenant, e.detail) == ("p-new", "t-a", f"invite={secret_hash(secret)[:12]}")
    hold(w, "p-new")
    accept(w, secret)  # the same invite, once they are gone


def test_a_new_invite_waits_while_the_old_roles_cannot_be_read(w):
    accept(w, invite(w))
    w.repo.remove_membership_recording_version("p-new", "t-a", at=w.clock())
    w.clock.advance(60)
    secret, first = invite(w), invite(w, channel=OTHER)
    w.resolver.roles[("t-a", "p-new")] = RuntimeError("down")
    assert code(lambda: accept(w, secret)) == "IDN-012" and w.audit.events()[-1].tenant == "t-a"
    w.add_person("p-other", OTHER.address, mfa=False, member_of=())
    w.resolver.roles[("t-a", "p-other")] = RuntimeError("down")
    accept(w, first, "p-other")  # who was never a member has no old roles to wait for
    hold(w, "p-new")
    accept(w, secret)


def test_roles_in_another_company_are_not_waited_for(w):
    accept(w, invite(w))
    w.repo.remove_membership_recording_version("p-new", "t-a", at=w.clock())
    w.clock.advance(60)
    w.resolver.roles[("t-b", "p-new")] = (OWNER,)
    accept(w, invite(w))


def test_only_the_one_who_waits_is_named_in_the_company(w):
    accept(w, invite(w))
    hold(w, "p-new", SALES)
    w.repo.remove_membership_recording_version("p-new", "t-a", at=w.clock())
    w.clock.advance(60)
    secret = invite(w)
    for who, s, want in (("p-clerk", secret, "IDN-033"), ("p-new", "guess", "IDN-031"), ("nobody", secret, "IDN-010")):
        assert code(lambda: accept(w, s, who)) == want and w.audit.events()[-1].tenant is None
    hold(w, "p-new")
    before_the_write(w, lambda: withdraw(w, secret))
    assert code(lambda: accept(w, secret)) == "IDN-031" and w.audit.events()[-1].tenant is None


# --- a stolen account -------------------------------------------------------------------------------------------------
def everywhere(w, who):
    w.idn.end_own_sessions(w.claims(who))


def compromise(w, who, by="p-owner"):
    from identity.bindings import SESSION_REVOKE, member_act_digest
    c = w.claims(by)
    t = w.put_ticket(c, SESSION_REVOKE, who, member_act_digest(SESSION_REVOKE, "t-a", who, "compromise"))
    w.idn.revoke_sessions(c, who, "t-a", "compromise", t)


@pytest.mark.parametrize("act", [everywhere, compromise, lambda w, who: w.idn.revoke_sessions(
    w.claims(who), who, "t-a", "compromise")], ids=["everywhere", "by an owner", "by oneself"])
def test_the_invites_of_a_stolen_account_end_with_its_sessions(w, act):
    secret, stays = invite(w, "p-admin"), invite(w)
    act(w, "p-admin")
    assert code(lambda: accept(w, secret)) == "IDN-031" and "sender_signed_out" in why(w)[3]
    accept(w, stays)
    w.repo.remove_membership_recording_version("p-new", "t-a", at=w.clock())
    w.clock.advance(1)
    accept(w, invite(w, "p-admin"))


def test_signing_out_everywhere_ends_the_invites_in_every_company(w):
    w.repo.put_membership(Membership("p-admin", "t-b"))
    w.resolver.permissions[("t-b", "p-admin")] = ANYWHERE
    secret = w.invites.create(w.claims("p-admin", "t-b"), "t-b", NEW)
    everywhere(w, "p-admin")
    assert code(lambda: accept(w, secret)) == "IDN-031"


@pytest.mark.parametrize("act", [everywhere, compromise])
def test_an_invite_stored_right_before_the_sessions_end_is_ended_too(w, act):
    """Stored after every read of the service, seconds later on the clock, and before the write. Signing out everywhere
    has marked the person by then, so there the invite is not even stored."""
    swap, secrets = w.repo._swap_membership, []
    thief = w.claims("p-admin")
    w.repo._staff_lock = threading.RLock()  # the invite comes from this thread, right in front of the write

    def late(expected, new):
        if new is not None and new.person_id == "p-admin" and not secrets:
            w.clock.advance(5)
            if act is everywhere:
                assert code(lambda: w.invites.create(thief, "t-a", NEW)) == "IDN-009" and "everywhere" in why(w)[3]
                secrets.append(None)
            else:
                secrets.append(w.invites.create(thief, "t-a", NEW))
        return swap(expected, new)
    w.repo._swap_membership = late
    act(w, "p-admin")
    assert secrets and (act is everywhere or code(lambda: accept(w, secrets[0])) == "IDN-031"
                        and "sender_signed_out" in why(w)[3])
    assert code(lambda: w.invites.create(thief, "t-a", NEW)) == "IDN-009"


@pytest.mark.parametrize("act", [everywhere, compromise])
def test_a_second_sign_out_ends_what_was_sent_since_the_first(w, act):
    act(w, "p-admin")
    w.clock.advance(60)
    secret = invite(w, "p-admin")
    act(w, "p-admin")
    assert code(lambda: accept(w, secret)) == "IDN-031"
    if act is everywhere:  # a sign-in in the same second: not known which came first, and it is told so at once
        assert code(lambda: invite(w, "p-admin")) == "IDN-009"
        w.clock.advance(1)
    accept(w, invite(w, "p-admin"))  # sent in the new session


@pytest.mark.parametrize("reason", sorted(REVOKE_REASONS - {"compromise"}))
def test_an_ordinary_sign_out_leaves_the_invites(w, reason):
    secret = invite(w, "p-admin")
    w.idn.revoke_sessions(w.claims("p-admin"), "p-admin", "t-a", reason)
    accept(w, secret)


def test_a_changed_second_factor_leaves_the_invites(w):
    secret = invite(w, "p-admin")
    w.idn._end_person_sessions("p-admin")  # what `MfaService` calls
    accept(w, secret)


# --- one step of the store --------------------------------------------------------------------------------------------
def test_an_invite_that_ends_in_the_last_moment(w):
    secret = invite(w, ttl=60)
    assert w.repo.accept_invite(secret_hash(secret), w.clock() + 60, Membership("p-new", "t-a")) == "ended"
    assert w.repo.get_membership("p-new", "t-a") is None and w.repo.get_invite(secret_hash(secret)).used_at is None
    version = w.idn.next_session_version
    w.idn.next_session_version = lambda *a: w.clock.advance(60) or version(*a)  # after the reads, before the write
    assert code(lambda: accept(w, secret)) == "IDN-032" and w.repo.get_membership("p-new", "t-a") is None


def test_using_the_invite_and_joining_are_one_write(w):
    secret = invite(w)
    m = Membership("p-new", "t-a", session_version=1, invites_from_session=1)
    assert w.repo.accept_invite("unknown", w.clock(), m) == "unknown"
    assert w.repo.accept_invite(secret_hash(secret), w.clock(), m.__class__("p-new", "t-b")) == "unknown"
    assert w.repo.accept_invite(secret_hash(secret), w.clock(), m) is None
    assert w.repo.get_membership("p-new", "t-a") == m and w.repo.get_invite(secret_hash(secret)).used_at == w.clock()
    assert w.repo.accept_invite(secret_hash(secret), w.clock(), m) == "used"


def test_the_refusals_have_plain_words_and_name_no_address(w):
    for c in ("IDN-030", "IDN-031", "IDN-093"):
        assert c in MESSAGES and c in PUBLIC_TEXT and c in PUBLIC_TEXT_AR
    secret = invite(w)
    withdraw(w, secret)
    assert "new@example.test" not in repr(w.audit.events()) and secret_hash(secret)[:13] not in repr(w.audit.events())
    assert ADMIN.is_admin and w.repo.get_membership("p-admin", "t-a").status is MembershipStatus.ACTIVE
