"""SEC-009, ADR-0156: how long the shared limit store takes, and what one tenant's burst does. About a minute, against
a real Valkey, in .github/workflows/limit-store.yml. Prints Markdown. It is a measurement: it fails only when a
promise of docs/security/chat-rate-limits.md section 7 is broken, never because a machine is slow.

All "servers" here are limiters in one Python process on one small machine next to the store, so the client side is
slower than separate servers would be, and the network is faster than a real one; `delay` stands in for it."""
import conftest  # noqa: F401  puts services/operate on the path
import logging
import os
import secrets
import threading
import time
from collections import Counter

import valkey
from runtime import RateLimited, RateRule
from runtime.sharedlimit import STORE_WAIT_S, SharedRateLimiter, Window
from runtime.valkeystore import ValkeyCounterStore
from test_valkeystore import PASSWORD, Server, settings, stored

SECRET = secrets.token_bytes(32)
MS = 1000


class Far:
    """The store with a longer way to it."""

    def __init__(self, store, delay_s):
        self.store, self.delay_s = store, delay_s

    def take(self, *a):
        time.sleep(self.delay_s)
        return self.store.take(*a)


class Counting(SharedRateLimiter):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.alone = Counter()

    def _no_answer(self, why, began, tenant):
        self.alone[why] += 1
        return super()._no_answer(why, began, tenant)

    def _leave_alone(self, now, tenant):
        rests = super()._leave_alone(now, tenant)
        self.alone["rests"] += rests
        return rests


def spread(times) -> str:
    t = sorted(times)
    return " | ".join(f"{t[min(len(t) - 1, int(len(t) * p))] * MS:.2f}" for p in (0.5, 0.95, 0.99, 1))


def one_by_one(store) -> None:
    print("\n### One call after the other\n\n| Call | Calls | Middle ms | 95 % | 99 % | Longest |\n"
          "|---|---|---|---|---|---|")
    for name, n in (("one counter", 1), ("three counters, as a chat turn", 3)):
        tenant, times = secrets.token_hex(16), []
        windows = tuple(Window(f"{tenant}.{secrets.token_hex(16)}", 60.0, 1000) for _ in range(n))
        for i in range(3000):
            start = time.perf_counter()
            store.take(windows, f"{i:016x}", (), 1.0)
            times.append(time.perf_counter() - start)
        print(f"| {name} | {len(times)} | {spread(times)} |")


def burst(server) -> None:
    """Finding F1 of #1005: 150 turns through one server, then 150 at once on another, limit 200 for the tenant."""
    print("\n### One tenant's burst\n\nLimit 200 a minute, 2 servers, 150 turns admitted on the first, then 150 at "
          "once on the second.\n\n| Way to the store | Admitted in all | Refused: limit | Refused: our fault "
          "| Counted alone | Longest wait ms |\n|---|---|---|---|---|---|")
    for delay in (0, 0.005, 0.02):
        rules = (RateRule("turn", "tenant", 60, 200),)
        a, b = (Counting(time.monotonic, Far(server.store(), delay), 2, SECRET, rules) for _ in range(2))
        tenant, seen, waits, gate = secrets.token_hex(8), Counter(), [], threading.Barrier(150)
        for i in range(150):
            a.admit("turn", tenant, f"u_{i}")

        def turn(i):
            gate.wait(30)
            start = time.perf_counter()
            try:
                b.admit("turn", tenant, f"u_{i}")
                seen["ok"] += 1
            except RateLimited as e:
                seen[e.reason] += 1
            waits.append(time.perf_counter() - start)
        ts = [threading.Thread(target=turn, args=(i,)) for i in range(150)]
        [t.start() for t in ts]
        [t.join(60) for t in ts]
        total = 150 + seen["ok"]
        print(f"| +{delay * MS:.0f} ms | {total} | {seen['tenant_limit']} | {seen['store_error']} | "
              f"{sum(b.alone.values())} | {max(waits) * MS:.0f} |")
        assert total < 400, "less than two limits in all"


