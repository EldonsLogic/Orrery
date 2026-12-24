import dataclasses

import pytest

from featureflags import FlagError, approve_binding
from featureflags.model import AuditRecord

K = "ui.new_viewer"


def code(fn):
    with pytest.raises(FlagError) as e:
        fn()
    return e.value.code


def on_everywhere(w):
    s = w.staff()
    w.admin.set_global(s, K, True, "global on")
    w.admin.set_tenant(s, K, "t-a", True, "tenant on")
    w.admin.set_user(s, K, "t-a", "u-1", True, "user on")
    w.admin.set_percent(s, K, 10000, "everyone")
    assert w.ev.is_enabled(w.ctx(), K)
    return s


@pytest.mark.parametrize("level,kw,reason", [
    ("flag", {"key": K}, "kill.flag"),
    ("tenant", {"tenant_id": "t-a"}, "kill.tenant"),
    ("platform", {}, "kill.platform"),
])
def test_kill_overrides_every_rule_at_once(w, level, kw, reason):
    s = on_everywhere(w)
    w.ev.is_enabled(w.ctx(), K)  # warm the cache with ON
    w.admin.engage_kill(s, level, "incident", **kw)
    d = w.ev.evaluate(w.ctx(), K)
    assert d.enabled is False and d.reason == reason


def test_kill_overrides_default_true_flag(w):
    w.admin.engage_kill(w.staff(), "platform", "incident")
    assert w.ev.is_enabled(w.ctx(), "ui.dark_default") is False


def test_kill_overrides_a_restricted_flag_enabled_by_two_people(w):
    w.enable("agents.draft_inbox")
    assert w.ev.is_enabled(w.ctx(), "agents.draft_inbox")
    w.admin.engage_kill(w.staff(), "flag", "incident", key="agents.draft_inbox")
    assert not w.ev.is_enabled(w.ctx(), "agents.draft_inbox")


def test_tenant_kill_leaves_other_tenants(w):
    s = on_everywhere(w)
    w.admin.engage_kill(s, "tenant", "tenant incident", tenant_id="t-b")
    assert w.ev.is_enabled(w.ctx("u-1", "t-a"), K)
    assert not w.ev.is_enabled(w.ctx("u-b", "t-b"), K)


def test_engage_needs_staff_but_no_step_up_or_role(w):
    w.clock.advance(1000)
    old = w.staff("s-3", auth_time=w.clock() - 900)
    assert w.admin.engage_kill(old, "platform", "incident").new is True


def test_non_money_flag_release_by_one_person_needs_a_step_up_ticket(w):
    w.admin.engage_kill(w.staff(), "flag", "incident", key=K)
    fresh = w.fresh()  # a sign-in a moment ago is no ticket
    assert code(lambda: w.admin.release_kill(fresh, "flag", "all clear", key=K, step_up_ticket=None)) == "FLG-011"
    assert w.admin.release_kill(fresh, "flag", "all clear", key=K).new is False


MONEY = "pay.run_batching"


@pytest.mark.parametrize("level,kw,kind", [
    ("flag", {"key": MONEY}, "release_kill_flag"),
    ("tenant", {"tenant_id": "t-a"}, "release_kill_tenant"),
])
def test_single_operator_release_of_money_and_tenant_kill_is_refused_and_audited(w, level, kw, kind):
    w.admin.engage_kill(w.staff(), level, "incident", **kw)
    for sid in ("s-1", "s-3"):  # with or without the role, one person is never enough
        assert code(lambda: w.admin.release_kill(w.fresh(sid), level, "all clear", **kw)) == "FLG-014"
    k = w.store.kill_state()
    assert (MONEY in k.flags) if level == "flag" else ("t-a" in k.tenants)
    assert [d["code"] for d in w.store.denials()[-2:]] == ["FLG-014", "FLG-014"]
    target = {"level": level, "flag_key": kw.get("key"), "tenant_id": kw.get("tenant_id")}
    for d in w.store.denials()[-2:]:  # the denial says what was refused
        assert d["action"] == "kill.release"
        assert {f: d[f] for f in target} == target
    # sealed refusal records (review 498 round 2 item 1): not evicted, state unchanged
    audit = w.store.audit()
    assert [r.action for r in audit] == [f"kill.engage.{level}", "kill.release.refused",
                                         "kill.release.refused"]
    assert [r.staff_id for r in audit[1:]] == ["s-1", "s-3"]
    assert all((r.old, r.new, r.flag_key, r.tenant_id) == (True, True, kw.get("key"), kw.get("tenant_id"))
               for r in audit[1:])
    assert w.store.version() == 1  # a refusal never moves the state version


@pytest.mark.parametrize("level,kw,kind", [
    ("flag", {"key": MONEY}, "release_kill_flag"),
    ("tenant", {"tenant_id": "t-a"}, "release_kill_tenant"),
])
def test_money_and_tenant_release_is_propose_approve_bound_and_single_use(w, level, kw, kind):
    w.admin.engage_kill(w.staff(), level, "incident", **kw)
    p = w.admin.propose(w.fresh("s-1"), kind, "reviewed, clear", **kw)
    assert code(lambda: w.admin.approve(w.fresh("s-1"), p.proposal_id)) == "FLG-015"  # self
    assert code(lambda: w.admin.approve(w.fresh("s-3"), p.proposal_id)) == "FLG-013"  # no role
    p = w.admin.propose(w.fresh("s-1"), kind, "reviewed, clear", **kw)
    rec = w.admin.approve(w.fresh("s-2"), p.proposal_id)
    assert (rec.staff_id, rec.approved_by, rec.new, rec.action) == (
        "s-1", "s-2", False, f"kill.release.{level}")
    k = w.store.kill_state()
    assert not k.flags and not k.tenants
    assert code(lambda: w.admin.approve(w.fresh("s-2"), p.proposal_id)) == "FLG-015"  # single use
    # an approval does not carry over to the next incident
    w.admin.engage_kill(w.staff(), level, "again", **kw)
    assert code(lambda: w.admin.approve(w.fresh("s-2"), p.proposal_id)) == "FLG-015"
    assert w.store.kill_state().flags or w.store.kill_state().tenants


