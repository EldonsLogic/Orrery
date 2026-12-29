"""OPR-013 (ADR-0173, Proposed): the clock of the scheduler's process, checked against a source that nobody can set."""
import math

import pytest

from runtime import schedule as S
from runtime.steady_clock import AGREE_S, DRIFT_S, FOLLOW_AFTER, SteadyClock
from schedule_worker import scheduler
from runtime.schedule_store import ScheduleStore
from test_schedule import OWNER, SPEC, digest_agent


class Machine:
    """A machine whose clock can be set and whose second source cannot."""

    def __init__(self, at=1_000_000.0):
        self.offset, self.up = at, 0.0
        self.clock = SteadyClock(lambda: self.offset + self.up if self.offset is not None else 1 / 0, lambda: self.up)

    def pass_(self, seconds):
        self.up += seconds
        return self


def test_it_tells_the_machines_time():
    m = Machine()
    assert math.isnan(m.clock()), "unknown until it was compared once"
    assert m.clock.agree() and m.clock() == 1_000_000
    m.pass_(15)
    assert m.clock() == 1_000_015 and m.clock.agree()


@pytest.mark.parametrize("jump", [86400, -86400, AGREE_S + 0.1, -AGREE_S - 0.1])
def test_while_a_tick_runs_a_clock_that_is_set_changes_nothing(jump):
    m = Machine()
    m.clock.agree()
    m.offset += jump
    m.pass_(3)
    assert m.clock() == 1_000_003


@pytest.mark.parametrize("jump", [86400, -86400])
def test_a_new_time_is_followed_only_when_it_stays(jump):
    m = Machine()
    m.clock.agree()
    m.offset += jump
    assert [m.pass_(15).clock.agree() for _ in range(FOLLOW_AFTER)] == [False] * (FOLLOW_AFTER - 1) + [True]
    assert m.clock() == 1_000_000 + jump + 15 * FOLLOW_AFTER
    m.offset -= jump                                                  # one wrong reading, then right again
    assert not m.pass_(15).clock.agree()
    m.offset += jump
    assert m.pass_(15).clock.agree()


@pytest.mark.parametrize("step", [1.5, -1.5])
def test_a_time_that_moves_away_little_by_little_is_followed_and_told_once_for_each_minute(step):
    m, told = Machine(), []
    m.clock.agree()
    for look in range(1, 90):
        m.offset += step
        assert m.pass_(15).clock.agree() and m.clock() == 1_000_000 + 15 * look + step * look
        told += [look] * m.clock.drifted
    assert told == [41, 82] and DRIFT_S == 60, "more than a minute since the start, and since it was told"


def test_corrections_to_and_fro_and_a_jump_that_was_told_are_no_drift():
    m = Machine()
    m.clock.agree()
    for look in range(200):
        m.offset += 1.5 if look % 2 else -1.5
        assert m.pass_(15).clock.agree() and not m.clock.drifted
    m.offset += 86400
    for look in range(FOLLOW_AFTER + 5):
        m.pass_(15).clock.agree()
        assert not m.clock.drifted


def test_a_clock_that_keeps_jumping_or_cannot_be_read_is_never_followed():
    m = Machine()
    m.clock.agree()
    for i in range(10):
        m.offset += 1000 * (i + 1)
        assert not m.pass_(15).clock.agree()
    m.offset = None
    assert not any(m.pass_(15).clock.agree() for _ in range(10))
    m.offset = math.nan
    assert not any(m.pass_(15).clock.agree() for _ in range(10))
    fresh = Machine()
    fresh.offset = None
    assert not any(fresh.pass_(15).clock.agree() for _ in range(10)) and math.isnan(fresh.clock())


def test_small_corrections_are_followed_at_once():
    m = Machine()
    m.clock.agree()
    for _ in range(20):
        m.offset -= 1
        assert m.pass_(15).clock.agree()
    assert m.clock() == 1_000_000 + 20 * 15 - 20


def test_one_wrong_reading_in_a_tick_no_longer_costs_the_finished_drafts():
    """ADR-0064 item 10 accepted that cost for a host with one clock."""
    m, events = Machine(), []
    m.clock.agree()
    s = scheduler(ScheduleStore.in_memory(), m.clock, events)
    for _ in range(3):
        s.create(OWNER, **SPEC | {"period_cap": 50_000, "start_at": 1_000_000})

    def agent(ctx):
        m.offset += 400 * 86400                                       # far ahead, and right again in the next run
        digest_agent(ctx)
        m.offset -= 800 * 86400
        m.offset += 400 * 86400
    m.pass_(1)
    assert [(r.outcome, len(r.drafts)) for r in s.tick(agent)] == [("completed", 1)] * 3
    assert S.CODES and not [e for e in events if e["type"].startswith("agent.scheduler_clock")]
