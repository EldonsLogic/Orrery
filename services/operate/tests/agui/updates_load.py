"""Load measurement of the live feed (OPR-027, ADR-0097 items 8 and 9). About four minutes:

    python3 services/operate/tests/agui/updates_load.py

It needs the packages of services/blueprint/requirements.txt. In one process and on fakes: no sockets, no HTTP layer,
no database, no engine. The streams run as the route runs them (`UpdatesStream.aiter`), with the product's own limits,
the real outbox feed and the real rights (`FeedRights`). Every outside call sleeps for the given time, which stands
for the network; the real service's own work comes on top. The stand-in for the identity service is asked once per check,
where the real one is asked for the person and for the roles, and it keeps no numbers of repeated checks.

Each cell opens as many streams as one process allows (three tenants with ten each). When all are open the trouble of
the cell starts, and an event that everybody may see happens for every tenant at a steady rate. A cell passes when
- every stream of a healthy tenant gets every event once and in order, 95 of 100 within two polls;
- no stream is silent for as long as the web client waits before it gives a stream up (30 s). Every byte counts for
  that, also a comment line; the column after it says how long a screen waited for a frame;
- the tenant with the trouble is shown nothing that could not be decided, and gets everything if the trouble ends;
- every slot is given back.
With `--identity-seconds 0.1 0.7 2` it measures instead what a slow identity service of one tenant does: below the
time limit of 2 s none of its streams may fail or skip an event, at the limit they end as failed, and the others get
everything as above.
Exit code 1: a cell did not pass. `test_updates_load.py` runs the same code at a tiny size and asserts no speed."""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import platform
import sys
import threading
import time
from collections import Counter
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from types import SimpleNamespace

SERVICES = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(SERVICES / "operate"), str(SERVICES / "blueprint/events")]

from agui import Dependencies, Principal, UpdatesConfig, handle_updates_request  # noqa: E402
from agui.audit import Auditor  # noqa: E402
from agui.outbox import OutboxNotificationFeed  # noqa: E402
from agui.rights import FeedRights, Record  # noqa: E402
from agui.updates import answer_updates_request  # noqa: E402
from evstream import Context, MemoryStore, build_event  # noqa: E402

TENANTS = ("t_load0", "t_load1", "t_load2")
HOSTS = {f"{t[2:]}.example.test": t for t in TENANTS}
SICK = TENANTS[0]  # the tenant whose service is in trouble, in the cells that have one
CLIENT_PATIENCE = 30.0  # seconds: `idleTimeoutMs` in web/app/src/updates/ssePort.ts
TOOL = {"name": "leave_request.get", "kind": "read", "entity": "leave_request",
        "requires": {"roles": ["hr"], "scopes_by_role": {"hr": {"type": "company"}}},
        "output_schema": {"type": "object", "properties": {"subject": {"type": "string"}}},
        "field_access": {"hidden_by_role": {}, "read_only_by_role": {}, "unread_by_role": {}}}


@dataclass(frozen=True)
class Cell:
    name: str
    slower: int = 1  # times the delay of one outside call
    service: str = ""  # the service of tenant SICK that is in trouble, if any
    fails_for: float = 0.0  # it raises for so many seconds and is well again; 0: it never answers
    ends: str = "RUN_FINISHED"  # how a stream of SICK ends
    slow: tuple = ()  # (service, seconds): services of SICK that answer, each after so long. SICK may fall behind but must
    # not skip an event


CELLS = (Cell("healthy"), Cell("services four times slower", slower=4),
         Cell("record reads hang", service="record"), Cell("identity checks hang", service="identity", ends="RUN_ERROR"),
         Cell("record reads fail for 5 s", service="record", fails_for=5.0),
         Cell("identity answers in 1.9 s and record reads in 0.9 s", slow=(("identity", 1.9), ("record", 0.9))))