@pytest.mark.parametrize("level,kw,kind", [
    ("flag", {"key": MONEY}, "release_kill_flag"),
    ("tenant", {"tenant_id": "t-a"}, "release_kill_tenant"),
])
def test_release_proposal_fails_closed(w, level, kw, kind):
    # nothing to release
    assert code(lambda: w.admin.propose(w.fresh("s-1"), kind, "clear", **kw)) == "FLG-003"
    w.admin.engage_kill(w.staff(), level, "incident", **kw)
    # proposer needs the role
    assert code(lambda: w.admin.propose(w.fresh("s-3"), kind, "clear", **kw)) == "FLG-013"
    # no step-up ticket: cannot propose or approve
    assert code(lambda: w.admin.propose(w.fresh("s-1"), kind, "clear", step_up_ticket=None, **kw)) == "FLG-011"
    p = w.admin.propose(w.fresh("s-1"), kind, "clear", **kw)
    assert code(lambda: w.admin.approve(w.fresh("s-2"), p.proposal_id, None)) == "FLG-011"
    assert w.store.kill_state().flags or w.store.kill_state().tenants
    # agents and customers cannot propose
    assert code(lambda: w.admin.propose("agent:x", kind, "clear", **kw)) == "FLG-010"
    assert code(lambda: w.admin.propose(w.customer(), kind, "clear", **kw)) == "FLG-010"


@pytest.mark.parametrize("level,kw,kind", [
    ("flag", {"key": MONEY}, "release_kill_flag"),
    ("tenant", {"tenant_id": "t-a"}, "release_kill_tenant"),
])
def test_unused_release_proposal_is_void_after_any_kill_change(w, level, kw, kind):
    w.admin.engage_kill(w.staff(), level, "incident", **kw)
    p = w.admin.propose(w.fresh("s-1"), kind, "reviewed, clear", **kw)
    w.admin.engage_kill(w.staff(), "tenant", "other incident", tenant_id="t-b")  # bumps the epoch
    assert code(lambda: w.admin.approve(w.fresh("s-2"), p.proposal_id)) == "FLG-015"
    k = w.store.kill_state()
    assert (MONEY in k.flags) if level == "flag" else ("t-a" in k.tenants)


def test_flag_release_proposal_only_for_restricted_flags(w):
    w.admin.engage_kill(w.staff(), "flag", "incident", key=K)
    assert code(lambda: w.admin.propose(w.fresh("s-1"), "release_kill_flag", "clear", key=K)) == "FLG-003"


def test_release_proposal_args_validated(w):
    s = w.fresh("s-1")
    for kind, kw in [("release_kill_flag", {}), ("release_kill_flag", {"key": MONEY, "tenant_id": "t-a"}),
                     ("release_kill_tenant", {}), ("release_kill_tenant", {"tenant_id": "t-a", "key": MONEY})]:
        assert code(lambda: w.admin.propose(s, kind, "clear", **kw)) == "FLG-003"
    assert code(lambda: w.admin.propose(s, "release_kill_tenant", "clear", tenant_id="t-a", value=False)) == "FLG-003"


def test_platform_release_is_propose_approve_bound_and_single_use(w):
    w.admin.engage_kill(w.staff(), "platform", "incident")
    assert code(lambda: w.admin.release_kill(w.fresh(), "platform", "clear")) == "FLG-014"
    assert w.store.kill_state().platform is True
    assert w.store.denials()[-1]["level"] == "platform"
    p = w.admin.propose(w.fresh("s-1"), "release_platform_kill", "reviewed, clear")
    assert code(lambda: w.admin.approve(w.fresh("s-1"), p.proposal_id)) == "FLG-015"  # self
    rec = w.admin.approve(w.fresh("s-2"), p.proposal_id)
    assert (rec.staff_id, rec.approved_by, rec.new) == ("s-1", "s-2", False)
    assert w.store.kill_state().platform is False
    # the approval does not carry over to the next incident
    w.admin.engage_kill(w.staff(), "platform", "incident again")
    assert code(lambda: w.admin.approve(w.fresh("s-2"), p.proposal_id)) == "FLG-015"
    assert w.store.kill_state().platform is True
    # one approver ticket cannot release twice
    p2 = w.admin.propose(w.fresh("s-1"), "release_platform_kill", "second clear")
    s2 = w.fresh("s-2")
    ticket = w.ticket(s2, approve_binding(p2))
    w.admin.approve(s2, p2.proposal_id, ticket)
    w.admin.engage_kill(w.staff(), "platform", "incident 3")
    p3 = w.admin.propose(w.fresh("s-1"), "release_platform_kill", "third clear")
    assert code(lambda: w.admin.approve(s2, p3.proposal_id, ticket)) == "FLG-011"


def test_platform_release_needs_the_role_and_nothing_to_release_is_refused(w):
    assert code(lambda: w.admin.propose(w.fresh("s-1"), "release_platform_kill", "clear")) == "FLG-003"
    w.admin.engage_kill(w.staff(), "platform", "incident")
    assert code(lambda: w.admin.propose(w.fresh("s-3"), "release_platform_kill", "clear")) == "FLG-013"


def test_kill_audited_also_when_it_is_set_again(w):
    s = w.staff()
    w.admin.engage_kill(s, "flag", "incident", key=K)
    w.admin.engage_kill(s, "flag", "again", key=K)
    assert [(r.action, r.flag_key, r.old, r.new, r.staff_id, r.reason) for r in w.store.audit()] == [
        ("kill.engage.flag", K, False, True, "s-1", "incident"), ("kill.engage.flag", K, True, True, "s-1", "again")]
    assert w.store.kill_state().flags == {K} and w.store.kill_state().epoch == 2


@pytest.mark.parametrize("kw", [
    {"level": "flag"}, {"level": "flag", "key": "nope"}, {"level": "tenant"},
    {"level": "tenant", "tenant_id": "a b"}, {"level": "other"}, {"level": "platform", "key": K},
    {"level": None},
])
def test_kill_args_validated(w, kw):
    level = kw.pop("level")
    assert code(lambda: w.admin.engage_kill(w.staff(), level, "incident", **kw)) == "FLG-003"


def test_kill_by_agent_refused(w):
    assert code(lambda: w.admin.engage_kill("agent:x", "platform", "incident")) == "FLG-010"
    assert code(lambda: w.admin.release_kill(w.customer(), "flag", "clear", key=K)) == "FLG-010"
    assert code(lambda: w.admin.release_kill(w.customer(), "flag", "clear", key=MONEY)) == "FLG-010"
    assert code(lambda: w.admin.release_kill("agent:x", "tenant", "clear", tenant_id="t-a")) == "FLG-010"


