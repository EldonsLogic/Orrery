"""OPR-027: the load measurement of the feed at a tiny size. It checks counting and grading; no speed is asserted."""
import copy

import pytest

import updates_load as load

TINY = dict(delay=0.0, every=0.05, polls=12, people=2, poll_seconds=0.1)


@pytest.fixture(scope="module")
def healthy():
    world = load.World(load.CELLS[0], 0.0, poll_seconds=0.1)
    out = load.asyncio.run(load._run(world, 12, 2, 0.05))
    return world, out


def test_a_healthy_cell_shows_every_event_to_everybody_once(healthy):
    world, out = healthy
    assert load.grade(world, out)["faults"] == [] and out["events"] > 1 and len(out["streams"]) == 6
    assert all(out["per_second"][k] > 0 for k in ("identity", "definitions", "record", "event store"))


@pytest.mark.parametrize("spoil,fault", [
    (lambda s: s["got"].pop(), "events shown"), (lambda s: s["got"].append(s["got"][-1]), "events shown"),
    (lambda s: s["got"].reverse(), "events shown"), (lambda s: s.update(end="RUN_ERROR"), "ended with RUN_ERROR"),
    (lambda s: s.update(silence=30.0), "silent for 30.0 s")])
def test_a_lost_doubled_or_late_event_and_a_silent_stream_fail_the_cell(healthy, spoil, fault):
    world, out = healthy
    out = copy.deepcopy(out)
    spoil(out["streams"][0])
    faults = load.grade(world, out)["faults"]
    assert len(faults) == 1 and fault in faults[0]


def test_a_cell_without_events_or_with_a_slot_kept_fails(healthy):
    world, out = healthy
    out = dict(copy.deepcopy(out), events=0)
    for s in out["streams"]:
        s["got"] = []
    assert load.grade(world, out)["faults"] == ["nothing happened: the cell measured nothing"]
    world.cfg._open["t", "u"] = 1
    try:
        assert "slots not given back: 1" in load.grade(world, out)["faults"]
    finally:
        world.cfg._open.clear()


@pytest.mark.parametrize("name", ["record reads hang", "identity checks hang"])
def test_one_tenants_hanging_service_shows_it_nothing_and_leaves_the_others_alone(name):
    cell = next(c for c in load.CELLS if c.name == name)
    out, graded = load.measure(cell, call_seconds=0.3, resolve_seconds=0.2, **TINY)
    assert graded["faults"] == [] and out["stuck"] > 0  # they stay stuck until the measurement is over


@pytest.mark.parametrize("takes,ends", [(0.02, "RUN_FINISHED"), (0.4, "RUN_ERROR")])
def test_a_slow_identity_service_fails_streams_only_beyond_the_time_limit(takes, ends):
    cell = load.Cell("slow", service="identity", takes=takes, ends=ends)
    _, graded = load.measure(cell, call_seconds=0.3, **TINY)
    assert graded["faults"] == []


def test_after_an_outage_the_tenant_gets_every_event_it_waited_for():
    _, graded = load.measure(load.Cell("short", service="record", fails_for=0.3), **TINY)
    assert graded["faults"] == []
