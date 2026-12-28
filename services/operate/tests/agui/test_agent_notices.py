"""OPR-013 (ADR-0169, Proposed): what the scheduler tells people arrives in their list in the app, in their language, and in
nobody else's. From the notifier through the company's event stream to the frames the web client reads."""
from types import SimpleNamespace

import pytest

from agui import Principal, UpdatesConfig
from agui.notifications import AGENT_KINDS, KINDS_OF, Unresolved, check, message_for
from agui.outbox import OutboxNotificationFeed
from agui.rights import FeedRights
from evstream import Context, MemoryStore, build_event, validate_event
from runtime.admin_notice import PAUSES, RUN_ENDS, AgentNotice, AppNotifier, notice_for
from runtime.schedule_store import Schedule, ScheduleStore, StoreUnavailable

from conftest import collect, make  # noqa: F401  (make is a fixture)
from test_outbox_feed import emit, resolve
from test_updates import KEY, ROLES, allow_all, note, notes, updates
from test_updates_alerts import soon

OWNER, BOSS, COLLEAGUE = "u_1", "u_2", "u_3"


class Company:
    """The notifier writes into the store that the feed reads."""

    def __init__(self):
        self.store, self.roles = MemoryStore(), {OWNER: ("sales",), BOSS: ("admin",), COLLEAGUE: ("sales",)}
        self.notifier = AppNotifier(lambda t: (BOSS,), lambda t, u: self.roles[u], self.emit)

    def emit(self, record):
        ctx = Context(tenant_id=record["tenant_id"], actor_kind="system", actor_id="scheduler", service="operate.runtime",
                      correlation_id="c1")
        assert validate_event(self.store.append(build_event(ctx, record["type"], record["data"]))).ok

    def end(self, reason, drafts=0, run=1, tenant="t_acme"):
        self.notifier.notify(AgentNotice(f"srun_sch_1_v1_{run}_end", tenant, "sch_1", OWNER, reason, 1, 1000, "sales", drafts))

    def seen_by(self, make, user, roles=("sales",), locale="en", surfaces=("agents",), tenant="t_acme"):
        deps, _ = make()
        deps.verifier.tokens["tok-x"] = Principal(tenant, user, roles, "s9")
        cfg = UpdatesConfig(feed=OutboxNotificationFeed(self.store, lambda t, e: None), cursor_key=KEY, authorize=allow_all,
                            product_domain="example.test", surface_roles=lambda t: ROLES | {"agents": ("sales", "admin")})
        answer = updates(deps, cfg=cfg, token="tok-x", data={"surfaces": list(surfaces)}, headers={"accept-language": locale})
        return notes(collect(answer)[0])


@pytest.mark.parametrize("locale", ["en", "ar"])
def test_the_owner_reads_in_their_language_that_drafts_wait(make, locale):
    c = Company()
    c.end("run_drafts", drafts=4)
    [n] = c.seen_by(make, OWNER, locale=locale)
    assert n["message"] == message_for("notifications.agents.run_drafts", locale, {"count": "4"}) and "4" in n["message"]
    assert {k: v for k, v in n.items() if k not in ("message", "cursor")} == {
        "id": "srun_sch_1_v1_1_end", "surface": "agents", "kind": "run_drafts", "titleKey": "notifications.agents.run_drafts",
        "severity": "attention", "change": "updated", "refType": "agent", "refId": "sch_1", "params": {"count": "4"}}


def test_nobody_else_sees_the_end_of_a_run(make):
    c = Company()
    c.end("run_drafts", drafts=4)
    assert c.seen_by(make, COLLEAGUE) == [] and c.seen_by(make, BOSS, ("admin",)) == []
    assert c.seen_by(make, OWNER, tenant="t_other") == [], "the same user id in another company"
    assert c.seen_by(make, OWNER, surfaces=("inbox",)) == [], "only where it was asked for"
    feed = OutboxNotificationFeed(c.store, lambda t, e: None)
    assert feed.read(Principal("t_acme", OWNER, ("sales",), "s1"), ("inbox",), None, 10) == [], "the feed leaves it out too"


