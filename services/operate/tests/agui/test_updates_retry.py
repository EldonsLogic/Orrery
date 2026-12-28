"""OPR-027, ADR-0097 item 4: an item that could not be decided is asked about again, a bounded number of
times. It is never shown before it is decided, nothing behind it is shown first, and a reconnect does not lose it."""
import threading
from types import SimpleNamespace

import pytest

from agui import Principal
from agui import cursor as cursors
from agui.calls import NotAsked
from agui.notifications import NameChanged, Unresolved
from agui.outbox import OutboxNotificationFeed, Target
from agui.tries import Tries
from agui.updates import MAX_UNDECIDED_AUDITS
from evstream import MemoryStore

from conftest import make  # noqa: F401  (make is a fixture)
from test_outbox_feed import ALL, SALES, emit, resolve
from test_updates import KEY, FakeFeed, allow_all, cfg_for, collect, note, notes, updates
from test_updates_alerts import soon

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


@pytest.mark.parametrize("where", ["authorizer", "resolver"])
def test_in_a_run_of_undecided_items_the_first_takes_all_tries_and_each_further_one_a_poll(make, where):
    deps, store = make()
    down = Flaky(1, 2, 3, 4)
    if where == "authorizer":
        cfg = cfg_for(FakeFeed([note(i) for i in range(1, 6)]), authorize=down, undecided_tries=4)
    else:
        cfg = cfg_for(outbox(down, count=5), undecided_tries=4)
    evs, _ = collect(updates(deps, cfg=cfg, polls=7))
    first_look = [5, 4] if where == "resolver" else []  # the newest first, up to the first that fails
    assert down.asked == first_look + [1, 1, 1, 1, 2, 3, 4] and ids(evs) == []
    assert cfg.given_up_count == 4 and reasons(store) == ["undecided"] * 4  # every one is counted and audited
    evs, _ = collect(updates(deps, cfg=cfg, data=dict(SURFACES, cursor=pings(evs)[-1]), polls=1))
    assert ids(evs) == ["thr_5"]


def test_an_item_that_is_decided_ends_the_run(make):
    deps, _ = make()
    down = Flaky(1, 3)
    cfg = cfg_for(FakeFeed([note(1), note(2), note(3), note(4)]), authorize=down, undecided_tries=4)
    evs, _ = collect(updates(deps, cfg=cfg, polls=9))
    assert ids(evs) == ["thr_2", "thr_4"] and [down.asked.count(i) for i in (1, 3)] == [4, 4]


def test_an_item_that_nobody_was_asked_about_does_not_end_the_run(make):
    deps, _ = make()
    down = Flaky(1, 3)
    items = [note(1), note(2, audience_roles=("hr",)), note(3), note(4)]
    evs, _ = collect(updates(deps, cfg=cfg_for(FakeFeed(items), authorize=down, undecided_tries=4), polls=6))
    assert ids(evs) == ["thr_4"] and [down.asked.count(i) for i in (1, 3)] == [4, 1]


def test_a_question_that_was_not_put_does_not_end_the_run(make):
    """The first item takes its four polls. The second one is not asked about once and then once in vain: it is behind a
    given-up item, so that is enough."""
    deps, _ = make()
    asked = []

    def authorize(principal, n):
        asked.append(n.seq)
        if n.seq == 2 and asked.count(2) == 1:
            raise NotAsked("too many calls of others are stuck")
        if n.seq < 3:
            raise RuntimeError("down")
        return allow_all(principal, n)

    cfg = cfg_for(FakeFeed([note(1), note(2), note(3)]), authorize=authorize, undecided_tries=4)
    evs, _ = collect(updates(deps, cfg=cfg, polls=7))
    assert ids(evs) == ["thr_3"] and [asked.count(i) for i in (1, 2)] == [4, 2] and cfg.given_up_count == 2


def test_a_quiet_poll_ends_the_run(make):
    """The next item came later. A short fault must not cost it all its tries but one."""
    deps, _ = make()
    down = Flaky(1, 2)

    class Later(FakeFeed):
        def read(self, *a):
            if len(self.calls) == 5:  # four polls for the first item, one that finds nothing new
                self.items.append(note(2))
            return super().read(*a)

    cfg = cfg_for(Later([note(1)]), authorize=down, undecided_tries=4)
    collect(updates(deps, cfg=cfg, polls=12))
    assert [down.asked.count(i) for i in (1, 2)] == [4, 4]


