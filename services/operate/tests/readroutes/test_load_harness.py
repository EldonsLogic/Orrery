"""OPR-046: the load harness at a tiny size. It checks counting, grading, refusals and slots; no speed is asserted.

One case needs all 16 slots taken within the route's own time limit, as every measured run or home cell does."""
import time

import pytest

import load_harness as lh


@pytest.fixture(scope="module")
def world():
    return lh.World(200, time_limit_s=60.0)  # a limit no small run meets, so served counts do not depend on speed


@pytest.mark.parametrize("what", ["list reports", "list departments", "run four", "run twenty", "home sales",
                                  "home accounting"])
def test_every_route_at_the_caps_is_served_and_counted(world, what):
    cell = lh.measure(world, what, waves=1)
    assert dict(cell["codes"]) == {"served": lh.PROCESS} and cell["calls"] == lh.PROCESS
    assert cell["verdict"] == "pass" and cell["in_use"] == 0
    assert (cell["hold"] is None) == what.startswith("list")  # list routes take no slot


@pytest.mark.parametrize("what", ["run four", "home accounting"])
def test_a_cell_that_does_not_fill_the_caps_stops_with_an_error(what):
    world = lh.World(20, time_limit_s=60.0)
    world.slots.per_tenant -= 1  # one call of each tenant is refused, so a slot stays free
    with pytest.raises(RuntimeError, match="caps were not reached"):
        lh.measure(world, what, waves=1)
    world.slots.drain()
    assert world.gate is None and world.slots.in_use() == 0


def test_a_cell_with_a_time_limit_no_call_meets_fails_and_counts_every_refusal(monkeypatch):
    world = lh.World(20)
    load = world.load

    def slow(tenant):
        events = load(tenant)  # returns once every slot is taken
        time.sleep(lh.TIME_LIMIT_S + 0.5)
        return events
    monkeypatch.setattr(world, "load", slow)
    cell = lh.measure(world, "home accounting", waves=1)
    assert cell["verdict"] == "FAIL" and dict(cell["codes"]) == {"DEP-003": lh.PROCESS}


@pytest.mark.parametrize("what, code", [("run four", "RPT-007"), ("home sales", "DEP-003")])
def test_a_cell_whose_loader_fails_is_invalid_never_pass(world, what, code):
    world.error = OSError("store down")
    try:
        cell = lh.measure(world, what, waves=1)
    finally:
        world.error = None
    assert cell["verdict"] == "INVALID"
    assert dict(cell["codes"]) == {f"{code} before the time limit": lh.PROCESS}


def test_a_failed_load_is_invalid_also_when_its_call_took_the_time_limit(monkeypatch):
    world = lh.World(20)

    def one_late_failure(*_):
        world.error = OSError("store down")
        code = world.ask("home sales")[1]  # a real failed load, answered with the time-out's own code
        world.error = None
        world.slots.drain()
        return [SERVED] * 19 + [(5.0, 503, code, 5.0)]  # the call as a whole took the limit
    monkeypatch.setattr(lh, "wave", one_late_failure)
    cell = lh.measure(world, "home sales", waves=1)
    assert dict(cell["codes"]) == {"served": 19, "DEP-003": 1} and cell["verdict"] == "INVALID"


def test_the_stuck_loader_probe_does_not_depend_on_how_soon_the_work_starts(monkeypatch):
    world = lh.World(20)
    monkeypatch.setattr(lh, "STUCK_LIMIT_S", 0.2)
    submit = world.slots.submit

    def late(tenant, fn):
        return submit(tenant, lambda: (time.sleep(0.4), fn())[1])  # every slot thread starts after the limit
    monkeypatch.setattr(world.slots, "submit", late)
    got = lh.probe_slot_caps(world)
    assert (got["held_after_timeouts"], got["held_at_end"], got["next_call"]) == (lh.PROCESS, 0, "served")
    assert lh.core.Deadline.__name__ == "Deadline"  # the product's own deadline is back


def test_a_cell_with_one_slot_left_free_stops_with_an_error(monkeypatch):
    world = lh.World(20, time_limit_s=60.0)
    world.slots.process -= 1  # 15 calls are admitted, the 16th is refused
    ask = world.ask

    def late_refusal(*args):
        got = ask(*args)
        if got[1] != "served":
            time.sleep(0.2)  # time enough for a harness that lets the loads go at 15 slots to do so
        return got
    monkeypatch.setattr(world, "ask", late_refusal)
    with pytest.raises(RuntimeError, match="caps were not reached"):
        lh.measure(world, "home sales", waves=1)
    world.slots.drain()


