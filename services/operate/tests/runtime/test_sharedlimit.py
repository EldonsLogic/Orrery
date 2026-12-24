"""SEC-009, Q-562: one count for all servers, and each server alone with its share while the store does not answer."""
import asyncio
import math
import multiprocessing
import threading
import time

import evstream  # noqa: F401  on the path via conftest; a missing package fails, never skips
import pytest

from counter_store_contract import Bench, CounterStoreContract
from counter_store_fake import MemoryCounterStore, Serving
from runtime import DEFAULT_RULES, RateLimited, RateLimitedTools, RateLimiter, RateRule, ToolRequest
from runtime.sharedlimit import STORE_WORKERS, TENANT_WORKERS, SharedRateLimiter, StoreReply, _Slots

SECRET = b"k" * 32
USER2 = (RateRule("turn", "user", 60, 2),)
FAR = 3600.0  # sync by hand
DAY = 86400.0


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


class Switch:
    """A store that can be taken away: `mode` is None (works) or a function called instead of the store."""

    def __init__(self, inner):
        self.inner, self.mode = inner, None

    def take(self, *a):
        return self.inner.take(*a) if self.mode is None else self.mode(*a)


def down(*_):
    raise ConnectionError("redis://user:pass@10.0.0.1 refused")


def world(rules=USER2, servers=2, n=None, clock=None, **kw):
    """`n` servers (default: all of them) with one clock each, on one store that has run for a day."""
    clock = clock or Clock()
    store = Switch(MemoryCounterStore(clock, DAY))
    kw = {"sync_every_s": FAR, **kw}
    return [SharedRateLimiter(clock, store, servers, SECRET, rules, **kw) for _ in range(n or servers)], store, clock


def reason(lim, *a):
    with pytest.raises(RateLimited) as ei:
        lim.admit(*(a or ("turn", "t_a", "u_1")))
    return ei.value


def admitted(lims, tries, *a):
    """How many of `tries` calls get through, sent to the servers in turn."""
    ok = 0
    for i in range(tries):
        try:
            lims[i % len(lims)].admit(*(a or ("turn", "t_a", "u_1")))
            ok += 1
        except RateLimited:
            pass
    return ok


# ---- the store's contract, on the fake and on a store in another process with its own clock -----------------------
class TestFakeStore(CounterStoreContract):
    @pytest.fixture
    def bench(self):
        clock = Clock()
        store = MemoryCounterStore(clock)

        def advance(seconds):
            clock.t += seconds
        yield Bench(lambda: store, advance, store.holds, store.lose)


class TestStoreInAnotherProcess(CounterStoreContract):
    @pytest.fixture
    def bench(self):
        with Serving(ctx=multiprocessing.get_context("spawn")) as s:
            store = s.Store()
            yield Bench(lambda: store, time.sleep, store.holds, store.lose)


# ---- one count for all servers -----------------------------------------------------------------------------------
def test_servers_share_one_count_and_the_refusal_is_the_old_one():
    lims, _, clock = world((RateRule("turn", "user", 60, 2), RateRule("turn", "tenant", 60, 3)), n=3)
    lims[0].admit("turn", "t_a", "u_1")
    clock.t += 15
    lims[1].admit("turn", "t_a", "u_1")
    e = reason(lims[2])
    assert (e.code, e.reason, e.retryable, e.retry_after_s, e.first) == ("rate_limited", "user_limit", True, 45, True)
    assert reason(lims[2]).first is False
    for lim in lims:
        reason(lim)  # refused calls cost the tenant nothing
    lims[0].admit("turn", "t_a", "u_2")
    assert reason(lims[1], "turn", "t_a", "u_3").reason == "tenant_limit"
    clock.t += 45
    lims[2].admit("turn", "t_a", "u_1")


def test_servers_with_their_own_clocks_share_one_count():
    """A monotonic clock starts anywhere on each machine, so no server's time is ever compared with another's."""
    clock = Clock()
    lims, store, _ = world(clock=clock)
    other = SharedRateLimiter(Clock(9_000_000.0), store, 2, SECRET, USER2, sync_every_s=FAR)
    assert admitted([lims[0], other], 6) == 2