def test_the_tries_go_on_when_the_client_reconnects(make):
    """Every connection breaks after two polls. The tries of all of them count, so the item behind gets through."""
    deps, store = make()
    now, down, cursor = [0.0], Flaky(1), None
    cfg, asked, shown = cfg_for(FakeFeed([note(1), note(2)]), authorize=down, undecided_tries=4), [], []
    for _ in range(3):
        now[0] += 1  # sooner than the next poll would have come
        evs, _ = collect(updates(deps, cfg=cfg, data=dict(SURFACES, cursor=cursor), polls=2, clock=lambda: now[0],
                                 sleep=lambda s: now.__setitem__(0, now[0] + s)))
        cursor, shown = pings(evs)[-1], shown + ids(evs)
        asked.append(down.asked.count(1))
    assert asked == [2, 4, 6] and shown == [] and cfg.given_up_count == 1  # a new connection comes too soon to count
    assert ids(collect(updates(deps, cfg=cfg, data=dict(SURFACES, cursor=cursor), polls=1))[0]) == ["thr_2"]
    assert reasons(store) == ["undecided"]


def test_the_count_of_others_never_passes_over_an_item_that_is_decided_for_this_person(make):
    office = Office(make, lambda who, nth: who == "u_1", tries=2)
    assert office.connect("ann", 4) == [] and office.cfg.given_up_count == 1
    assert office.connect("ben", 1) == ["thr_1"]


@pytest.mark.parametrize("breaks", [False, True])
@pytest.mark.parametrize("fails,shown", [(1, ["thr_1"]), (14, ["thr_1"]), (15, [])])
def test_everybody_has_a_round_of_own_questions_also_when_colleagues_have_used_up_theirs(make, fails, shown, breaks):
    """Ann's fifteen questions found no answer and she is past the item. Two seconds later Ben meets it."""
    office = Office(make, lambda who, nth: who == "u_1" or nth <= fails)
    assert office.connect("ann", 16) == [] and office.cfg.given_up_count == 1
    got = []
    for polls in [1] * 15 if breaks else [15]:  # on one connection, or with a new one for each question
        got += office.connect("ben", polls) if not got else []
        office.now += 2 * breaks
    assert got == shown and office.cfg.given_up_count == (1 if shown else 2)


def test_an_item_nobody_can_decide_holds_each_screen_for_one_round_and_nobody_for_the_round_of_another(make):
    """Ten people of one company look at the same time, and one comes later. What lies behind the item reaches the ten
    after their fifteen questions, and the late one after fifteen own ones. She holds up nobody but herself."""
    deps, _ = make()
    deps.verifier.tokens.update({f"tok-{i}": Principal("t_acme", f"p_{i}", ("sales",), f"s{i}") for i in range(11)})
    now, feed = [0.0], FakeFeed([note(1), note(2)])
    cfg = cfg_for(feed, authorize=Flaky(1), max_streams_per_tenant=11)
    screens, shown = {}, {}

    def poll():
        for i, body in screens.items():
            for raw in body:
                if b"notification.new" in raw:
                    shown[i, ids(collect(SimpleNamespace(body=[raw]))[0])[0]] = now[0]
                if b"live.ping" in raw or b"live.update" in raw and feed.items[-1].ref_id.encode() in raw:
                    break
        now[0] += cfg.poll_seconds

    def open_screens(people):
        screens.update({i: updates(deps, cfg=cfg, token=f"tok-{i}", polls=60, clock=lambda: now[0]).body for i in people})

    open_screens(range(10))
    for _ in range(16):
        poll()
    assert shown == {(i, "thr_2"): 30.0 for i in range(10)} and cfg.given_up_count == 10
    began = now[0]
    open_screens([10])
    poll()
    feed.items.append(note(3))
    for _ in range(16):
        poll()
    assert {shown[i, "thr_3"] for i in range(10)} == {began + 2} and shown[10, "thr_2"] == began + 30
    for body in screens.values():
        body.close()


