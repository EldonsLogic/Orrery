"""OPR-013 (ADR-0173, ADR-0064 item 10, both Proposed): the pilot host in the process that calls its tick, and a store of
flags or grants that gives one company no answer."""
import os
import signal
import threading
import time

import pytest

from pilot_world import A, B, WHO, WHO_B
from runtime import runner as R
from runtime.schedule import Principal
from runtime.schedule_store import ScheduleStore
from test_pilot_host import items, last, world  # noqa: F401  (world is a fixture)

WAIT = 10


@pytest.mark.parametrize("store,code", [("flags", "kill_switch_engaged"), ("grants", "grant_not_active")])
def test_a_switch_or_grant_without_an_answer_stops_one_company_only(world, store, code):
    go, waiting, real = threading.Event(), [], getattr(world, store)

    class Slow:
        @staticmethod
        def ask(*key):
            if A in key or a and f"ag_{a.id}" in key:
                waiting.append(key)
                go.wait(WAIT)
            return real.get(*key) if store == "flags" else real.current(*key)
        get = current = ask
    a, world.host = None, world.another_host(**{store: Slow})
    a, b = world.pilot(), world.pilot(WHO_B)
    try:
        began = time.monotonic()
        for n in range(4):
            world.host.tick()
            assert last(world, b, WHO_B)["outcome"] == "completed"
            expected = code if n < 3 else "kill_switch_engaged"       # its three places are taken: not even a flag is read
            assert (last(world, a)["code"], last(world, a)["detail"]) == (expected, "unreachable")
            world.later()
        assert time.monotonic() - began < 4 and len(waiting) <= 3, "a store is given up after the time it is told"
        assert world.tools_asked(A) == [] and items(world, a) == []
    finally:
        go.set()


def run(host, ticks, clock_of_the_machine=time.time):
    """The runner in this process, until it was about to call its `ticks`th tick."""
    asked, alerts = [], []

    def machine():
        asked.append(1)
        if len(asked) == ticks:
            os.kill(os.getpid(), signal.SIGTERM)
        return clock_of_the_machine()
    code = R.Runner(host, R.SteadyClock(machine), lambda *a: alerts.append(a), every_s=0.01).run()
    return code, alerts


def test_the_process_runs_the_host_and_its_drafts_are_in_the_inbox(world):
    a, b = world.pilot(), world.pilot(WHO_B)
    assert run(world.host, 3) == (0, [])
    assert len(items(world, a)) == 4 and world.tools_asked(B) and last(world, b, WHO_B)["drafts"] == 1


def test_the_process_takes_the_host_only_with_a_store_that_lasts(world, tmp_path, monkeypatch):
    """A program that takes it all the same ends at its first tick, so that this test ends too."""
    told, ticks = [], []
    monkeypatch.setattr(type(world.host), "tick", lambda self: (ticks.append(1), os.kill(os.getpid(), signal.SIGTERM)))
    assert world.host.lasting is False and R.main(lambda **_: world.host, lambda *a: told.append(a[0])) == R.NO_STORE
    ScheduleStore.create(tmp_path / "s.db")
    assert told == ["store_does_not_last"] and ticks == [] and world.another_host(store=ScheduleStore(tmp_path / "s.db")).lasting is True


def test_at_a_stop_the_open_run_of_the_host_finishes_and_the_next_one_waits(world):
    a, b, seen = world.pilot(), world.pilot(WHO_B), []

    def stop(tenant, tool, args):
        if not seen:
            seen.append(world.host.open_runs())
            os.kill(os.getpid(), signal.SIGTERM)
    world.engine.before = stop
    assert run(world.host, 99) == (0, [])
    assert seen == [((A, a.id),)] and world.host.open_runs() == ()
    assert len(items(world, a)) == 4 and world.tools_asked(B) == []
    world.host = world.another_host(store=world.host._scheduler._store)
    world.host.tick()
    assert last(world, b, WHO_B)["drafts"] == 1


def test_a_host_that_cannot_start_a_tick_is_told(world):
    world.pilot()
    world.host._scheduler._clock = lambda: float("nan")
    code, alerts = run(world.host, 6)
    assert world.host.trouble == "platform_unavailable", "the last tick came after the stop, which is no trouble"
    assert (code, alerts) == (0, [("scheduler_stands_still_clock_fault", None, None)])


def test_calls_of_a_company_that_hang_do_not_hide_that_its_agent_is_switched_off(world):
    a, b = world.pilot(), world.pilot(WHO_B)
    world.flags[("tenant", A)] = True
    go = threading.Event()
    late = [threading.Thread(target=lambda: _quiet(world.host._ask, go), daemon=True) for _ in range(3)]
    [t.start() for t in late]
    [t.join(WAIT) for t in late]
    try:
        world.host.tick()
        assert last(world, a)["detail"] == "engaged" and last(world, b, WHO_B)["outcome"] == "completed"
    finally:
        go.set()


def _quiet(ask, go):
    try:
        ask.call(WHO.tenant_id, go.wait, WAIT, timeout_s=0.01)
    except TimeoutError:
        pass


def test_a_company_that_falls_silent_at_the_hand_over_waits_once_for_all_its_agents(world):
    go, waiting, began, real = threading.Event(), [], [], world.flags

    class Slow:
        @staticmethod
        def get(*key):
            if began and A in key:
                waiting.append(key)
                go.wait(WAIT)
            return real.get(*key)
    world.roles[(A, "u_two")] = ("accountant",)
    world.host = world.another_host(flags=Slow)
    first, second = world.pilot(), world.pilot(Principal(A, "u_two", ("accountant",)))
    b, hand_over = world.pilot(WHO_B), world.host._hand_over
    world.host._hand_over = lambda rec: (began.append(1), hand_over(rec))[1]
    try:
        world.host.tick()
        assert len(waiting) == 1 and items(world, first) == [] and last(world, b, WHO_B)["drafts"] == 1
        assert last(world, second, Principal(A, "u_two", ("accountant",)))["detail"] == "unreachable"
    finally:
        go.set()
