"""OPR-027, ADR-0097 item 4: an item that could not be decided is asked about again, a bounded number of
times. It is never shown before it is decided, nothing behind it is shown first, and a reconnect does not lose it."""
import pytest

from agui import Principal
from agui import cursor as cursors
from agui.calls import NotAsked
from agui.notifications import Unresolved
from agui.outbox import BACKLOG_UNRESOLVED, OutboxNotificationFeed
from evstream import MemoryStore

from conftest import make  # noqa: F401  (make is a fixture)
from test_outbox_feed import ALL, SALES, emit, resolve
from test_updates import KEY, FakeFeed, allow_all, cfg_for, collect, note, notes, updates

SURFACES = {"surfaces": ["inbox", "board", "hr"]}


class Flaky:
    """Raises for the given sequences until it was asked `times` times about each of them."""

    def __init__(self, *seqs, times=10 ** 6):
        self.left = dict.fromkeys(seqs, times)
        self.asked = []

    def fails(self, seq):
        self.asked.append(seq)
        self.left[seq] = self.left.get(seq, 0) - 1
        return self.left[seq] >= 0

    def __call__(self, principal, n):
        if self.fails(n.seq):
            raise RuntimeError("down")
        return allow_all(principal, n)


def ids(evs):
    return [n["refId"] for n in notes(evs)]


def pings(evs):
    return [e["value"]["cursor"] for e in evs if e.get("name") == "live.ping"]


def position(token, surfaces=("board", "inbox")):
    return cursors.unseal(KEY, "t_acme", ["u_1", list(surfaces), ["sales"]], token)[0]


def reasons(store):
    return [e["data"]["reason_code"] for e in store.read("t_acme", limit=1000) if e["type"] == "permission.denied"]


def test_an_item_the_authorizer_could_not_decide_is_shown_once_decided_in_order(make):
    deps, store = make()
    down = Flaky(2, times=2)
    items = [note(1), note(2, kind="approval_needed"), note(3)]
    evs, _ = collect(updates(deps, cfg=cfg_for(FakeFeed(items), authorize=down), polls=4))
    assert ids(evs) == ["thr_1", "thr_2", "thr_3"]  # each once, and thr_3 did not overtake thr_2
    assert notes(evs)[1]["kind"] == "approval_needed" and reasons(store) == []


def test_nothing_of_it_or_behind_it_is_shown_while_it_is_undecided(make):
    deps, _ = make()
    down = Flaky(2)
    evs, raw = collect(updates(deps, cfg=cfg_for(FakeFeed([note(1), note(2), note(3)]), authorize=down), polls=4))
    assert ids(evs) == ["thr_1"] and "thr_2" not in raw and "thr_3" not in raw
    assert 3 not in down.asked  # one question per poll while the authorizer is down, not one per item
    assert [position(c) for c in pings(evs)] == [1, 1, 1]  # the heartbeat stays before the item


def test_a_reconnect_after_the_outage_still_gets_the_item(make):
    deps, _ = make()
    feed = FakeFeed([note(1), note(2)])
    evs, _ = collect(updates(deps, cfg=cfg_for(feed, authorize=Flaky(2)), polls=2))
    evs, _ = collect(updates(deps, cfg=cfg_for(feed), data=dict(SURFACES, cursor=pings(evs)[-1]), polls=1))
    assert ids(evs) == ["thr_2"]


def test_it_is_given_up_after_the_last_try_counted_audited_and_never_shown(make):
    deps, store = make()
    down = Flaky(1)
    cfg = cfg_for(FakeFeed([note(1), note(2)]), authorize=down, undecided_tries=3)
    evs, raw = collect(updates(deps, cfg=cfg, polls=6))
    assert ids(evs) == ["thr_2"] and "thr_1" not in raw
    assert down.asked.count(1) == 3 and cfg.given_up_count == 1 and reasons(store) == ["undecided"]


def test_the_tries_start_again_for_the_next_item(make):
    deps, _ = make()
    down = Flaky(1, 2)
    cfg = cfg_for(FakeFeed([note(1), note(2), note(3)]), authorize=down, undecided_tries=2)
    evs, _ = collect(updates(deps, cfg=cfg, polls=5))
    assert ids(evs) == ["thr_3"] and down.asked.count(1) == down.asked.count(2) == 2 and cfg.given_up_count == 2


