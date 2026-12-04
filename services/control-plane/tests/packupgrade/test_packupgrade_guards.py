"""CMP-053 review round 1: a roll-back always ends, one open schedule per market, the roll-back target is re-checked,
and the edge cases of a hold in flight, an unpinned tenant and audit ids per attempt."""
from pu_support import FDR, World, index, refused, staff


def _running():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    w.advance(sid)  # canary moved
    return w, sid


def _statuses(w, sid):
    return {t: m["status"] for t, m in w.store.schedules[sid]["moves"].items()}


# --- finding 1: a roll-back the mover keeps refusing ends ------------------------------------------------------
def test_rollback_refusal_holds_instead_of_retrying_forever():
    w, sid = _running()
    w.rollback(sid)
    w.mover.fail.add("tenant-c2")
    s = w.advance(sid)["schedule"]
    assert s["state"] == "held" and s["holdReason"] == "rollback_failed" and s["heldFrom"] == "rolling_back"
    assert s["moves"]["tenant-c1"]["status"] == "rolled_back"
    assert s["moves"]["tenant-c2"]["status"] == "rollback_failed"
    calls = len(w.mover.calls)
    assert refused(w.advance, sid) == "PU-020"  # held: no further attempts, no further audit entries
    assert len(w.mover.calls) == calls


def test_release_of_a_held_rollback_resumes_the_rollback_not_the_upgrade():
    w, sid = _running()
    w.rollback(sid)
    w.mover.fail.add("tenant-c2")
    w.advance(sid)
    w.mover.fail.clear()
    out = w.release(sid)
    assert out["schedule"]["state"] == "rolling_back"
    e = w.audit.entries[out["auditId"]]
    assert e["fromState"] == "held" and e["toState"] == "rolling_back"
    w.at(5)  # the general window is open, but a roll-back never moves anyone forward
    s = w.advance(sid)["schedule"]
    assert s["state"] == "rolled_back" and "tenant-g1" not in s["moves"]
    assert w.mover.pins["tenant-c2"] == "0.2.0" and w.mover.pins["tenant-g1"] == "0.2.0"


def test_founder_or_accountant_can_hold_a_rolling_back_schedule():
    w, sid = _running()
    w.rollback(sid)
    out = w.hold(sid)
    assert out["schedule"]["state"] == "held" and out["schedule"]["heldFrom"] == "rolling_back"
    e = w.audit.entries[out["auditId"]]
    assert e["fromState"] == "rolling_back" and e["toState"] == "held"
    calls = len(w.mover.calls)
    assert refused(w.advance, sid) == "PU-020"
    assert len(w.mover.calls) == calls


def test_held_rollback_cannot_be_rolled_back_again():
    w, sid = _running()
    w.rollback(sid)
    w.hold(sid)
    assert refused(w.rollback, sid, approval="approval:rollback-02") == "PU-020"
    assert w.store.schedules[sid]["rollback"]["ref"] == "approval:rollback-01"


def test_pin_on_a_newer_version_is_superseded_audited_and_final():
    w, sid = _running()
    w.rollback(sid)
    w.mover.pins["tenant-c1"] = "0.4.0"  # moved on by something else
    s = w.advance(sid)["schedule"]
    assert w.mover.pins["tenant-c1"] == "0.4.0"
    assert s["moves"]["tenant-c1"]["status"] == "rollback_superseded"
    assert s["moves"]["tenant-c2"]["status"] == "rolled_back"
    assert s["state"] == "rolled_back"
    sup = [e for e in w.audit.entries.values() if e["action"] == "country_pack.upgrade.tenant_rollback_superseded"]
    assert len(sup) == 1 and sup[0]["tenantId"] == "tenant-c1" and sup[0]["pinVersion"] == "0.4.0"
    assert not [c for c in w.mover.calls if c["op"] == "rollback" and c["tenantId"] == "tenant-c1"]


def test_superseded_is_not_marked_when_its_audit_fails():
    w, sid = _running()
    w.rollback(sid)
    w.mover.pins["tenant-c1"] = "0.4.0"
    w.audit.fail = True
    assert refused(w.advance, sid) == "PU-030"
    assert _statuses(w, sid)["tenant-c1"] == "moved"


# --- finding 2: one open schedule per market -------------------------------------------------------------------
def test_second_schedule_for_a_market_is_refused_while_one_is_open():
    w = World()
    w.create()
    n = len(w.audit.entries)
    assert refused(w.create, version="0.3.0") == "PU-023"
    assert refused(w.create, version="0.2.0") == "PU-023"
    assert len(w.audit.entries) == n and len(w.store.schedules) == 1