@pytest.mark.parametrize("already", ["the tries were used up before", "behind a given-up item"])
def test_an_item_nobody_was_asked_about_is_never_given_up_whatever_was_counted_before(make, already):
    deps, _ = make()
    crowded = [3]

    def not_put(principal, n):
        if n.seq == 1:
            raise RuntimeError("down")
        if crowded[0]:
            crowded[0] -= 1
            raise NotAsked("too many calls of others are stuck")
        return allow_all(principal, n)

    cfg = cfg_for(FakeFeed([note(2)] if already.startswith("the") else [note(1), note(2)]), undecided_tries=2,
                  authorize=Flaky(2))
    if already.startswith("the"):
        now = [0.0]
        collect(updates(deps, cfg=cfg, polls=3, clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s)))
        assert cfg._tries._people["t_acme", "u_1"][2][0] == 2
    before, cfg.authorize = cfg.given_up_count, not_put
    evs, _ = collect(updates(deps, cfg=cfg, polls=8, clock=lambda: 5.0))
    assert ids(evs) == ["thr_2"] and crowded == [0]
    assert cfg.given_up_count - before == (0 if already.startswith("the") else 1)


def test_a_stream_audits_a_limited_number_of_given_up_items_and_counts_all(make):
    deps, store = make()
    n = MAX_UNDECIDED_AUDITS + 5
    cfg = cfg_for(FakeFeed([note(i) for i in range(1, n + 1)]), authorize=Flaky(*range(1, n + 1)), undecided_tries=1,
                  initial_backlog=n)
    collect(updates(deps, cfg=cfg, polls=n))
    assert cfg.given_up_count == n and reasons(store) == ["undecided"] * MAX_UNDECIDED_AUDITS


# -- what a person's count does after an answer, with colleagues and over time ---------------------------------------
class Office:
    """One company, one item, a clock that only the pauses of its streams move. `fails(person, how often it was asked)`
    says whether the authorizer gives no answer."""
    PEOPLE = {"ann": "tok-a", "ben": "tok-u2"}

    def __init__(self, make, fails, answer=allow_all, tries=15):
        self.deps, self.store = make()
        self.now, self.fails, self.answer, self.asked = 0.0, fails, answer, {"u_1": 0, "u_2": 0}
        self.cfg = cfg_for(FakeFeed([note(1)]), authorize=self.authorize, undecided_tries=tries)

    def authorize(self, principal, n):
        self.asked[principal.subject] += 1
        if self.fails(principal.subject, self.asked[principal.subject]):
            raise RuntimeError("down")
        return self.answer(principal, n)

    def connect(self, person, polls, on_pause=None, cursor=None):
        def sleep(seconds):
            self.now += seconds
            if on_pause:
                on_pause()

        evs, _ = collect(updates(self.deps, cfg=self.cfg, token=self.PEOPLE[person], polls=polls, sleep=sleep,
                                 clock=lambda: self.now, data=dict(SURFACES, cursor=cursor)))
        return ids(evs)


@pytest.mark.parametrize("later", ["ann", "ben"])
@pytest.mark.parametrize("answer,shown", [(allow_all, ["thr_1"]), (lambda p, n: None, [])])
def test_an_answer_ends_the_count_so_one_short_fault_later_costs_nobody_the_item(make, later, answer, shown):
    """Fourteen polls without an answer, then one: the item is decided. A new screen meets it with a single fault."""
    office = Office(make, lambda who, nth: who == "u_1" and nth <= 14, answer)
    assert office.connect("ann", 15) == shown and office.cfg.given_up_count == 0
    office.answer, seen = allow_all, office.asked["u_1" if later == "ann" else "u_2"]
    office.fails = lambda who, nth: nth == seen + 1
    office.now += 5
    assert office.connect(later, 2) == ["thr_1"] and office.cfg.given_up_count == 0


def tried(cfg):
    """What is counted now for the item of an `Office` and Ann."""
    return cfg._tries._people.get(("t_acme", "u_1"), {}).get(1, (0,))[0]


def leaves_at(office, person, frame, polls=20):
    """The client is gone when the stream hands over the first frame of this name."""
    body = updates(office.deps, cfg=office.cfg, token=office.PEOPLE[person], polls=polls, clock=lambda: office.now,
                   sleep=lambda s: setattr(office, "now", office.now + s), data=SURFACES).body
    assert any(frame.encode() in raw for raw in body)
    body.close()
    assert office.cfg._open == {}


