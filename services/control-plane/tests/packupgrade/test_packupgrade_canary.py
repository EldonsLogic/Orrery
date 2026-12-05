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


# --- Fable review of #527: an empty canary and a token soak -----------------------------------------------------
def _no_canary_rows(w):
    w.registry.rows[:] = [r for r in w.registry.rows if r["cohort"] != "canary"]


def test_create_refuses_a_market_with_no_canary_tenant():
    w = World()
    _no_canary_rows(w)
    assert refused(w.create) == "PU-002"
    _nothing_happened(w)


def test_advance_holds_when_the_canary_roster_is_empty():
    from pu_support import World as W
    w = W()
    sid = w.create()["schedule"]["id"]
    _no_canary_rows(w)  # the canary tenants leave after the schedule was made
    w.at(5)
    out = w.advance(sid)
    assert out["schedule"]["state"] == "held" and out["schedule"]["holdReason"] == "canary_empty"
    assert out["moved"] == [] and w.mover.calls == []  # general moved nobody


def test_advance_holds_when_no_canary_tenant_was_moved():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.at(5)  # the window was never seen open: the roster is the current rows, none moved
    out = w.advance(sid)
    assert out["schedule"]["state"] == "held"


def test_one_second_canary_is_refused():
    w = World()
    from pu_support import stamp, T0, HOUR
    c = [{"cohort": "canary", "start": stamp(T0 + HOUR), "end": stamp(T0 + HOUR + 1)},
         {"cohort": "general", "start": stamp(T0 + 5 * HOUR), "end": stamp(T0 + 8 * HOUR)}]
    assert refused(w.create, cohorts=c) == "PU-002"
    _nothing_happened(w)


def test_general_straight_after_canary_is_refused():
    w = World()
    from pu_support import stamp, T0, HOUR
    c = [{"cohort": "canary", "start": stamp(T0 + HOUR), "end": stamp(T0 + 3 * HOUR)},
         {"cohort": "general", "start": stamp(T0 + 3 * HOUR), "end": stamp(T0 + 8 * HOUR)}]
    assert refused(w.create, cohorts=c) == "PU-002"
    _nothing_happened(w)


def test_stored_general_first_schedule_is_held_not_run():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.store.schedules[sid]["cohorts"] = [w.store.schedules[sid]["cohorts"][1]]
    w.at(5)
    out = w.advance(sid)
    assert out["schedule"]["holdReason"] == "canary_missing" and out["moved"] == []
