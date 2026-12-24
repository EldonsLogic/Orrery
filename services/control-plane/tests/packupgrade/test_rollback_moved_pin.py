"""CMP-047: a roll-back undoes only the pin its own schedule wrote, never a later schedule's move over the same two
versions (partner review of PR #930, L2). Real scheduler and registry, fake stores. All data is fictional."""
import pytest

from packupgrade.pinregistry import schedule_move_key
from test_pinregistry import BOUNDARY, D2, FOUNDER, PID, SCHED
from test_rollback_approval import D4, PID4, Case, _shared, _with_0_4_0

NOT_BOUND = {"status": "refused", "code": "approval_not_bound", "permanent": True}
D5 = "sha256:" + "55" * 32


@pytest.fixture
def c():
    return Case()


def _pin(r):
    return r.store.get_pin("tenant-c1", "SA")["version"]


def _outside(r, version, content, publish):
    """Something other than the two schedules put the tenant on `version`."""
    r.store.seed_pin("tenant-c1", "SA", "sa", version, content, publish)


def _moved_by_a_schedule(w, r, version, start):
    """A new schedule that moved tenant-c1 to `version` and completed."""
    r.index.put(_with_0_4_0())
    windows = w.cohorts(canary=(start, start + 30), general=(start + 102, start + 126))
    sid = w.create(version, cohorts=windows)["schedule"]["id"]
    w.at(start + 1)
    w.advance(sid)
    assert _pin(r) == version
    w.store.schedules[sid]["state"] = "completed"
    return sid


def _rolled_back(w, sid):
    w.rollback(sid)
    assert w.advance(sid)["schedule"]["state"] == "rolled_back"


@pytest.mark.parametrize("ended, another", [("current", False), ("superseded", False), ("current", True)])
def test_an_old_approval_never_undoes_a_later_schedules_move(c, ended, another):
    """The first roll-back ended without a move, so no use was stored. A later schedule moved the tenant over the same
    two versions, and someone who can write the first schedule's record opens it again. `another`: a third schedule
    moved the tenant on and was rolled back, so a roll-back wrote the pin that stands on the later schedule's move."""
    if ended == "superseded":
        _outside(c.r, "0.4.0", D4, PID4)
    else:
        _outside(c.r, "0.2.0", D2, PID["0.2.0"])
    assert c.w.advance(c.sid)["schedule"]["state"] == "rolled_back" and c.r.store.uses == set()
    _outside(c.r, "0.2.0", D2, PID["0.2.0"])
    later = _moved_by_a_schedule(c.w, c.r, "0.3.0", 100)
    if another:
        _rolled_back(c.w, _moved_by_a_schedule(c.w, c.r, "0.4.0", 300))
    old = c.w.store.schedules[c.sid]
    old["state"], old["moves"]["tenant-c1"]["status"] = "rolling_back", "moved"
    before = c.everything()
    assert c.back() == NOT_BOUND
    assert c.everything() == before and c.pin() == "0.3.0"
    s = c.w.advance(c.sid)["schedule"]
    assert (s["state"], s["moves"]["tenant-c1"]["refusalCode"], c.pin()) == ("held", "approval_not_bound", "0.3.0")
    c.w.store.schedules[c.sid]["state"] = "rolled_back"
    _rolled_back(c.w, later)  # the later schedule's own approval still works
    assert c.pin() == "0.2.0"


def test_an_earlier_schedule_still_rolls_back_after_later_ones_were_rolled_back():
    """0.2.0 to 0.3.0, then twice on to 0.4.0 and back: each roll-back wrote a new pin, the tenant stands on the first
    schedule's move again."""
    w, r = _shared()
    first = _moved_by_a_schedule(w, r, "0.3.0", 1)
    for start in (200, 400):
        _rolled_back(w, _moved_by_a_schedule(w, r, "0.4.0", start))
        assert _pin(r) == "0.3.0"
    _rolled_back(w, first)
    assert _pin(r) == "0.2.0"


@pytest.mark.parametrize("by", ["a later move", "a later schedule's roll-back"])
def test_the_same_version_with_other_content_is_not_the_pin_the_schedule_wrote(by):
    """0.3.0 was published again with other content, and the first schedule's record is changed to name it."""
    w, r = _shared()
    first = _moved_by_a_schedule(w, r, "0.3.0", 1)
    second = _moved_by_a_schedule(w, r, "0.4.0", 200) if by != "a later move" else None
    again = {**_with_0_4_0(), "indexSeq": 5}
    next(e for e in again["published"] if e["version"] == "0.3.0")["contentDigest"] = D5
    r.index.put(again)
    if second:
        _rolled_back(w, second)
    else:
        out = r.reg.check_upgrade("req:again", tenant_id="tenant-c1", country="SA", target_version="0.3.0",
                                  content_digest=D5, publish_id=PID["0.3.0"], schedule_ref=SCHED, actor=FOUNDER,
                                  approval=BOUNDARY)
        assert out["status"] == "moved"
    w.store.schedules[first]["contentDigest"] = D5
    w.rollback(first)
    s = w.advance(first)["schedule"]
    assert (s["state"], s["moves"]["tenant-c1"]["refusalCode"], _pin(r)) == ("held", "approval_not_bound", "0.3.0")


def test_a_record_without_the_moved_pins_number_moves_nothing(c):
    key = schedule_move_key(c.sid, "tenant-c1", "SA")
    c.r.store.schedule_moves[key] = {"fromVersion": "0.2.0", "toVersion": "0.3.0"}
    before = c.everything()
    assert c.back() == NOT_BOUND and c.everything() == before