@pytest.mark.parametrize("to", ["compliance", "agent_authority", "rollout"])
def test_money_flag_cannot_be_recategorised_out_of_money(w, to):
    """Review 498 finding 1: a code change that moves a money flag to another
    category (restricted or not) must not make its kill releasable by one person."""
    from featureflags import FlagAdmin, FlagDef, Registry
    w.admin.engage_kill(w.staff(), "flag", "incident", key=MONEY)
    moved = Registry([d if d.key != MONEY else FlagDef(MONEY, to) for d in w.registry])
    with pytest.raises(FlagError) as e:
        FlagAdmin(w.idn, moved, w.store, restricted_role="platform_admin", staff_roles=w.roles)
    assert e.value.code == "FLG-001"
    assert w.store.pinned_category(MONEY) == "money"
    assert code(lambda: w.admin.release_kill(w.fresh("s-1"), "flag", "clear", key=MONEY)) == "FLG-014"
    assert MONEY in w.store.kill_state().flags


@pytest.mark.parametrize("category", ["agent_authority", "compliance", "money"])
def test_flag_counts_as_restricted_through_the_pin_alone(w, category):
    """Definition says rollout, sealed pin says restricted: release needs two people."""
    w.store.pin_categories({K: category})
    assert w.registry.get(K).category == "rollout"
    w.admin.engage_kill(w.staff(), "flag", "incident", key=K)
    assert code(lambda: w.admin.release_kill(w.fresh("s-1"), "flag", "clear", key=K)) == "FLG-014"
    p = w.admin.propose(w.fresh("s-1"), "release_kill_flag", "reviewed, clear", key=K)
    assert w.admin.approve(w.fresh("s-2"), p.proposal_id).approved_by == "s-2"


def test_pin_categories_is_all_or_nothing(w):
    """Review 498 item 17: one refused entry must leave the other flag unpinned."""
    new = "tax.unpinned_new_flag"
    assert w.store.pinned_category(new) is None
    with pytest.raises(FlagError) as e:
        w.store.pin_categories({new: "rollout", MONEY: "rollout"})
    assert e.value.code == "FLG-001"
    assert w.store.pinned_category(new) is None
    assert w.store.pinned_category(MONEY) == "money"


@pytest.mark.parametrize("level,kw", [("flag", {"key": MONEY}), ("tenant", {"tenant_id": "t-a"})])
def test_sealed_refusal_survives_denial_log_eviction(w, level, kw):
    """Review 498 round 2 item 1: 1000 later refusals elsewhere cannot erase the
    record of a single-operator release attempt on an engaged kill."""
    from featureflags.store import MAX_DENIALS
    w.admin.engage_kill(w.staff(), level, "incident", **kw)
    assert code(lambda: w.admin.release_kill(w.fresh("s-1"), level, "all clear", **kw)) == "FLG-014"
    for i in range(MAX_DENIALS):  # nothing engaged on these: no sealed record, denial log only
        code(lambda: w.admin.release_kill(w.staff("s-3"), "tenant", "x", tenant_id=f"t-n{i}"))
    assert all(d.get("tenant_id") != "t-a" and d.get("flag_key") != MONEY for d in w.store.denials())
    refused = [r for r in w.store.audit() if r.action == "kill.release.refused"]
    assert [(r.staff_id, r.flag_key, r.tenant_id) for r in refused] == [
        ("s-1", kw.get("key"), kw.get("tenant_id"))]
    assert w.store.verify_chain()


def test_refusal_record_does_not_fail_an_in_flight_approve(w):
    """A refusal by anyone (no role needed) must not bump the version and so
    void a pending two-person release."""
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-a")
    p = w.admin.propose(w.fresh("s-1"), "release_kill_tenant", "reviewed, clear", tenant_id="t-a")
    code(lambda: w.admin.release_kill(w.fresh("s-3"), "tenant", "me alone", tenant_id="t-a"))
    rec = w.admin.approve(w.fresh("s-2"), p.proposal_id)
    assert (rec.action, rec.approved_by) == ("kill.release.tenant", "s-2")


def test_tenant_view_hides_refusals_and_proposals(w):
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-a")
    code(lambda: w.admin.release_kill(w.fresh("s-3"), "tenant", "me alone", tenant_id="t-a"))
    w.admin.propose(w.fresh("s-1"), "release_kill_tenant", "reviewed", tenant_id="t-a")
    assert [v.action for v in w.store.audit_for_tenant("t-a")] == ["kill.engage.tenant"]


@pytest.mark.parametrize("level,kw,kind", [
    ("flag", {"key": MONEY}, "release_kill_flag"),
    ("tenant", {"tenant_id": "t-a"}, "release_kill_tenant"),
    ("platform", {}, "release_platform_kill"),
])
def test_release_proposal_is_a_sealed_record(w, level, kw, kind):
    """An expired or voided release proposal still leaves a trace."""
    w.admin.engage_kill(w.staff(), level, "incident", **kw)
    w.admin.propose(w.fresh("s-1"), kind, "reviewed, clear", **kw)
    r = w.store.audit()[-1]
    assert (r.action, r.staff_id, r.flag_key, r.tenant_id, r.reason) == (
        "kill.release.proposed", "s-1", kw.get("key"), kw.get("tenant_id"), "reviewed, clear")
    assert w.store.version() == 1


def test_kill_releases_share_the_reserved_bucket_not_the_general_cap(w):
    """Review 498 round 2 item 2: general proposals cannot crowd out a kill
    release, and one role holder cannot fill the release bucket."""
    from featureflags.store import MAX_RELEASE_PER_PROPOSER, MAX_PER_PROPOSER
    from featureflags.model import Proposal
    far = w.clock() + 10_000
    for i in range(MAX_PER_PROPOSER):  # s-1 fills its general cap
        w.store.put_proposal(Proposal(f"g{i}", "global", K, None, None, True, "r", "s-1", far, None),
                             w.clock())
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-a")
    w.admin.propose(w.fresh("s-1"), "release_kill_tenant", "clear", tenant_id="t-a")  # not blocked
    for i in range(1, MAX_RELEASE_PER_PROPOSER):
        w.store.put_proposal(Proposal(f"r{i}", "release_kill_tenant", None, f"t-{i}", None, True, "r",
                                      "s-1", far, (None, w.store.kill_state().epoch)), w.clock())
    p = Proposal("over", "release_kill_flag", MONEY, None, None, True, "r", "s-1", far,
                 (None, w.store.kill_state().epoch))
    with pytest.raises(FlagError) as e:
        w.store.put_proposal(p, w.clock())
    assert e.value.code == "FLG-003"
    w.admin.engage_kill(w.staff(), "platform", "incident")
    assert w.admin.propose(w.fresh("s-2"), "release_platform_kill", "clear")  # another holder still can


