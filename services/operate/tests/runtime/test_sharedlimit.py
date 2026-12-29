"""SEC-009, Q-562: one count for all servers, and each server alone with its share while the store does not answer."""
import asyncio
import math
import multiprocessing
import threading
import time
from concurrent.futures import Future
from types import SimpleNamespace

import evstream  # noqa: F401  on the path via conftest; a missing package fails, never skips
import pytest

from counter_store_contract import Bench, CounterStoreContract, in_a_fork
from counter_store_fake import MemoryCounterStore, Serving
from runtime import DEFAULT_RULES, RateLimited, RateLimitedTools, RateLimiter, RateRule, ToolRequest
from runtime import sharedlimit
from runtime.sharedlimit import REST_AFTER, STORE_WORKERS, TENANT_WORKERS, SharedRateLimiter, StoreReply, _Slots

SECRET = b"k" * 32
USER2 = (RateRule("turn", "user", 60, 2),)
FAR = 3600.0  # sync by hand
DAY = 86400.0
LONG = 60.0  # more than any step here takes on any machine: whoever waits this long is held up, not slow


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
    """`n` servers (default: all of them) with one clock each, on one store that has run for a day. They ask it again
    at once after a failure; the tests of the rest say how long it lasts. They give it five seconds to answer, so that a
    slow machine is not taken for an outage; the tests of the time limit say a shorter time."""
    clock = clock or Clock()
    store = Switch(MemoryCounterStore(clock, DAY))
    kw = {"sync_every_s": FAR, "rest_s": 0, "wait_s": 5.0, **kw}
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
    other = SharedRateLimiter(Clock(9_000_000.0), store, 2, SECRET, USER2, sync_every_s=FAR, wait_s=5.0)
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
    SharedRateLimiter(clock, store, 2, b"z" * 32, USER2, wait_s=5.0).admit("turn", "acme-trading", "layla@acme.example")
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
                                 {"rules": ()}, {"sync_every_s": 0}, {"rest_s": -1}, {"rest_s": None}])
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


def test_waiting_tenants_take_turns():
    """One free slot and three tenants with three calls each, "x" first and "z" last: neither the first nor the last to
    come is served before the others had their turn."""
    slots, order = _Slots(), []
    held = [t for t in "abcd" for _ in range(TENANT_WORKERS)]
    assert all(slots.take(t, 1) for t in held)

    def wait(tenant):
        if slots.take(tenant, 30):
            order.append(tenant)
            slots.give(tenant)
    ts = []
    for tenant in "xyz" * 3:
        ts.append(threading.Thread(target=wait, args=(tenant,)))
        ts[-1].start()
        while sum(slots._waiting.values()) < len(ts):
            time.sleep(0.001)
    slots.give(held[0])
    [t.join(30) for t in ts]
    assert "".join(order) == "xyz" * 3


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
    lims, store, _ = world((RateRule("turn", "user", 60, 4),), wait_s=1.0)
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


# ---- a store that fails again and again is left alone ------------------------------------------------------------
def keeps_its_limit(_, __, ___, timeout_s):
    time.sleep(timeout_s)
    raise TimeoutError


def never_answers(*_):
    time.sleep(3)
    raise TimeoutError


def answers_too_late(_, __, ___, timeout_s):
    time.sleep(timeout_s * 1.5)


@pytest.mark.parametrize("hangs", [keeps_its_limit, never_answers, answers_too_late])
def test_a_store_that_hangs_holds_up_a_few_calls_and_not_every_one(hangs):
    (lim, _), store, _ = world((RateRule("turn", "user", 60, 100),), wait_s=0.2, rest_s=60)
    asked = []
    store.mode = lambda *a: (asked.append(1), hangs(*a))
    start = time.monotonic()
    assert admitted([lim], 40) == 40  # 40 of this server's 50; at 0.2 s each they would take 8 s
    assert time.monotonic() - start < 2.5 and len(asked) <= REST_AFTER
    assert reason_after(lim, 10).reason == "user_limit"  # its share, as in every outage


