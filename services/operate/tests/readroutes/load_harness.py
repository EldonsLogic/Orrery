"""Load measurement of the report and department read routes (OPR-046, ADR-0126 items 7, 15 (g) and 16).

In process on fakes: `handle_request` is called from threads, with no sockets, HTTP layer, database or engine. The
event loader hands back a list already in memory. A real loader's work comes on top of every figure here, and the
part of it that needs the interpreter (decoding) is multiplied by the calls running at once.

    python3 services/operate/tests/readroutes/load_harness.py --repeat 3

A latency cell sends waves of as many simultaneous calls as the process-wide cap (the per-tenant cap from each
tenant), lets every slot drain between waves and starts each wave with an empty metric cache. In a run or home cell
no event load returns before every slot is taken; a wave that never fills them stops the harness with an error. A
cell passes when the 95th percentile of all answers, counted from the common release, is under the time limit and
the only refusals are the time limit's own ("pass, N refused" when there are any). The routes give a failed loader
those codes too, so a refusal counts as the time limit's own only when that call itself took the time limit, and the
harness records a failed load itself (the route's limit starts later than the call does). Any other refusal, or any
failed load, makes the cell INVALID. Exit code 1 means a cell did not pass. `test_load_harness.py` runs the same
code at a tiny size and asserts no speed.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import platform
import subprocess
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from rr_support import NOW, SECRET, SETUP, FakeVerifier, MemoryStore, call, inv

from metrics import MetricService, default_registry
from readroutes import Dependencies, SecurityCounter, Session, SlotPool, core, default_limiter

_CAPS = SlotPool()  # the product's own default caps and time limit (ADR-0126 item 16 (d))
PER_TENANT, PROCESS = _CAPS.per_tenant, _CAPS.process
TIME_LIMIT_S = Dependencies.time_limit_s
TENANTS = PROCESS // PER_TENANT
RUN = "/v1/reports/run"
TIMEOUT_CODES = ("RPT-007", "DEP-003")
STUCK_LIMIT_S = 2.0  # how long a caller of the stuck-loader probe waits for its refusal
VOLUMES = (1000, 2500, 5000, 10000, 25000)  # events per tenant; no cap exists in code or ADR
YEARS_BACK_DAYS = 3652  # events spread over the oldest date a run may ask for (ADR-0126 item 14)
REPORTS_STORED = 100  # the list's cap; every run checks every stored definition
METRICS = tuple(default_registry())  # the four served metrics


def _report(rid: str, n_metrics: int) -> dict:
    return {"id": rid, "kind": "report", "labels": {"ar": "تقرير", "en": "Report"}, "visibleToRoles": ["owner"],
            "metrics": [{"ref": METRICS[i % len(METRICS)]} for i in range(n_metrics)]}


# 98 full-size definitions, then the two that are run: four metrics, and 20 (the most a definition may hold).
REPORTS = [_report(f"filler_{i}", 20) for i in range(REPORTS_STORED - 2)] + [_report("four", 4),
                                                                            _report("twenty", 20)]


def events_for(tenant: str, n: int) -> list:
    """Synthetic events spread evenly over ten years: 3 in 4 are invoices or credit notes, 1 in 4 payments."""
    first = NOW.date() - timedelta(days=YEARS_BACK_DAYS)
    out = []
    for seq in range(1, n + 1):
        day: date = first + timedelta(days=seq * YEARS_BACK_DAYS // n)
        e = inv(seq, tenant, f"{day.isoformat()}T10:00:00Z")
        if seq % 4 == 0:
            e["type"], e["data"] = "payment.created", {"posting_date": day.isoformat(), "currency": "SAR", "amount": "25.00"}
        elif seq % 19 == 0:
            e["data"]["document_type"] = "credit_note"
        out.append(e)
    return out


class Slots(SlotPool):
    """Records how long each admitted slot was held: from admission until its work ended."""

    def __init__(self):
        super().__init__(PER_TENANT, PROCESS)
        self.holds: list = []

    def submit(self, tenant_id, fn):
        start = time.perf_counter()

        def timed():
            try:
                return fn()
            finally:
                self.holds.append(time.perf_counter() - start)
        return super().submit(tenant_id, timed)

    def drain(self, timeout_s: float = 300.0) -> None:
        end = time.monotonic() + timeout_s
        while self.in_use():
            if time.monotonic() > end:
                raise RuntimeError(f"slot not given back: {self.in_use()} still held")
            time.sleep(0.005)


class _Unchecked(core.Deadline):
    """For the stuck-loader probe: the caller still times out, but the work does not stop itself first, so it
    reaches the stuck load and holds its slot however late its thread starts."""

    def check(self) -> None:
        pass


class World:
    """TENANTS tenants at the caps plus one more, to meet the process-wide cap from outside."""

    def __init__(self, n_events: int, time_limit_s: float = TIME_LIMIT_S, limiter_clock=time.monotonic):
        self.events = {f"t_load{t}": events_for(f"t_load{t}", n_events) for t in range(TENANTS + 1)}
        self.gate = None  # a threading.Event the loader waits on
        self.error = None
        self.load_errors: list = []  # one entry per failed load, whatever answer the route gave
        verifier = FakeVerifier()
        for t in range(TENANTS + 1):
            for u in range(10):
                verifier.sessions[f"tok{t}_{u}"] = Session(f"t_load{t}", f"u{t}_{u}", frozenset({"owner"}), "s")
        hosts = {f"load{t}.example.test": f"t_load{t}" for t in range(TENANTS + 1)}
        self.slots = Slots()
        self.deps = Dependencies(
            enabled=True, verifier=verifier, resolve_tenant=hosts.get, reports=lambda t: list(REPORTS),
            blueprint=lambda t: SETUP, tenant_profile=lambda t: {"currency": "SAR", "timezone": "Asia/Riyadh"},
            metrics=None, limiter=default_limiter(limiter_clock), audit=MemoryStore(),
            counter=SecurityCounter(), slots=self.slots, watermark_secret=SECRET, now=lambda: NOW,
            time_limit_s=time_limit_s)
        self.cold()

    def load(self, tenant):
        gate = self.gate
        if gate is not None:
            gate.wait(60)
        if self.error:
            raise self.error
        return list(self.events[tenant])

    def _recorded_load(self, tenant):
        try:
            return self.load(tenant)
        except Exception:
            self.load_errors.append(tenant)
            raise

    def cold(self):
        self.deps.metrics = MetricService(default_registry(), self._recorded_load)

    def ask(self, what: str, tenant: int = 0, user: int = 0):
        """One call of route `what`: (status, code or "served", response)."""
        kw = dict(who=f"tok{tenant}_{user}", host=f"load{tenant}.example.test")
        if what in ("run four", "run twenty"):
            body = json.dumps({"report_id": what.split()[1], "period": NOW.strftime("%Y-%m"),
                               "as_of": "2026-11-21"}).encode()  # today: receivables reads every event
            res = call(self.deps, "POST", RUN, body=body, **kw)
        else:
            path = {"list reports": "/v1/reports", "list departments": "/v1/departments",
                    "home sales": "/v1/departments/sales", "home accounting": "/v1/departments/accounting"}[what]
            res = call(self.deps, path=path, **kw)
        return res.status, "served" if res.status == 200 else json.loads(res.body)["code"], res


def wave(world: World, what: str) -> list:
    """PROCESS calls released together; (seconds since the release, status, code, seconds the call itself took) of
    each. Event loads wait until every slot is taken, so a fast cell is measured at the caps too."""
    released, out, takes_slots, full = [], [], not what.startswith("list"), False
    barrier = threading.Barrier(PROCESS, action=lambda: released.append(time.perf_counter()))

    def one(i):
        barrier.wait()
        start = time.perf_counter()
        status, code, _ = world.ask(what, i // PER_TENANT, i % PER_TENANT)
        end = time.perf_counter()
        out.append((end - released[0], status, code, end - start))
    threads = [threading.Thread(target=one, args=(i,)) for i in range(PROCESS)]
    world.gate = threading.Event() if takes_slots else None
    for t in threads:
        t.start()
    if takes_slots:
        while not full and not out:  # an answer before the loads are let go is a refusal: the caps were not filled
            full = world.slots.in_use() == PROCESS
            time.sleep(0.001)
        world.gate.set()
    for t in threads:
        t.join()
    world.gate = None
    if takes_slots and not full:
        raise RuntimeError(f"the caps were not reached: {what}, {dict(Counter(c[2] for c in out))}")
    if len(out) != PROCESS:
        raise RuntimeError("a client thread failed")
    return out


def percentile(values, q: float) -> float:
    """Nearest rank."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(q * len(ordered)) - 1)]


