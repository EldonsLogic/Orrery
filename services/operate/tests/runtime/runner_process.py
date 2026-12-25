"""A real process that runs the scheduler over a store file, for the tests of the runner.
Usage: runner_process.py <store> <what the agent does> [<grace s> <hung after s> <alerting> <seconds that
keeping the drafts of one run takes>]. One line per event."""
import json
import sys
import time

from runtime import runner as R
from runtime.schedule_store import ScheduleStore
from schedule_worker import scheduler
from test_schedule import OWNER, SPEC, call, digest_agent


def say(*what):
    print(json.dumps(what), flush=True)


class Events(list):
    def append(self, record):
        say("event", record["type"], record["tenant_id"], record["data"].get("detail") or record["data"].get("code") or "")


class Host:
    trouble = None

    lasting = True

    def __init__(self, store, clock, on_alert, what, keeping):
        self.s = scheduler(store, clock, Events(), roles_of=lambda t, u: ("sales",), on_alert=on_alert)
        self.what, self.announce_stop, self.open_runs = what, self.s.announce_stop, self.s.open_runs
        self.keeping = keeping

    def tick(self):
        self.s.tick(self.agent, self.hand_over)
        say("tick")

    def hand_over(self, r):
        if self.keeping:
            say("keeps", r.tenant_id)
            time.sleep(self.keeping)
        say("run", r.tenant_id, r.outcome, r.detail or r.code, len(r.drafts))
        return len(r.drafts), r.code, r.detail

    def agent(self, ctx):
        mine = ctx.caller()["tenant_id"] == ("t_beta" if self.what.endswith(" after another one") else "t_acme")
        say("agent", ctx.caller()["tenant_id"])
        if mine and self.what == "takes a moment":
            time.sleep(1)
        elif mine and self.what.startswith("hangs"):
            while True:
                pass
        elif mine and self.what == "never lets another thread run":
            sum(range(10**13))
        elif mine and self.what == "sleeps":
            time.sleep(60)
        elif mine and self.what == "swallows every signal":
            while True:
                try:
                    time.sleep(60)
                except BaseException:
                    pass
        elif mine and self.what == "goes on after its time":
            while True:
                try:
                    call(ctx)
                except Exception:
                    pass
        digest_agent(ctx)


def main(path, what, grace="6", hung="660", alerting="works", keeping="0"):
    def build(clock, on_alert):
        return Host(ScheduleStore(path), clock, on_alert, what, float(keeping))

    def alert(*what_happened):
        say("alert", *what_happened)
        if alerting == "hangs":
            time.sleep(60)
    return R.main(build, alert, every_s=0.3, grace_s=float(grace), hung_after_s=float(hung), cut_s=2.0, hung_cut_s=3.0)


if __name__ == "__main__":
    code = main(*sys.argv[1:])
    say("ends", code)
    sys.exit(code)
