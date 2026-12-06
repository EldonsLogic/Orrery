"""CMP-053 partner review (Sam, round 1): approval bound to this schedule and single use (Medium 1), guard tests (Low 2),
follow-up open caps at canary (Low 3), a lost 'current' answer is still rolled back (Low 5)."""
import copy

from packupgrade import Actor
from pu_support import ACC, FDR, SVC, D3, T0, World, index, refused, staff


def _create_with(w, su, version="0.3.0", cohorts=None, rid=None):
    return w.create(version=version, cohorts=cohorts, step_up=su, approver=ACC, rid=rid)


# --- Medium 1: the accountant's step-up approves this change only, once ---------------------------------------
def test_accountant_step_up_used_for_schedule_a_is_refused_for_schedule_b():
    w = World()
    su = w.step_up(subject=ACC)
    a = _create_with(w, su)["schedule"]["id"]
    w.rollback(a)  # A ends, the market is free again once rolled back
    w.advance(a)
    assert w.store.schedules[a]["state"] in ("rolled_back", "rollback_blocked")
    assert refused(_create_with, w, su, "0.3.0", w.cohorts(canary=(10, 12), general=(13, 15))) == "PU-011"
    assert len([s for s in w.store.schedules.values()]) == 1


def test_step_up_is_single_use_even_for_the_same_statement_under_a_new_request_id():
    w = World()
    su = w.step_up(subject=ACC)
    first = _create_with(w, su)["schedule"]["id"]
    w.rollback(first)
    w.advance(first)
    assert refused(_create_with, w, su) == "PU-011"


def test_same_request_id_retry_replays_and_does_not_burn_a_second_step_up():
    w = World()
    su = w.step_up(subject=ACC)
    rid = w.rid("create")
    one = _create_with(w, su, rid=rid)
    again = _create_with(w, su, rid=rid)
    assert again["replayed"] is True and again["schedule"]["id"] == one["schedule"]["id"]


def test_refused_create_does_not_use_up_the_step_up():
    w = World()
    su = w.step_up(subject=ACC)
    assert refused(_create_with, w, su, "9.9.9") == "PU-021"  # not a published version
    assert _create_with(w, su)["schedule"]["state"] == "scheduled"


def test_schedule_records_the_digest_its_approval_is_bound_to():
    w = World()
    s = w.create()["schedule"]
    assert s["approval"]["statementDigest"].startswith("sha256:")


# --- Low 2: guards that worked but had no negative test --------------------------------------------------------
def test_only_a_configured_service_may_advance():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.at(2)
    assert refused(w.advance, sid, actor=Actor("svc:other", "tok:svc-02", "service")) == "PU-001"
    assert w.mover.moves_applied == 0


def test_a_staff_member_who_is_not_a_founder_may_not_advance():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.at(2)
    assert refused(w.advance, sid, actor=staff(ACC)) == "PU-011"
    assert w.mover.moves_applied == 0


def test_a_changed_digest_at_advance_holds_instead_of_moving():
    w = World()
    sid = w.create()["schedule"]["id"]
    idx = index()
    idx["published"][2]["contentDigest"] = "sha256:" + "99" * 32
    w.index.indexes["SA"] = idx
    w.at(2)
    s = w.advance(sid)["schedule"]
    assert s["state"] == "held" and s["holdReason"] == "target_not_allowed" and w.mover.moves_applied == 0


def test_duplicate_registry_row_holds_the_schedule():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.registry.rows.append(dict(w.registry.rows[0]))
    w.at(2)
    s = w.advance(sid)["schedule"]
    assert s["state"] == "held" and s["holdReason"] == "registry_mismatch" and w.mover.moves_applied == 0


def test_general_before_canary_is_refused_even_with_consistent_times():
    w = World()
    wrong = list(reversed(w.cohorts(canary=(4, 8), general=(1, 3))))
    assert refused(w.create, cohorts=wrong) == "PU-002"


def test_a_version_in_both_published_and_withdrawn_is_not_allowed():
    w = World()
    idx = index()
    idx["withdrawn"].append({"version": "0.3.0", "contentDigest": D3, "reasonRef": "reason:law-01"})
    w.index.indexes["SA"] = idx
    assert refused(w.create) == "PU-021"


def test_an_index_for_another_country_is_not_used():
    w = World()
    idx = index()
    idx["countryCode"] = "AE"
    w.index.indexes["SA"] = idx
    assert refused(w.create) == "PU-021"


# --- Low 3: a target whose follow-up is open stops at canary (ADR-0071 section 4, Q-657) ---------------------
def test_target_with_open_follow_up_cannot_be_scheduled_for_the_general_cohort():
    w = World()
    idx = index()
    idx["followUpOpen"] = [idx["published"][2]["publishId"]]
    w.index.indexes["SA"] = idx
    assert refused(w.create) == "PU-002"  # canary and general
    canary_only = [w.cohorts()[0]]
    assert w.create(cohorts=canary_only)["schedule"]["state"] == "scheduled"


def test_follow_up_opened_after_creation_holds_before_the_general_cohort():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.at(2)
    w.advance(sid)
    w.at(2.5)
    w.advance(sid)  # canary done
    idx = index()
    idx["followUpOpen"] = [idx["published"][2]["publishId"]]
    w.index.indexes["SA"] = idx
    w.at(5)
    s = w.advance(sid)["schedule"]
    assert s["state"] == "held" and s["holdReason"] == "follow_up_open"
    assert w.mover.pins["tenant-g1"] == "0.2.0"


# --- Low 5: a lost move answer retried as 'current' is still rolled back --------------------------------------
def test_lost_answer_then_retry_current_is_treated_as_moved_and_rolled_back():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.at(2)
    w.mover.boom_after.add("tenant-c1")
    held = w.advance(sid)["schedule"]
    assert held["state"] == "held"
    w.release(sid)
    w.advance(sid)  # the retry replays 'moved' or sees 'current' (pin already on the target)
    s = w.store.schedules[sid]
    assert s["moves"]["tenant-c1"]["status"] == "moved"
    w.rollback(sid)
    w.advance(sid)
    assert w.mover.pins["tenant-c1"] == "0.2.0"