@pytest.mark.parametrize("later", ["ann", "ben"])
@pytest.mark.parametrize("frame", ["notification.new", "live.update"])
def test_the_count_of_a_shown_item_ends_also_when_the_client_leaves_at_its_frames(make, later, frame):
    """The frame may not have arrived, so the client can ask for the item again. It is decided all the same: one short
    fault after it is the first try, not the fifteenth."""
    office = Office(make, lambda who, nth: who == "u_1" and nth <= 14)
    leaves_at(office, "ann", frame)
    assert tried(office.cfg) == 0
    seen = office.asked["u_1" if later == "ann" else "u_2"]
    office.fails, office.now = lambda who, nth: nth == seen + 1, office.now + 5
    assert office.connect(later, 2) == ["thr_1"] and office.cfg.given_up_count == 0


@pytest.mark.parametrize("answer", ["yes", "no"])
@pytest.mark.parametrize("identity", ["another role", "signed out", "does not answer"])
def test_an_answer_just_before_the_frame_ends_the_count_also_when_the_identity_check_after_it_ends_the_stream(
        make, answer, identity):
    office = Office(make, lambda who, nth: nth <= 4)
    tokens, verify = office.deps.verifier.tokens, office.deps.verifier.verify

    def answered(principal, n):
        if office.asked["u_1"] < 6:
            return allow_all(principal, n)
        if identity == "another role":
            tokens["tok-a"] = Principal("t_acme", "u_1", ("hr",), "s1")
        elif identity == "signed out":
            office.deps.verifier.revoked.add("tok-a")
        else:
            office.cfg.call_seconds, office.deps.verifier.verify = 0.05, lambda *a: threading.Event().wait(1)
        return allow_all(principal, n) if answer == "yes" else None

    office.answer = answered
    assert office.connect("ann", 9) == [] and office.asked["u_1"] == 6
    office.deps.verifier.verify = verify
    assert tried(office.cfg) == 0


@pytest.mark.parametrize("fails,given_up", [
    (lambda nth: True, 0),  # it waits
    (lambda nth: nth <= 4 or nth % 2 == 0, 0),  # an answer first, and none just before the frame
    (lambda nth: True, 1)])  # the last try was used up
def test_an_item_without_an_answer_keeps_its_count_when_the_client_leaves(make, fails, given_up):
    office = Office(make, lambda who, nth: fails(nth), tries=5 if given_up else 15)
    for _ in range(5):
        leaves_at(office, "ann", "live.ping", polls=1)
        office.now += 5
    assert tried(office.cfg) == 5 and office.cfg.given_up_count == given_up


def test_an_item_keeps_its_count_when_the_stream_ends_before_it_is_asked_about(make):
    office = Office(make, lambda who, nth: True)
    assert office.connect("ann", 3) == [] and tried(office.cfg) == 3
    read, office.now = office.cfg.feed.read, office.now + 5

    def signed_out(*a):
        office.deps.verifier.revoked.add("tok-a")
        return read(*a)

    office.cfg.feed.read = signed_out
    assert office.connect("ann", 3) == [] and office.asked["u_1"] == 3 and tried(office.cfg) == 3


def test_a_colleague_the_item_is_not_for_does_not_end_the_count(make):
    """Ann's screen passes Ben's item, and nobody was asked. Ben's next connection goes on with his four tries."""
    office = Office(make, lambda who, nth: True, tries=6)
    office.cfg.feed.items = [note(1, audience_roles=(), audience_subjects=("u_2",))]
    assert office.connect("ben", 4) == [] and office.connect("ann", 1) == []
    assert office.asked == {"u_1": 0, "u_2": 4} and office.cfg.given_up_count == 0
    office.now += 5
    assert office.connect("ben", 2) == [] and office.cfg.given_up_count == 1


