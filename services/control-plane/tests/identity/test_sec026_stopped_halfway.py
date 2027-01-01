"""SEC-026: a removal, a sign-out, a suspension, a role change or a joining that stops halfway leaves the person fully in
or fully out: sessions, invites and the membership say the same. Each act is cut at every step it asks of the store."""
import dataclasses

import pytest
from conftest import ADMIN, OWNER, SALES, World
from mfa_helpers import MfaWorld
from test_plt034 import code
from test_sec026_admin_rule import answer
from test_sec026_caller_checks import LOST, alone, pay, run, s  # noqa: F401  (s is a fixture)
from test_sec026_reasons_and_roles import change
from test_sec026_role_scope import hold

from identity import Channel, IdentityError, Membership, MembershipStatus, TenantStatus
from identity.bindings import ROLE_GRANT, ROLE_REMOVE, SESSION_REVOKE, member_act_digest, role_change_digest
from identity.errors import MESSAGES, PUBLIC_TEXT, PUBLIC_TEXT_AR
from identity.repository import InMemoryRepository, Repository
from identity.service import secret_hash

NEW, OTHER = Channel("email", "new@example.test"), Channel("email", "other@example.test")
ANYWHERE = frozenset({("member.invite", "company")})


class Cut(InMemoryRepository):
    """Counts the steps asked of the store from outside it, each of which is one atomic step in a real store, and stops
    at number `at`: "refused" (not done), "lost" (done, the answer lost) or "down" (this one and all after it)."""
    at = how = None
    steps = depth = 0

    def __getattribute__(self, name):
        got = super().__getattribute__(name)
        if name not in Repository.__abstractmethods__ or self.at is None:
            return got

        def step(*a, **k):
            if self.depth:
                return got(*a, **k)
            self.steps += 1
            hit = self.steps == self.at or self.how == "down" and self.steps > self.at
            if hit and self.how != "lost":
                raise ConnectionError(name)
            self.depth += 1
            try:
                out = got(*a, **k)
            finally:
                self.depth -= 1
            if hit:
                raise ConnectionError(name)
            return out
        return step


def world():
    w = World()
    for pid, role in (("p-owner2", OWNER), ("p-admin", ADMIN)):
        w.add_person(pid, f"{pid}@example.test", mfa=True)
        hold(w, pid, role)
    w.add_person("p-other", OTHER.address, mfa=False, member_of=())
    for tenant in ("t-a", "t-b"):
        for pid in ("p-owner", "p-owner2", "p-admin", "p-acct"):
            w.resolver.permissions[(tenant, pid)] = ANYWHERE
    w.repo.__class__ = Cut
    w.mfa = MfaWorld(w)
    w.idn.step_up_redeemer = w.mfa.svc.redeem_step_up
    return w


def end(act, who):
    def ready(w):
        c = w.claims("p-owner")
        t = pay(w, act, c, who)
        return lambda: run(w, act, c, who, t)
    return ready


def stolen(w):
    c = w.claims("p-owner")
    t = w.put_ticket(c, SESSION_REVOKE, "p-admin", member_act_digest(SESSION_REVOKE, "t-a", "p-admin", "compromise"))
    return lambda: w.idn.revoke_sessions(c, "p-admin", "t-a", "compromise", t)


def leaves(w):
    c = w.claims("p-admin")
    t = pay(w, "remove", c, "p-admin")
    return lambda: run(w, "remove", c, "p-admin", t)


def everywhere(w):
    c = w.claims("p-acct")
    return lambda: w.idn.end_own_sessions(c)


def moves(action, who, role):
    def ready(w):
        c = w.claims("p-owner")
        t = w.put_ticket(c, action, who, role_change_digest(action, "t-a", who, role))
        return lambda: change(w, action, c, who, role, t)
    return ready


# act -> whose access it is about, how it starts, whether it ends the invites they sent
ACTS = {
    "removed": ("p-admin", end("remove", "p-admin"), True),
    "an owner removed": ("p-owner2", end("remove", "p-owner2"), True),
    "leaves": ("p-admin", leaves, True),
    "suspended": ("p-admin", end("suspend", "p-admin"), True),
    "signed out": ("p-admin", end("revoke", "p-admin"), False),
    "signed out as stolen": ("p-admin", stolen, True),
    "signs out everywhere": ("p-acct", everywhere, True),
    "given a role with a second factor": ("p-acct", moves(ROLE_GRANT, "p-acct", ADMIN), False),
    "given another role": ("p-acct", moves(ROLE_GRANT, "p-acct", SALES), False),
    "a role taken": ("p-admin", moves(ROLE_REMOVE, "p-admin", ADMIN), True),
    "an owner role taken": ("p-owner2", moves(ROLE_REMOVE, "p-owner2", OWNER), True),
}