def test_a_pause_reaches_the_owner_and_the_admin(make):
    c = Company()
    c.notifier.notify(notice_for("t_acme", "sch_1", OWNER, "budget_exhausted", 1, 1000))
    for user, roles in ((OWNER, ("sales",)), (BOSS, ("admin",))):
        [n] = c.seen_by(make, user, roles)
        assert (n["kind"], n["severity"], n["params"]) == ("paused_budget", "attention", {})
    assert c.seen_by(make, COLLEAGUE) == []


@pytest.mark.parametrize("locale,switch,room", [
    ("en", "switching it off and on", "If its budget has no room, you can switch it on again when the budget period is over."),
    ("ar", "أوقفته ثم شغّلته", "وإن كانت ميزانيته لا تكفي، فيمكنك تشغيله من جديد عند انتهاء فترة الميزانية.")])
def test_an_owner_whose_agent_waits_for_a_cost_reads_what_to_do_with_and_without_room_in_the_budget(make, locale, switch, room):
    c = Company()
    c.end("run_cost_unknown")
    [n] = c.seen_by(make, OWNER, locale=locale)
    assert (n["kind"], n["severity"]) == ("run_cost_unknown", "attention") and switch in n["message"]
    assert room in n["message"]
    assert not any(code in n["message"] for code in ("_", "cost_unreadable", "platform")) and c.seen_by(make, BOSS) == []


def test_a_missing_permission_needs_somebody_and_a_stop_does_not(make):
    c = Company()
    c.end("run_off")
    c.end("run_not_allowed", run=2)
    assert [(n["kind"], n["severity"]) for n in c.seen_by(make, OWNER)] == [("run_off", "info"), ("run_not_allowed", "attention")]


def test_the_true_end_takes_the_place_of_what_was_told_before(make):
    c = Company()
    c.end("run_failed")
    c.end("run_drafts", drafts=1)
    shown = c.seen_by(make, OWNER)
    assert [n["kind"] for n in shown] == ["run_failed", "run_drafts"] and len({n["id"] for n in shown}) == 1


def test_every_notice_has_a_kind_and_a_text_and_the_same_key_on_both_sides():
    kinds = {AgentNotice("srun_sch_1_v1_1_end", "t", "sch_1", OWNER, r, 1, 0, "sales", int(r == "run_drafts")).message_key
             for r in RUN_ENDS} | {notice_for("t", "sch_1", OWNER, r, 1, 0).message_key for r in PAUSES}
    assert kinds == {f"notifications.agents.{k}" for k in AGENT_KINDS}


@pytest.mark.parametrize("over", [dict(surface="agents"), dict(kind="run_done"), dict(ref_type="agent"),
                                  dict(surface="agents", kind="run_done"), dict(surface="agents", ref_type="agent"),
                                  dict(kind="run_done", ref_type="agent")], ids=str)
def test_the_kinds_of_agents_stay_on_their_own_surface(over):
    asked = frozenset(KINDS_OF)
    assert check(note(1, **over), "t_acme", asked)[0] == "malformed"
    assert check(note(1, surface="agents", kind="run_done", ref_type="agent", ref_id="sch_1"), "t_acme", asked)[0] == "ok"


def test_a_notice_that_cannot_be_read_is_counted_and_the_next_one_arrives(make):
    c = Company()
    c.end("run_done")
    real, c.store.read = c.store.read, lambda *a, **k: [e | {"data": {}} if e["sequence"] == 1 else e for e in real(*a, **k)]
    c.end("run_capped", run=2)
    lost = []
    feed = OutboxNotificationFeed(c.store, lambda t, e: None, on_alert=lambda *a: lost.append(a))
    shown = feed.read(Principal("t_acme", OWNER, ("sales",), "s1"), ("agents",), None, 10)
    assert [n.kind for n in shown] == ["run_capped"] and feed.resolve_failure_count == 1
    assert soon(lambda: lost == [("resolve_failed", "t_acme")])