def test_an_answer_of_the_resolver_ends_the_count_also_for_a_screen_the_item_is_not_for(make):
    """While the resolver is down nobody knows whose item it is, so Ben's screen counts too. Then it turns out to be
    Ann's: Ben's screen passes it without a question to the authorizer."""
    office = Office(make, lambda who, nth: nth == 1)
    store, left = MemoryStore(), [14]
    emit(store, "thread")

    def looked_up(tenant_id, event):
        if left[0]:
            left[0] -= 1
            raise RuntimeError("lookup down")
        return Target(ref_id="thr_1", audience_subjects=("u_1",))

    office.cfg.feed = OutboxNotificationFeed(store, looked_up)
    assert office.connect("ben", 15) == [] and left == [0] and office.asked["u_2"] == 0
    assert office.connect("ann", 2) == ["thr_1"] and office.cfg.given_up_count == 0


@pytest.mark.parametrize("behind", [False, True])
@pytest.mark.parametrize("answer,left", [("for nobody", 0), ("none", 5)])
def test_the_count_ends_when_the_resolver_says_the_item_is_for_nobody_and_stays_when_it_is_given_up(
        make, behind, answer, left):
    """In both cases the stream gets past the item, and the page of the next poll no longer has it."""
    office = Office(make, lambda who, nth: False, tries=5)
    store, looked = MemoryStore(), []
    for rid in ("1", "2")[:1 + behind]:
        emit(store, "thread", rid=rid)

    def looked_up(tenant_id, event):
        if event["sequence"] == 2:
            return resolve(tenant_id, event)
        looked.append(1)
        if answer == "for nobody" and len(looked) > 4:
            return None
        raise RuntimeError("lookup down")

    office.cfg.feed = OutboxNotificationFeed(store, looked_up)
    assert len(office.connect("ann", 8)) == behind and office.cfg.given_up_count == (answer == "none")
    assert tried(office.cfg) == left


@pytest.mark.parametrize("items,scanned,left", [
    ([note(2)], None, 0),  # a feed that does not say how far it scanned
    ([], 0, 3), ([], "9", 3), ([], 10 ** 30, 3)])  # not past it, and two answers that say nothing
def test_the_count_ends_only_when_a_later_page_really_goes_past_the_item(make, items, scanned, left):
    office = Office(make, lambda who, nth: True, tries=9)
    pauses = []

    def on_pause():
        pauses.append(1)
        if len(pauses) == 3:
            office.cfg.feed.items, office.fails = items, lambda who, nth: False
            if scanned is not None:
                office.cfg.feed.read_page = lambda *a: (items, scanned)

    assert office.connect("ann", 5, on_pause=on_pause) == [f"thr_{n.seq}" for n in items] and tried(office.cfg) == left


@pytest.mark.parametrize("pause,shown", [(60, []), (121, ["thr_1"])])
def test_a_count_nobody_added_to_for_two_minutes_is_over(make, pause, shown):
    """60 s is the longest pause of our web client before it connects again (`MAX_RESUME_MS`)."""
    office = Office(make, lambda who, nth: nth <= 15)
    assert office.connect("ann", 14) == [] and office.cfg.given_up_count == 0
    office.now += pause
    assert office.connect("ann", 2) == shown and office.cfg.given_up_count == (0 if shown else 1)


def test_a_colleague_who_still_gets_no_answer_keeps_the_count_of_the_own_connection(make):
    """Ann is answered while Ben waits. That does not let Ben wait longer than one round."""
    office = Office(make, lambda who, nth: who == "u_2", tries=6)
    ann = []
    assert office.connect("ben", 6, on_pause=lambda: ann.append(office.connect("ann", 1))) == []
    assert ann == [["thr_1"]] * 5 and office.asked["u_2"] == 6 and office.cfg.given_up_count == 1


def test_what_a_colleague_counted_before_an_answer_costs_nobody_else_the_item(make):
    """Ben had five of six tries when Ann was answered. A single fault of her own later is her first try."""
    office = Office(make, lambda who, nth: who == "u_2", tries=6)
    pauses = []

    def on_pause():
        pauses.append(1)
        if len(pauses) == 5:
            assert office.connect("ann", 1) == ["thr_1"]

    assert office.connect("ben", 6, on_pause=on_pause) == [] and office.cfg.given_up_count == 1
    seen = office.asked["u_1"]
    office.fails, office.now = lambda who, nth: nth == seen + 1, office.now + 5
    assert office.connect("ann", 2) == ["thr_1"] and office.cfg.given_up_count == 1