def works(act):
    try:
        act()
        return True
    except IdentityError:
        return False


def fully_in_or_out(w, who, tenant, version, pair, sent, ends_invites, refresh_may_end):
    row = w.repo.get_membership(who, tenant)
    access = works(lambda: w.idn.verify_customer_token(pair.access_token, tenant))
    refresh = works(lambda: w.idn.refresh(pair.refresh_token, tenant))
    is_in = row is not None and row.status is MembershipStatus.ACTIVE
    same = is_in and row.session_version == version
    assert access is same and (refresh is same or refresh_may_end and not refresh)
    assert works(lambda: w.login(who, tenant)) is is_in
    marked = w.repo.get_person(who).signed_out_at is not None  # signing out everywhere has begun
    assert works(lambda: w.invites.accept(sent, "p-new")) is (not marked and (same or is_in and not ends_invites))
    if is_in:
        w.clock.advance(60)
        w.invites.accept(w.invites.create(w.claims(who, tenant), tenant, OTHER), "p-other")  # a new one always works
    assert (w.repo.left_at(who, tenant) is not None) is (row is None)
    ended = {f for f in w.repo.families_for(who, tenant) if w.repo.is_family_revoked(f)}
    assert row is not None or ended == w.repo.families_for(who, tenant) != set()
    assert w.repo.get_session_high_water(who, tenant) == (version if row is None else 0)
    return is_in, same


@pytest.mark.parametrize("how", ["refused", "lost", "down"])
@pytest.mark.parametrize("name", ACTS)
def test_an_act_cut_at_any_step_leaves_the_person_fully_in_or_fully_out(name, how):
    who, ready, ends_invites = ACTS[name]
    seen, at = set(), 0
    while True:
        at += 1
        w = world()
        places = ("t-a", "t-b") if name == "signs out everywhere" else ("t-a",)
        before = [(t, w.repo.get_membership(who, t).session_version, w.login(who, t),
                   w.invites.create(w.claims(who, t), t, NEW)) for t in places]
        act = ready(w)
        w.repo.at, w.repo.how, w.repo.steps = at, how, 0
        try:
            act()
            stopped = False
        except (IdentityError, ConnectionError):
            stopped = True
        done, w.repo.at = w.repo.steps < at, None
        for place in before:
            seen.add((stopped, *fully_in_or_out(w, who, *place, ends_invites, name == "signs out everywhere")))
        if stopped and who != "p-acct" and w.repo.get_membership(who, "t-a") is not None:
            ready(w)()  # it can be asked for again, and then it is done
            assert w.repo.get_membership(who, "t-a") is None or name not in ("removed", "an owner removed", "leaves")
        if done:
            assert not stopped and at > 5
            break
    assert (True, True, True) in seen  # it did stop before anything had changed


@pytest.mark.parametrize("how", ["refused", "lost", "down"])
def test_joining_cut_at_any_step_leaves_a_member_or_an_open_invite(how):
    at, done = 0, False
    while not done:
        at += 1
        w = world()
        secret = w.invites.create(w.claims("p-owner"), "t-a", NEW)
        w.repo.at, w.repo.how, w.repo.steps = at, how, 0
        joined = None
        try:
            joined = w.invites.accept(secret, "p-new")
        except (IdentityError, ConnectionError):
            pass
        done, w.repo.at = w.repo.steps < at, None
        if w.repo.get_membership("p-new", "t-a") is None:
            assert joined is None
            w.invites.accept(secret, "p-new")
        w.login("p-new")
        assert code(lambda: w.invites.accept(secret, "p-other")) == "IDN-031"


# --- a removal that the store refuses ---------------------------------------------------------------------------------
def everything(w):
    r = w.repo
    return tuple(map(dict, (r._members, r._high_water, r._left_at, r._refresh, r._invites))), set(r._revoked_families)


REFUSED = {**{name: (lost, "IDN-009") for name, lost in LOST.items() if name in ("suspended", "removed", "signed out")},
           "the other owner went": (lambda w: alone(w, "no second factor"), "IDN-082"),
           "the row stays busy": (lambda w: setattr(w.repo, "_swap_membership", lambda *a: False), "IDN-075")}


