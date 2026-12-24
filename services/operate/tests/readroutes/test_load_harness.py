"""OPR-046: the load harness at a tiny size. It checks counting, refusals and slots; no timing is asserted."""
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
