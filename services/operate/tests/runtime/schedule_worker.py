"""A worker of its own for the store's tests: one process and one scheduler over a file it is given.
Usage: schedule_worker.py <file> <time> <what>. It says `ready`, waits for a line, works, and prints what happened."""
import json
import os
import sys
import time

from runtime import schedule_store
from runtime.schedule import Scheduler, ScheduleRefused
from runtime.schedule_store import ScheduleStore
from test_schedule import CLASSES, DEFS, OWNER, SPEC, Clock, FakeKillSwitch, call, digest_agent, fake_port


def scheduler(store, clock, events, **more):
    return Scheduler(**dict(tool_defs=lambda t: DEFS, roles_of=lambda t, u: ("sales",), port_factory=fake_port, clock=clock,
                            emit=events.append, market_for=lambda t: "SA", kill_switch=FakeKillSwitch(), store=store,
                            **CLASSES) | more)


def main(path, at, what):
    events = []
    s = scheduler(ScheduleStore(path), Clock(float(at)), events)
    if what.startswith("dies in "):                                   # the process ends in the middle of this step
        step, real = what.removeprefix("dies in "), None
        real = getattr(schedule_store.Tx, step)
        setattr(schedule_store.Tx, step, lambda *a, **k: (real(*a, **k), os._exit(9)))
    print("ready", flush=True)
    sys.stdin.readline()

    def agent(ctx):
        if what == "dies":
            call(ctx)
            os._exit(9)
        if what == "is slow":
            time.sleep(0.3)
        digest_agent(ctx)
    try:
        out = s.create(OWNER, **SPEC).id if what == "creates" else [
            (r.run_id, r.outcome, r.code, r.cost, len(r.drafts)) for r in s.tick(agent)]
    except ScheduleRefused as exc:
        out = exc.code
    print(json.dumps({"out": out, "told": [(e["type"], e["subject"], e["data"].get("detail")) for e in events]}))


if __name__ == "__main__":
    main(*sys.argv[1:])
