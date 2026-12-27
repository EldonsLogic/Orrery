"""OPR-013 (ADR-0169, Proposed): what the scheduler tells people arrives in their list in the app, in their language, and in
nobody else's. From the notifier through the company's event stream to the frames the web client reads."""
import pytest

from agui import Principal, UpdatesConfig
from agui.notifications import AGENT_KINDS, KINDS_OF, Unresolved, check, message_for
from agui.outbox import OutboxNotificationFeed
from evstream import Context, MemoryStore, build_event, validate_event
from runtime.admin_notice import PAUSES, RUN_ENDS, AgentNotice, AppNotifier, notice_for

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