def test_a_notice_is_read_without_a_look_up_and_is_not_passed_over_while_look_ups_fail():
    c, asked, down = Company(), [], [True]
    c.end("run_drafts", drafts=2)
    emit(c.store, "card")
    c.end("run_done", run=2)

    def lookup(tenant, event):
        asked.append(event["type"])
        if down[0]:
            raise ConnectionError("down")
        return resolve(tenant, event)
    feed, owner = OutboxNotificationFeed(c.store, lookup), Principal("t_acme", OWNER, ("sales",), "s1")
    shown, scanned = feed.read_page(owner, ("agents", "board"), None, 10)
    assert [getattr(n, "kind", None) for n in shown] == ["run_drafts", None] and shown[1] == Unresolved(2) and scanned == 1
    down[0] = False
    shown, scanned = feed.read_page(owner, ("agents", "board"), str(scanned), 10)
    assert [n.kind for n in shown] == ["item_updated", "run_done"] and scanned == 3
    assert set(asked) == {"card.updated"}


class RealRights(Company):
    """The rights a host connects (`FeedRights`) in place of an open door: the Blueprint's tools, the store of the
    schedules and the admins of this moment. Everybody here holds roles that the Blueprint names."""

    def __init__(self):
        super().__init__()
        self.schedules, self.admins, self.failed = ScheduleStore.in_memory(), {"t_acme": (BOSS,), "t_other": ()}, []
        with self.schedules.tx() as db:
            db.put(Schedule("sch_1", "t_acme", OWNER, "sales", ("task.get",), 86400, 0, 1, 86400, 1))
        tools = [{"name": "task.get", "kind": "read", "entity": "task", "requires": {
            "roles": ["sales", "admin", "viewer"], "scopes_by_role": {}}}]
        self.rights = FeedRights(lambda t: SimpleNamespace(tenant_id=t, tools=tools, locations=[]), lambda *a: None,
                                 agent=self.schedules.whose, admins_of=lambda t: self.admins[t])
        self.end("run_drafts", drafts=4)
        self.notifier.notify(notice_for("t_acme", "sch_1", OWNER, "budget_exhausted", 1, 1000))

    def seen_by(self, make, user, roles=("sales",), surfaces=("agents",), tenant="t_acme"):
        deps, _ = make()
        deps.verifier.tokens["tok-x"] = Principal(tenant, user, roles, "s9")
        cfg = UpdatesConfig(feed=OutboxNotificationFeed(self.store, self.rights.resolve), cursor_key=KEY,
                            authorize=self.rights.authorize, product_domain="example.test",
                            surface_roles=self.rights.surface_roles, on_alert=lambda *a: self.failed.append(a))
        answer = updates(deps, cfg=cfg, token="tok-x", data={"surfaces": list(surfaces)})
        assert answer.status == (200 if tenant == "t_acme" else 401)
        return [(n["kind"], n["params"]) for n in notes(collect(answer)[0])]


DRAFTS, PAUSE = ("run_drafts", {"count": "4"}), ("paused_budget", {})


def test_with_the_real_rights_the_owner_reads_both_and_the_admin_the_pause(make):
    c = RealRights()
    assert c.seen_by(make, OWNER) == [DRAFTS, PAUSE]
    assert c.seen_by(make, OWNER, surfaces=("board", "inbox", "hr", "agents")) == [DRAFTS, PAUSE]
    assert c.seen_by(make, BOSS, ("admin",)) == [PAUSE]


def test_newer_notices_for_others_do_not_push_the_own_ones_out_of_a_first_request(make):
    c = RealRights()
    for n in range(UpdatesConfig.initial_backlog + 4):
        c.emit({"type": "agent.notice_sent", "tenant_id": "t_acme", "subject": "sch_2", "data": {
            "notice_id": f"srun_sch_2_v1_{n}_end", "schedule_id": "sch_2", "owner_id": COLLEAGUE, "kind": "run_done",
            "drafts": 0, "at": 1, "recipients": [COLLEAGUE]}})
    assert c.seen_by(make, OWNER) == [DRAFTS, PAUSE] and c.seen_by(make, BOSS, ("admin",)) == [PAUSE]
    feed = OutboxNotificationFeed(c.store, c.rights.resolve, window=2, max_look_back=100)
    shown, scanned = feed.read_page(Principal("t_acme", OWNER, ("sales",), "s1"), ("agents",), None, 10)
    assert [n.kind for n in shown] == ["run_drafts", "paused_budget"] and scanned == c.store.last_sequence("t_acme")