def test_a_denial_is_final_and_asked_about_once(make):
    deps, _ = make()
    asked = []
    cfg = cfg_for(FakeFeed([note(1), note(2)]), authorize=lambda p, n: asked.append(n.seq))
    evs, _ = collect(updates(deps, cfg=cfg, polls=3))
    assert notes(evs) == [] and asked == [1, 2] and cfg.given_up_count == 0


def test_a_failure_just_before_the_first_frame_is_tried_again_and_shown_once(make):
    deps, _ = make()
    calls = []

    def second_call_fails(principal, n):
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("down")
        return allow_all(principal, n)

    evs, _ = collect(updates(deps, cfg=cfg_for(FakeFeed([note(1)]), authorize=second_call_fails), polls=2))
    assert ids(evs) == ["thr_1"] and len([e for e in evs if e.get("name") == "live.update"]) == 1


def test_an_item_shown_in_part_is_not_shown_again(make):
    deps, _ = make()
    calls = []

    def third_call_fails(principal, n):
        calls.append(1)
        if len(calls) == 3:
            raise RuntimeError("down")
        return allow_all(principal, n)

    evs, _ = collect(updates(deps, cfg=cfg_for(FakeFeed([note(1)]), authorize=third_call_fails), polls=3))
    assert ids(evs) == ["thr_1"]


def test_a_revoked_session_ends_the_stream_while_an_item_waits(make):
    deps, _ = make()

    def down(principal, n):
        deps.verifier.revoked.add("tok-a")
        raise RuntimeError("down")

    evs, _ = collect(updates(deps, cfg=cfg_for(FakeFeed([note(1)]), authorize=down), polls=5))
    assert evs[-1]["type"] == "RUN_ERROR" and evs[-1]["code"] == "permission_denied" and notes(evs) == []


# -- the resolver of the outbox feed --------------------------------------------------------------------------------
def outbox(flaky, count=3, **kw):
    store = MemoryStore()
    for i in range(1, count + 1):
        emit(store, "thread", rid=str(i))

    def looked_up(tenant_id, event):
        if flaky.fails(event["sequence"]):
            raise RuntimeError("lookup down")
        return resolve(tenant_id, event)

    return OutboxNotificationFeed(store, looked_up, **kw)


def test_a_resumed_read_stops_before_the_event_it_could_not_look_up():
    items, scanned = outbox(Flaky(2)).read_page(SALES, ALL, "0", 10)
    assert [n.seq for n in items] == [1, 2] and items[1] == Unresolved(2) and scanned == 1


def test_a_first_backlog_with_an_event_it_could_not_look_up_is_read_again():
    items, scanned = outbox(Flaky(2)).read_page(SALES, ALL, None, 10)
    assert [n.seq for n in items] == [1, 2, 3] and items[1] == Unresolved(2) and scanned == 0


def test_a_first_backlog_in_an_outage_asks_a_few_times_only():
    flaky = Flaky(*range(1, 51))
    items, scanned = outbox(flaky, count=50).read_page(SALES, ALL, None, 20)
    assert len(flaky.asked) == BACKLOG_UNRESOLVED and scanned == 0
    assert all(isinstance(n, Unresolved) for n in items)


def test_a_first_backlog_looks_up_no_more_than_it_shows():
    flaky = Flaky()
    items, _ = outbox(flaky, count=50).read_page(SALES, ALL, None, 5)
    assert [n.seq for n in items] == [46, 47, 48, 49, 50] and sorted(flaky.asked) == [46, 47, 48, 49, 50]


@pytest.mark.parametrize("failing", [(2,), (1, 2, 3)])
def test_the_stream_shows_the_whole_backlog_once_the_resolver_is_back(make, failing):
    deps, _ = make()
    cfg = cfg_for(outbox(Flaky(*failing, times=2)))
    evs, _ = collect(updates(deps, cfg=cfg, polls=6))
    assert ids(evs) == ["thr_1", "thr_2", "thr_3"] and evs[-1]["type"] == "RUN_FINISHED"