class World:
    def __init__(self, cell: Cell, delay: float, **limits):
        self.cell, self.delay, self.store, self.calls, self.sent = cell, delay * cell.slower, MemoryStore(), Counter(), {}
        self.trouble_since, self.over = None, threading.Event()
        rights = FeedRights(lambda t: self.answer("definitions", t, SimpleNamespace(
            tenant_id=t, tools=[TOOL], locations=[])), self.record,
                            agent=lambda t, sid: None, admins_of=lambda t: ())
        resolve_seconds = limits.pop("resolve_seconds", 1.0)
        self.cfg = UpdatesConfig(feed=OutboxNotificationFeed(self, rights.resolve, resolve_seconds=resolve_seconds),
                                 surface_roles=rights.surface_roles, authorize=rights.authorize,
                                 cursor_key=os.urandom(32), product_domain="example.test", **limits)
        self.deps = Dependencies(verifier=self, runtime=None, approvals=None, auditor=Auditor(self),
                                 resolve_tenant=HOSTS.get, updates=self.cfg)

    def answer(self, service: str, tenant: str, value):
        self.calls[service] += 1
        if self.trouble_since is not None and tenant == SICK:
            time.sleep(dict(self.cell.slow).get(service, 0.0))
            if service == self.cell.service and not self.cell.fails_for:
                self.over.wait()
            elif service == self.cell.service and time.monotonic() - self.trouble_since < self.cell.fails_for:
                raise OSError("down")
        time.sleep(self.delay)
        return value

    # the ports of the stream, the feed and the rights
    def record(self, tenant, entity, rid):
        return self.answer("record", tenant, Record(tenant, entity, rid, title_field="subject", title="Layla"))

    def verify(self, token, tenant):
        return self.answer("identity", tenant, Principal(tenant, token, ("hr",), "s"))

    def read(self, tenant, after_sequence=0, limit=100):
        return self.answer("event store", tenant, self.store.read(tenant, after_sequence, limit))

    def last_sequence(self, tenant):
        return self.answer("event store", tenant, self.store.last_sequence(tenant))

    def append(self, event):
        return self.answer("audit", event["tenant_id"], self.store.append(event))

    def happen(self, tenant: str, number: int) -> None:
        """One new event, straight into the store: its producer is not what is measured."""
        rid = f"rec_{number}"
        ctx = Context(tenant_id=tenant, actor_kind="user", actor_id="u", service="operate", correlation_id="c")
        self.sent[tenant, rid] = time.monotonic()
        self.store.append(build_event(ctx, "leave_request.updated", {}, subject={"entity": "leave_request", "id": rid}))


async def watch(world: World, tenant: str, person: str, polls: int, opened: list) -> dict:
    """One screen: what it got and when, its longest silence, its longest wait for a frame and its last frame."""
    to = {"method": "POST", "host": f"{tenant[2:]}.example.test"}
    res = await answer_updates_request(world.deps, partial(
        handle_updates_request, world.deps, headers={"authorization": f"Bearer {person}"}, body=b'{"surfaces":["hr"]}',
        max_polls=polls, **to), **to)
    if res.status != 200:
        raise RuntimeError(f"a stream was refused: {res.status}")
    got, last, silence, end = [], time.monotonic(), 0.0, ""
    framed, wait = last, 0.0
    async for raw in res.body.aiter():
        now = time.monotonic()
        last, silence = now, max(silence, now - last)
        if raw.startswith(b":"):  # a comment line: the stream is alive and has nothing to say yet
            continue
        frame = json.loads(raw.decode()[6:])
        framed, wait, end = now, max(wait, now - framed), frame["type"]
        if frame.get("name") == "live.ping" and tenant + person not in opened:
            opened.append(tenant + person)  # its position is known: from here on it must miss nothing
        if frame.get("name") == "notification.new":
            got.append((frame["value"]["refId"], now))
    return {"tenant": tenant, "person": person, "got": got, "silence": silence, "wait": wait, "end": end}


async def _run(world: World, polls: int, people: int, every: float) -> dict:
    opened, threads, stuck, number, calls, began = [], 0, 0, 0, Counter(), time.monotonic()
    others = threading.active_count()  # of the cells before this one: their idle threads stay until the process ends
    tasks = [asyncio.create_task(watch(world, t, f"u{i}", polls, opened)) for t in TENANTS for i in range(people)]
    try:
        while len(opened) < len(tasks) and not any(t.done() for t in tasks):
            await asyncio.sleep(0.01)
        world.trouble_since = start = time.monotonic()
        calls.update(world.calls)
        while not all(t.done() for t in tasks):
            if time.monotonic() - start < (polls - 4) * world.cfg.poll_seconds:  # the last ones have polls left to arrive
                number += 1
                for tenant in TENANTS:
                    world.happen(tenant, number)
            again = time.monotonic() + every
            while time.monotonic() < again:
                threads = max(threads, threading.active_count() - others)
                counted = world.cfg._calls, world.cfg._connecting, world.cfg.feed._calls
                stuck = max(stuck, sum(calls_.stuck() for calls_ in counted))
                await asyncio.sleep(min(every, 0.05))
        streams = [t.result() for t in tasks]
    finally:
        world.over.set()
    seconds = time.monotonic() - start
    return {"streams": streams, "events": number, "threads": threads, "stuck": stuck,
            "seconds": time.monotonic() - began,
            "per_second": {k: (n - calls[k]) / seconds for k, n in world.calls.items()}}