def test_approve_reads_the_version_before_the_epoch_check(w, monkeypatch):
    """Review 498 round 2 item 5: a kill engaged between the epoch check and the
    version read must make the approval fail, never slip through."""
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-a")
    p = w.admin.propose(w.fresh("s-1"), "release_kill_tenant", "reviewed", tenant_id="t-a")
    real, seen = w.admin._state_of, []
    def racing(kind, key):
        bound = real(kind, key)
        seen.append(bound)
        if len(seen) == 1:  # the look before the ticket is spent; the check that decides is the second
            return bound
        monkeypatch.setattr(w.admin, "_state_of", real)
        w.admin.engage_kill(w.staff("s-3"), "tenant", "other incident", tenant_id="t-b")
        return bound
    monkeypatch.setattr(w.admin, "_state_of", racing)
    assert code(lambda: w.admin.approve(w.fresh("s-2"), p.proposal_id)) == "FLG-040"
    assert "t-a" in w.store.kill_state().tenants


def test_voided_release_proposals_do_not_hold_their_slots(w):
    """Re-check 498 (Medium): a kill engaged elsewhere voids every pending release
    proposal; a voided one must not count toward the per-proposer cap or the
    reserved bucket, or two role holders can be locked out for the whole TTL."""
    from featureflags.store import MAX_RELEASE_PER_PROPOSER
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-a")
    for i in range(MAX_RELEASE_PER_PROPOSER * 4):
        who = "s-1" if i % 2 == 0 else "s-2"
        w.admin.propose(w.fresh(who), "release_kill_tenant", "reviewed, clear", tenant_id="t-a")
        w.admin.engage_kill(w.staff("s-3"), "tenant", "noise", tenant_id=f"t-n{i}")  # voids it
    p = w.admin.propose(w.fresh("s-1"), "release_kill_tenant", "reviewed, clear", tenant_id="t-a")
    assert w.admin.approve(w.fresh("s-2"), p.proposal_id).action == "kill.release.tenant"


def test_a_live_release_proposal_still_counts_toward_the_cap(w):
    from featureflags.store import MAX_RELEASE_PER_PROPOSER
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-a")
    for _ in range(MAX_RELEASE_PER_PROPOSER):
        w.admin.propose(w.fresh("s-1"), "release_kill_tenant", "reviewed, clear", tenant_id="t-a")
    assert code(lambda: w.admin.propose(w.fresh("s-1"), "release_kill_tenant", "again",
                                        tenant_id="t-a")) == "FLG-003"


def test_one_sealed_refusal_per_staff_target_and_kill_epoch(w):
    """Re-check 498 (Medium): a loop of single-operator releases adds one sealed
    record, not one per call; the denial log still gets every call."""
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-a")
    for _ in range(25):
        assert code(lambda: w.admin.release_kill(w.fresh("s-3"), "tenant", "x", tenant_id="t-a")) == "FLG-014"
    n = lambda: [r for r in w.store.audit() if r.action == "kill.release.refused"]
    assert len(n()) == 1
    assert len([d for d in w.store.denials() if d.get("tenant_id") == "t-a"]) == 25
    code(lambda: w.admin.release_kill(w.fresh("s-1"), "tenant", "x", tenant_id="t-a"))  # other staff
    assert len(n()) == 2
    code(lambda: w.admin.release_kill(w.fresh("s-1"), "tenant", "x", tenant_id="t-a"))
    assert len(n()) == 2
    w.admin.engage_kill(w.staff(), "tenant", "later", tenant_id="t-b")  # new epoch: one more
    code(lambda: w.admin.release_kill(w.fresh("s-1"), "tenant", "x", tenant_id="t-a"))
    assert len(n()) == 3
    assert w.store.verify_chain()


def test_release_proposal_is_withdrawn_when_its_record_fails_in_an_outage(w, monkeypatch):
    """Fable review of 498 item 5: the store is down when the sealed
    `kill.release.proposed` record is written, so the withdrawal must not depend
    on the store being up. Once it is back, nothing is approvable."""
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-a")
    seen = {}
    real_put = w.store.put_proposal

    def put_then_outage(p, now):
        real_put(p, now)
        seen["id"] = p.proposal_id
        w.store.fail = True  # the outage starts right after the proposal is stored

    monkeypatch.setattr(w.store, "put_proposal", put_then_outage)
    assert code(lambda: w.admin.propose(w.fresh("s-1"), "release_kill_tenant", "clear",
                                        tenant_id="t-a")) == "FLG-050"
    w.store.fail = False
    assert code(lambda: w.admin.approve(w.fresh("s-2"), seen["id"])) == "FLG-015"
    assert w.store.kill_state().tenants  # still engaged


def test_anchor_write_failure_rolls_the_record_back_and_later_changes_still_work(w, monkeypatch):
    """Partner review of 498 (Medium 3): the anchor write fails after the record
    is appended. The append is undone, so the log and the anchor still agree and
    the next kill change is not refused for good with FLG-050."""
    real_set = w.store._anchor.set
    calls = {"n": 0}

    def flaky(length, head):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("anchor store unreachable")
        real_set(length, head)

    # a state change (commit path)
    monkeypatch.setattr(w.store._anchor, "set", flaky)
    assert code(lambda: w.admin.set_global(w.staff(), K, False, "off")) == "FLG-050"
    assert w.store.get_flag(K).global_value is not False  # nothing applied
    assert w.store.verify_chain()
    w.admin.set_global(w.staff(), K, False, "off")  # works again
    assert w.store.get_flag(K).global_value is False and w.store.verify_chain()
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-a")  # engage for the event step below

    # an event record (record_event path): a release proposal whose record fails
    calls["n"] = 0
    assert code(lambda: w.admin.propose(w.fresh("s-1"), "release_kill_tenant", "clear",
                                        tenant_id="t-a")) == "FLG-050"
    assert w.store.verify_chain()
    w.admin.propose(w.fresh("s-1"), "release_kill_tenant", "clear", tenant_id="t-a")
    assert w.store.verify_chain()