def measure(world: World, what: str, waves: int) -> dict:
    """One latency cell: one call alone, then `waves` waves at the caps. `waves` stays within the rate limits."""
    world.deps.limiter = default_limiter()
    world.load_errors.clear()
    world.cold()
    start = time.perf_counter()
    world.ask(what, TENANTS)
    alone = time.perf_counter() - start
    world.slots.drain()
    world.slots.holds.clear()
    calls = []
    for _ in range(waves):
        world.cold()
        calls += wave(world, what)
        world.slots.drain()
    seconds = [c[0] for c in calls]
    limit = world.deps.time_limit_s
    codes = Counter(f"{code} before the time limit" if code in TIMEOUT_CODES and took < limit else code
                    for _, _, code, took in calls)
    p95 = percentile(seconds, 0.95)
    other = set(codes) - {"served", *TIMEOUT_CODES}
    refused = len(calls) - codes["served"]
    passed = f"pass, {refused} refused" if refused else "pass"
    verdict = "INVALID" if other or world.load_errors else passed if p95 < limit else "FAIL"
    return {"calls": len(calls), "codes": codes, "alone": alone, "p50": percentile(seconds, 0.50), "p95": p95,
            "p99": percentile(seconds, 0.99), "hold": max(world.slots.holds, default=None), "verdict": verdict,
            "in_use": world.slots.in_use()}


