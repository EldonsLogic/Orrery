"""The contract of `CounterStore` as tests (SEC-009, Q-562). Every store runs the same ones, the fake included:

    class TestMyStore(CounterStoreContract):
        @pytest.fixture
        def bench(self):
            yield Bench(connect=..., advance=time.sleep, holds=..., lose=...)

They use only the port and the four hooks of `Bench`, own keys per test, and times with room for a slow machine, so a
real store on its own clock passes them as well (about 12 seconds of waiting). An adapter still shows by itself that
it gives up after `timeout_s`, and that a failover or a restored copy starts `memory_s` at 0."""
import os
import secrets
import signal
import threading
import time
from dataclasses import dataclass
from typing import Callable

from runtime import RateLimited, RateRule
from runtime.sharedlimit import Owed, SharedRateLimiter, StoreReply, Window

W, SLACK = 4.0, 0.9  # seconds: the window of the timed tests, and what a slow machine may add


@dataclass
class Bench:
    connect: Callable    # () -> one more client of the same store
    advance: Callable    # (seconds) -> the store's time passes: a fake clock moves, a real one is waited for
    holds: Callable      # (key) -> does the store still keep anything under this key
    lose: Callable       # () -> the store loses everything, as in a restart without a saved copy


def key() -> str:
    return f"{secrets.token_hex(16)}.{secrets.token_hex(16)}"


def in_a_fork(call) -> bool:
    """Whether `call` returns True in a forked process, within ten seconds."""
    try:
        pid = os.fork()
    except OSError as e:  # each thread that an earlier test left behind reserves a whole stack
        e.add_note(f"{threading.active_count()} threads in this process")
        raise
    if not pid:
        good = False
        try:
            good = call() is True
        finally:
            os._exit(0 if good else 1)
    end = time.monotonic() + 10
    while time.monotonic() < end:
        done, status = os.waitpid(pid, os.WNOHANG)
        if done:
            return status == 0
        time.sleep(0.02)
    os.kill(pid, signal.SIGKILL)
    os.waitpid(pid, 0)
    return False


class CounterStoreContract:
    def test_a_full_window_refuses_and_frees_a_place_when_the_oldest_hit_leaves(self, bench):
        store, w = bench.connect(), (Window(key(), W, 2),)
        first = store.take(w, "a", (), 1.0)
        assert type(first) is StoreReply and first.recorded is True and first.counts[0][0] == 1
        bench.advance(1.0)
        assert store.take(w, "b", (), 1.0).counts[0][0] == 2
        full = store.take(w, "c", (), 1.0)
        (n, wait), = full.counts
        assert (full.recorded, n) == (False, 2) and W - 1.0 - SLACK <= wait <= W - 1.0
        bench.advance(wait + 0.05)
        again = store.take(w, "d", (), 1.0)  # dropped and counted in one step; "c" was never recorded
        assert again.recorded and again.counts[0][0] <= 2

    def test_a_hit_is_in_every_window_or_in_none(self, bench):
        store, user, tenant = bench.connect(), key(), key()
        store.take((Window(tenant, 60.0, 1),), "a", (), 1.0)
        reply = store.take((Window(user, 60.0, 5), Window(tenant, 60.0, 1)), "b", (), 1.0)
        assert (reply.recorded, [n for n, _ in reply.counts]) == (False, [0, 1])

    def test_a_hit_sent_twice_counts_once(self, bench):
        store, w = bench.connect(), (Window(key(), 60.0, 3),)
        assert [store.take(w, "a", (), 1.0).counts[0][0] for _ in range(3)] == [1, 1, 1]

    def test_owed_hits_count_at_their_age_and_once(self, bench):
        store, k = bench.connect(), key()
        w, owed = (Window(k, W, 2),), (Owed(k, W, "x", W - 2.0), Owed(k, W, "old", W))
        for _ in range(3):  # a server that saw no answer sends them again
            assert store.take((), "", owed, 1.0).recorded is True
        assert store.take(w, "a", (), 1.0).counts[0][0] == 2  # "x" once; "old" had left its window
        store.take((), "", owed[:1], 1.0)  # still there: it keeps its first time
        bench.advance(2.05)
        assert store.take(w, "b", (), 1.0).recorded is True

    def test_owed_hits_are_added_even_when_the_call_is_refused(self, bench):
        store, k = bench.connect(), key()
        store.take((Window(k, 60.0, 1),), "a", (), 1.0)
        reply = store.take((Window(k, 60.0, 1),), "b", (Owed(k, 60.0, "x", 1.0),), 1.0)
        assert (reply.recorded, reply.counts[0][0]) == (False, 2)

    def test_no_counter_outlives_its_window(self, bench):
        store, k = bench.connect(), key()
        store.take((Window(k, W, 2),), "a", (), 1.0)
        assert bench.holds(k)
        bench.advance(W + 0.5)
        assert not bench.holds(k)  # without another call for this key

    def test_the_store_says_for_how_long_it_has_forgotten_nothing(self, bench):
        one, two, w = bench.connect(), bench.connect(), (Window(key(), 60.0, 9),)
        before = one.take(w, "a", (), 1.0).memory_s
        bench.advance(1.0)
        assert two.take(w, "b", (), 1.0).memory_s >= before + 0.9
        bench.lose()
        reply = one.take(w, "c", (), 1.0)
        assert reply.counts[0][0] == 1 and 0 <= reply.memory_s <= SLACK

    def test_two_clients_that_race_never_pass_the_limit(self, bench):
        tenant, user = Window(key(), 60.0, 50), Window(key(), 60.0, 7)
        start, got = threading.Barrier(8), []

        def client(i):
            store = bench.connect()
            start.wait(30)
            for n in range(5):
                got.append(store.take((user, tenant), f"{i}-{n}", (), 5.0).recorded)
        ts = [threading.Thread(target=client, args=(i,)) for i in range(8)]
        [t.start() for t in ts]
        [t.join(60) for t in ts]
        assert (len(got), sum(got)) == (40, 7)
        last = bench.connect().take((user, tenant), "end", (), 1.0)
        assert [n for n, _ in last.counts] == [7, 7]  # refused calls are in neither window

    def test_the_limiter_believes_every_answer(self, bench, caplog):
        rules = (RateRule("turn", "user", 60, 4), RateRule("turn", "tenant", 60, 6))
        secret, ok = secrets.token_bytes(32), 0
        lims = [SharedRateLimiter(time.monotonic, bench.connect(), 2, secret, rules, wait_s=5.0) for _ in range(2)]
        for i in range(12):
            try:
                lims[i % 2].admit("turn", "t_a", "u_1")
                ok += 1
            except RateLimited as e:
                assert e.reason == "user_limit"
        assert ok == 4 and "not usable" not in caplog.text