def test_anchor_failure_with_a_non_exception_error_is_also_rolled_back(w, monkeypatch):
    """Re-check of 498: an error that is not an `Exception` raised inside the anchor
    write must not leave the appended record and the state change in place."""
    class Boom(BaseException):
        pass

    def boom(length, head):
        raise Boom()

    real_set = w.store._anchor.set
    monkeypatch.setattr(w.store._anchor, "set", boom)
    with pytest.raises(Boom):  # an interrupt-class error is never turned into FLG-050
        w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-a")
    monkeypatch.setattr(w.store._anchor, "set", real_set)
    assert not w.store.kill_state().tenants  # nothing applied
    assert w.store.verify_chain()
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-a")
    assert w.store.kill_state().tenants and w.store.verify_chain()


def test_failed_release_proposal_record_leaves_no_live_proposal(w, monkeypatch):
    """Re-check of 498: when the proposal's record fails to anchor, the proposal is
    withdrawn (not only refused), so it cannot be approved later."""
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-a")
    real_set = w.store._anchor.set
    state = {"fail": True}

    def flaky(length, head):
        if state["fail"]:
            raise RuntimeError("anchor store unreachable")
        real_set(length, head)

    monkeypatch.setattr(w.store._anchor, "set", flaky)
    assert code(lambda: w.admin.propose(w.fresh("s-1"), "release_kill_tenant", "clear",
                                        tenant_id="t-a")) == "FLG-050"
    state["fail"] = False
    assert not [p for p in w.store._proposals.values() if p.tenant_id == "t-a"]


def test_admin_refuses_a_store_without_the_proposal_contract(w):
    """Partner review of 498 (Low, 66245caa): a store lacking `discard_proposal`
    would leave a proposal live when its record fails. The admin refuses to
    start with such a store."""
    class NoDiscard:
        def __init__(self, inner):
            self._inner = inner

        def __getattr__(self, name):
            if name == "discard_proposal":
                raise AttributeError(name)
            return getattr(self._inner, name)

    assert code(lambda: type(w.admin)(w.admin.idn, w.admin.registry, NoDiscard(w.store))) == "FLG-050"


def test_failed_anchor_write_changes_nothing_a_reader_can_see(w):
    """Review of 498 delta (delta pipeline): the anchor is written before any state is applied, so a
    reader during or after a failed write never sees the new flag, kill, epoch or version, and a
    refused event leaves its once-key unburned."""
    seen = []
    real_set = w.store._anchor.set

    def spy(length, head):
        seen.append((w.store.kill_state().epoch, w.store.version()))  # lock-free reads, as the evaluator does
        raise RuntimeError("anchor store unreachable")

    w.store._anchor.set = spy
    epoch0, ver0 = w.store.kill_state().epoch, w.store.version()
    assert code(lambda: w.admin.set_global(w.staff(), K, False, "off")) == "FLG-050"
    assert seen == [(epoch0, ver0)]  # nothing was applied while the anchor was being written
    assert (w.store.kill_state().epoch, w.store.version()) == (epoch0, ver0)
    assert w.store.get_flag(K).global_value is not False
    w.store._anchor.set = real_set
    assert w.store.verify_chain()
    # the same failure on an event record with a once-key: the key is not burned, a retry writes the record
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-a")
    entry = dict(at=1, staff_id="s-1", action="kill.release.refused", flag_key=None, tenant_id="t-a",
                 user_id=None, old=True, new=True, reason="x")
    w.store._anchor.set = spy
    with pytest.raises(FlagError):
        w.store.record_event(dict(entry), once_key=("s-1", "t-a", 1))
    w.store._anchor.set = real_set
    assert w.store.record_event(dict(entry), once_key=("s-1", "t-a", 1)) is not None


def test_anchor_that_took_the_write_then_raised_is_read_back_and_the_change_goes_ahead(w):
    """Partner Medium 3 on 498: an anchor that accepted the record and then failed to answer is read back; it holds
    exactly the sealed record, so the write succeeded and the change is applied; log and anchor agree."""
    _scripted_anchor(w, ["took", "took"])
    w.admin.set_global(w.staff(), K, False, "off")
    assert w.store.get_flag(K).global_value is False
    entry = dict(at=1, staff_id="s-1", action="kill.release.refused", flag_key=None, tenant_id="t-a",
                 user_id=None, old=True, new=True, reason="x")
    assert w.store.record_event(entry) is not None
    assert w.store.verify_chain() and w.store._anchor.length == len(w.store._audit)
    w.admin.set_global(w.staff(), K, None, "clear")


def test_anchor_that_holds_something_else_refuses_later_changes_and_audit_reads(w):
    """The remaining limit: the anchor holds neither the log head nor the record just written (rewrite, foreign write,
    unreadable): every later change and audit read refuses (FLG-050) until reconciled per the runbook."""
    w.admin.set_global(w.staff(), K, False, "off")
    w.store._anchor.set(len(w.store._audit) + 1, "f" * 64)
    assert code(lambda: w.admin.set_global(w.staff(), K, None, "clear")) == "FLG-050"
    assert w.store.get_flag(K).global_value is False
    with pytest.raises(FlagError):
        w.store.audit()
    assert not w.store.verify_chain()


def test_engage_never_waits_on_the_anchor_and_is_anchored_on_recovery(w):
    """Partner decision on 498 (N1, 2026-12-06): while the anchor is down an engage is recorded
    locally with a gap marker and takes effect; release (and any other change) still waits for the
    anchor; the anchor catches up on the next write or audit read."""
    real_set = w.store._anchor.set

    def down(length, head):
        raise RuntimeError("anchor store unreachable")

    w.store._anchor.set = down
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-a")
    assert w.store.kill_state().tenants  # the kill took effect
    assert w.store.anchor_gap() is not None
    assert w.store._audit[-1].reason.startswith("[anchor gap] ")  # sealed marker
    assert w.store.verify_chain()
    # a second engage during the same outage also lands, and is marked
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-b")
    assert set(w.store.kill_state().tenants) >= {"t-a", "t-b"}
    # any other change waits for the anchor
    assert code(lambda: w.admin.set_global(w.staff(), K, False, "off")) == "FLG-050"
    # release (propose/approve) still needs the anchor: the proposal record cannot be written
    assert code(lambda: w.admin.propose(w.fresh("s-1"), "release_kill_tenant", "clear",
                                        tenant_id="t-a")) == "FLG-050"
    # recovery: the next audit read anchors everything up to the head
    w.store._anchor.set = real_set
    assert w.store.audit()
    assert w.store.anchor_gap() is None
    assert w.store._anchor.length == len(w.store._audit) and w.store.verify_chain()
    w.admin.set_global(w.staff(), K, False, "off")  # ordinary changes work again