def test_after_an_answer_a_colleague_who_keeps_reconnecting_still_gets_past_the_item(make):
    office = Office(make, lambda who, nth: who == "u_2", tries=6)
    office.connect("ben", 2)
    assert office.connect("ann", 1) == ["thr_1"]
    for _ in range(6):
        office.connect("ben", 2)
    assert office.cfg.given_up_count >= 1


@pytest.mark.parametrize("fails,colleague", [
    (lambda who, nth: who == "u_2", True),  # each time a colleague gets an answer in between
    (lambda who, nth: nth % 2 == 0, False)])  # an answer first, and none just before the frame
def test_a_person_who_keeps_reconnecting_waits_no_longer_than_one_round(make, fails, colleague):
    office, connects = Office(make, fails, tries=6), 0
    while not office.cfg.given_up_count and connects < 20:
        connects += 1
        assert office.connect("ben", 2) == []
        if colleague:
            assert office.connect("ann", 1) == ["thr_1"]
        office.now += 5
    assert connects == 3 and office.cfg.given_up_count == 1  # two questions a connection, six tries
    assert list(office.cfg._tries._people) == [("t_acme", "u_2")]  # a person's id may be in several companies


def test_an_answer_that_did_not_decide_the_item_does_not_end_the_count(make):
    """An answer first, and none just before the frame: nobody got the item. Two connections use up a round each."""
    office = Office(make, lambda who, nth: nth % 2 == 0, tries=4)
    for person, given_up in (("ben", 0), ("ann", 0), ("ben", 1), ("ann", 2)):
        assert office.connect(person, 2) == [] and office.cfg.given_up_count == given_up
        office.now += 5


def test_a_persons_own_tries_end_with_the_item_and_only_questions_that_were_put_count(make):
    office = Office(make, lambda who, nth: nth in (1, 2, 3, 4, 5, 9), tries=6)

    def not_put(principal, n):
        raise NotAsked("too many calls of others are stuck")

    put, office.cfg.authorize = office.cfg.authorize, not_put
    assert office.connect("ben", 5) == []
    office.cfg.authorize = put
    for polls, shown in ((5, []), (1, ["thr_1"]), (2, ["thr_1"])):  # five in vain; shown; a new screen after one fault
        office.now += 5
        assert office.connect("ben", polls) == shown
    assert office.cfg.given_up_count == 0