def _worker(store, gate, out, tries):
    from runtime import RateLimited as Refused
    lim = SharedRateLimiter(time.monotonic, store, 2, SECRET, (RateRule("turn", "user", 60, 20),), wait_s=5.0,
                            sync_every_s=FAR)
    lim.admit("turn", "t_warm", "u_1")  # connected, before the race starts
    gate.wait(30)
    ok = 0
    for _ in range(tries):
        try:
            lim.admit("turn", "t_a", "u_1")
            ok += 1
        except Refused:
            pass
    out.put((ok, sum(len(o.owed) for o in lim._own.values())))


def test_two_worker_processes_race_for_one_count():
    ctx = multiprocessing.get_context("spawn")
    with Serving(ctx=ctx) as s:
        store = s.Store(time.monotonic, DAY)
        gate, out = ctx.Barrier(2), ctx.Queue()
        ps = [ctx.Process(target=_worker, args=(store, gate, out, 40)) for _ in range(2)]
        [p.start() for p in ps]
        got = [out.get(timeout=60) for _ in ps]
        [p.join(30) for p in ps]
    assert [owed for _, owed in got] == [0, 0]  # the store answered every call: nobody fell back
    assert sum(ok for ok, _ in got) == 20


def test_two_servers_that_check_at_the_same_moment():
    """Both calls stand between check and record. With one step for both, the second sees the first."""
    lims, store, _ = world((RateRule("turn", "user", 60, 1),), servers=1, n=2, wait_s=5.0)
    both = threading.Barrier(2)

    def between():
        try:
            both.wait(0.2)
        except threading.BrokenBarrierError:
            pass
    store.inner.between = between
    ok = []
    ts = [threading.Thread(target=lambda lim=lim: ok.append(admitted([lim], 1))) for lim in lims]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sum(ok) == 1


# ---- keys --------------------------------------------------------------------------------------------------------
def test_keys_hold_no_personal_data_and_need_the_secret():
    lims, store, clock = world()
    lims[0].admit("turn", "acme-trading", "layla@acme.example")
    sent = repr(store.inner.calls)
    assert not any(word in sent for word in ("acme", "layla", "turn", "user"))
    key = store.inner.calls[0][0][0].key
    lims[1].admit("turn", "acme-trading", "layla@acme.example")
    assert store.inner.calls[1][0][0].key == key  # every server finds the same counter
    SharedRateLimiter(clock, store, 2, b"z" * 32, USER2).admit("turn", "acme-trading", "layla@acme.example")
    assert store.inner.calls[2][0][0].key != key  # a guessed id cannot be checked without the secret
    lims[0].admit("turn", "other-company", "layla@acme.example")
    assert not set(store.inner.calls[3][0][0].key.split(".")) & set(key.split("."))  # one person, two companies


@pytest.mark.parametrize("one,two", [(("t_a", "u_1"), ("t_b", "u_1")), (("t_a", "bu_1"), ("t_ab", "u_1")),
                                     (("t", '","u'), ('t","', "u"))])
def test_no_tenant_or_user_can_fill_the_counter_of_another(one, two):
    lims, store, _ = world((RateRule("turn", "user", 60, 2), RateRule("turn", "tenant", 60, 9)))
    assert admitted(lims, 5, "turn", *one) == 2
    assert admitted(lims, 5, "turn", *two) == 2


def test_ids_that_are_not_valid_text_still_have_their_own_counter():
    lims, store, _ = world()
    for user in ("\ud800", "\ud801"):  # one call each: no refusal, so no log line with the broken id
        lims[0].admit("turn", "t_a", user)
    assert len({call[0][0].key for call in store.inner.calls}) == 2