# ---- counting probes: refusals and slots, no timing ---------------------------------------------------------------

def probe_slot_caps(world: World) -> dict:
    """Fill both caps with runs whose event load is stuck: they time out and keep their slots."""
    limit = world.deps.time_limit_s
    world.deps.limiter, world.deps.time_limit_s, world.gate = default_limiter(), STUCK_LIMIT_S, threading.Event()
    codes: Counter = Counter()
    checked, core.Deadline = core.Deadline, _Unchecked

    def together(tenants):
        callers = [(t, u) for t in tenants for u in range(PER_TENANT)]
        with ThreadPoolExecutor(len(callers)) as pool:
            codes.update(pool.map(lambda c: world.ask("run four", *c)[1], callers))
    try:
        together([0])
        codes["5th of one tenant: " + world.ask("run four", 0, 4)[1]] += 1
        together(range(1, TENANTS))
        codes["over the process cap: " + world.ask("home sales", TENANTS)[1]] += 1
        held = world.slots.in_use()
    finally:
        world.gate.set()
        world.gate, world.deps.time_limit_s, core.Deadline = None, limit, checked
    world.slots.drain()
    after = world.ask("home sales")[1]
    world.slots.drain()
    return {"codes": codes, "held_after_timeouts": held, "held_at_end": world.slots.in_use(), "next_call": after}