def test_held_or_rolling_back_schedule_still_blocks_a_new_one():
    w, sid = _running()
    later = w.cohorts(canary=(2, 3))
    w.hold(sid)
    assert refused(w.create, cohorts=later) == "PU-023"
    w.rollback(sid)
    assert refused(w.create, cohorts=later) == "PU-023"


def test_new_schedule_allowed_once_the_previous_is_completed_or_rolled_back():
    w, sid = _running()
    w.rollback(sid)
    w.advance(sid)
    assert w.store.schedules[sid]["state"] == "rolled_back"
    assert w.create(cohorts=w.cohorts(canary=(2, 3)))["schedule"]["state"] == "scheduled"


def test_race_two_creates_the_store_refuses_the_second_open_schedule():
    w = World()
    w.store.on_put = lambda: w.create(rid="req:create-other")  # the other create commits first
    assert refused(w.create, rid="req:create-mine") == "PU-023"
    assert len([s for s in w.store.schedules.values() if s["state"] == "scheduled"]) == 1


def test_rollback_of_a_completed_schedule_refused_while_a_newer_one_is_open():
    w = World()
    sid = w.create(cohorts=w.cohorts(canary=(1, 2), general=(2, 3)))["schedule"]["id"]
    w.at(1.5)
    w.advance(sid)
    w.at(2.5)
    w.advance(sid)
    w.at(3.5)
    assert w.advance(sid)["schedule"]["state"] == "completed"
    w.index.indexes["SA"] = index(seq=4)
    w.create(version="0.3.0", cohorts=w.cohorts(canary=(5, 6), general=(7, 8)))
    assert refused(w.rollback, sid) == "PU-023"
    assert w.store.schedules[sid]["state"] == "completed"


def test_open_schedule_lookup_error_fails_closed():
    w = World()
    w.store.fail_open = True
    assert refused(w.create) == "PU-031"
    assert not w.store.schedules and not w.audit.entries


# --- finding 3: the roll-back target is re-checked -------------------------------------------------------------
def test_rollback_to_a_withdrawn_version_is_blocked_not_re_pinned():
    w, sid = _running()
    w.index.indexes["SA"] = index(seq=4, withdrawn=("0.2.0",))
    w.rollback(sid)
    s = w.advance(sid)["schedule"]
    assert w.mover.pins["tenant-c1"] == "0.3.0" and w.mover.pins["tenant-c2"] == "0.3.0"
    assert not [c for c in w.mover.calls if c["op"] == "rollback"]
    assert {t: m["status"] for t, m in s["moves"].items()} == {"tenant-c1": "rollback_blocked",
                                                              "tenant-c2": "rollback_blocked"}
    assert s["state"] == "rollback_blocked"  # final: the founders pick a new target with a new schedule
    blocked = [e for e in w.audit.entries.values() if e["action"] == "country_pack.upgrade.tenant_rollback_blocked"]
    assert sorted(e["tenantId"] for e in blocked) == ["tenant-c1", "tenant-c2"]
    assert all(e["toVersion"] == "0.2.0" and e["reasonCode"] == "rollback_target_not_allowed" for e in blocked)


def test_rollback_below_the_floor_is_blocked():
    w, sid = _running()
    w.index.indexes["SA"] = index(seq=4, floor="0.3.0")
    w.rollback(sid)
    w.advance(sid)
    assert set(_statuses(w, sid).values()) == {"rollback_blocked"}
    assert w.mover.pins["tenant-c1"] == "0.3.0"


def test_rollback_target_check_store_error_moves_nobody():
    w, sid = _running()
    w.rollback(sid)
    w.index.boom = True
    calls = len(w.mover.calls)
    assert refused(w.advance, sid) == "PU-031"
    assert len(w.mover.calls) == calls and w.store.schedules[sid]["state"] == "rolling_back"