@pytest.mark.parametrize("name", REFUSED)
def test_a_removal_refused_in_its_last_step_changes_nothing(name):
    w = world()
    w.repo.__class__ = InMemoryRepository
    happens, want = REFUSED[name]
    who = "p-owner" if want == "IDN-082" else "p-admin"
    w.resolver.permissions[("t-a", who)] = ANYWHERE
    pair, sent = w.login(who), w.invites.create(w.claims(who), "t-a", NEW)
    c, write, left = w.claims("p-owner"), w.repo._write_membership, []
    t = pay(w, "remove", c, who)

    def late(*a):  # after every check of the service
        w.repo._write_membership = write
        happens(w)
        left.append(everything(w))
        return write(*a)
    w.repo._write_membership = late
    assert code(lambda: run(w, "remove", c, who, t)) == want
    assert everything(w) == left[0]
    w.repo.__dict__.pop("_swap_membership", None)
    w.idn.verify_customer_token(pair.access_token, "t-a")
    w.idn.refresh(pair.refresh_token, "t-a")
    w.clock.advance(3600)
    w.invites.accept(w.invites.create(w.claims(who), "t-a", OTHER), "p-other")  # one sent an hour later
    w.invites.accept(sent, "p-new")  # and the one from before: they never left


# --- signing out everywhere -------------------------------------------------------------------------------------------
@pytest.fixture
def two_places(s):  # noqa: F811
    """p-acct is in t-a and t-b, may invite in both, is signed in twice in t-a and has one open invite in each."""
    for t in ("t-a", "t-b"):
        s.resolver.permissions[(t, "p-acct")] = ANYWHERE
    s.stolen, s.pair, s.mine = s.claims("p-acct"), s.login("p-acct"), s.claims("p-acct", "t-b")
    s.sent = {t: s.invites.create(c, t, NEW) for t, c in (("t-a", s.stolen), ("t-b", s.mine))}
    s.add_person("p-other", OTHER.address, mfa=False, member_of=())
    s.clock.advance(5)
    return s


def fails(w, name, when=lambda *a: True):
    real = getattr(w.repo, name)

    def step(*a, **k):
        if when(*a, **k):
            raise ConnectionError(name)
        return real(*a, **k)
    setattr(w.repo, name, step)


def in_t_a(expected, new):
    return expected.tenant_id == "t-a"


def lines(w, tenant):
    return [(e.action, e.decision, e.code, e.subject, e.detail) for e in w.audit.for_tenant(tenant)
            if e.action.startswith("session.revoke")]


def test_where_signing_out_everywhere_fails_the_invites_end_all_the_same(two_places):
    w = two_places
    version = w.repo.get_membership("p-acct", "t-b").session_version
    fails(w, "_cas_membership", in_t_a)
    assert code(lambda: w.idn.end_own_sessions(w.mine)) == "IDN-094"
    assert w.repo.get_membership("p-acct", "t-b").session_version == version + 1
    for t in ("t-a", "t-b"):
        assert code(lambda: w.invites.accept(w.sent[t], "p-new")) == "IDN-031"
    assert code(lambda: w.idn.refresh(w.pair.refresh_token, "t-a")) == "IDN-020"
    w.clock.advance(60)
    w.idn.verify_customer_token(w.pair.access_token, "t-a")  # what is left, until it ends by itself
    assert code(lambda: w.invites.create(w.stolen, "t-a", OTHER)) == "IDN-009"  # and it sends no new invite
    w.invites.accept(w.invites.create(w.claims("p-acct"), "t-a", OTHER), "p-other")  # a new sign-in does


def log_of(w, tenant, before=0):
    return [(e.action, e.decision, e.code, e.subject, e.detail) for e in w.audit.events()[before:] if e.tenant == tenant]


DONE = ("session.revoke_own", "allow", "OK", "p-acct", "")
LEFT = ("session.revoke_all", "deny", "ERROR", "p-acct", "reason=logout left=access")


