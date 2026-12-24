"""CMP-053: schedule creation, cohorts and windows, tracking, fail-closed auto-hold."""
import copy
import json
from pathlib import Path

import pytest

from pu_support import ACC, D3, FDR, OTHER, SVC, T0, World, index, refused, staff, stamp


# --- create ----------------------------------------------------------------------------------------------------
def test_create_binds_the_published_version_and_is_audited():
    w = World()
    out = w.create(rid="req:create-a")
    s = out["schedule"]
    assert s["state"] == "scheduled" and s["countryCode"] == "SA" and s["targetVersion"] == "0.3.0"
    assert s["contentDigest"] == D3 and s["indexSeqAtSchedule"] == 3 and s["moves"] == {}
    assert s["approval"] == {"kind": "accountant_boundary", "ref": "approval:boundary-01", "approvedBy": ACC,
                             "stepUpRef": s["approval"]["stepUpRef"], "requestId": "req:create-a",
                             "statementDigest": s["approval"]["statementDigest"]}
    e = w.audit.entries[out["auditId"]]
    assert e["action"] == "country_pack.upgrade.schedule" and e["targetVersion"] == "0.3.0"
    assert w.store.schedules[s["id"]]["seq"] == 1


def test_create_refuses_a_version_that_is_not_allowed():
    w = World()
    assert refused(w.create, version="0.9.0") == "PU-021"
    w.index.indexes["SA"] = index(withdrawn=("0.3.0",))
    assert refused(w.create, version="0.3.0") == "PU-021"
    w.index.indexes["SA"] = index(floor="0.3.0")
    assert refused(w.create, version="0.2.0") == "PU-021"
    w.index.indexes.pop("SA")
    assert refused(w.create) == "PU-021"


def test_create_needs_the_market_accountant_boundary_approval():
    w = World()
    assert refused(w.create, approver=FDR) == "PU-011"
    assert refused(w.create, approver=OTHER) == "PU-011"
    assert refused(w.create, actor=staff(OTHER)) == "PU-011"
    assert refused(w.create, actor=SVC) == "PU-011"
    assert w.audit.entries == {} and w.store.schedules == {}


def test_create_refuses_bad_cohorts_and_windows():
    w = World()
    c = w.cohorts()
    bad = [
        [],
        [c[1], c[0]],  # general before canary
        [c[0], c[0]],  # duplicate
        [{**c[0], "cohort": "beta"}],
        [{**c[0], "end": c[0]["start"]}],  # empty window
        [c[0], {**c[1], "start": c[0]["start"]}],  # overlap
        [{**c[0], "start": stamp(T0 - 60)}],  # in the past
        [{**c[0], "start": "2030-03-17 18:00"}],
    ]
    for cohorts in bad:
        assert refused(w.create, cohorts=cohorts) == "PU-002", cohorts


def test_create_takes_no_tenant_list_or_per_tenant_values():
    w = World()
    c = w.cohorts()
    assert refused(w.create, cohorts=[{**c[0], "tenants": ["tenant-c1"]}, c[1]]) == "PU-002"
    assert refused(w.create, cohorts=[{**c[0], "values": {"tax.rate": "0.2"}}, c[1]]) == "PU-002"


def test_create_refused_when_audit_fails():
    w = World()
    w.audit.fail = True
    assert refused(w.create) == "PU-030"
    assert w.store.schedules == {}


def test_create_is_idempotent_on_request_id():
    w = World()
    a = w.create(rid="req:create-x")
    b = w.sched.create("req:create-x", country="SA", target_version="0.3.0", cohorts=w.cohorts(),
                       actor=staff(FDR), approval={"signerId": ACC, "ref": "approval:boundary-01",
                                                   "stepUp": {"ref": a["schedule"]["approval"]["stepUpRef"],
                                                              "authTime": stamp(T0 - 10)}})
    assert b["replayed"] and b["schedule"]["id"] == a["schedule"]["id"]
    assert refused(w.create, rid="req:create-x", version="0.2.0") == "PU-040"


# --- advance: windows and cohorts ------------------------------------------------------------------------------
def test_advance_before_any_window_moves_nobody():
    w = World()
    sid = w.create()["schedule"]["id"]
    out = w.advance(sid)
    assert out["moved"] == [] and w.mover.calls == []


def test_canary_then_general_each_in_its_own_window():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    out = w.advance(sid)
    assert sorted(out["moved"]) == ["tenant-c1", "tenant-c2"]
    assert w.mover.pins["tenant-g1"] == "0.2.0"
    w.at(3.5)
    assert w.advance(sid)["moved"] == []
    w.at(4.5)
    assert sorted(w.advance(sid)["moved"]) == ["tenant-g1", "tenant-g2"]
    w.at(8.5)
    s = w.advance(sid)["schedule"]
    assert s["state"] == "completed"
    m = s["moves"]["tenant-g1"]
    assert m["status"] == "moved" and m["fromVersion"] == "0.2.0" and m["cohort"] == "general"
    ups = [e for e in w.audit.entries.values() if e["action"] == "country_pack.upgrade.tenant_move"]
    assert len(ups) == 4 and all(e["scheduleId"] == sid for e in ups)
    assert "country_pack.upgrade.complete" in w.actions()


