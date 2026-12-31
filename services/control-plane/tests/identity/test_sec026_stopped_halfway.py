"""SEC-026: a removal, a sign-out, a suspension, a role change or a joining that stops halfway leaves the person fully in
or fully out: sessions, invites and the membership say the same. Each act is cut at every step it asks of the store."""
import dataclasses

import pytest
from conftest import ADMIN, OWNER, SALES, World
from mfa_helpers import MfaWorld
from test_plt034 import code
from test_sec026_caller_checks import LOST, alone, pay, run, s  # noqa: F401  (s is a fixture)
from test_sec026_reasons_and_roles import change
from test_sec026_role_scope import hold

from identity import Channel, IdentityError, Membership, MembershipStatus
from identity.bindings import ROLE_GRANT, ROLE_REMOVE, SESSION_REVOKE, member_act_digest, role_change_digest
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
    "a role taken": ("p-admin", moves(ROLE_REMOVE, "p-admin", ADMIN), False),
    "an owner role taken": ("p-owner2", moves(ROLE_REMOVE, "p-owner2", OWNER), False),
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
    assert works(lambda: w.invites.accept(sent, "p-new")) is (same or is_in and not ends_invites)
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
def test_a_company_whose_row_cannot_be_written_does_not_spare_the_others(s):  # noqa: F811
    before = s.repo.get_membership("p-acct", "t-b").session_version
    c, write = s.claims("p-acct"), s.repo._cas_membership

    def broken(expected, new):
        if expected.tenant_id == "t-a":
            raise ConnectionError
        return write(expected, new)
    s.repo._cas_membership = broken
    pair = s.login("p-acct")
    with pytest.raises(ConnectionError):
        s.idn.end_own_sessions(c)
    assert s.repo.get_membership("p-acct", "t-b").session_version == before + 1
    assert code(lambda: s.idn.refresh(pair.refresh_token, "t-a")) == "IDN-020"  # what is left there ends by itself


def test_a_sign_in_right_after_signing_out_everywhere_is_whole(s):  # noqa: F811
    c, old, new, bump = s.claims("p-acct"), s.login("p-acct"), [], s.idn._bump_all

    def then_a_sign_in(*a, **k):
        bump(*a, **k)
        new.append(s.login("p-acct"))
    s.idn._bump_all = then_a_sign_in
    s.idn.end_own_sessions(c)
    assert code(lambda: s.idn.refresh(old.refresh_token, "t-a")) == "IDN-020"
    s.idn.verify_customer_token(new[0].access_token, "t-a")
    s.idn.refresh(new[0].refresh_token, "t-a")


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