def grade(world: World, out: dict) -> dict:
    cell, faults, waits = world.cell, [], []
    everything = [f"rec_{n}" for n in range(1, out["events"] + 1)]
    if not everything:
        faults.append("nothing happened: the cell measured nothing")
    for s in out["streams"]:
        sick, ids = bool(cell.service or cell.slow) and s["tenant"] == SICK, [rid for rid, _ in s["got"]]
        expected = [] if sick and not cell.fails_for else everything
        if sick and cell.slow:
            expected = everything[:len(ids)]  # it may be behind when the measurement ends
        if ids != expected:
            faults.append(f"{s['tenant']} {s['person']}: {len(ids)} events shown, not the {len(expected)} expected")
        if s["end"] != (cell.ends if sick else "RUN_FINISHED"):
            faults.append(f"{s['tenant']} {s['person']}: ended with {s['end'] or 'nothing'}")
        if s["silence"] >= CLIENT_PATIENCE:
            faults.append(f"{s['tenant']} {s['person']}: silent for {s['silence']:.1f} s")
        if not sick:
            waits += [at - world.sent[s["tenant"], rid] for rid, at in s["got"]]
    if world.cfg._open:
        faults.append(f"slots not given back: {sum(world.cfg._open.values())}")
    waits.sort()
    p50, p95 = (waits[max(0, math.ceil(q * len(waits)) - 1)] if waits else math.inf for q in (0.5, 0.95))
    return {"p50": p50, "p95": p95, "slow": p95 > 2 * world.cfg.poll_seconds, "faults": faults,
            "silence": max(s["silence"] for s in out["streams"]), "wait": max(s["wait"] for s in out["streams"])}


def measure(cell: Cell, *, delay: float, every: float, polls: int = 8, people: int = 10, **limits) -> tuple:
    world = World(cell, delay, **limits)
    out = asyncio.run(_run(world, polls, people, every))
    return out, grade(world, out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--delay-ms", type=float, default=5.0, help="time one outside call takes")
    ap.add_argument("--every", type=float, default=2.0, help="seconds between two events of one tenant")
    ap.add_argument("--identity-seconds", type=float, nargs="+", default=(), metavar="S",
                    help="only these cells: the identity service of one tenant needs S seconds for each answer")
    a = ap.parse_args(argv)
    limit = UpdatesConfig.call_seconds
    cells = [Cell(f"identity answers in {s:g} s", slow=(("identity", s),),
                  ends="RUN_ERROR" if s >= limit else "RUN_FINISHED") for s in a.identity_seconds] or CELLS
    print(f"Machine: {platform.machine()}, {os.cpu_count()} cores, {platform.system()}, Python {platform.python_version()}; "
          f"load average at start {os.getloadavg()[0]:.1f}\n{len(TENANTS)} tenants with 10 streams each; one event per "
          f"tenant every {a.every:g} s; {a.delay_ms:g} ms per outside call\n\n"
          "| cell | event to screen p50 | p95 | longest silence | longest wait for a frame | threads | stuck calls | that tenant's failed streams | "
          "calls per second | result |\n|---|---|---|---|---|---|---|---|---|---|", flush=True)
    failed = False
    for cell in cells:
        out, g = measure(cell, delay=a.delay_ms / 1000, every=a.every)
        ok = not g["faults"] and not g["slow"]
        failed |= not ok
        rates = ", ".join(f"{k} {n:.0f}" for k, n in sorted(out["per_second"].items()))
        lost = sum(s["tenant"] == SICK and s["end"] == "RUN_ERROR" for s in out["streams"]) if cell.service or cell.slow else "-"
        print(f"| {cell.name} | {g['p50']:.2f} s | {g['p95']:.2f} s | {g['silence']:.1f} s | {g['wait']:.1f} s | "
              f"{out['threads']} | "
              f"{out['stuck']} | {lost} | {rates} | "
              f"{'pass' if ok else 'FAIL'}{' (too slow)' if g['slow'] else ''} |", flush=True)
        for fault in g["faults"][:5]:
            print(f"  {fault}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    import logging
    logging.disable(logging.CRITICAL)  # the trouble cells log a line per refused call
    sys.exit(main())