def test_cohort_comes_from_the_registry_never_from_the_caller_and_other_markets_are_untouched():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    w.advance(sid)
    assert "tenant-ae" not in w.store.schedules[sid]["moves"]
    assert all(c["tenantId"] != "tenant-ae" for c in w.mover.calls)
    assert all(c["scheduleRef"] == sid for c in w.mover.calls)


def test_registry_row_from_another_market_or_cohort_is_refused_and_holds():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.registry.rows.append({"tenantId": "tenant-x", "countryCode": "SA", "cohort": "canary", "siteClass": "production"})
    w.registry.lie = {"tenant-x": {"countryCode": "AE"}}
    w.at(1.5)
    out = w.advance(sid)
    assert out["schedule"]["state"] == "held" and out["schedule"]["holdReason"] == "registry_mismatch"


def test_a_failed_move_holds_the_schedule_and_stops_further_moves():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.mover.fail.add("tenant-c1")
    w.at(1.5)
    out = w.advance(sid)
    s = out["schedule"]
    assert s["state"] == "held" and s["holdReason"] == "move_failed"
    assert s["moves"]["tenant-c1"]["status"] == "failed" and "tenant-c2" not in s["moves"]
    hold = [e for e in w.audit.entries.values() if e["action"] == "country_pack.upgrade.hold"]
    assert hold and hold[-1]["actor"]["kind"] == "service" and hold[-1]["reasonCode"] == "move_failed"
    # after a founder release the failed tenant is tried again
    w.mover.fail.clear()
    w.release(sid)
    assert sorted(w.advance(sid)["moved"]) == ["tenant-c1", "tenant-c2"]


def test_mover_error_is_a_failure_not_a_crash():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.mover.boom = True
    w.at(1.5)
    assert w.advance(sid)["schedule"]["state"] == "held"


def test_window_that_closes_with_tenants_left_holds_instead_of_moving_on():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.at(4.5)  # canary window missed entirely
    out = w.advance(sid)
    assert out["moved"] == [] and out["schedule"]["state"] == "held"
    assert out["schedule"]["holdReason"] == "cohort_incomplete"
    assert all(c["tenantId"] not in ("tenant-g1", "tenant-g2") for c in w.mover.calls)


def test_target_withdrawn_after_scheduling_holds_before_any_move():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.index.indexes["SA"] = index(seq=4, withdrawn=("0.3.0",))
    w.at(1.5)
    out = w.advance(sid)
    assert out["schedule"]["state"] == "held" and out["schedule"]["holdReason"] == "target_not_allowed"
    assert w.mover.calls == []


def test_tenant_already_at_target_is_tracked_as_current():
    w = World()
    w.mover.pins["tenant-c2"] = "0.3.0"
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    s = w.advance(sid)["schedule"]
    assert s["moves"]["tenant-c2"]["status"] == "current" and s["state"] == "scheduled"


def test_batch_limit_bounds_one_advance():
    w = World()
    w.sched.batch = 1
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    assert len(w.advance(sid)["moved"]) == 1
    assert len(w.advance(sid)["moved"]) == 1


def test_advance_audit_failure_moves_nobody():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.audit.fail = True
    w.at(1.5)
    assert refused(w.advance, sid) == "PU-030"
    assert w.mover.calls == []


def test_store_down_moves_nobody():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    w.store.fail_put = True
    assert refused(w.advance, sid) == "PU-031"
    assert w.mover.calls == []


def test_lost_final_commit_keeps_every_moved_tenant_tracked_and_retry_replays():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    w.store.fail_request_puts = True  # intents land, the final commit of the advance is lost
    assert refused(w.advance, sid) == "PU-031"
    stored = w.store.schedules[sid]["moves"]
    assert stored["tenant-c1"]["status"] == "moved" and stored["tenant-c2"]["status"] == "moving"
    first = [c["requestId"] for c in w.mover.calls]
    w.store.fail_request_puts = False
    s = w.advance(sid)["schedule"]
    # tenant-c2's outcome was lost: the retry uses the same mover request id, so the registry replays it
    assert w.mover.calls[-1]["requestId"] == first[-1]
    assert w.mover.moves_applied == 2 and s["moves"]["tenant-c2"]["fromVersion"] == "0.2.0"


def test_hold_landing_during_an_advance_stops_the_next_move():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    w.store.on_put = lambda: w.hold(sid)
    assert refused(w.advance, sid) == "PU-031"
    assert w.mover.calls == [] and w.store.schedules[sid]["state"] == "held"