@pytest.mark.parametrize("fault", ["none", "here", "elsewhere", "both", "the cleanup here", "the cleanup elsewhere"])
@pytest.mark.parametrize("start", ["t-a", "t-b"])
def test_the_log_of_a_company_says_only_what_happened_there(two_places, start, fault):
    """Here is t-a. Its log is the same whatever failed elsewhere, and where it failed also wherever it was started."""
    w = two_places
    here, there = fault in ("here", "both"), fault in ("elsewhere", "both")
    if fault.startswith("the cleanup"):
        fails(w, "families_for", lambda person, tenant: tenant == ("t-a" if fault.endswith("here") else "t-b"))
    fails(w, "_cas_membership", lambda expected, new: here if expected.tenant_id == "t-a" else there)
    before = len(w.audit.events())
    got = answer(lambda: w.idn.end_own_sessions(w.stolen if start == "t-a" else w.mine))
    assert got == (None if fault == "none" else "IDN-094")
    assert log_of(w, "t-a", before) == ([LEFT] if here else [DONE] if start == "t-a" else [])
    ours = log_of(w, None, before)
    assert got is None or ("session.revoke_own", "deny", "IDN-094", "p-acct", "reason=ERROR") in ours  # the whole answer


@pytest.mark.parametrize("closed", ["paused", "a suspended company"])
def test_a_company_where_nobody_could_be_signed_in_gets_no_line(two_places, closed):
    w = two_places
    if closed == "paused":
        w.repo.bump_membership_session("p-acct", "t-a", status=MembershipStatus.SUSPENDED)
    else:
        w.repo.put_tenant(dataclasses.replace(w.repo.get_tenant("t-a"), status=TenantStatus.SUSPENDED))
    fails(w, "_cas_membership", in_t_a)
    before = len(w.audit.events())
    assert code(lambda: w.idn.end_own_sessions(w.mine)) == "IDN-094"
    assert log_of(w, "t-a", before) == []


def test_a_company_that_may_be_open_gets_its_line(two_places):
    w = two_places
    fails(w, "_cas_membership", lambda *a: in_t_a(*a) and not fails(w, "get_membership"))  # down from there on
    assert code(lambda: w.idn.end_own_sessions(w.mine)) == "IDN-094"
    assert lines(w, "t-a") == [LEFT]


def test_a_session_from_before_signing_out_everywhere_cannot_do_it_again(two_places):
    w = two_places
    fails(w, "_cas_membership", in_t_a)
    assert code(lambda: w.idn.end_own_sessions(w.mine)) == "IDN-094"
    del w.repo.__dict__["_cas_membership"]
    w.clock.advance(60)
    new, at = w.claims("p-acct", "t-b"), w.repo.get_person("p-acct").signed_out_at
    sent, rows = w.invites.create(new, "t-b", OTHER), w.repo.memberships_for_person("p-acct")
    assert code(lambda: w.idn.end_own_sessions(w.stolen)) == "IDN-009"
    assert w.repo.get_person("p-acct").signed_out_at == at and w.repo.memberships_for_person("p-acct") == rows
    e = w.audit.for_tenant("t-a")[-1]
    assert (e.action, e.decision, e.code, e.detail) == (
        "session.revoke_own", "deny", "IDN-009", "reason=signed_out_everywhere")
    w.idn._live_member(new, "t-b")
    w.invites.accept(sent, "p-other")
    w.idn.revoke_sessions(w.stolen, "p-acct", "t-a", "logout")  # it can still be ended where it is left
    assert code(lambda: w.idn._live_member(w.stolen, "t-a")) == "IDN-009"
    w.idn.end_own_sessions(new)  # and the new sign-in does it again
    assert code(lambda: w.idn._live_member(new, "t-b")) == "IDN-009"


def test_a_sign_in_of_the_same_second_needs_one_more_to_sign_out_everywhere(two_places):
    w = two_places
    w.idn.end_own_sessions(w.mine)
    same = w.claims("p-acct")
    assert code(lambda: w.idn.end_own_sessions(same)) == "IDN-009"  # not known which came first
    w.clock.advance(1)
    w.idn.end_own_sessions(w.claims("p-acct"))
    assert code(lambda: w.idn._live_member(same, "t-a")) == "IDN-009"


def test_where_the_companies_cannot_be_listed_the_invites_end_all_the_same(two_places):
    w = two_places
    fails(w, "memberships_for_person")
    assert code(lambda: w.idn.end_own_sessions(w.mine)) == "IDN-094"
    for t in ("t-a", "t-b"):
        assert code(lambda: w.invites.accept(w.sent[t], "p-new")) == "IDN-031"
    assert code(lambda: w.invites.create(w.stolen, "t-a", OTHER)) == "IDN-009"
    assert lines(w, "t-a") == lines(w, "t-b") == []  # not known which companies there are, so no log has a line
    del w.repo.__dict__["memberships_for_person"]
    w.clock.advance(60)
    w.idn.end_own_sessions(w.claims("p-acct"))
    assert (lines(w, "t-a"), lines(w, "t-b")) == ([DONE], [])
    assert code(lambda: w.idn._live_member(w.stolen, "t-a")) == "IDN-009"