@pytest.mark.parametrize("change", [{"tenant_id": "t_other"}, {"data": {}}, {"data": {"recipients": "u_9"}}, {"data": None}],
                         ids=str)
def test_only_a_sound_notice_of_the_own_company_is_left_out_unseen(change):
    c = Company()
    c.end("run_done")
    real, c.store.read = c.store.read, lambda *a, **k: [e | change for e in real(*a, **k)]
    feed = OutboxNotificationFeed(c.store, lambda t, e: None)
    shown = feed.read(Principal("t_acme", COLLEAGUE, ("sales",), "s1"), ("agents",), None, 10)
    assert [n.id for n in shown] == ["foreign"] if "tenant_id" in change else shown == [] and feed.resolve_failure_count == 1


def test_with_the_real_rights_nobody_else_reads_anything_whatever_roles_they_hold(make):
    c = RealRights()
    everything = ("sales", "admin", "viewer")
    assert c.seen_by(make, COLLEAGUE, everything) == [] and c.seen_by(make, OWNER, everything, tenant="t_other") == []
    c.admins["t_acme"] = (BOSS, COLLEAGUE)
    assert c.seen_by(make, COLLEAGUE, everything) == [], "an admin since then: the notice does not name them"


def test_who_lost_the_right_since_the_notice_was_sent_no_longer_reads_it(make):
    c = RealRights()
    assert c.seen_by(make, OWNER, ("viewer",)) == [PAUSE], "still in the company, without the role of the agent"
    c.admins["t_acme"] = (COLLEAGUE,)
    assert c.seen_by(make, BOSS, ("admin",)) == [], "no longer an admin"


def test_the_owner_who_is_no_admin_reads_the_pause_and_an_admin_never_the_end_of_a_run(make):
    c = RealRights()
    c.emit({"type": "agent.notice_sent", "tenant_id": "t_acme", "subject": "sch_1", "data": {
        "notice_id": "srun_sch_1_v1_9_end", "schedule_id": "sch_1", "owner_id": BOSS, "kind": "run_done", "drafts": 0,
        "at": 1, "recipients": [BOSS]}})
    assert c.seen_by(make, BOSS, ("admin", "sales")) == [PAUSE], "whose agent it is comes from the store, not from the event"


@pytest.mark.parametrize("break_it", [
    lambda c: setattr(c.rights, "_agent", lambda *a: 1 / 0), lambda c: c.admins.update(t_acme=None),
    lambda c: c.admins.update(t_acme="u_2"), lambda c: setattr(c.rights, "_agent", lambda *a: ("u_1",))],
    ids=["store down", "no admins known", "a bare text", "half an answer"])
def test_a_look_up_that_fails_shows_nothing_and_is_no_silent_no(make, break_it):
    c = RealRights()
    break_it(c)
    assert c.seen_by(make, BOSS, ("admin",)) == [] and soon(lambda: ("authorize_failed", "t_acme") in c.failed)


def test_an_agent_that_is_not_known_is_shown_to_nobody(make):
    c = RealRights()
    assert c.schedules.whose("t_acme", "sch_1") == (OWNER, "sales") and c.schedules.whose("t_other", "sch_1") is None
    c.rights._agent = lambda *a: None
    assert c.seen_by(make, OWNER) == [] and c.seen_by(make, BOSS, ("admin",)) == []


def test_the_store_that_cannot_be_read_raises_and_does_not_say_that_there_is_no_agent():
    store = ScheduleStore.in_memory()
    store._shared.execute("PRAGMA application_id = 1")
    with pytest.raises(StoreUnavailable):
        store.whose("t_acme", "sch_1")
