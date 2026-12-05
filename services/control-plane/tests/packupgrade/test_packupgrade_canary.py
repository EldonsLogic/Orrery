"""CMP-059: a canary cohort is mandatory (ADR-0093 section 2, Q-761). Every schedule names `canary` first, then
`general`; only a target whose publish id has an open follow-up may name `canary` alone. All data is fictional."""
from pu_support import ACC, World, index, refused


def _follow_up_open(w):
    idx = index()
    idx["followUpOpen"] = [idx["published"][2]["publishId"]]  # the 0.3.0 target
    w.index.indexes["SA"] = idx


def _nothing_happened(w):
    assert w.audit.entries == {}
    assert w.stepups.used == {}  # the accountant's step-up is not spent by a refused create
    assert w.mover.calls == []
    assert w.store.open_schedule("SA") is None


def test_general_only_schedule_is_refused():
    w = World()
    assert refused(w.create, cohorts=[w.cohorts()[1]]) == "PU-002"
    _nothing_happened(w)


def test_general_only_schedule_is_refused_with_a_follow_up_open():
    w = World()
    _follow_up_open(w)
    assert refused(w.create, cohorts=[w.cohorts()[1]]) == "PU-002"
    _nothing_happened(w)


def test_general_only_refused_before_any_port_is_asked():
    w = World()
    w.index.boom = True  # a port fault would be PU-031; the cohort shape is refused first
    w.stepups.boom = True
    assert refused(w.create, cohorts=[w.cohorts()[1]]) == "PU-002"


def test_canary_only_schedule_is_refused_without_a_follow_up():
    w = World()
    assert refused(w.create, cohorts=[w.cohorts()[0]]) == "PU-002"
    _nothing_happened(w)


def test_canary_only_schedule_is_accepted_with_a_follow_up_open():
    w = World()
    _follow_up_open(w)
    s = w.create(cohorts=[w.cohorts()[0]])["schedule"]
    assert s["state"] == "scheduled" and [c["cohort"] for c in s["cohorts"]] == ["canary"]


def test_canary_then_general_is_accepted():
    w = World()
    s = w.create()["schedule"]
    assert s["state"] == "scheduled" and [c["cohort"] for c in s["cohorts"]] == ["canary", "general"]
    assert s["approval"]["approvedBy"] == ACC


def test_canary_and_general_refused_with_a_follow_up_open():
    w = World()
    _follow_up_open(w)
    assert refused(w.create) == "PU-002"
    _nothing_happened(w)


def test_refused_general_only_does_not_block_a_later_valid_schedule():
    w = World()
    assert refused(w.create, cohorts=[w.cohorts()[1]]) == "PU-002"
    assert w.create()["schedule"]["state"] == "scheduled"
