"""PLT-047: the feature-flag approval asks identity at decision time whether the approver is the same human as the
proposer (link group in either direction, through a chain, or a shared verified channel) and refuses, failing
closed on a lookup error. A refused approver neither applies nor burns the proposal. Synthetic data only."""
import dataclasses

import pytest

from featureflags import FlagError
from identity import Channel, StaffIdentity
from identity.tokens import PrincipalKind, decode, encode


def row(w, sid, **kw):
    cur = w.repo.get_staff(sid)  # the sessions stay as they are: ended ones would refuse first
    w.repo._store_staff(StaffIdentity(sid, sid, mfa_enrolled=True,  # unchecked test write
                                      session_version=cur.session_version if cur else 1, **kw))


def err(fn):
    with pytest.raises(FlagError) as e:
        fn()
    return e.value.code


def propose(w):
    return w.admin.propose(w.fresh("s-1"), "global", "approved rollout", key="pay.run_batching")


def on(w):
    return w.store.get_flag("pay.run_batching").global_value is True


@pytest.mark.parametrize("setup", [
    lambda w: row(w, "s-2", linked_staff_ids=frozenset({"s-1"})),                 # approver lists proposer
    lambda w: row(w, "s-1", linked_staff_ids=frozenset({"s-2"})),                 # proposer lists approver
    lambda w: (row(w, "s-3", linked_staff_ids=frozenset({"s-1", "s-2"}))),        # a third account joins them
    lambda w: (row(w, "s-1", verified_channels=frozenset({Channel("email", "x@example.test")})),
               row(w, "s-2", verified_channels=frozenset({Channel("email", "X@example.test")}))),
])
def test_same_human_approver_is_refused_and_does_not_burn(w, setup):
    p = propose(w)
    setup(w)  # links appear after the proposal: checked at decision time
    assert err(lambda: w.admin.approve(w.fresh("s-2"), p.proposal_id)) == "FLG-012"
    assert not on(w)
    assert [d["code"] for d in w.store.denials()][-1] == "FLG-012"
    # the proposal is still live for a genuinely different person
    w.roles.held.add(("s-4", "platform_admin"))
    row(w, "s-4")
    w.enrol("s-4")
    w.admin.approve(w.fresh("s-4"), p.proposal_id)
    assert on(w)


def test_lookup_error_fails_closed(w):
    p = propose(w)
    row(w, "s-2", linked_staff_ids=frozenset({"s-gone"}))  # dangling link: the group cannot be read
    assert err(lambda: w.admin.approve(w.fresh("s-2"), p.proposal_id)) == "FLG-012"
    assert not on(w)


def test_store_error_in_the_lookup_fails_closed(w):
    p = propose(w)

    def boom(*a, **k):
        raise RuntimeError("store down")
    w.repo.staff_linking_to = boom
    assert err(lambda: w.admin.approve(w.fresh("s-2"), p.proposal_id)) == "FLG-012"
    assert not on(w)


def test_unrelated_approver_still_applies(w):
    p = propose(w)
    w.admin.approve(w.fresh("s-2"), p.proposal_id)
    assert on(w)


def test_release_of_platform_kill_uses_the_same_rule(w):
    w.admin.engage_kill(w.fresh("s-3"), "platform", "incident 1")
    p = w.admin.propose(w.fresh("s-1"), "release_platform_kill", "all clear")
    row(w, "s-2", linked_staff_ids=frozenset({"s-1"}))
    assert err(lambda: w.admin.approve(w.fresh("s-2"), p.proposal_id)) == "FLG-012"
    assert w.store.kill_state().platform is True


def test_approver_who_is_the_targeted_user_is_refused(w):
    # a user rule for the approver's own customer account: the approver is a party
    row(w, "s-2", linked_person_ids=frozenset({"u-1"}))
    p = w.admin.propose(w.fresh("s-1"), "user", "approved rollout", key="pay.run_batching",
                        tenant_id="t-a", user_id="u-1")
    assert err(lambda: w.admin.approve(w.fresh("s-2"), p.proposal_id)) == "FLG-012"
    assert ("t-a", "u-1") not in w.store.get_flag("pay.run_batching").users


# -- review of #629 (Eldon line-by-line, items 2, 3, 5, 6, 11) -------------------------
def test_non_bool_identity_answer_refuses(w):
    p = propose(w)
    w.idn.same_human_as_any = lambda *a: "no"
    assert err(lambda: w.admin.approve(w.fresh("s-2"), p.proposal_id)) == "FLG-012"
    assert not on(w)