# (seconds since the release, status, code, seconds the call took), under a limit of 5 s
SERVED, TIMED_OUT = (0.1, 200, "served", 0.1), (5.0, 503, "RPT-007", 5.0)


@pytest.mark.parametrize("calls, verdict", [
    ([SERVED] * 20, "pass"),
    ([SERVED] * 19 + [TIMED_OUT], "pass, 1 refused"),  # the p95 does not see one call in 20
    ([SERVED] * 18 + [TIMED_OUT] * 2, "FAIL"),
    ([SERVED] * 15 + [TIMED_OUT], "FAIL"),  # a p95 over served calls only would pass
    ([SERVED] * 19 + [(0.1, 503, "RPT-007", 0.1)], "INVALID"),  # a time-out code that came at once
    ([SERVED] * 19 + [(5.2, 503, "DEP-003", 4.9)], "INVALID"),  # the call's own time counts, not the wave's
    ([SERVED] * 19 + [(0.1, 429, "rate_limited", 0.1)], "INVALID"),
])
def test_how_a_cell_is_graded(monkeypatch, calls, verdict):
    world = lh.World(20)
    monkeypatch.setattr(lh, "wave", lambda *_: list(calls))
    assert lh.measure(world, "list reports", waves=1)["verdict"] == verdict


@pytest.mark.parametrize("verdict, exit_code", [("pass", 0), ("pass, 1 refused", 0), ("FAIL", 1), ("INVALID", 1)])
def test_the_exit_code_follows_the_verdicts(monkeypatch, verdict, exit_code):
    cell = {"calls": 16, "codes": lh.Counter(served=16), "alone": 0.1, "p50": 0.1, "p95": 0.1, "p99": 0.1,
            "hold": None, "verdict": verdict, "in_use": 0}
    monkeypatch.setattr(lh, "measure", lambda *_: dict(cell))
    monkeypatch.setattr(lh, "probe_slot_caps", lambda _: {"codes": {}, "held_after_timeouts": 0, "held_at_end": 0,
                                                          "next_call": "served"})
    monkeypatch.setattr(lh, "probe_errors", lambda _: {"codes": {}, "held_at_end": 0})
    monkeypatch.setattr(lh, "probe_rate_limits", lambda _: {})
    assert lh.main(["--events", "20"]) == exit_code


def test_every_event_load_waits_until_all_slots_are_taken(world, monkeypatch):
    seen, load = [], world.load

    def spy(tenant):
        events = load(tenant)
        seen.append(world.gate is not None and world.gate.is_set())
        return events
    monkeypatch.setattr(world, "load", spy)
    world.cold()
    lh.wave(world, "home sales")
    world.slots.drain()
    assert seen == [True] * lh.PROCESS


def test_caps_refuse_and_timed_out_work_keeps_and_then_returns_its_slot(world):
    got = lh.probe_slot_caps(world)
    assert dict(got["codes"]) == {"RPT-007": lh.PROCESS, "5th of one tenant: rate_limited": 1,
                                  "over the process cap: rate_limited": 1}
    assert (got["held_after_timeouts"], got["held_at_end"], got["next_call"]) == (lh.PROCESS, 0, "served")


def test_no_slot_is_lost_after_a_loader_error(world):
    got = lh.probe_errors(world)
    assert dict(got["codes"]) == {"RPT-007": lh.PROCESS // 2, "DEP-003": lh.PROCESS // 2}
    assert got["held_at_end"] == 0


def test_rate_limit_refusals_are_counted(world):
    got = {k: dict(v) for k, v in lh.probe_rate_limits(world).items()}
    assert got == {"runs, one user": {"served": 20, "rate_limited": 1},
                   "reads, one user": {"served": 60, "rate_limited": 1},
                   "calls, one tenant": {"served": 600, "a further user: rate_limited": 1}}


def test_percentile_is_nearest_rank():
    values = list(range(1, 101))
    assert [lh.percentile(values, q) for q in (0.50, 0.95, 0.99)] == [50, 95, 99]
    assert lh.percentile([7.0], 0.99) == 7.0