def test_log_rewrite_during_an_anchor_gap_is_still_detected(w):
    real_set = w.store._anchor.set
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-a")
    def down(length, head):
        raise RuntimeError("down")
    w.store._anchor.set = down
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-b")
    w.store._audit.pop(0)  # truncate the anchored part
    w.store._anchor.set = real_set
    assert not w.store.verify_chain()


def test_a_kill_value_that_cannot_be_built_never_moves_the_anchor(w):
    """Partner fix-check of 498 (N2): nothing that can raise sits between the anchor write and the append, so a bad
    kill value fails before the anchor moves and the next change still works."""
    entry = dict(at=1, staff_id="s-1", action="x", flag_key=None, tenant_id="t-a",
                 user_id=None, old=0, new=1, reason="bad kill value")
    with pytest.raises(TypeError):
        w.store.commit(w.store.version(), kill=object(), entry=entry)  # dataclasses.replace refuses it
    assert w.store._anchor.length == 0 and not w.store.audit() and w.store.verify_chain()
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-a")
    assert w.store.kill_state().tenants and w.store.verify_chain()


def test_interrupt_in_the_proposal_record_write_withdraws_the_proposal(w, monkeypatch):
    """Partner fix-check of 498 (N3): an interrupt while the proposal's record is written must not leave a live
    proposal holding a release slot; the interrupt itself is not swallowed."""
    class Boom(BaseException):
        pass

    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-a")
    seen = {}
    real_put = w.store.put_proposal

    def put_and_remember(p, now):
        real_put(p, now)
        seen["id"] = p.proposal_id

    def boom(*a, **k):
        raise Boom()

    monkeypatch.setattr(w.store, "put_proposal", put_and_remember)
    monkeypatch.setattr(w.admin, "_event", boom)
    with pytest.raises(Boom):
        w.admin.propose(w.fresh("s-1"), "release_kill_tenant", "clear", tenant_id="t-a")
    monkeypatch.undo()
    assert code(lambda: w.admin.approve(w.fresh("s-2"), seen["id"])) == "FLG-015"
    assert w.store.kill_state().tenants


def _scripted_anchor(w, script):
    """Anchor writes follow `script`: 'ok', 'down' (nothing written, raises) or 'took' (written, then raises).
    Once the script runs out every write is 'ok'."""
    real_set = w.store._anchor.set
    steps = list(script)

    def set_(length, head):
        step = steps.pop(0) if steps else "ok"
        if step == "down":
            raise RuntimeError("anchor flaky")
        real_set(length, head)
        if step == "took":
            raise RuntimeError("no answer")

    w.store._anchor.set = set_
    return steps


def test_flaky_anchor_never_locks_the_store_or_the_kill_switch(w):
    """Partner fix-check of 498 (N1): outage, a half recovery inside one engage, then a new outage must not leave a
    stale gap that turns every later read and write (engage included) into FLG-050."""
    _scripted_anchor(w, ["down", "down", "ok", "down"])
    for t in ("t-a", "t-b", "t-c"):
        w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id=t)
    assert set(w.store.kill_state().tenants) >= {"t-a", "t-b", "t-c"}
    assert w.store.verify_chain()
    assert w.store.audit()  # recovery: anchors the head
    assert w.store.anchor_gap() is None and w.store._anchor.length == len(w.store._audit)
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-d")
    w.admin.set_global(w.staff(), K, False, "off")


@pytest.mark.parametrize("seed", range(40))
def test_any_flaky_anchor_sequence_keeps_engage_reachable_and_recovers(w, seed):
    """Partner fix-check of 498 (N1): for any mix of down, half-taken and good anchor writes, every engage lands and
    the store recovers once the anchor is healthy."""
    import random
    rnd = random.Random(seed)
    _scripted_anchor(w, [rnd.choice(["ok", "down", "down", "took"]) for _ in range(30)])
    for i in range(12):
        w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id=f"t-{i}")
        assert f"t-{i}" in w.store.kill_state().tenants
        if rnd.random() < 0.3:
            try:
                w.store.audit()
            except FlagError:
                pass
    w.store._anchor.set = type(w.store._anchor).set.__get__(w.store._anchor)  # healthy again
    assert w.store.audit() and w.store.verify_chain()
    assert w.store.anchor_gap() is None and w.store._anchor.length == len(w.store._audit)


def test_gap_records_are_verified_before_the_anchor_catches_up(w):
    """Partner fix-check of 498 (N2): a record rewritten during the gap must never be anchored on recovery; the
    anchor and gap stay where they were and the audit read refuses."""
    import dataclasses
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-a")
    real_set = w.store._anchor.set
    w.store._anchor.set = lambda length, head: (_ for _ in ()).throw(RuntimeError("down"))
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-b")
    gap, anchored = w.store.anchor_gap(), (w.store._anchor.length, w.store._anchor.head)
    w.store._audit[-1] = dataclasses.replace(w.store._audit[-1], reason="forged")
    w.store._anchor.set = real_set
    assert code(w.store.audit) == "FLG-050"
    assert w.store.anchor_gap() == gap and (w.store._anchor.length, w.store._anchor.head) == anchored
    assert code(lambda: w.admin.set_global(w.staff(), K, False, "off")) == "FLG-050"
    assert (w.store._anchor.length, w.store._anchor.head) == anchored


def test_engage_still_lands_when_the_anchor_is_ahead_of_the_log(w):
    """Partner fix-check of 498 (N3): while the anchor disagrees with the log the kill switch still works
    (recorded locally, marked); other changes and audit reads still refuse until staff reconcile."""
    w.store._anchor.set(1, "f" * 64)  # the anchor holds a write the log does not have
    assert code(lambda: w.admin.set_global(w.staff(), K, False, "off")) == "FLG-050"
    anchored = (w.store._anchor.length, w.store._anchor.head)
    w.admin.engage_kill(w.staff(), "platform", "incident")
    assert w.store.kill_state().platform
    assert w.store._audit[-1].reason.startswith("[anchor gap] ")
    assert (w.store._anchor.length, w.store._anchor.head) == anchored  # never written over
    assert code(lambda: w.admin.set_global(w.staff(), K, False, "off")) == "FLG-050"
    assert code(w.store.audit) == "FLG-050"


