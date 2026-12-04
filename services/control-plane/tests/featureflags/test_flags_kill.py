import pytest

from featureflags import FlagError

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


def test_non_money_flag_release_still_needs_a_fresh_step_up_spent_once(w):
    s = w.staff()
    w.admin.engage_kill(s, "flag", "incident", key=K)
    w.admin.engage_kill(s, "flag", "incident", key="ui.dark_default")
    w.clock.advance(1000)
    old = w.staff(auth_time=w.clock() - 900)
    assert code(lambda: w.admin.release_kill(old, "flag", "all clear", key=K)) == "FLG-011"
    fresh = w.fresh()
    assert w.admin.release_kill(fresh, "flag", "all clear", key=K).new is False
    assert code(lambda: w.admin.release_kill(fresh, "flag", "clear", key="ui.dark_default")) == "FLG-011"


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
    audit = w.store.audit()
    assert len(audit) == 1 and audit[0].action == f"kill.engage.{level}"  # nothing was released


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
    # a stale step-up cannot propose or approve
    w.clock.advance(1000)
    old = w.staff("s-1", auth_time=w.clock() - 900)
    assert code(lambda: w.admin.propose(old, kind, "clear", **kw)) == "FLG-011"
    p = w.admin.propose(w.fresh("s-1"), kind, "clear", **kw)
    old2 = w.staff("s-2", auth_time=w.clock() - 900)
    assert code(lambda: w.admin.approve(old2, p.proposal_id)) == "FLG-011"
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


def test_flag_release_proposal_only_for_money_flags(w):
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
    # one approver session cannot release three times
    s2 = w.fresh("s-2")
    p2 = w.admin.propose(w.fresh("s-1"), "release_platform_kill", "second clear")
    w.admin.approve(s2, p2.proposal_id)
    w.admin.engage_kill(w.staff(), "platform", "incident 3")
    p3 = w.admin.propose(w.fresh("s-1"), "release_platform_kill", "third clear")
    assert code(lambda: w.admin.approve(s2, p3.proposal_id)) == "FLG-011"


def test_platform_release_needs_the_role_and_nothing_to_release_is_refused(w):
    assert code(lambda: w.admin.propose(w.fresh("s-1"), "release_platform_kill", "clear")) == "FLG-003"
    w.admin.engage_kill(w.staff(), "platform", "incident")
    assert code(lambda: w.admin.propose(w.fresh("s-3"), "release_platform_kill", "clear")) == "FLG-013"


def test_kill_audited_and_idempotent(w):
    s = w.staff()
    w.admin.engage_kill(s, "flag", "incident", key=K)
    assert w.admin.engage_kill(s, "flag", "again", key=K) is None
    r = w.store.audit()[0]
    assert (r.action, r.flag_key, r.old, r.new, r.staff_id) == ("kill.engage.flag", K, False, True, "s-1")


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


def test_flag_counts_as_money_through_the_pin_alone(w):
    """Definition says compliance, sealed pin says money: release needs two people."""
    tax = "tax.new_pack_path"
    w.store.pin_categories({tax: "money"})
    assert w.registry.get(tax).category == "compliance"
    w.admin.engage_kill(w.staff(), "flag", "incident", key=tax)
    assert code(lambda: w.admin.release_kill(w.fresh("s-1"), "flag", "clear", key=tax)) == "FLG-014"
    p = w.admin.propose(w.fresh("s-1"), "release_kill_flag", "reviewed, clear", key=tax)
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