def test_what_is_left_is_named_when_more_fails(two_places):
    w = two_places
    for name in ("mark_signed_out", "revoke_family"):
        fails(w, name)
    fails(w, "_cas_membership", in_t_a)
    assert code(lambda: w.idn.end_own_sessions(w.mine)) == "IDN-094"
    assert lines(w, "t-a")[0][4] == "reason=logout left=access,refresh,invites"
    assert code(lambda: w.idn._live_member(w.mine, "t-b")) == "IDN-009"


@pytest.mark.parametrize("log", ["t-a", "t-b"], ids=["where it failed", "where it was started"])
def test_a_log_that_fails_does_not_stop_it(two_places, log):
    w = two_places
    record = w.audit.record

    def down(**k):
        if k["tenant"] == log:
            raise ConnectionError
        return record(**k)
    w.audit.record = down
    fails(w, "_cas_membership", in_t_a)
    assert code(lambda: w.idn.end_own_sessions(w.mine)) == "IDN-094"
    assert code(lambda: w.idn._live_member(w.mine, "t-b")) == "IDN-009"


@pytest.mark.parametrize("name, when", [("families_for", lambda person, tenant: tenant == "t-a"), ("mark_signed_out", lambda *a: True),
                                        ("end_invites", lambda *a: True), ("revoke_family", lambda family: True)])
@pytest.mark.parametrize("act", ["everywhere", "a new second factor"])
def test_another_step_that_fails_spares_no_company(two_places, name, when, act):
    w, marks = two_places, ("mark_signed_out", "end_invites")  # each act has one; every row ends the invites as well
    others = w.login("p-acct", "t-b")
    fails(w, name, when)
    if act == "everywhere":
        got = answer(lambda: w.idn.end_own_sessions(w.mine))
        assert got == (None if name in marks else "IDN-094")  # every row was written: nothing is left
    elif name not in marks:
        with pytest.raises(ConnectionError):
            w.idn._end_person_sessions("p-acct")
    else:
        w.idn._end_person_sessions("p-acct")
    del w.repo.__dict__[name]
    for pair, tenant in ((w.pair, "t-a"), (others, "t-b")):
        assert code(lambda: w.idn.verify_customer_token(pair.access_token, tenant)) == "IDN-009"
        assert answer(lambda: w.idn.refresh(pair.refresh_token, tenant)) in ("IDN-009", "IDN-020")
    assert not [x for x in lines(w, "t-a") if "left=" in x[4]]
    for t in ("t-a", "t-b"):
        assert code(lambda: w.invites.accept(w.sent[t], "p-new")) == "IDN-031"
    assert act == "everywhere" or w.repo.get_person("p-acct").signed_out_at is None


def test_one_refresh_token_that_cannot_be_ended_spares_no_other(two_places):
    w = two_places
    pairs, families = [w.pair, w.login("p-acct"), w.login("p-acct")], []
    fails(w, "_cas_membership", in_t_a)
    fails(w, "revoke_family", lambda family: families.append(family) or len(families) == 1)
    assert code(lambda: w.idn.end_own_sessions(w.mine)) == "IDN-094"
    assert sorted(bool(answer(lambda: w.idn.refresh(p.refresh_token, "t-a") and None)) for p in pairs) in (
        [False, True, True], [True, True, True])  # the fourth sign-in of t-a may be the one


def test_the_time_of_signing_out_everywhere_is_taken_in_the_write_and_never_goes_back(two_places):
    w = two_places
    mark = w.repo.mark_signed_out
    w.repo.mark_signed_out = lambda *a: w.clock.advance(7) or mark(*a)
    w.idn.end_own_sessions(w.mine)
    assert w.repo.get_person("p-acct").signed_out_at == w.clock()
    mark("p-acct", w.clock() - 50)
    assert w.repo.get_person("p-acct").signed_out_at == w.clock()
    assert mark("nobody", w.clock()) is False
    p = w.repo.get_person("p-acct")
    w.repo.put_person(dataclasses.replace(p, display_name="x", signed_out_at=None))  # an import does not know it
    assert w.repo.get_person("p-acct") == dataclasses.replace(p, display_name="x")