def flood(server, seconds=15) -> None:
    """One tenant floods both servers; nine others talk normally. Refused calls stay off the store."""
    rules = (RateRule("turn", "user", 60, 20), RateRule("turn", "user", 3600, 300),
             RateRule("turn", "tenant", 60, 200))
    lims = [Counting(time.monotonic, server.store(), 2, SECRET, rules) for _ in range(2)]
    end, times = time.monotonic() + seconds, {"flood": [], "others": []}
    seen = {"flood": Counter(), "others": Counter()}

    def talk(who, tenant, user, pause, lim):
        n = 0
        while time.monotonic() < end:
            start = time.perf_counter()
            try:
                lim.admit("turn", tenant, f"{user}_{n // 5}")  # five turns each, so no user limit is met
                seen[who]["ok"] += 1
            except RateLimited as e:
                seen[who][e.reason] += 1
            times[who].append(time.perf_counter() - start)
            n += 1
            time.sleep(pause)
    ts = [threading.Thread(target=talk, args=("flood", "t_flood", f"f{i}", 0.001, lims[i % 2])) for i in range(24)]
    ts += [threading.Thread(target=talk, args=("others", f"t_{i}", f"o{i}", 0.5, lims[i % 2])) for i in range(9)]
    [t.start() for t in ts]
    [t.join(seconds + 30) for t in ts]
    print(f"\n### {seconds} seconds of one tenant's flood\n\nOne tenant with 24 callers that never stop, nine tenants "
          "with two turns a second each, 2 servers.\n\n| Who | Calls | Admitted | Refused | Middle ms | 95 % | 99 % "
          f"| Longest | Over {STORE_WAIT_S * MS:.0f} ms |\n|---|---|---|---|---|---|---|---|---|")
    for who, t in times.items():
        refused = {k: v for k, v in seen[who].items() if k != "ok"}
        print(f"| {who} | {len(t)} | {seen[who]['ok']} | {refused or 0} | {spread(t)} | "
              f"{sum(x > STORE_WAIT_S for x in t)} |")
    print(f"\nCounted alone, by reason: {dict(lims[0].alone + lims[1].alone) or 'never'}.")
    assert seen["flood"]["ok"] < 400, "less than two limits in all"


def busy(server, seconds=15) -> None:
    """Every call reaches the store: 40 tenants on 2 servers, none over its limit, none ever pausing."""
    rules = (RateRule("turn", "user", 1, 100_000), RateRule("turn", "tenant", 1, 100_000))
    lims = [Counting(time.monotonic, server.store(), 2, SECRET, rules) for _ in range(2)]
    end, times = time.monotonic() + seconds, []

    def talk(i):
        while time.monotonic() < end:
            start = time.perf_counter()
            lims[i % 2].admit("turn", f"t_{i}", "u_1")
            times.append(time.perf_counter() - start)
    ts = [threading.Thread(target=talk, args=(i,)) for i in range(40)]
    [t.start() for t in ts]
    [t.join(seconds + 30) for t in ts]
    print(f"\n### {seconds} seconds with a busy store\n\n40 tenants that never stop and never meet a limit, 2 servers."
          "\n\n| Calls | Calls a second | Middle ms | 95 % | 99 % | Longest "
          f"| Over {STORE_WAIT_S * MS:.0f} ms | Counted alone |\n|---|---|---|---|---|---|---|---|\n"
          f"| {len(times)} | {len(times) / seconds:.0f} | {spread(times)} | "
          f"{sum(x > STORE_WAIT_S for x in times)} | {dict(lims[0].alone + lims[1].alone) or 0} |")


def memory(server) -> None:
    print("\n### Memory\n\n| Hits in one counter | Bytes | Bytes a hit |\n|---|---|---|")
    store = server.store()
    for n in (20, 128, 300, 600):
        k = f"{secrets.token_hex(16)}.{secrets.token_hex(16)}"
        for _ in range(n):
            store.take((Window(k, 600.0, n),), secrets.token_hex(8), (), 1.0)
        size = server.admin.memory_usage(stored(k), samples=0)
        print(f"| {n} | {size} | {size / n:.0f} |")


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)  # a line for each refusal would hide the tables
    server = Server("LIMIT_STORE_PORT")
    server.admin.flushall()
    info = server.admin.info("server")
    print(f"## Shared limit store, measured\n\nValkey {info.get('valkey_version')}, client {valkey.__version__}, "
          f"{os.cpu_count()} processors, store and clients on the same machine.")
    server.store().check()
    server.admin.hincrby("limits:memory", "since", -7200 * 1_000_000)  # as if it had been up for two hours
    one_by_one(ValkeyCounterStore(settings(server.port, password=PASSWORD)))
    memory(server)
    burst(server)
    flood(server)
    busy(server)