def test_proposer_without_a_staff_row_refuses(w):
    p = propose(w)
    del w.repo._staff["s-1"]
    assert err(lambda: w.admin.approve(w.fresh("s-2"), p.proposal_id)) == "FLG-012"
    assert w.store.denials()[-1]["reason"] == "link_lookup"


def test_same_person_and_lookup_failure_are_recorded_apart(w):
    p = propose(w)
    row(w, "s-2", linked_staff_ids=frozenset({"s-1"}))
    err(lambda: w.admin.approve(w.fresh("s-2"), p.proposal_id))
    assert w.store.denials()[-1]["reason"] == "same_person"


def test_take_proposal_needs_the_same_person_check(w):
    p = propose(w)
    with pytest.raises(FlagError) as e:
        w.store.take_proposal(p.proposal_id, w.clock(), not_by="s-2")
    assert e.value.code == "FLG-012"
    assert w.store.take_proposal(p.proposal_id, w.clock(), not_by="s-2", same_human=lambda prop: False) is not None


def test_expired_proposal_is_expired_for_everyone(w):
    p = propose(w)
    row(w, "s-2", linked_staff_ids=frozenset({"s-1"}))
    w.clock.advance(901)
    assert err(lambda: w.admin.approve(w.fresh("s-2"), p.proposal_id)) == "FLG-015"


# -- partner review of #629, Medium 2 and Low 7 ------------------------------------
def _never_asks(w, real, pid, now, not_by, ask, pay):
    return real(pid, now, not_by=not_by, same_human=lambda p: False, pay=pay)


def _ignores_the_answer(w, real, pid, now, not_by, ask, pay):
    ask(w.store._proposals[pid])
    return real(pid, now, not_by=not_by, same_human=lambda p: False, pay=pay)


def _asks_about_another_proposal(w, real, pid, now, not_by, ask, pay):
    w.roles.held.add(("s-3", "platform_admin"))  # so that the answer about the other one is a clean False
    ask(dataclasses.replace(w.store._proposals[pid], proposer="s-3"))
    return real(pid, now, not_by=not_by, same_human=lambda p: False, pay=pay)


def _asks_twice_keeps_the_false(w, real, pid, now, not_by, ask, pay):
    p = w.store._proposals[pid]
    ask(p)  # True: the approver is the proposer's person
    row(w, "s-2")  # the link is gone before the second question
    ask(p)  # False now; the earlier True must still refuse
    return real(pid, now, not_by=not_by, same_human=lambda q: False, pay=pay)


def _asks(w, real, pid, now, not_by, ask, pay):
    return real(pid, now, not_by=not_by, same_human=ask, pay=pay)


def _store_that(w, fake):
    real = w.store.take_proposal
    w.store.take_proposal = lambda pid, now, not_by=None, same_human=None, pay=None: fake(
        w, real, pid, now, not_by, same_human, pay)


@pytest.mark.parametrize("fake", [_never_asks, _ignores_the_answer, _asks_about_another_proposal,
                                  _asks_twice_keeps_the_false])
def test_approval_refuses_unless_the_store_got_a_false_answer_for_it(w, fake):
    p = propose(w)
    row(w, "s-2", linked_staff_ids=frozenset({"s-1"}))  # the approver is the proposer's person
    _store_that(w, fake)
    assert err(lambda: w.admin.approve(w.fresh("s-2"), p.proposal_id)) == "FLG-012"
    assert not on(w)
    assert w.store.denials()[-1]["reason"] == "not_asked"


def test_unrelated_approver_applies_through_a_store_that_asks(w):
    p = propose(w)
    _store_that(w, _asks)
    w.admin.approve(w.fresh("s-2"), p.proposal_id)
    assert on(w)


def test_service_kind_staff_claims_cannot_approve(w):
    # a staff-realm token of kind service that also claims MFA: refused for its kind
    p = propose(w)
    w.clock.advance(1)
    now = w.clock()
    tok, _ = encode(w.idn.staff, subject="s-2", tenant=None, session_version=w.repo.get_staff("s-2").session_version,
                    mfa_satisfied=True, auth_time=now, now=now,
                    kind=PrincipalKind.SERVICE, session_id="s")
    svc = decode(tok, w.idn.staff, now=now, tenant=None)
    assert err(lambda: w.admin.approve(svc, p.proposal_id)) == "FLG-010"
    assert not on(w)