@pytest.mark.parametrize("signed_in", [0, None, "9", True], ids=repr)
def test_an_invite_that_does_not_say_when_its_sender_signed_in_counts_only_without_a_mark(two_places, signed_in):
    w = two_places
    h = secret_hash(w.sent["t-a"])
    w.repo._invites[h] = dataclasses.replace(w.repo._invites[h], sender_signed_in=signed_in)
    assert w.repo.invite_refused(w.repo.get_invite(h)) is None
    w.repo.mark_signed_out("p-acct", 0)
    assert w.repo.invite_refused(w.repo.get_invite(h)) == "sender_invites_ended"


def test_a_sign_in_right_after_signing_out_everywhere_is_whole(s):  # noqa: F811
    c, old, new, bump = s.claims("p-acct"), s.login("p-acct"), [], s.repo.bump_membership_session

    def then_a_sign_in(person, tenant, *a, **k):
        done = bump(person, tenant, *a, **k)
        if tenant == "t-a":
            s.clock.advance(1)
            new.append(s.login("p-acct"))
        return done
    s.repo.bump_membership_session = then_a_sign_in
    s.idn.end_own_sessions(c)
    assert code(lambda: s.idn.refresh(old.refresh_token, "t-a")) == "IDN-020"
    s.resolver.permissions[("t-a", "p-acct")] = ANYWHERE
    c = s.idn.verify_customer_token(new[0].access_token, "t-a")
    s.idn.refresh(new[0].refresh_token, "t-a")
    s.invites.accept(s.invites.create(c, "t-a", NEW), "p-new")


def test_the_refusal_says_what_is_left_to_do_in_both_languages():
    assert "IDN-094" in MESSAGES
    assert "Sign in again" in PUBLIC_TEXT["IDN-094"] and "ask an owner" in PUBLIC_TEXT["IDN-094"]
    assert "سجّل الدخول مرة أخرى" in PUBLIC_TEXT_AR["IDN-094"] and "مالك" in PUBLIC_TEXT_AR["IDN-094"]


# --- the time of leaving ----------------------------------------------------------------------------------------------
def test_an_invite_stored_while_its_person_is_being_removed_is_no_way_back(s):  # noqa: F811
    s.add_person("p-away", "away@example.test", mfa=False)
    c, delete, sent = s.claims("p-owner"), s.repo._delete_membership, []
    t = pay(s, "remove", c, "p-away")

    def late(*a):  # after everything the service reads
        s.clock.advance(1)
        sent.append(s.invites.create(s.claims("p-owner"), "t-a", Channel("email", "away@example.test")))
        return delete(*a)
    s.repo._delete_membership = late
    run(s, "remove", c, "p-away", t)
    s.clock.advance(1)
    assert code(lambda: s.invites.accept(sent[0], "p-away")) == "IDN-031"


def test_a_clock_that_fails_in_the_write_removes_nobody(s):  # noqa: F811
    before = everything(s)
    with pytest.raises(ZeroDivisionError):
        s.repo.remove_membership_recording_version("p-clerk", "t-a", at=lambda: 1 // 0)
    assert everything(s) == before


# --- the version an invite carries ------------------------------------------------------------------------------------
@pytest.mark.parametrize("version", [0, -1, 2, None, "1", True, 1.0], ids=repr)
def test_an_invite_of_a_version_that_cannot_be_right_lets_nobody_in(s, version):  # noqa: F811
    secret = s.invites.create(s.claims("p-owner"), "t-a", NEW)
    h = secret_hash(secret)
    s.repo._store_membership(dataclasses.replace(s.repo.get_membership("p-owner", "t-a"), invites_from_session=0))
    s.repo._invites[h] = dataclasses.replace(s.repo._invites[h], sender_session=version)
    assert code(lambda: s.invites.accept(secret, "p-new")) == "IDN-031"
    s.repo._invites[h] = dataclasses.replace(s.repo._invites[h], sender_session=1)
    s.invites.accept(secret, "p-new")


def test_the_store_itself_leaves_the_invites_of_an_earlier_membership_ended(s):  # noqa: F811
    secret = s.invites.create(s.claims("p-owner"), "t-a", NEW)
    s.repo.remove_membership_recording_version("p-owner", "t-a", at=s.clock())
    s.repo.put_membership(Membership("p-owner", "t-a", session_version=2))  # whoever stores it does not have to know
    assert s.repo.get_membership("p-owner", "t-a").invites_from_session == 2
    assert code(lambda: s.invites.accept(secret, "p-new")) == "IDN-031"