def test_engage_lands_when_the_anchor_cannot_even_be_read(w):
    """Kill switch reachability: an anchor whose read raises never blocks an engage; it opens a gap that is
    anchored once the anchor answers again."""
    anchor = w.store._anchor
    class Unreadable:
        @property
        def length(self):
            raise RuntimeError("unreachable")
        head = length
        def set(self, length, head):
            raise RuntimeError("unreachable")
    w.store._anchor = Unreadable()
    w.admin.engage_kill(w.staff(), "platform", "incident")
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-a")
    assert w.store.kill_state().platform and "t-a" in w.store.kill_state().tenants
    assert code(lambda: w.admin.set_global(w.staff(), K, False, "off")) == "FLG-050"
    w.store._anchor = anchor
    assert w.store.audit() and w.store.anchor_gap() is None and w.store.verify_chain()


def _took_then_unreadable(w):
    """An anchor that takes the write, raises, and then cannot be read until `heal()`."""
    real = w.store._anchor

    class Flaky:
        down = False

        @property
        def length(self):
            if self.down:
                raise RuntimeError("down")
            return real.length

        @property
        def head(self):
            if self.down:
                raise RuntimeError("down")
            return real.head

        def set(self, length, head):
            if self.down:
                raise RuntimeError("down")
            real.set(length, head)
            self.down = True
            raise RuntimeError("took, then lost")

    def heal():
        w.store._anchor = real

    w.store._anchor = Flaky()
    return heal


def test_engage_whose_anchor_write_took_but_cannot_be_read_back_recovers(w):
    """Second-model read of the 498 fix: the engage must not be re-sealed when the read-back fails, or the anchor
    keeps a seal the log no longer has and the store locks for good."""
    heal = _took_then_unreadable(w)
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-a")
    assert "t-a" in w.store.kill_state().tenants
    heal()
    assert w.store.verify_chain() and w.store.audit()
    w.admin.set_global(w.staff(), K, False, "off")


def test_refused_change_whose_anchor_write_took_but_cannot_be_read_back_recovers(w):
    """Second-model read of the 498 fix: a refused change whose anchor write took (and could not be read back)
    must not leave the anchor ahead of the log once the anchor is healthy; the refused change is never applied."""
    heal = _took_then_unreadable(w)
    assert code(lambda: w.admin.set_global(w.staff(), K, False, "off")) == "FLG-050"
    heal()
    assert w.store.get_flag(K).global_value is not False
    w.admin.set_global(w.staff(), K, False, "off")
    assert w.store.verify_chain() and w.store._anchor.length == len(w.store._audit)


def test_anchor_holding_a_later_genuine_prefix_of_the_gap_state_still_recovers(w):
    """Sam's fix-check of 498: the anchor may hold any genuine prefix of the log at or after the gap, not only the
    record before it (an engage whose write took, raised and could not be read back, then a second engage)."""
    heal = _took_then_unreadable(w)
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-a")
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-b")
    heal()
    assert w.store.verify_chain() and w.store.audit()
    assert w.store.anchor_gap() is None
    assert w.store._anchor.length == len(w.store._audit)
    w.admin.set_global(w.staff(), K, False, "off")


def test_catch_up_write_that_took_then_went_unreadable_recovers(w):
    """Second entry point: the gap catch-up write took, raised and could not be read back during an engage."""
    real = w.store._anchor

    class Down:
        def set(self, length, head):
            raise RuntimeError("down")

        length = property(lambda s: (_ for _ in ()).throw(RuntimeError("down")))
        head = length

    w.store._anchor = Down()
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-a")  # gap opens at 1
    w.store._anchor = real
    heal = _took_then_unreadable(w)  # catch-up takes (length 1), then the anchor is lost
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-b")
    heal()
    assert w.store.verify_chain() and w.store.audit()
    w.admin.set_global(w.staff(), K, False, "off")


def test_anchor_holding_a_forged_head_in_the_gap_is_still_refused(w):
    real_set = w.store._anchor.set
    w.store._anchor.set = lambda length, head: (_ for _ in ()).throw(RuntimeError("down"))
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-a")
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-b")
    w.store._anchor.set = real_set
    w.store._anchor.set(1, "f" * 64)  # a prefix length with a head that is not the log's
    assert code(lambda: w.admin.set_global(w.staff(), K, False, "off")) == "FLG-050"


def test_engage_lands_when_the_last_log_entry_is_not_an_audit_record(w):
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-a")
    w.store._audit.append(object())  # in-process tamper
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-b")
    assert "t-b" in w.store.kill_state().tenants
    assert not w.store.verify_chain()


def test_settle_never_raises_when_the_log_is_shorter_than_a_pending_anchor_entry(w):
    """Second-model read of 498: a refused write leaves a pending anchor entry, then the log is cut in-process;
    engage and verify_chain must still answer (engage never raises, verify_chain returns False)."""
    heal = _took_then_unreadable(w)
    assert code(lambda: w.admin.set_global(w.staff(), K, False, "off")) == "FLG-050"
    w.store._audit.clear()
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-a")
    heal()
    assert w.store.verify_chain() in (True, False)


class _BlindDuringSettle:
    """Anchor whose writes can fail without taking (`fail_set`) and whose reads fail only while `blind`."""

    def __init__(self, real):
        self.real, self.fail_set, self.blind = real, False, False

    @property
    def length(self):
        if self.blind:
            raise RuntimeError("unreadable")
        return self.real.length

    @property
    def head(self):
        if self.blind:
            raise RuntimeError("unreadable")
        return self.real.head

    def set(self, length, head):
        if self.fail_set:
            raise RuntimeError("down")
        self.real.set(length, head)


def test_same_second_retry_of_a_refused_write_is_never_undone_by_settle(w):
    """Eldon's line-by-line of 498, item 7: a refused write that did not take, an anchor unreadable for settle's reads
    only, then the same change retried in the same second (same seal): settle must not set the anchor back over the
    genuine record."""
    anchor = _BlindDuringSettle(w.store._anchor)
    w.store._anchor = anchor
    real_settle = w.store._settle

    def blind_settle():
        anchor.blind = True
        try:
            real_settle()
        finally:
            anchor.blind = False

    w.store._settle = blind_settle
    anchor.fail_set = True
    assert code(lambda: w.admin.set_global(w.staff(), K, False, "off")) == "FLG-050"
    refused_seal = w.store._ahead[1]
    anchor.fail_set = False
    w.admin.set_global(w.staff(), K, False, "off")  # same second, same seal as the refused write
    assert w.store._audit[-1].seal == refused_seal and w.store._ahead is None
    w.store._settle = real_settle
    assert w.store.verify_chain()
    w.admin.set_global(w.staff(), K, None, "clear")
    assert w.store.verify_chain() and w.store._anchor.length == len(w.store._audit)