def test_the_store_is_only_asked_about_the_callers_tenant():
    lims, store, _ = world((RateRule("turn", "user", 60, 4), RateRule("turn", "tenant", 60, 8)))
    store.mode = down
    lims[0].admit("turn", "t_b", "u_9")  # owed by another tenant
    store.mode = None
    lims[0].admit("turn", "t_a", "u_1")
    windows, _, owed = store.inner.calls[-1]
    assert owed == () and len({w.key.split(".")[0] for w in windows}) == 1


# ---- the store does not answer: each server with its share -------------------------------------------------------
@pytest.mark.parametrize("limit,servers", [(20, 1), (20, 3), (7, 2), (10, 10), (11, 4), (300, 7)])
def test_shares_never_add_up_to_more_than_the_limit(limit, servers):
    lims, store, _ = world((RateRule("turn", "user", 3600, limit),), servers)
    store.mode = down
    got = [admitted([lim], limit + 5) for lim in lims]
    assert got == [limit // servers] * servers and sum(got) <= limit


def test_a_share_refusal_reads_like_every_other_limit_refusal():
    (lim, _), store, clock = world((RateRule("turn", "user", 60, 4),))
    store.mode = down
    lim.admit("turn", "t_a", "u_1")
    clock.t += 20
    lim.admit("turn", "t_a", "u_1")
    e = reason(lim)
    assert (e.reason, e.retryable, e.retry_after_s) == ("user_limit", True, 40)
    clock.t += 40
    lim.admit("turn", "t_a", "u_1")


@pytest.mark.parametrize("rules", [(RateRule("turn", "user", 60, 2),), DEFAULT_RULES])
def test_more_servers_than_the_smallest_limit_is_a_wrong_setup(rules, caplog):
    """The share would be nothing, so the first outage would refuse every chat. The store works here."""
    least = min(r.limit for r in rules)
    kind = rules[0].kind
    world(rules, least)[0][0].admit(kind, "t_a", "u_1")
    assert "setup refused" not in caplog.text
    lims, store, _ = world(rules, least + 1, n=1)
    assert "setup refused: servers" in caplog.text  # at setup, not only with the first call
    assert (reason(lims[0], kind, "t_a", "u_1").reason, store.inner.calls) == ("policy_missing", [])


@pytest.mark.parametrize("servers", [None, 0, -1, 1.5, True, "3", float("nan"), 10 ** 9])
def test_an_unknown_or_wrong_server_count_refuses_from_the_first_call(servers):
    lims, store, _ = world(servers=servers, n=1)  # found on the first day, with a store that works
    e = reason(lims[0])
    assert (e.reason, e.retryable, store.inner.calls) == ("policy_missing", False, [])


@pytest.mark.parametrize("bad", [{"key_secret": b"short"}, {"key_secret": "k" * 32}, {"key_secret": None},
                                 {"wait_s": 0}, {"wait_s": float("inf")}, {"wait_s": 30}, {"store": None},
                                 {"rules": ()}, {"sync_every_s": 0}])
def test_a_wrong_setup_refuses(bad):
    kw = {"store": MemoryCounterStore(Clock()), "servers": 2, "key_secret": SECRET, "rules": USER2, **bad}
    assert reason(SharedRateLimiter(Clock(), **kw)).reason == "policy_missing"


def cancelled(*_):
    raise asyncio.CancelledError


def _reply(recorded=True, memory_s=86400.0, counts=((1, 0.0),)):
    return lambda *_: StoreReply(recorded, memory_s, counts)


@pytest.mark.parametrize("lie", [
    cancelled, lambda *_: None, lambda *_: "OK", lambda *_: 1, lambda *_: (True, 86400.0, ((1, 0.0),)),
    _reply(recorded=1), _reply(recorded="yes"), _reply(counts=()), _reply(counts=((1, 0.0), (1, 0.0))),
    _reply(counts=[(1, 0.0)]), _reply(counts=((1,),)), _reply(counts=((-1, 0.0),)), _reply(counts=(("1", 0.0),)),
    _reply(counts=((True, 0.0),)), _reply(counts=((0, 0.0),)), _reply(counts=((10 ** 30, 0.0),)),
    _reply(counts=((5, 0.0),)), _reply(memory_s=-1.0), _reply(memory_s="1"), _reply(memory_s=float("nan")),
    _reply(memory_s=1e300), _reply(False, counts=((10 ** 30, 5.0),)), _reply(False, counts=((4, -5.0),)),
    _reply(False, counts=((4, 0.0),)), _reply(False, counts=((4, 60.1),)), _reply(False, counts=((4, "5"),)),
    _reply(False, counts=((4, float("nan")),)), _reply(False, counts=((1, 5.0),)),
    _reply(),  # always "you are the first": believable once, not when this server knows better
])
def test_a_store_that_lies_counts_as_a_store_that_is_down(lie):
    lims, store, _ = world((RateRule("turn", "user", 60, 4),))
    store.mode = lie
    assert [admitted([lim], 9) for lim in lims] == [2, 2]


def test_a_counter_the_store_dropped_is_noticed_by_the_server_that_filled_it():
    lims, store, _ = world((RateRule("turn", "user", 60, 6),))
    assert admitted(lims[:1], 4) == 4
    store.inner._keys.clear()  # evicted, and the store says nothing about it
    assert admitted(lims[:1], 20) == 2  # not believed until its count can be true again: 6 in all


# ---- the time limit ----------------------------------------------------------------------------------------------
def test_no_call_waits_longer_than_the_time_limit():
    (lim, _), store, _ = world((RateRule("turn", "user", 60, 100),), wait_s=0.1)
    free = threading.Event()
    store.mode = lambda *_: free.wait(30)
    waits, before = [], threading.active_count()

    def call():
        t = time.monotonic()
        lim.admit("turn", "t_a", "u_1")
        waits.append(time.monotonic() - t)
    try:
        ts = [threading.Thread(target=call) for _ in range(24)]  # more than the limiter has store workers
        [t.start() for t in ts]
        [t.join() for t in ts]
        assert len(waits) == 24 and max(waits) < 2.0  # 0.1 s and a loaded machine; the store holds each for 30 s
        assert threading.active_count() - before <= 9  # hung calls keep eight workers (and one sync timer) at most
    finally:
        free.set()


def test_a_flood_during_an_outage_takes_only_its_own_share():
    """Refused calls that still wait for the store must not take the places of another user of the same tenant."""
    rules = (RateRule("turn", "user", 60, 4), RateRule("turn", "tenant", 60, 12))
    (lim, _), store, _ = world(rules, wait_s=0.3)
    free, got = threading.Event(), []
    store.mode = lambda *_: free.wait(30)

    def call(user):
        if admitted([lim], 1, "turn", "t_a", user):
            got.append(user)
    try:
        ts = [threading.Thread(target=call, args=(u,)) for u in ["u_1"] * 20 + ["u_2"]]
        [t.start() for t in ts]
        [t.join() for t in ts]
    finally:
        free.set()
    assert sorted(got) == ["u_1", "u_1", "u_2"]


def held_for(tenant, store, gate):
    """The store answers everyone but `tenant`, whose calls wait for `gate`. Returns the list of its waiting calls."""
    waiting, mark = [], []

    def take(windows, hit, owed, timeout_s):
        if windows and windows[0].key.startswith(mark[0]):
            waiting.append(hit)
            gate.wait(30)
        return store.inner.take(windows, hit, owed, timeout_s)
    mark.append(SharedRateLimiter(Clock(), store, 1, SECRET, USER2)._key(USER2[0], tenant, "").split(".")[0])
    store.mode = take
    return waiting


def test_one_tenant_cannot_use_up_the_way_to_the_store():
    """The store is healthy and tenant A floods it. Tenant B, half way to its limit, is judged by the store."""
    rules = (RateRule("turn", "user", 60, 20),)
    (lim, _), store, _ = world(rules, wait_s=5.0)
    assert admitted([lim], 10, "turn", "t_b", "u_1") == 10  # B's share of 20 on this server is used
    gate = threading.Event()
    waiting = held_for("t_a", store, gate)
    ts = [threading.Thread(target=admitted, args=([lim], 1, "turn", "t_a", f"u_{i}")) for i in range(40)]
    try:
        [t.start() for t in ts]
        while len(waiting) < 2:
            time.sleep(0.005)
        assert admitted([lim], 5, "turn", "t_b", "u_1") == 5
        assert len(waiting) == 2 < STORE_WORKERS
    finally:
        gate.set()
        [t.join() for t in ts]


def test_a_free_slot_goes_to_the_tenant_served_longest_ago():
    """Four busy tenants hold every slot and more of their calls wait. A fifth tenant comes last and is served first."""
    slots, order = _Slots(), []
    busy = [t for t in "abcd" for _ in range(TENANT_WORKERS)]
    assert len(busy) == STORE_WORKERS and all(slots.take(t, 1) for t in busy)
    assert slots.take("e", 0.01) is False

    def wait(tenant):
        if slots.take(tenant, 30):
            order.append(tenant)
            slots.give(tenant)
    ts = [threading.Thread(target=wait, args=(t,)) for t in "aaaabbbbccccdddd"]
    [t.start() for t in ts]
    while sum(slots._waiting.values()) < 16:
        time.sleep(0.005)
    ts.append(threading.Thread(target=wait, args=("e",)))
    ts[-1].start()
    while "e" not in slots._waiting:
        time.sleep(0.005)
    slots.give(busy[0])  # one place: until "e" gives it back, nobody else can have it
    ts[-1].join(30)
    assert order[:1] == ["e"]
    [slots.give(t) for t in busy[1:]]
    [t.join(30) for t in ts]
    assert len(order) == 17
    assert not (slots._used or slots._waiting or slots._served)  # nothing is kept for tenants that are gone


def test_a_refused_flood_does_not_reach_the_store():
    lims, store, clock = world()
    assert admitted(lims[:1], 3) == 2
    asked = len(store.inner.calls)
    clock.t += 20
    e = [reason(lims[0]) for _ in range(50)][-1]
    assert (e.reason, e.retry_after_s, len(store.inner.calls)) == ("user_limit", 40, asked)
    lims[0].admit("turn", "t_a", "u_2")  # only the full counter is remembered
    clock.t += 40
    lims[0].admit("turn", "t_a", "u_1")  # and only until the store has a place again


def test_a_server_that_knows_the_limit_is_reached_gives_no_share_in_an_outage():
    lims, store, _ = world((RateRule("turn", "user", 60, 6),))
    assert (admitted(lims[:1], 6), admitted(lims[1:], 1)) == (6, 0)
    store.mode = down
    assert admitted(lims, 20) == 0


def test_a_refusal_learned_while_a_call_waits_holds_for_that_call_too():
    lims, store, _ = world((RateRule("turn", "user", 60, 6),), wait_s=5.0)
    assert admitted(lims[:1], 6) == 6

    def meanwhile(*_):
        store.mode = None
        reason(lims[1])  # another call of the same user asks the store, which is full
        raise ConnectionError
    store.mode = meanwhile
    assert reason(lims[1]).reason == "user_limit"


def test_no_way_to_the_store_is_our_fault_and_not_too_fast():
    rules = (RateRule("turn", "user", 60, 4),)
    (lim, _), store, _ = world(rules, wait_s=0.1)
    gate = threading.Event()
    waiting = held_for("t_a", store, gate)
    ts = [threading.Thread(target=admitted, args=([lim], 1, "turn", "t_a", f"v_{i}")) for i in range(2)]
    try:
        [t.start() for t in ts]
        while len(waiting) < 2:
            time.sleep(0.005)
        assert admitted([lim], 2) == 2  # both slots of the tenant are taken: this server's share
        e = reason(lim)
        assert (e.reason, e.retryable) == ("store_error", False)  # two of four: the caller is not over the limit
    finally:
        gate.set()
        [t.join() for t in ts]


def test_an_answer_that_comes_too_late_is_counted_once():
    lims, store, _ = world((RateRule("turn", "user", 60, 4),), wait_s=0.1)
    go, done = threading.Event(), threading.Event()

    def late(*a):
        go.wait(30)
        store.inner.take(*a)
        done.set()
    store.mode = late
    lims[0].admit("turn", "t_a", "u_1")  # its share
    store.mode = None
    assert lims[0].sync() is True
    go.set()
    assert done.wait(30)
    assert store.inner.total() == [1]
    assert admitted(lims[1:], 9) == 3


def test_an_outage_is_logged_once_a_minute_without_ids_or_the_raw_error(caplog):
    (lim, _), store, clock = world((RateRule("turn", "user", 60, 100),))
    store.mode = down
    with caplog.at_level("ERROR", logger="ratelimit"):
        for _ in range(5):
            lim.admit("turn", "t_a", "u_1")
        clock.t += 60
        lim.admit("turn", "t_a", "u_1")
    lines = [r.getMessage() for r in caplog.records]
    assert lines == ["rate limit store not usable reason=ConnectionError servers=2: this server counts alone"] * 2


# ---- before, during and after an outage --------------------------------------------------------------------------
def test_what_a_server_admitted_before_the_outage_counts_against_its_share():
    lims, store, _ = world((RateRule("turn", "user", 60, 6),))
    assert admitted(lims[:1], 9) == 6
    store.mode = down
    assert admitted(lims[:1], 9) == 0  # no second allowance on the server the user sits on


def test_after_an_outage_the_store_knows_what_every_server_admitted():
    lims, store, clock = world((RateRule("turn", "user", 60, 6),), servers=3)
    store.mode = down
    assert admitted(lims, 30) == 6
    clock.t += 10
    store.mode = None
    assert [lim.sync() for lim in lims] == [True] * 3
    sent = len(store.inner.calls)
    assert [lim.sync() for lim in lims] == [True] * 3 and len(store.inner.calls) == sent  # handed over once
    assert admitted(lims, 30) == 0
    clock.t += 50  # they leave the window at their real age, not at the age of the hand-over
    assert admitted(lims, 30) == 6


def test_the_first_call_after_an_outage_brings_its_own_hits_along():
    lims, store, _ = world((RateRule("turn", "user", 60, 6),))
    store.mode = down
    assert admitted(lims[:1], 9) == 3
    store.mode = None
    assert admitted(lims[:1], 9) == 3  # no sync ran


def test_hits_are_handed_over_without_another_call():
    lims, store, _ = world((RateRule("turn", "user", 60, 6),), sync_every_s=0.02)
    store.mode = down
    assert admitted(lims[:1], 9) == 3
    time.sleep(0.1)  # some tries fail first
    store.mode = None
    end = time.monotonic() + 20
    while store.inner.total() != [3] and time.monotonic() < end:
        time.sleep(0.01)
    assert store.inner.total() == [3]


def test_a_store_that_restarts_empty_gives_nobody_a_second_full_allowance():
    lims, store, clock = world((RateRule("turn", "user", 60, 6),), servers=3)
    assert admitted(lims[:1], 6) == 6  # all of it on one server, which has not been refused yet
    store.inner = MemoryCounterStore(clock)  # restarted, and it forgot everything
    assert [admitted([lim], 9) for lim in lims] == [0, 2, 2]  # shares until it has seen a whole window
    clock.t += 60
    assert admitted(lims, 30) == 6


def test_a_server_that_alone_loses_the_store_adds_at_most_its_share():
    clock = Clock()
    inner = MemoryCounterStore(clock, DAY)
    near, far = Switch(inner), Switch(inner)
    rules = (RateRule("turn", "user", 60, 6),)
    one, two = (SharedRateLimiter(clock, s, 2, SECRET, rules, sync_every_s=FAR) for s in (near, far))
    far.mode = down
    assert (admitted([one], 9), admitted([two], 9)) == (6, 3)
    far.mode = None
    assert two.sync() is True
    clock.t += 1
    e = reason(one)  # nine hits in the store: a place is free when four of them have left
    assert (e.reason, e.retry_after_s) == ("user_limit", 59)


def test_a_restarted_server_finds_its_counts_in_the_store():
    lims, store, clock = world()
    assert admitted(lims, 4) == 2
    fresh = SharedRateLimiter(clock, store, 2, SECRET, USER2, sync_every_s=FAR)
    assert admitted([fresh], 4) == 0


def test_a_server_that_restarts_during_an_outage_gets_one_share():
    lims, store, clock = world((RateRule("turn", "user", 60, 6),), servers=3)
    store.mode = down
    assert admitted(lims, 30) == 6
    fresh = SharedRateLimiter(clock, store, 3, SECRET, lims[0].rules, sync_every_s=FAR)
    assert admitted([fresh], 9) == 2


# ---- clocks ------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("jump", [-900.0, -3.0, 5000.0])
def test_a_jumping_server_clock_does_not_change_the_shared_count(jump):
    clock = Clock()
    lims, store, _ = world(clock=clock)
    jumpy = Clock()
    lim = SharedRateLimiter(jumpy, store, 2, SECRET, USER2, sync_every_s=FAR)
    assert admitted([lim], 1) == 1
    jumpy.t += jump
    assert admitted([lim, lims[0]], 6) == 1


def test_a_clock_set_back_during_an_outage_keeps_the_share():
    (lim, _), store, clock = world((RateRule("turn", "user", 60, 4),))
    store.mode = down
    assert admitted([lim], 9) == 2
    clock.t -= 900
    assert admitted([lim], 9) == 0
    clock.t += 60
    assert admitted([lim], 9) == 2


@pytest.mark.parametrize("bad", [float("nan"), -5, 1e300, "5", None])
def test_a_bad_clock_refuses_and_asks_the_store_nothing(bad):
    lims, store, clock = world()
    clock.t = bad
    store.inner._clock = Clock()
    e = reason(lims[0])
    assert (e.reason, e.retryable, store.inner.calls) == ("store_error", False, [])


def test_a_clock_that_breaks_during_the_call_leaves_nothing_behind():
    (lim, _), store, clock = world((RateRule("turn", "user", 60, 4),))

    def breaks(*_):
        clock.t = math.nan
        raise ConnectionError
    store.mode = breaks
    assert reason(lim).reason == "store_error"
    clock.t, store.mode = 1000.0, down
    assert admitted([lim], 9) == 2


# ---- the rest of the limiter -------------------------------------------------------------------------------------
def test_missing_identity_and_unknown_kind_refuse_before_the_store_is_asked():
    lims, store, _ = world()
    assert reason(lims[0], "turn", "t_a", " ").reason == "identity_missing"
    assert reason(lims[0], "export", "t_a", "u_1").reason == "policy_missing"
    assert store.inner.calls == []


def test_old_counters_leave_the_servers_memory():
    lims, _, clock = world(n=1, sweep_every=50)
    for i in range(100):
        lims[0].admit("turn", f"t{i}", "u")
    clock.t += 100
    for i in range(50):
        lims[0].admit("turn", f"v{i}", "u")
    assert len(lims[0]._own) <= 50


def test_tools_give_the_same_error_with_a_shared_count():
    class Tools:
        def call(self, request):
            return "sent"
    rules = (RateRule("tool", "user", 10, 1),)
    treq = ToolRequest("sales_order.get", {}, "idem_1", "t_a", "u_1", ("sales",), "s1", "run_1")
    alone = RateLimitedTools(Tools(), RateLimiter(Clock(), rules))
    shared = RateLimitedTools(Tools(), world(rules, servers=1)[0][0])
    assert alone.call(treq) == shared.call(treq) == "sent"
    assert alone.call(treq) == shared.call(treq)
    assert shared.call(treq).error == {"code": "rate_limited", "retryable": True, "retry_after_s": 10}