def test_lost_move_answer_is_unknown_holds_and_is_rolled_back():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.mover.boom_after.add("tenant-c1")  # the pin moved but the answer was lost
    w.at(1.5)
    s = w.advance(sid)["schedule"]
    assert s["state"] == "held" and s["moves"]["tenant-c1"]["status"] == "unknown"
    assert w.mover.pins["tenant-c1"] == "0.3.0"
    w.rollback(sid)
    s = w.advance(sid)["schedule"]
    assert s["state"] == "rolled_back" and w.mover.pins["tenant-c1"] == "0.2.0"


def test_unknown_move_not_seen_on_the_target_holds_instead_of_rolling_back_as_current():
    """Sam #527 fix-check (Medium): the lost forward call may still land, so a pin still on the earlier version is
    not a fact; while the registry cannot settle that call, the roll-back is not asked (its `current` answer would
    end the move) and the schedule holds."""
    w = World()
    sid = w.create()["schedule"]["id"]
    w.mover.boom = True
    w.at(1.5)
    w.advance(sid)
    w.mover.boom, w.mover.cancel_down = False, {"tenant-c1"}
    w.rollback(sid)
    s = w.advance(sid)["schedule"]
    assert s["state"] == "held" and s["holdReason"] == "rollback_outcome_unknown"
    assert s["moves"]["tenant-c1"]["status"] == "unknown"
    assert w.mover.moves_applied == 0 and not [c for c in w.mover.calls if c["op"] == "rollback"]


def test_unknown_move_retried_after_release_keeps_the_original_from_version():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.mover.boom_after.add("tenant-c1")
    w.at(1.5)
    w.advance(sid)
    w.release(sid)
    s = w.advance(sid)["schedule"]
    assert s["moves"]["tenant-c1"]["status"] == "moved" and s["moves"]["tenant-c1"]["fromVersion"] == "0.2.0"
    assert w.mover.moves_applied == 2


def test_create_retry_after_the_window_opened_replays():
    w = World()
    a = w.create(rid="req:create-late")
    w.at(1.5)
    b = w.sched.create("req:create-late", country="SA", target_version="0.3.0", cohorts=w.cohorts(),
                       actor=staff(FDR), approval={"signerId": ACC, "ref": "approval:boundary-01",
                                                   "stepUp": {"ref": a["schedule"]["approval"]["stepUpRef"],
                                                              "authTime": stamp(T0 - 10)}})
    assert b["replayed"] and b["schedule"]["id"] == a["schedule"]["id"]


def test_advance_needs_a_known_actor_and_schedule():
    w = World()
    sid = w.create()["schedule"]["id"]
    assert refused(w.advance, "upgrade:nope") == "PU-022"
    assert refused(w.sched.advance, "req:a-1", sid, actor="svc:pack-scheduler") == "PU-001"


def test_unexpected_port_error_is_a_refusal():
    w = World()
    w.index.boom = True
    assert refused(w.create) == "PU-031"


def test_pin_approvals_passed_to_the_mover_match_the_pin_schema():
    jsonschema = pytest.importorskip("jsonschema")
    referencing = pytest.importorskip("referencing")
    contracts = Path(__file__).resolve().parents[4] / "contracts"
    reg = referencing.Registry()
    for f in contracts.glob("country-pack-*.schema.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        reg = reg.with_resource(d["$id"], referencing.Resource.from_contents(d))
    pin = json.loads((contracts / "country-pack-pin.schema.json").read_text(encoding="utf-8"))

    def errors(def_name, doc):
        schema = {**pin["$defs"][def_name], "$defs": pin["$defs"]}
        return [e.message for e in jsonschema.Draft202012Validator(schema, registry=reg).iter_errors(doc)]

    w = World()
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    w.advance(sid)
    w.rollback(sid)
    w.advance(sid)
    ups = [c["approval"] for c in w.mover.calls if c["op"] == "upgrade"]
    backs = [c["approval"] for c in w.mover.calls if c["op"] == "rollback"]
    assert ups and backs
    assert all(a == {"kind": "accountant_boundary", "ref": "approval:boundary-01", "scheduleRef": sid} for a in ups)
    assert all(errors("accountantBoundary", a) == [] for a in ups)
    assert all(errors("founderRollback", a) == [] for a in backs)


def test_an_auto_hold_records_the_actor_of_the_call_that_hit_it():
    """CMP-063: a founder's advance that fails a move holds with the founder as actor, not a service actor."""
    w = World()
    sid = w.create()["schedule"]["id"]
    w.mover.fail.add("tenant-c1")
    w.at(1.5)
    assert w.advance(sid, actor=staff(FDR))["schedule"]["holdReason"] == "move_failed"
    hold = [e for e in w.audit.entries.values() if e["action"] == "country_pack.upgrade.hold"]
    assert hold[-1]["actor"]["kind"] == "staff" and hold[-1]["actor"]["subject"] == FDR