# --- finding 4: a hold that lands while one move is in flight --------------------------------------------------
def test_hold_landing_after_the_intent_save_lets_at_most_that_one_move_land_and_it_is_rolled_back():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    real = w.mover.check_upgrade

    def hold_then_move(*a, **k):
        w.mover.check_upgrade = real
        w.hold(sid)  # commits between the intent save and the pin move
        return real(*a, **k)

    w.mover.check_upgrade = hold_then_move
    assert refused(w.advance, sid) == "PU-031"  # the final commit loses the race
    assert w.mover.pins == {"tenant-c1": "0.3.0", "tenant-c2": "0.2.0", "tenant-g1": "0.2.0", "tenant-g2": "0.2.0"}
    s = w.store.schedules[sid]
    assert s["state"] == "held" and s["moves"]["tenant-c1"]["status"] == "moving" and "tenant-c2" not in s["moves"]
    w.rollback(sid)
    w.advance(sid)
    assert w.mover.pins["tenant-c1"] == "0.2.0" and w.store.schedules[sid]["state"] == "rolled_back"


# --- finding 5: a tenant with no pin holds the schedule --------------------------------------------------------
def test_unpinned_tenant_holds_the_schedule_with_its_own_reason():
    w = World()
    del w.mover.pins["tenant-c2"]
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    s = w.advance(sid)["schedule"]
    assert s["state"] == "held" and s["holdReason"] == "tenant_unpinned"
    assert "tenant-c2" not in s["moves"]
    e = w.audit.entries[s["auditIds"][-1]]
    assert e["reasonCode"] == "tenant_unpinned" and e["tenantId"] == "tenant-c2"


# --- finding 7: tenant audit ids differ per attempt ------------------------------------------------------------
def test_tenant_audit_id_differs_per_attempt_for_the_same_request():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    w.mover.fail.add("tenant-c1")
    w.advance(sid, rid="req:adv-same")
    first = w.store.schedules[sid]["moves"]["tenant-c1"]["auditId"]
    w.mover.fail.clear()
    w.release(sid, actor=staff(FDR))
    w.advance(sid)
    second = w.store.schedules[sid]["moves"]["tenant-c1"]
    assert second["attempt"] == 2 and second["auditId"] != first
    sched = w.sched
    ids = {sched._tenant_audit_id("req:x", "tenant-c1", "tenant_move", n) for n in (1, 2)}
    assert len(ids) == 2


def test_unreadable_pin_during_rollback_falls_back_to_the_mover_guard():
    w, sid = _running()
    w.rollback(sid)

    def down(tenant, country):
        raise OSError("registry down")

    w.mover.current_version = down
    s = w.advance(sid)["schedule"]
    assert s["state"] == "rolled_back" and w.mover.pins["tenant-c1"] == "0.2.0"


# --- second-look review --------------------------------------------------------------------------------------
def test_hold_landing_during_a_rollback_stops_the_next_rollback_move():
    w, sid = _running()
    w.rollback(sid)
    real = w.mover.rollback

    def hold_then_back(*a, **k):
        w.mover.rollback = real
        w.hold(sid)  # commits while the first roll-back move is in flight
        return real(*a, **k)

    w.mover.rollback = hold_then_back
    assert refused(w.advance, sid) == "PU-031"
    assert w.mover.pins["tenant-c1"] == "0.2.0" and w.mover.pins["tenant-c2"] == "0.3.0"  # c2 never tried
    assert w.store.schedules[sid]["state"] == "held"


def test_tenant_with_no_pin_left_ends_superseded_not_a_hold_loop():
    w, sid = _running()
    w.rollback(sid)
    del w.mover.pins["tenant-c1"]  # offboarded
    s = w.advance(sid)["schedule"]
    assert s["moves"]["tenant-c1"]["status"] == "rollback_superseded" and s["state"] == "rolled_back"


def test_blocked_rollback_ends_in_its_own_final_state_not_rolled_back():
    w, sid = _running()
    w.index.indexes["SA"] = index(seq=4, withdrawn=("0.2.0",))
    w.rollback(sid)
    s = w.advance(sid)["schedule"]
    assert s["state"] == "rollback_blocked"
    assert w.audit.entries[s["auditIds"][-1]]["toState"] == "rollback_blocked"
    for fn in (w.advance, w.hold, w.release, w.rollback):
        assert refused(fn, sid) == "PU-020"
    assert w.create(cohorts=w.cohorts(canary=(2, 3)))["schedule"]["state"] == "scheduled"  # market not stuck


def test_missing_index_during_rollback_refuses_instead_of_blocking_for_good():
    w, sid = _running()
    w.rollback(sid)
    del w.index.indexes["SA"]
    assert refused(w.advance, sid) == "PU-031"
    assert set(_statuses(w, sid).values()) == {"moved"}
