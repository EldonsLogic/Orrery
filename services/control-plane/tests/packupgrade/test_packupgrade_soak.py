"""CMP-059: the soak values of ADR-0093 section 2.1 (24 h canary window, general at least 72 h after it ends) and the
fail-closed `current` canary. Real values here (marker `real_soak`). All data is fictional."""
import pytest

from packupgrade import scheduler
from pu_support import HOUR, T0, World, refused, stamp

pytestmark = pytest.mark.real_soak


def _c(canary_h, general_h):
    return [{"cohort": "canary", "start": stamp(T0 + HOUR), "end": stamp(T0 + HOUR + canary_h)},
            {"cohort": "general", "start": stamp(T0 + HOUR + canary_h + general_h[0]), "end": stamp(T0 + HOUR + canary_h + general_h[0] + 10 * HOUR)}]


def test_values_are_the_adr_values():
    assert scheduler.MIN_CANARY_SECONDS == 24 * HOUR
    assert scheduler.MIN_CANARY_GAP_SECONDS == 72 * HOUR


def test_canary_one_second_short_of_a_day_is_refused():
    w = World()
    assert refused(w.create, cohorts=_c(24 * HOUR - 1, (72 * HOUR,))) == "PU-002"
    assert w.audit.entries == {} and w.stepups.used == {}


def test_gap_one_second_short_of_72_hours_is_refused():
    w = World()
    assert refused(w.create, cohorts=_c(24 * HOUR, (72 * HOUR - 1,))) == "PU-002"


def test_exact_limits_are_accepted():
    w = World()
    assert w.create(cohorts=_c(24 * HOUR, (72 * HOUR,)))["schedule"]["state"] == "scheduled"


def test_one_second_above_each_limit_is_accepted():
    w = World()
    assert w.create(cohorts=_c(24 * HOUR + 1, (72 * HOUR + 1,)))["schedule"]["state"] == "scheduled"


def test_a_move_at_the_last_second_still_has_72_hours_before_general():
    w = World()
    sid = w.create(cohorts=_c(24 * HOUR, (72 * HOUR,)))["schedule"]["id"]
    end = 1 + 24
    w.now = T0 + (end - 0) * HOUR - 1  # one second before the canary window ends
    out = w.advance(sid)
    assert sorted(out["moved"]) == ["tenant-c1", "tenant-c2"]
    general_start = T0 + (end + 72) * HOUR
    w.now = general_start - 1
    assert w.advance(sid)["moved"] == []  # nothing of general before its window
    assert w.mover.pins["tenant-g1"] == "0.2.0"
    w.now = general_start
    assert sorted(w.advance(sid)["moved"]) == ["tenant-g1", "tenant-g2"]
    assert general_start - (T0 + end * HOUR - 1) >= scheduler.MIN_CANARY_GAP_SECONDS


def test_every_canary_tenant_already_current_is_not_a_test():
    """Fail closed (ADR-0093 section 2.1): canary tenants already on the target tested nothing in this schedule,
    so `general` never starts, and a release does not help. The history-based continuation is not built."""
    w = World()
    w.mover.pins.update({"tenant-c1": "0.3.0", "tenant-c2": "0.3.0"})
    sid = w.create(cohorts=_c(24 * HOUR, (72 * HOUR,)))["schedule"]["id"]
    w.now = T0 + 2 * HOUR
    w.advance(sid)
    w.now = T0 + (1 + 24 + 72) * HOUR
    out = w.advance(sid)
    assert out["schedule"]["state"] == "held" and out["schedule"]["holdReason"] == "canary_untested"
    assert out["moved"] == [] and w.mover.pins["tenant-g1"] == "0.2.0"


def test_release_after_canary_untested_holds_again():
    w = World()
    w.mover.pins.update({"tenant-c1": "0.3.0", "tenant-c2": "0.3.0"})
    sid = w.create(cohorts=_c(24 * HOUR, (72 * HOUR,)))["schedule"]["id"]
    w.now = T0 + 2 * HOUR
    w.advance(sid)
    w.now = T0 + (1 + 24 + 72) * HOUR
    assert w.advance(sid)["schedule"]["holdReason"] == "canary_untested"
    w.release(sid)
    w.now += HOUR
    out = w.advance(sid)
    assert out["schedule"]["state"] == "held" and out["schedule"]["holdReason"] == "canary_untested"
    assert out["moved"] == [] and w.mover.pins["tenant-g1"] == "0.2.0"