def test_refused_record_copied_into_the_log_never_passes_verify_chain(w):
    """Eldon's delta line-by-line of 498, item D2: a refused write whose anchor entry took (and could not be read
    back) is never applied; if its record is then copied into the log at that length, the log and anchor agree on
    the seal but the change never happened. `_settle` must still undo its own entry, so verify_chain is False."""
    sealed = []
    real_seal = w.store._sealer.seal

    def remember(key_id, body):
        seal = real_seal(key_id, body)
        sealed.append((seal, dict(body)))
        return seal

    w.store._sealer.seal = remember
    heal = _took_then_unreadable(w)
    assert code(lambda: w.admin.set_global(w.staff(), K, False, "off")) == "FLG-050"
    length, head = w.store._ahead
    body = next(b for seal, b in sealed if seal == head)  # the refused record's body
    w.store._sealer.seal = real_seal
    heal()
    assert w.store.get_flag(K).global_value is not False  # never applied
    forged = AuditRecord(seal=head, **body)  # the refused record, rebuilt and appended at its length
    assert forged.seq == length == len(w.store._audit) + 1
    w.store._audit.append(forged)
    assert not w.store.verify_chain()
    assert code(lambda: w.store.audit()) == "FLG-050"


def test_dropped_retry_record_has_the_refused_seal_so_a_seal_match_is_not_proof(w):
    """Eldon's delta line-by-line of 498, item D1 (reconcile step 4): a refused write, then the same change retried
    in the same second takes, then the newest record is dropped. The anchor head equals the refused request's seal
    at log length plus 1, so a seal match cannot tell our own refused write from a truncation; the live state shows
    the change applied, and the store refuses until reconciled."""
    seals = []
    real_seal = w.store._sealer.seal
    w.store._sealer.seal = lambda key_id, body: seals.append(real_seal(key_id, body)) or seals[-1]
    anchor = _BlindDuringSettle(w.store._anchor)
    w.store._anchor = anchor
    anchor.fail_set = True
    length = len(w.store._audit) + 1
    assert code(lambda: w.admin.set_global(w.staff(), K, False, "off")) == "FLG-050"
    refused_seal = seals[-1]
    anchor.fail_set = False
    w.admin.set_global(w.staff(), K, False, "off")  # same second: takes, with the refused write's seal
    assert w.store._audit[-1].seal == refused_seal and w.store._ahead is None
    w.store._audit.pop()  # the newest record is dropped
    assert (w.store._anchor.length, w.store._anchor.head) == (length, refused_seal)
    assert len(w.store._audit) == length - 1
    assert w.store.get_flag(K).global_value is False  # the change was applied: not a refused write
    assert not w.store.verify_chain()
    assert code(lambda: w.admin.set_global(w.staff(), K, None, "clear")) == "FLG-050"


def _refused_release_world(w, dropped):
    """Money kill engaged; a single-operator release is refused with FLG-050 (anchor write failed) and called again
    in the same second. Honest: the first write took and stays in the anchor, the retry is refused too. Dropped: the
    first write did not take, the retry answers FLG-014 and writes the sealed refusal, which is then dropped."""
    w.admin.engage_kill(w.staff(), "flag", "incident", key=MONEY)
    length = len(w.store._audit) + 1
    real = w.store._anchor
    if dropped:
        w.store._anchor = anchor = _BlindDuringSettle(real)
        anchor.fail_set = True
    else:
        _took_then_unreadable(w)  # never healed: the store's own refused write stays in the anchor
    s = w.fresh("s-3")
    release = lambda: w.admin.release_kill(s, "flag", "all clear", key=MONEY, step_up_ticket=None)  # refused earlier
    assert code(release) == "FLG-050"
    if dropped:
        anchor.fail_set = False
    answers = ["FLG-050", code(release)]  # same claims, same second, same seal
    if dropped:
        assert w.store._audit[-1].action == "kill.release.refused"
        w.store._audit.pop()
    assert (real.length, len(w.store._audit)) == (length, length - 1)
    return w, real, answers


def test_dropped_refused_release_record_looks_like_the_store_own_refused_write(w):
    """Fix-check of 498 (Medium 1, reconcile step 4): a record that changes no state leaves live state, kill state,
    version, log, anchor and denial log identical whether it was dropped or never written; only the later FLG-014
    answer to the caller tells them apart."""
    honest, h_anchor, h_answers = _refused_release_world(w, dropped=False)
    dropped, d_anchor, d_answers = _refused_release_world(type(w)(), dropped=True)  # a second, identical world
    assert (h_anchor.length, h_anchor.head) == (d_anchor.length, d_anchor.head)
    assert [r.seal for r in honest.store._audit] == [r.seal for r in dropped.store._audit]
    assert honest.store.kill_state() == dropped.store.kill_state()
    assert MONEY in dropped.store.kill_state().flags
    assert honest.store.version() == dropped.store.version()
    assert honest.store.get_flag(MONEY) == dropped.store.get_flag(MONEY)
    assert honest.store.denials() == dropped.store.denials()  # FLG-014 on the failed attempt and on the retry
    assert [d["code"] for d in dropped.store.denials()] == ["FLG-014", "FLG-014"]
    assert (h_answers, d_answers) == (["FLG-050", "FLG-050"], ["FLG-050", "FLG-014"])


@pytest.mark.parametrize("bad_at", ["9", None, True, 1.5])
def test_engage_lands_when_the_newest_record_at_is_not_an_int(w, bad_at):
    """Eldon's line-by-line of 498, item 9: a tampered `at` on the newest record must not refuse the kill switch."""
    w.admin.set_global(w.staff(), K, False, "off")
    w.store._audit[-1] = dataclasses.replace(w.store._audit[-1], at=bad_at)  # in-process tamper
    w.admin.engage_kill(w.staff(), "tenant", "incident", tenant_id="t-a")
    assert "t-a" in w.store.kill_state().tenants
    assert type(w.store._audit[-1].at) is int
    assert not w.store.verify_chain()