def test_the_place_the_feed_has_scanned_to_does_not_pass_over_an_undecided_item(make):
    """The feed looked all three up and says so; the authorizer has not decided about the second one yet."""
    deps, _ = make()
    evs, _ = collect(updates(deps, cfg=cfg_for(outbox(Flaky()), authorize=Flaky(2, times=1)), polls=3))
    assert ids(evs) == ["thr_1", "thr_2", "thr_3"]


@pytest.mark.parametrize("where", ["authorizer", "just before the frame", "resolver"])
def test_a_question_that_was_not_asked_because_of_others_never_uses_up_the_tries(make, where):
    """More calls hang in the process than it bears. The item waits longer than `undecided_tries` and is not lost."""
    deps, store = make()
    calls, crowded = [], [7]

    def answer(real, *args):
        calls.append(1)
        if crowded[0] and (where != "just before the frame" or len(calls) % 2 == 0):  # the item's own question passes
            crowded[0] -= 1
            raise NotAsked("too many calls are stuck in this process")
        return real(*args)

    events = MemoryStore()
    emit(events, "thread")
    if where == "resolver":
        cfg = cfg_for(OutboxNotificationFeed(events, lambda *a: answer(resolve, *a)), undecided_tries=2)
    else:
        cfg = cfg_for(OutboxNotificationFeed(events, resolve), undecided_tries=2, authorize=lambda *a: answer(allow_all, *a))
    evs, _ = collect(updates(deps, cfg=cfg, polls=9))
    assert ids(evs) == ["thr_1"] and crowded == [0] and cfg.given_up_count == 0 and reasons(store) == []


@pytest.mark.parametrize("asked,sent", [(2, []), (3, ["notification.new"])])
def test_roles_taken_away_while_the_record_is_read_stop_the_frame(make, asked, sent):
    """The authorizer is asked once for the item and again before each of its two frames."""
    deps, _ = make()
    calls = []

    def reads_the_record(principal, n):
        calls.append(principal.role_ids)
        if len(calls) == asked:
            deps.verifier.tokens["tok-a"] = Principal("t_acme", "u_1", ("hr",), "s1")
        return allow_all(principal, n)

    evs, raw = collect(updates(deps, cfg=cfg_for(FakeFeed([note(1)]), authorize=reads_the_record), polls=2))
    assert [e["name"] for e in evs if e["type"] == "CUSTOM"] == sent and evs[-1]["type"] == "RUN_ERROR"
    assert ("Layla" in raw) is bool(sent)


def test_an_event_that_can_never_be_looked_up_is_given_up_and_the_rest_is_shown(make):
    deps, store = make()
    flaky = Flaky(2)
    cfg = cfg_for(outbox(flaky), undecided_tries=3)
    evs, _ = collect(updates(deps, cfg=cfg, polls=8))
    assert ids(evs) == ["thr_1", "thr_3"] and flaky.asked.count(2) == 3
    assert cfg.given_up_count == 1 and reasons(store) == ["undecided"]


def test_a_read_that_takes_long_ends_with_what_it_has_and_goes_on_from_there():
    now = iter(range(100))  # every look at the clock is one second later
    feed = outbox(Flaky(), count=6, read_seconds=2.5, clock=lambda: next(now))
    items, scanned = feed.read_page(SALES, ALL, "0", 10)
    assert [n.seq for n in items] == [1, 2, 3] and scanned == 3
    assert [n.seq for n in feed.read_page(SALES, ALL, str(scanned), 10)[0]] == [4, 5, 6]


def test_a_page_that_takes_long_to_check_is_continued_and_the_heartbeat_saves_the_place(make):
    deps, _ = make()
    now = [0.0]

    def slow_denial(principal, n):
        now[0] += 2
        return None if n.seq < 5 else allow_all(principal, n)

    cfg = cfg_for(FakeFeed([note(i) for i in range(1, 6)]), authorize=slow_denial, page_seconds=3)
    evs, _ = collect(updates(deps, cfg=cfg, polls=3, clock=lambda: now[0]))
    assert [position(c) for c in pings(evs)] == [2, 4] and ids(evs) == ["thr_5"]