def probe_errors(world: World) -> dict:
    """A failing event loader: every admitted call is refused and gives its slot back."""
    world.deps.limiter, world.error = default_limiter(), OSError("store down")
    codes: Counter = Counter()
    try:
        for i in range(PROCESS):
            what = ("run four", "home sales")[i % 2]
            codes[world.ask(what, i // PER_TENANT, i % PER_TENANT)[1]] += 1
    finally:
        world.error = None
    world.slots.drain()
    return {"codes": codes, "held_at_end": world.slots.in_use()}


def probe_rate_limits(world: World) -> dict:
    """The item 7 limits with a standing limiter clock: per user runs and reads, then per tenant."""
    out = {}
    for name, what, users, per_user in (("runs, one user", "run four", 1, 21),
                                        ("reads, one user", "list departments", 1, 61),
                                        ("calls, one tenant", "list departments", 10, 60)):
        world.deps.limiter = default_limiter(lambda: 1000.0)
        codes = Counter(world.ask(what, 0, u)[1] for u in range(users) for _ in range(per_user))
        if users > 1:  # every user is now at 60; a user with no calls yet meets the tenant limit
            world.deps.verifier.sessions["fresh"] = Session("t_load0", "fresh", frozenset({"owner"}), "s")
            res = call(world.deps, path="/v1/departments", who="fresh", host="load0.example.test")
            codes["a further user: " + json.loads(res.body).get("code", "served")] += 1
        world.slots.drain()
        out[name] = codes
    return out


# ---- the full measurement -----------------------------------------------------------------------------------------

def machine() -> str:
    def sysctl(key):
        try:
            return subprocess.run(["sysctl", "-n", key], capture_output=True, text=True, timeout=10).stdout.strip()
        except Exception:
            return ""
    mem = sysctl("hw.memsize")
    return (f"{sysctl('machdep.cpu.brand_string') or platform.machine()} ({sysctl('hw.model') or 'unknown model'}), "
            f"{os.cpu_count()} cores, {int(mem) // 2**30 if mem.isdigit() else '?'} GB, {platform.platform()}, "
            f"Python {platform.python_version()}")


def _codes(c: Counter) -> str:
    return ", ".join(f"{k} {v}" for k, v in sorted(c.items()) if k != "served") or "none"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--events", default=",".join(map(str, VOLUMES)), help="events per tenant, comma list")
    ap.add_argument("--waves", type=int, default=5, help="waves of concurrent calls per cell (at most 15)")
    ap.add_argument("--repeat", type=int, default=1)
    a = ap.parse_args(argv)
    if not 1 <= a.waves <= 15:
        ap.error("--waves must be 1 to 15, so that no rate limit is met in a latency cell")
    volumes = [int(v) for v in a.events.split(",")]
    print(f"Machine: {machine()}\nDate: {date.today().isoformat()}  load average at start: {os.getloadavg()}")
    print(f"Caps: {PER_TENANT} per tenant, {PROCESS} process-wide, time limit {TIME_LIMIT_S} s; {a.waves} waves of "
          f"{PROCESS} calls per cell; {REPORTS_STORED} stored reports; repeats: {a.repeat}", flush=True)
    cells: dict = {}
    for n in volumes:
        world = World(n)
        lists = ("list reports", "list departments") if n == volumes[0] else ()
        for what in (*lists, "run four", "run twenty", "home sales", "home accounting"):
            for r in range(a.repeat):
                c = measure(world, what, a.waves)
                cells.setdefault((what, "any" if what in lists else n), []).append(c)
                print(f"  [{n} events] {what} #{r + 1}: p95 {c['p95']:.3f} s {c['verdict']}", file=sys.stderr,
                      flush=True)
    print("\nSeconds; a value per repeat, separated by /. alone: one call with nothing else running.\n")
    print("| route | events per tenant | alone | p50 | p95 | p99 | served of calls | refusals | longest slot hold "
          "| p95 under limit |\n|---|---|---|---|---|---|---|---|---|---|")
    failed = False
    for (what, n), rs in cells.items():
        def each(key):
            return " / ".join(f"{c[key]:.3f}" for c in rs)
        codes = sum((c["codes"] for c in rs), Counter())
        holds = [c["hold"] for c in rs if c["hold"] is not None]
        verdict = " / ".join(c["verdict"] for c in rs)
        failed |= any(not c["verdict"].startswith("pass") for c in rs)
        print(f"| {what} | {n} | {each('alone')} | {each('p50')} | {each('p95')} | {each('p99')} | "
              f"{codes['served']} of {sum(c['calls'] for c in rs)} | {_codes(codes)} | "
              f"{f'{max(holds):.3f}' if holds else 'no slot'} | {verdict} |")
    print(f"\nThe p95 of a FAIL cell is cut at {TIME_LIMIT_S} s: the refusal is sent then, the work takes longer. "
          f"Every wave of a run or home cell held all {PROCESS} slots at once.")
    world = World(volumes[0])
    caps, errors, rates = probe_slot_caps(world), probe_errors(world), probe_rate_limits(world)
    print(f"\nSlot caps (stuck loader): {dict(caps['codes'])}; held after the time limits: "
          f"{caps['held_after_timeouts']}, after the loads ended: {caps['held_at_end']}, next call: "
          f"{caps['next_call']}")
    print(f"Loader error: {dict(errors['codes'])}; held at end: {errors['held_at_end']}")
    for name, codes in rates.items():
        print(f"Rate limit, {name}: {dict(codes)}")
    print(f"\nLoad average at end: {os.getloadavg()}\nVerdict against {TIME_LIMIT_S} s at the concurrent caps: "
          f"{'FAIL' if failed else 'pass'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