def lies(*_):
    return StoreReply(True, DAY, ((0, 0.0),))  # "counted", and no hit is there


def test_a_store_that_always_lies_rests_like_one_that_is_down():
    (lim, _), store, _ = world((RateRule("turn", "user", 60, 100),), rest_s=60)
    asked = []
    store.mode = lambda *a: (asked.append(1), lies(*a))[1]
    assert admitted([lim], 40) == 40  # of this server's 50
    assert len(asked) == REST_AFTER
    assert reason_after(lim, 10).reason == "user_limit"


def reason_after(lim, tries):
    assert admitted([lim], tries) == tries
    return reason(lim)


def test_one_call_tries_a_store_that_rests_and_all_return_when_it_answers(monkeypatch):
    """The time that the store rests passes only when the test says so, so a slow machine neither ends it early nor adds a
    second try."""
    now = [100.0]
    monkeypatch.setattr(sharedlimit, "time", SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(sharedlimit, "MAX_STORE_WAIT_S", LONG)
    (lim, _), store, _ = world((RateRule("turn", "user", 60, 100),), wait_s=LONG, rest_s=0.5)
    store.mode = down
    assert admitted([lim], 10) == 10
    gate, tried = threading.Event(), []

    def slow(*a):
        tried.append(1)
        gate.wait()
        return store.inner.take(*a)
    store.mode = slow
    lim.admit("turn", "t_a", "u_1")
    assert tried == []  # it rests
    now[0] += 0.5
    ts = [threading.Thread(target=admitted, args=([lim], 1, "turn", f"t_{i}", "u_1"), daemon=True) for i in range(10)]
    try:
        [t.start() for t in ts]
        end = time.monotonic() + LONG / 2
        while (not tried or sum(t.is_alive() for t in ts) > 1) and time.monotonic() < end:
            time.sleep(0.005)
        assert len(tried) == 1
        assert sum(t.is_alive() for t in ts) == 1  # the other nine did not wait for it
    finally:
        gate.set()
    [t.join(LONG) for t in ts]
    assert not any(t.is_alive() for t in ts)  # all return
    before = len(store.inner.calls)
    assert admitted([lim], 5) == 5 and len(store.inner.calls) == before + 5


def test_a_store_whose_try_fails_rests_again(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(sharedlimit, "time", SimpleNamespace(monotonic=lambda: now[0]))
    (lim, _), store, _ = world((RateRule("turn", "user", 60, 100),), rest_s=0.3)
    asked = []
    store.mode = lambda *_: (asked.append(1), down())
    admitted([lim], 10)
    assert len(asked) == REST_AFTER
    now[0] += 0.3
    admitted([lim], 10)
    assert len(asked) == REST_AFTER + 1


def test_failures_with_an_answer_between_them_do_not_make_it_rest():
    (lim, _), store, _ = world((RateRule("turn", "user", 60, 200),), rest_s=60)
    for _ in range(5):
        store.mode = down
        assert admitted([lim], REST_AFTER - 1) == REST_AFTER - 1
        store.mode = None
        before = len(store.inner.calls)
        lim.admit("turn", "t_a", "u_1")
        assert len(store.inner.calls) == before + 1


def until(true):
    end = time.monotonic() + LONG
    while not true() and time.monotonic() < end:
        time.sleep(0.005)
    assert true()


class ByHand:
    """One limiter on a clock that only the test moves, so no wait in it ends before the test says so. The store holds
    the calls of the tenants in `stuck` until `let_go`, which ends them without an answer, and answers all others."""
    WAIT = 4.0
    TENANTS = ("t_a", "t_b", "t_c", "t_d", "t_e", "t_f")

    def __init__(self, monkeypatch):
        self.now, self.stuck, self.threads = 100.0, ("t_a",), []
        self.held, self.waits = [], []  # the calls the store holds, oldest first; the callers that wait for it
        by_hand = self

        class Slot(threading.Condition):
            def wait_for(self, predicate, timeout=None):
                end = by_hand.now + timeout
                while not predicate() and by_hand.now < end:
                    self.wait(0.005)
                return predicate()

        class Answer(Future):
            def result(self, timeout=None):
                end = by_hand.now + timeout
                by_hand.waits.append(end)
                while not self.done() and by_hand.now < end:
                    time.sleep(0.005)
                return super().result(0)
        monkeypatch.setattr(sharedlimit, "time", SimpleNamespace(monotonic=lambda: self.now))
        monkeypatch.setattr(sharedlimit, "Future", Answer)
        (self.lim, _), self.store, _ = world((RateRule("turn", "user", 60, 400),), wait_s=self.WAIT, rest_s=1000)
        self.lim._slots._changed = Slot()
        self.names = {self.lim._key(self.lim.rules[0], t, "").split(".")[0]: t for t in self.TENANTS}
        self.store.mode = self._take

    def _take(self, windows, *rest):
        tenant = self.names[windows[0].key.split(".")[0]]
        if tenant in self.stuck:
            gate = threading.Event()
            self.held.append((tenant, gate))
            gate.wait(LONG)
            if tenant in self.stuck:
                raise TimeoutError
        return self.store.inner.take(windows, *rest)

    def queued(self) -> int:
        with self.lim._slots._changed:  # whoever is counted here has read the clock
            return sum(self.lim._slots._waiting.values())

    def call(self, tenant, n=1) -> list:
        """`n` calls side by side. Back when each has returned, waits for a slot or is held by the store; from then on
        the clock may move."""
        waits, held, queued = len(self.waits), len(self.held), self.queued()
        ts = [threading.Thread(target=admitted, args=([self.lim], 1, "turn", tenant, "u_1"), daemon=True)
              for _ in range(n)]
        self.threads += ts
        [t.start() for t in ts]
        until(lambda: sum(not t.is_alive() for t in ts) + self.queued() - queued
              + min(len(self.held) - held, len(self.waits) - waits) >= n)
        return ts

    def let_go(self, n):
        """The store ends the `n` calls it has held longest."""
        [self.held.pop(0)[1].set() for _ in range(n)]

    def ended(self, ts):
        until(lambda: not any(t.is_alive() for t in ts))

    def all_slots_free(self):
        self.let_go(len(self.held))
        until(lambda: not self.lim._slots._used)

    def is_asked(self, tenant) -> bool:
        """One more call of `tenant`: does the store get it? One that does not ask must not wait either."""
        before = len(self.held) + len(self.store.inner.calls)
        (t,) = self.call(tenant)
        asked = len(self.held) + len(self.store.inner.calls) > before
        assert asked or not t.is_alive()
        return asked

    def fails(self, tenant, times=1):
        """Calls one after the other, each of which waits its whole time and gets nothing."""
        for _ in range(times):
            ts = self.call(tenant)
            assert ts[0].is_alive()
            self.now += self.WAIT
            self.ended(ts)

    def end(self):
        self.now += 10 * self.WAIT
        while any(t.is_alive() for t in self.threads) or self.held:
            self.let_go(len(self.held))
            time.sleep(0.005)


@pytest.fixture
def by_hand(monkeypatch):
    one = ByHand(monkeypatch)
    yield one
    one.end()


@pytest.mark.parametrize("queue", [1, 38])
def test_a_burst_of_one_tenant_is_one_failure_when_the_store_gives_up_in_time(by_hand, queue):
    """Two calls get no answer. Their slots go to calls that waited behind them and have next to no time left."""
    first = by_hand.call("t_a", TENANT_WORKERS)
    by_hand.now += 1
    behind = by_hand.call("t_a", queue)
    by_hand.now += by_hand.WAIT - 1.5
    by_hand.let_go(TENANT_WORKERS)
    by_hand.ended(first)
    late = min(queue, TENANT_WORKERS)
    until(lambda: len(by_hand.held) == late and len(by_hand.waits) == TENANT_WORKERS + late)
    by_hand.now += 2
    by_hand.ended(behind)
    by_hand.all_slots_free()
    assert by_hand.is_asked("t_a") and by_hand.is_asked("t_b")


def test_a_burst_of_one_tenant_is_one_failure_when_the_store_keeps_the_slots_longer(by_hand):
    """The store holds each call one and a half times as long as a call waits: some find no slot, some get one late."""
    first = by_hand.call("t_a", TENANT_WORKERS)
    by_hand.now += 1
    first += by_hand.call("t_a", 38)
    by_hand.now += by_hand.WAIT
    by_hand.ended(first)
    second = by_hand.call("t_a", 20)  # they begin after the first ones failed
    by_hand.now += by_hand.WAIT / 2
    by_hand.let_go(TENANT_WORKERS)
    until(lambda: len(by_hand.held) == TENANT_WORKERS and len(by_hand.waits) == 2 * TENANT_WORKERS)
    by_hand.now += by_hand.WAIT / 2
    by_hand.ended(second)
    by_hand.all_slots_free()
    assert by_hand.is_asked("t_a") and by_hand.is_asked("t_b")  # two failures in a row, not sixty


def test_a_store_that_holds_the_slots_of_a_tenant_is_left_alone_by_it(by_hand):
    """The calls that hold the slots began before the last answer, and the store never ends them. Those that come later
    find no slot: three of them wait, the others do not."""
    first = by_hand.call("t_a", TENANT_WORKERS)
    by_hand.now += 1
    assert by_hand.is_asked("t_b")
    by_hand.now += by_hand.WAIT
    by_hand.ended(first)
    by_hand.fails("t_a", REST_AFTER)
    assert not by_hand.is_asked("t_a")
    assert by_hand.is_asked("t_b")


def test_a_store_that_holds_every_slot_is_left_alone_by_all(by_hand):
    """As above, but four tenants hold all slots of the server, so nobody finds one."""
    by_hand.stuck = by_hand.TENANTS
    first = [t for tenant in ("t_e", "t_a", "t_b", "t_c") for t in by_hand.call(tenant, 1 + (tenant != "t_e"))]
    first += by_hand.call("t_d", 2)  # one has the last slot, one waits
    assert (len(by_hand.held), by_hand.queued()) == (STORE_WORKERS, 1)
    by_hand.now += 1
    by_hand.stuck = by_hand.TENANTS[:4]
    by_hand.let_go(1)  # the store answers "t_e", and that slot goes to the one that waits
    until(lambda: len(by_hand.held) == STORE_WORKERS and len(by_hand.waits) == STORE_WORKERS + 1)
    by_hand.now += by_hand.WAIT
    by_hand.ended(first)
    [by_hand.fails(t) for t in ("t_e", "t_f", "t_e")]
    assert not any(by_hand.is_asked(t) for t in by_hand.TENANTS)


def test_answers_that_all_come_too_late_do_not_keep_a_store_from_being_left_alone(by_hand):
    for _ in range(REST_AFTER):
        by_hand.stuck = ("t_a",)
        by_hand.fails("t_a")
        by_hand.now += 1
        by_hand.stuck = ()
        by_hand.all_slots_free()  # a true answer, and nobody waits for it any more
    assert not by_hand.is_asked("t_a")


def test_failures_of_one_tenant_alone_leave_the_way_of_the_others_free():
    (lim, _), store, _ = world((RateRule("turn", "user", 60, 200),), rest_s=60)
    store.mode = down
    assert admitted([lim], 9) == 9
    store.mode = None
    lim.admit("turn", "t_a", "u_1")
    assert store.inner.calls == []  # this tenant rests
    lim.admit("turn", "t_b", "u_1")
    lim.admit("turn", "t_a", "u_1")
    assert len(store.inner.calls) == 2  # the other one was answered, and that ends it for both


def test_a_store_that_fails_a_second_tenant_too_is_left_alone_by_all():
    """One call of one other tenant finds out. Nobody after it waits, the first tenant neither."""
    (lim, _), store, _ = world((RateRule("turn", "user", 60, 200),), rest_s=60)
    asked = []
    store.mode = lambda *_: (asked.append(1), down())
    admitted([lim], 9)
    for i in range(9):
        admitted([lim], 1, "turn", f"t_{i}", "u_1")
    admitted([lim], 9)
    assert len(asked) == REST_AFTER + 1


def test_the_others_do_not_wait_for_the_call_that_finds_out(by_hand):
    by_hand.fails("t_a", REST_AFTER)
    by_hand.stuck = ("t_a", "t_b")
    assert by_hand.is_asked("t_b")
    assert not any(by_hand.is_asked(t) for t in ("t_b", "t_c", "t_a"))


def test_a_tenant_that_wins_the_try_after_the_rest_does_not_take_it_from_the_others(by_hand):
    by_hand.fails("t_a", REST_AFTER)
    by_hand.all_slots_free()
    by_hand.now += 1000
    by_hand.fails("t_a")
    assert not by_hand.is_asked("t_a") and by_hand.is_asked("t_b")


def test_calls_that_fail_while_others_are_answered_do_not_make_a_store_rest():
    """Four calls of two tenants are on their way when a third tenant gets its answer; then they fail."""
    (lim, _), store, _ = world((RateRule("turn", "user", 60, 200),), rest_s=60)
    gate, held = threading.Event(), []

    def fails(*_):
        held.append(1)
        gate.wait(LONG)
        raise TimeoutError
    store.mode = fails
    ts = [threading.Thread(target=admitted, args=([lim], 1, "turn", t, "u_1"), daemon=True) for t in ("t_a", "t_c") * 2]
    try:
        [t.start() for t in ts]
        until(lambda: len(held) == 4 > REST_AFTER)
        store.mode = None
        lim.admit("turn", "t_b", "u_1")
    finally:
        gate.set()
    [t.join(LONG) for t in ts]
    lim.admit("turn", "t_b", "u_1")
    assert len(store.inner.calls) == 2


def _ends_with_a_store_that_hangs():
    lim = SharedRateLimiter(time.monotonic, Switch(None), 2, SECRET, USER2, wait_s=0.05)
    lim.store.mode = lambda *_: time.sleep(60)
    lim.admit("turn", "t_a", "u_1")


def test_a_store_that_hangs_does_not_keep_the_process_from_ending():
    p = multiprocessing.get_context("spawn").Process(target=_ends_with_a_store_that_hangs)
    p.start()
    p.join(40)
    ended = p.exitcode
    p.kill()
    assert ended == 0


def test_a_closed_limiter_asks_nothing_more():
    (lim, _), store, _ = world((RateRule("turn", "user", 60, 6),), sync_every_s=0.05)
    store.mode = down
    lim.admit("turn", "t_a", "u_1")
    lim.close()
    store.mode = None
    time.sleep(0.3)
    assert admitted([lim], 9) == 2 and store.inner.calls == []  # what is left of its share
    lim.close()


def test_a_call_after_close_does_not_start_the_timer():
    (lim, _), store, _ = world((RateRule("turn", "user", 60, 6),), sync_every_s=0.05)
    lim.close()
    lim.admit("turn", "t_a", "u_1")  # its share, and a hit it would owe
    assert lim._timer is None and store.inner.calls == []


@pytest.mark.parametrize("waits", ["call", "hand-over"])
def test_what_waits_for_a_slot_asks_nothing_after_close(waits, caplog):
    (lim, _), store, _ = world((RateRule("turn", "user", 60, 6),), wait_s=5.0)
    store.mode = down
    lim.admit("turn", "t_a", "u_1")  # one hit of its share, owed
    store.mode = None
    caplog.clear()
    tenant, done = lim._key(lim.rules[0], "t_a", "u_1").split(".")[0], []
    assert all(lim._slots.take(tenant, 1.0) for _ in range(TENANT_WORKERS))
    t = threading.Thread(target=lambda: done.append(admitted([lim], 1) if waits == "call" else lim.sync()))
    t.start()
    while not lim._slots._waiting:
        time.sleep(0.005)
    lim.close()
    [lim._slots.give(tenant) for _ in range(TENANT_WORKERS)]
    t.join(20)
    assert store.inner.calls == [] and done == [waits == "call"]  # the call has its share, the hit is still owed
    assert lim._slots._used == {} and caplog.records == []  # a host that stops is no fault of the store


@pytest.mark.parametrize("held", ["slots", "lock", "timer"])
def test_a_forked_process_does_not_wait_for_threads_it_does_not_have(held):
    """A server that builds its limiter and then forks its workers: each gets a copy of what is in use at that moment."""
    (lim, _), store, _ = world((RateRule("turn", "user", 60, 8),))
    if held == "slots":
        tenant = lim._key(lim.rules[0], "t_a", "u_1").split(".")[0]
        assert all(lim._slots.take(tenant, 1.0) for _ in range(TENANT_WORKERS))
    elif held == "lock":
        lim._lock.acquire()
    else:
        store.mode = down
        lim.admit("turn", "t_a", "u_1")  # a timer for the hand-over waits, in a thread of this process

    def child():
        lim.sync_every_s = 0.05
        lim.admit("turn", "t_a", "u_1")
        if held != "timer":
            return len(store.inner.calls) == 1
        store.mode = None
        time.sleep(1.0)
        return not lim._owing
    assert in_a_fork(child)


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


def test_the_hand_over_is_one_call_for_many_counters_of_a_tenant(monkeypatch):
    (lim, _), store, _ = world((RateRule("turn", "user", 60, 6), RateRule("turn", "tenant", 60, 60)))
    store.mode = down
    for tenant in ("t_a", "t_b"):
        assert admitted([lim], 1, "turn", tenant, "u_0") == 1
        assert all(admitted([lim], 1, "turn", tenant, f"u_{i}") for i in range(1, 9))
    store.mode = None
    assert lim.sync() is True and len(store.inner.calls) == 2
    assert all(len({o.key.split(".")[0] for o in owed}) == 1 for _, _, owed in store.inner.calls)
    assert store.inner.total() == [9, 9] + [1] * 18

    monkeypatch.setattr(sharedlimit, "SYNC_HITS", 5)  # a call takes about this much, the rest goes with the next ones
    store.mode = down
    assert all(admitted([lim], 1, "turn", "t_c", f"u_{i}") for i in range(9))
    store.mode = None
    done = [lim.sync() for _ in range(6)]
    assert done[0] is False and done[-1] is True and max(len(c[2]) for c in store.inner.calls[2:]) <= 5 + 6
    assert store.inner.total() == [9, 9, 9] + [1] * 27


def test_a_busy_tenant_does_not_hold_up_the_hand_over_of_the_others():
    (lim, _), store, _ = world((RateRule("turn", "user", 60, 6),), wait_s=1.0)
    store.mode = down
    names = [f"t_{i}" for i in range(6)]
    assert all(admitted([lim], 1, "turn", t, "u_1") for t in names)
    store.mode = None
    busy = lim._key(lim.rules[0], names[0], "").split(".")[0]
    assert all(lim._slots.take(busy, 1) for _ in range(TENANT_WORKERS))
    assert lim.sync() is False and store.inner.total() == [1] * 5
    [lim._slots.give(busy) for _ in range(TENANT_WORKERS)]
    assert lim.sync() is True and store.inner.total() == [1] * 6


def test_one_call_that_times_out_does_not_end_the_hand_over_of_the_others():
    """A tenant whose call got its slot late, or takes too long, is passed over like a busy one."""
    (lim, _), store, _ = world((RateRule("turn", "user", 60, 6),), wait_s=1.0)
    store.mode = down
    assert all(admitted([lim], 1, "turn", f"t_{i}", "u_1") for i in range(6))
    first, gate = min(lim._owing), threading.Event()  # the pass goes by key

    def slow_for_one(windows, hit, owed, timeout_s):
        if owed[0].key == first:
            gate.wait(30)
        return store.inner.take(windows, hit, owed, timeout_s)
    store.mode = slow_for_one
    try:
        assert lim.sync() is False and store.inner.total() == [1] * 5
        assert lim._owing == {first}
    finally:
        gate.set()
    store.mode = None
    assert lim.sync() is True and store.inner.total() == [1] * 6


def test_a_hand_over_gives_up_on_a_store_that_hangs():
    """It goes on after a call without an answer, but the store rests after a few of them, for the hand-over too."""
    (lim, _), store, _ = world((RateRule("turn", "user", 60, 6),), wait_s=0.05, rest_s=60)
    store.mode = down
    assert all(admitted([lim], 1, "turn", f"t_{i}", "u_1") for i in range(20))
    asked, lim._faults = [], 0  # as if it had answered since
    store.mode = lambda *a: (asked.append(1), keeps_its_limit(*a))
    assert lim.sync() is False and len(asked) == REST_AFTER and len(lim._owing) == 20


def test_a_hand_over_gives_up_on_a_store_that_always_lies():
    (lim, _), store, _ = world((RateRule("turn", "user", 60, 6),), rest_s=60)
    store.mode = down
    assert all(admitted([lim], 1, "turn", f"t_{i}", "u_1") for i in range(20))
    asked, lim._faults = [], 0  # as if it had answered since
    store.mode = lambda *a: (asked.append(1), lies(*a))[1]
    assert lim.sync() is False and len(asked) == REST_AFTER and len(lim._owing) == 20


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
    one, two = (SharedRateLimiter(clock, s, 2, SECRET, rules, sync_every_s=FAR, rest_s=0, wait_s=5.0) for s in (near, far))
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
    fresh = SharedRateLimiter(clock, store, 2, SECRET, USER2, sync_every_s=FAR, wait_s=5.0)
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
    lim = SharedRateLimiter(jumpy, store, 2, SECRET, USER2, sync_every_s=FAR, wait_s=5.0)
    assert admitted([lim], 1) == 1
    jumpy.t += jump
    assert admitted([lim, lims[0]], 6) == 1


@pytest.mark.parametrize("scope", ["user", "tenant"])
def test_one_wrong_reading_in_the_middle_of_a_call_locks_nobody_out(scope):
    lims, store, clock = world((RateRule("turn", scope, 60, 2),))
    store.inner._clock = own = Clock()  # the store's machine reads its own clock
    assert admitted(lims[1:], 2) == 2

    def right_again(*a):
        clock.t = 1000.0
        return store.inner.take(*a)
    clock.t, store.mode = 1e6, right_again  # wrong when the store is asked, right when it has answered
    assert reason(lims[0]).retry_after_s == 60
    assert reason(lims[0]).retry_after_s == 60
    clock.t = own.t = 1060.0
    lims[0].admit("turn", "t_a", "u_1")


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


def test_old_counters_leave_a_slice_at_a_time():
    """A call holds the lock for a slice only, however many counters there are."""
    lims, _, clock = world(n=1, sweep_every=1000)
    lim, slice_ = lims[0], sharedlimit.SWEEP_KEYS
    for i in range(999):
        lim.admit("turn", f"t{i}", "u")
    clock.t += 100
    left = [len(lim._own)]
    for i in range(math.ceil(1000 / slice_)):
        lim.admit("turn", f"v{i}", "u")
        left.append(len(lim._own))
    assert all(a - b <= slice_ for a, b in zip(left, left[1:])) and left[-1] <= len(left)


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