def test_a_question_that_was_not_put_in_a_run_is_no_try_for_anybody_else(make):
    """Behind a given-up item one poll is enough, on that connection. It says nothing about a screen that opens now."""
    deps, _ = make()
    now, second = [0.0], [NotAsked("too many calls of others are stuck")]

    def authorize(principal, n):
        if n.seq == 1 and principal.subject == "u_1":
            raise RuntimeError("down")
        if n.seq == 2 and second:
            raise second.pop()
        return allow_all(principal, n)

    cfg = cfg_for(FakeFeed([note(1), note(2)]), authorize=authorize, undecided_tries=3)
    run = dict(cfg=cfg, clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
    assert ids(collect(updates(deps, polls=4, **run))[0]) == [] and cfg.given_up_count == 1 and second == []
    second.append(RuntimeError("one short fault"))
    now[0] += 5
    assert ids(collect(updates(deps, token="tok-u2", polls=2, **run))[0]) == ["thr_1", "thr_2"]
    assert cfg.given_up_count == 1


# -- the count itself -------------------------------------------------------------------------------------------------
def test_streams_that_ask_at_the_same_moment_do_not_add_up():
    tries = Tries()
    assert [tries.add("t", 7, None, True, now=10.0, every=2.0) for _ in range(10)] == [1] * 10
    assert [tries.add("t", 7, 1, True, now=12.0, every=2.0) for _ in range(10)] == [2] * 10
    assert tries.add("t", 7, None, True, now=13.9, every=2.0) == 2  # a new one, before the next poll is due
    assert tries.add("t", 7, None, True, now=14.0, every=2.0) == 3
    assert tries.add("t", 7, 1, True, now=14.0, every=2.0) == 3  # one that was behind goes on from the highest


def test_only_questions_that_were_put_are_stored():
    tries = Tries()
    assert [tries.add("t", 7, 14, False, now=float(i), every=2.0) for i in range(9)] == [14] * 9  # in a run
    assert tries._people == {}
    assert tries.add("t", 7, 14, True, now=9.0, every=2.0) == 15
    assert tries.add("t", 7, None, True, now=11.0, every=2.0) == 2  # for a new screen: the second question


def test_an_answer_ends_the_count_of_that_item_and_person_only():
    tries = Tries()
    for who, seq in (("a", 1), ("a", 2), ("b", 1)):
        tries.add(who, seq, None, True, now=0.0, every=2.0)
    tries.answered("a", 1)
    tries.answered("c", 1)  # never counted
    assert {who: list(items) for who, items in tries._people.items()} == {"a": [2], "b": [1]}
    tries.answered("a", 2)
    assert list(tries._people) == ["b"]  # nothing is kept about a person without a count


def test_a_count_ends_by_itself_and_every_try_keeps_it():
    tries = Tries(keep=10)
    assert [tries.add("t", 7, None, True, now=now, every=2.0) for now in (0.0, 9.0, 19.0, 29.1, 30.0)] == [1, 2, 3, 1, 1]


def test_the_counts_are_bounded_and_a_person_only_pushes_out_the_own_items():
    tries = Tries(items=3, people=2)
    for seq in (1, 2, 3):
        tries.add("a", seq, None, True, now=0.0, every=2.0)
    for seq in range(100):
        tries.add("b", seq, None, True, now=0.0, every=2.0)
    assert [tries.add("a", seq, None, False, now=1.0, every=2.0) for seq in (1, 2, 3)] == [1, 1, 1]
    assert {who: list(items) for who, items in tries._people.items()} == {"a": [1, 2, 3], "b": [97, 98, 99]}
    tries.add("a", 3, None, True, now=2.0, every=2.0)
    tries.add("c", 1, None, True, now=2.0, every=2.0)
    assert list(tries._people) == ["a", "c"]  # the one that asked longest ago goes


@pytest.mark.parametrize("renames,shown,given_up", [(1, ["thr_2"], 1), (99, [], 2)])
def test_a_renamed_item_has_a_full_round_also_behind_a_given_up_one_and_no_more(make, renames, shown, given_up):
    """The first item never gets an answer. The second one does, and its name is not the one that was looked up."""
    deps, _ = make()
    left, seen = [renames], []

    def authorize(principal, n):
        if n.seq == 1:
            raise RuntimeError("down")
        if left[0]:
            left[0] -= 1
            raise NameChanged
        return allow_all(principal, n)

    cfg = cfg_for(FakeFeed([note(1), note(2)]), authorize=authorize, undecided_tries=4, on_alert=lambda *a: seen.append(a))
    evs, _ = collect(updates(deps, cfg=cfg, polls=9))
    assert ids(evs) == shown and cfg.given_up_count == given_up and cfg.authorize_failed_count == 4
    assert 99 - left[0] == 4 or renames == 1  # one that is renamed all the time is given up after a round, with its alert
    assert soon(lambda: {name for name, _ in seen} == {"authorize_failed", "item_given_up"})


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


def test_a_first_backlog_with_an_event_it_could_not_look_up_stops_before_it():
    items, scanned = outbox(Flaky(2)).read_page(SALES, ALL, None, 10)
    assert [n.seq for n in items] == [1, 2] and items[1] == Unresolved(2) and scanned == 1


def test_a_first_backlog_in_an_outage_asks_twice_and_stays_before_its_oldest_event():
    flaky = Flaky(*range(1, 51))
    assert outbox(flaky, count=50).read_page(SALES, ALL, None, 20) == ([Unresolved(31)], 30)
    assert flaky.asked == [50, 31]


def test_the_oldest_event_of_a_first_backlog_that_fails_is_asked_about_once():
    flaky = Flaky(31)
    items, scanned = outbox(flaky, count=50).read_page(SALES, ALL, None, 20)
    assert [n.seq for n in items] == list(range(31, 51)) and items[0] == Unresolved(31) and scanned == 30
    assert flaky.asked.count(31) == 1


def every_item(evs, cfg, wanted):
    """What was shown, and that each of the others was given up, which counts and alerts it."""
    shown = ids(evs)
    assert shown == [f"thr_{i}" for i in wanted if f"thr_{i}" in shown]  # in order, each once
    assert len(shown) + cfg.given_up_count == len(wanted)
    return len(shown)


@pytest.mark.parametrize("asks_until_it_is_back,shown", [(10 ** 6, 0), (2, 15)])
def test_after_an_outage_no_item_of_the_first_backlog_is_passed_over_in_silence(make, asks_until_it_is_back, shown):
    deps, store = make()
    down, seen = Flaky(*range(1, 31), times=asks_until_it_is_back), []
    if shown:  # back after the first five were given up
        down.left.update(dict.fromkeys(range(16, 31), 0))
    feed = outbox(down, count=30)
    cfg = cfg_for(feed, undecided_tries=2, on_alert=lambda *a: seen.append(a))
    evs, _ = collect(updates(deps, cfg=cfg, polls=40))
    assert every_item(evs, cfg, range(11, 31)) == shown and set(range(11, 31)) <= set(down.asked)
    assert feed.resolve_failure_count >= cfg.given_up_count and len(reasons(store)) == cfg.given_up_count
    assert soon(lambda: seen) and seen == [("item_given_up", "t_acme")]


def test_a_lookup_that_is_only_slow_costs_a_first_backlog_nothing(make):
    """Each answer takes a second and a read has 2.5: the newest three used to be all that was ever asked about."""
    deps, _ = make()
    now = [0.0]

    class Slow(Flaky):
        def fails(self, seq):
            now[0] += 1
            return super().fails(seq)

    slow = Slow()
    cfg = cfg_for(outbox(slow, count=30, read_seconds=2.5, clock=lambda: now[0]))
    evs, _ = collect(updates(deps, cfg=cfg, polls=12))
    assert every_item(evs, cfg, range(11, 31)) == 20 and slow.asked[:4] == [30, 29, 28, 11]


@pytest.mark.parametrize("where", ["resolver", "authorizer", "plain feed", "after a reconnect"])
def test_newer_items_do_not_push_the_very_first_one_out_while_it_waits(make, where):
    deps, _ = make()
    store, plain, down = MemoryStore(), FakeFeed([note(1)]), Flaky(1, times=2)
    emit(store, "thread")

    def fails(seq):
        failed = down.fails(seq)
        if failed and len(plain.items) == 1:  # more than a first backlog holds
            plain.items += [note(i) for i in range(2, 31)]
            for i in range(2, 31):
                emit(store, "thread", rid=str(i))
        if failed:
            raise RuntimeError("down")

    looked_up = OutboxNotificationFeed(store, lambda t, e: (where == "authorizer" or fails(e["sequence"]), resolve(t, e))[1])
    cfg = cfg_for(plain if where == "plain feed" else looked_up)
    if where in ("authorizer", "plain feed"):
        cfg.authorize = lambda p, n: fails(n.seq) or allow_all(p, n)
    evs, _ = collect(updates(deps, cfg=cfg, polls=1 if where == "after a reconnect" else 6))
    if where == "after a reconnect":
        assert ids(evs) == [] and position(pings(evs)[-1]) == 0
        evs, _ = collect(updates(deps, cfg=cfg, data=dict(SURFACES, cursor=pings(evs)[-1]), polls=6))
    assert ids(evs) == [f"thr_{i}" for i in range(1, 31)] and cfg.given_up_count == 0


def test_a_badly_shaped_event_older_than_the_fault_is_counted():
    store = MemoryStore()
    for i in range(1, 5):
        emit(store, "thread", rid=str(i))
    events = [dict(e) for e in store.read("t_acme")]
    events[0]["subject"] = "thread"
    feed = OutboxNotificationFeed(store, lambda t, e: 1 / 0)
    feed._backlog = lambda tenant: (events, 4)
    assert feed.read_page(SALES, ALL, None, 10) == ([Unresolved(2)], 1)
    assert feed.resolve_failure_count == 3  # events 4 and 2, and the one nobody can read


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
    assert ids(evs) == ["thr_1", "thr_3"] and flaky.asked == [3, 2, 1, 2, 2, 2, 3]  # 3 and 2: the first look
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
