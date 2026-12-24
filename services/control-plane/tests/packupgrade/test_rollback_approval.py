"""CMP-047: a scheduled roll-back moves a pin only with the founder approval stored for that schedule, read again at
the moment of the move (ADR-0093 section 6, Q-655, Q-792). Real scheduler and registry, fake stores. Fictional data."""
import copy

import pytest

from packupgrade import CODES, action_statement
from pu_support import FDR, FDR2, T0, refused, staff, stamp
from test_pinregistry import BOUNDARY, D3, FOUNDER, PID, SCHED, SVC, _wired, idx

D4, PID4 = "sha256:" + "44" * 32, "01JD000000000000000000000D"
FIELDS = ("kind", "ref", "approvedBy", "stepUpRef", "reasonRef")


def _shared():
    """The real scheduler and the real registry, both on the scheduler's schedule store, step-ups and founders."""
    w, r = _wired()
    r.reg.schedules, r.reg.stepups, r.reg.trusted = w.store, w.stepups, w.trusted
    return w, r


class Case:
    """tenant-c1 was moved from 0.2.0 to 0.3.0 by the schedule, and a founder approved the schedule's roll-back."""

    def __init__(self):
        self.w, self.r = _shared()
        self.sid = self.w.create()["schedule"]["id"]
        self.w.at(1.5)
        self.w.advance(self.sid)
        self.w.rollback(self.sid)
        self.s = self.w.store.schedules[self.sid]  # the stored record itself: tests change it in place
        self.given = {k: self.s["rollback"][k] for k in FIELDS}

    def back(self, rid="req:back-1", **change):
        """The registry call for tenant-c1; the approval passed is what the store holds unless a test changes it."""
        stored = (self.w.store.schedules.get(self.sid) or {}).get("rollback") or self.given
        args = {"tenant_id": "tenant-c1", "country": "SA", "to_version": "0.2.0", "expected_version": "0.3.0",
                "schedule_ref": self.sid, "approval": {k: stored.get(k, self.given[k]) for k in FIELDS}, "actor": SVC, **change}
        return self.r.reg.rollback(rid, **args)

    def everything(self):
        st = self.r.store
        return copy.deepcopy([st.pins, st.rows, st.requests, st.uses, st.schedule_moves, self.r.audit.entries,
                              self.w.store.schedules, self.w.store.requests, self.w.audit.entries, self.w.stepups.used])

    def pin(self):
        return self.r.store.get_pin("tenant-c1", "SA")["version"]

    def forward_again(self):
        self.r.store.seed_pin("tenant-c1", "SA", "sa", "0.3.0", D3, PID["0.3.0"])


@pytest.fixture
def c():
    return Case()


def test_the_right_approval_moves_the_pin_and_the_audit_names_schedule_approver_and_actor(c):
    out = c.back()
    assert out["status"] == "moved" and c.pin() == "0.2.0"
    e = c.r.audit.entries[out["auditId"]]
    assert e["scheduleRef"] == c.sid and e["approval"] == c.given and e["approval"]["approvedBy"] == FDR
    assert e["actor"]["subject"] == SVC["subject"] and (e["fromVersion"], e["toVersion"]) == ("0.3.0", "0.2.0")


def _change(c, **change):
    """Change the stored approval and its digest with it, as someone with write access to the store could."""
    a = c.s["rollback"]
    a.update(change)
    a["statementDigest"] = action_statement("rollback", c.sid, a["requestId"], reasonRef=a["reasonRef"],
                                            approvalRef=a["ref"])


def _other_step_up(c):
    c.w.stepups.add("stepup:other", FDR, stamp(T0))  # the founder's own, never spent on this roll-back
    c.s["rollback"]["stepUpRef"] = "stepup:other"


def _on_other_schedule(c):
    c.w.store.schedules["upgrade:other"] = {**copy.deepcopy(c.s), "id": "upgrade:other"}
    return {"schedule_ref": "upgrade:other"}


STORED = {
    "no approval stored": (lambda c: c.s.update(rollback=None), "approval_missing"),
    "a part of it missing": (lambda c: c.s["rollback"].pop("reasonRef") and None, "approval_missing"),
    "reason changed": (lambda c: _change(c, reasonRef="reason:new"), "approval_not_bound"),
    "approval ref changed": (lambda c: _change(c, ref="approval:new"), "approval_not_bound"),
    "request changed": (lambda c: _change(c, requestId="req:new"), "approval_not_bound"),
    "approver swapped for the other founder": (lambda c: _change(c, approvedBy=FDR2), "approval_not_bound"),
    "step-up never spent on it": (_other_step_up, "approval_not_bound"),
    "approver is the scheduler": (lambda c: c.s["rollback"].update(approvedBy=SVC["subject"]), "approval_invalid"),
    "approver is no longer a founder": (lambda c: c.w.trusted.founders.pop(FDR) and None, "approval_invalid"),
}
CALL = {
    "schedule not found": (lambda c: {"schedule_ref": "upgrade:none"}, "approval_missing"),
    "copied to another schedule": (_on_other_schedule, "approval_not_bound"),
    "call names another approval": (lambda c: {"approval": {**c.given, "ref": "approval:x"}}, "approval_not_bound"),
    "another tenant": (lambda c: {"tenant_id": "tenant-g1"}, "approval_not_bound"),
    "another market": (lambda c: {"country": "AE"}, "approval_not_bound"),
    "another from-version": (lambda c: {"expected_version": "0.4.0"}, "approval_not_bound"),
    "another to-version": (lambda c: {"to_version": "0.1.0"}, "approval_not_bound"),
    "another pack content": (lambda c: c.s.update(contentDigest="sha256:" + "44" * 32), "approval_not_bound"),
    "tenant this schedule did not move": (lambda c: c.s["moves"]["tenant-c1"].update(status="failed"),
                                          "approval_not_bound"),
    "roll-back already ended": (lambda c: c.s.update(state="rolled_back"), "approval_used"),
    "tenant already rolled back": (lambda c: c.s["moves"]["tenant-c1"].update(status="rolled_back"), "approval_used"),
}


@pytest.mark.parametrize("name", [*STORED, *CALL])
def test_the_registry_refuses_any_other_approval_and_writes_nothing(c, name):
    change, code = {**STORED, **CALL}[name]
    call = change(c) or {}
    before = c.everything()
    assert c.back(**call) == {"status": "refused", "code": code, "permanent": True}  # the rule, no inside detail
    assert c.everything() == before and c.pin() == "0.3.0"


@pytest.mark.parametrize("name", STORED)
def test_a_roll_back_step_without_a_valid_approval_touches_no_tenant(c, name):
    """Also when the earlier version was withdrawn: such a tenant would else end `rollback_blocked` with no approval."""
    STORED[name][0](c)
    c.r.index.put(idx(4, withdrawn=("0.2.0",)))
    before = c.everything()
    assert refused(c.w.advance, c.sid) == "PU-013"
    assert c.everything() == before
    assert CODES["PU-013"] == "the roll-back has no valid founder approval for this schedule"


def test_a_hold_placed_after_the_step_began_stops_the_move_and_a_release_lets_it_run(c):
    c.s.update(state="held", heldFrom="rolling_back")
    before = c.everything()
    assert c.back() == {"status": "refused", "code": "rollback_held", "permanent": False}
    assert c.everything() == before
    c.s.update(state="rolling_back", heldFrom=None)
    assert c.back()["status"] == "moved"


def test_an_unreadable_schedule_or_step_up_refuses_and_can_be_tried_again(c):
    c.w.stepups.boom = True
    before = c.everything()
    assert c.back() == {"status": "refused", "code": "registry_unavailable", "permanent": False}
    assert refused(c.w.advance, c.sid) == "PU-031"
    assert c.everything() == before
    c.w.stepups.boom = False
    assert c.back()["status"] == "moved"


def test_the_age_of_the_step_up_is_not_judged_at_the_move(c):
    c.w.at(200)  # Q-792: judged once, when it was spent
    assert c.w.advance(c.sid)["schedule"]["state"] == "rolled_back" and c.pin() == "0.2.0"


def test_an_approval_works_once_per_tenant(c):
    out = c.back("req:back-1")
    assert c.back("req:back-1") == out  # the same request again is answered, not run
    c.forward_again()  # the schedule's own record still says `moved`: only the registry knows the approval was used
    before = c.everything()
    assert c.back("req:back-2") == {"status": "refused", "code": "approval_used", "permanent": True}
    assert c.everything() == before and c.pin() == "0.3.0"


def test_two_workers_move_the_pin_once(c):
    c.r.store.on_commit = lambda: c.back("req:worker-b")  # b lands between a's checks and a's write
    commits = c.r.store.commits
    assert c.back("req:worker-a")["code"] == "pin_changed"
    assert c.r.store.commits == commits + 1 and c.pin() == "0.2.0" and len(c.r.store.uses) == 1
    assert c.r.store.get_request("req:worker-a") is None


def test_a_crash_after_the_move_and_before_the_schedule_is_saved_neither_repeats_nor_loses_it(c):
    real, puts = c.w.store.put_schedule, []

    def crash_on_the_second_put(*a):
        puts.append(1)
        if len(puts) == 2:  # the first saves the tenant's intent, the second the step's result
            raise OSError("worker died")
        return real(*a)

    c.w.store.put_schedule = crash_on_the_second_put
    assert refused(c.w.advance, c.sid) == "PU-031"
    assert c.pin() == "0.2.0" and c.w.store.schedules[c.sid]["moves"]["tenant-c1"]["status"] == "moved"
    commits = c.r.store.commits
    s = c.w.advance(c.sid)["schedule"]
    assert s["state"] == "rolled_back" and c.r.store.commits == commits


def test_a_write_that_fails_does_not_use_the_approval(c):
    c.r.store.fail_commit = True
    with pytest.raises(OSError):
        c.back()
    assert c.r.store.uses == set() and c.pin() == "0.3.0"
    c.r.store.fail_commit = False
    assert c.back()["status"] == "moved" and len(c.r.store.uses) == 1


def test_a_founder_who_runs_the_step_needs_the_stored_approval_too(c):
    c.s["rollback"] = None
    assert c.back(actor=FOUNDER)["code"] == "approval_missing" and c.pin() == "0.3.0"


# --- the registry's own record of what the schedule moved (security review of PR #930, M1) ------------------------

def _with_0_4_0():
    newer = idx(4)
    newer["published"].append({"version": "0.4.0", "contentDigest": D4, "publishId": PID4})
    return newer


def _add_tenant(c):
    """tenant-g1 is on the target, but not through this schedule; the stored schedule now says that it was."""
    c.r.store.seed_pin("tenant-g1", "SA", "sa", "0.3.0", D3, PID["0.3.0"])
    c.s["moves"]["tenant-g1"] = {**copy.deepcopy(c.s["moves"]["tenant-c1"]), "status": "moved"}
    return "tenant-g1", "SA"


def _revive(c):
    c.w.advance(c.sid)
    c.s = c.w.store.schedules[c.sid]
    assert c.s["state"] == "rolled_back"
    c.s["state"] = "rolling_back"
    return _add_tenant(c)


def _relabel_market(c):
    """The same tenant also has a pin in another market; the stored schedule now names that market."""
    c.r.index.put({**idx(3), "countryCode": "AE"})
    c.r.reg.raise_floor("req:floor-ae", country="AE", min_index_seq=3, actor=FOUNDER)
    c.r.reg.set_row("req:row-ae", tenant_id="tenant-c1", country="AE", site_class="production", cohort="general", actor=SVC)
    c.r.store.seed_pin("tenant-c1", "AE", "ae", "0.3.0", D3, PID["0.3.0"])
    c.s["countryCode"] = "AE"
    return "tenant-c1", "AE"


def _earlier_from_version(c):
    c.s["moves"]["tenant-c1"]["fromVersion"] = "0.1.0"
    return "tenant-c1", "SA"


def _newer_target(c):
    """Another schedule has moved the tenant on to 0.4.0; the stored schedule now names that version as its target."""
    c.r.index.put(_with_0_4_0())
    c.r.store.seed_pin("tenant-c1", "SA", "sa", "0.4.0", D4, PID4)
    c.s.update(targetVersion="0.4.0", contentDigest=D4)
    return "tenant-c1", "SA"


@pytest.mark.parametrize("edit", [_add_tenant, _revive, _relabel_market, _earlier_from_version, _newer_target])
def test_a_schedule_changed_after_the_approval_moves_no_pin_the_registry_did_not_move_for_it(c, edit):
    tenant, country = edit(c)
    pin = c.r.store.get_pin(tenant, country)
    s = c.w.advance(c.sid)["schedule"]
    assert c.r.store.get_pin(tenant, country) == pin
    assert (s["state"], s["holdReason"]) == ("held", "rollback_failed")
    assert (s["moves"][tenant]["status"], s["moves"][tenant]["refusalCode"]) == ("rollback_failed", "approval_not_bound")


def test_a_move_made_by_another_schedule_is_not_rolled_back(c):
    """The other schedule's own roll-back is approved; it never moved tenant-c1, the first schedule did."""
    c.s["state"] = "completed"
    other = c.w.create(cohorts=c.w.cohorts(canary=(100, 130), general=(202, 226)))["schedule"]["id"]
    c.w.rollback(other)
    s = c.w.store.schedules[other]
    s["moves"]["tenant-c1"] = copy.deepcopy(c.s["moves"]["tenant-c1"])
    out = c.back(schedule_ref=other, approval={k: s["rollback"][k] for k in FIELDS})
    assert out == {"status": "refused", "code": "approval_not_bound", "permanent": True} and c.pin() == "0.3.0"


def test_a_tenant_someone_else_moved_to_the_target_holds_until_it_leaves_the_target():
    w, r = _shared()
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    w.store.on_put = lambda: r.up("req:other-1", actor=FOUNDER)  # lands between the scheduler's pin read and its move
    m = w.advance(sid)["schedule"]["moves"]["tenant-c1"]
    assert (m["status"], m["confirmed"]) == ("moved", False)
    w.rollback(sid)
    for again in (False, True):  # a release alone does not help
        if again:
            w.release(sid)
        s = w.advance(sid)["schedule"]
        assert (s["state"], s["holdReason"]) == ("held", "rollback_failed")
        assert s["moves"]["tenant-c1"]["refusalCode"] == "approval_not_bound"
        assert r.store.get_pin("tenant-c1", "SA")["version"] == "0.3.0"
    # the way out (README): the tenant leaves the target by its own approved move, here to a newer version
    r.index.put(_with_0_4_0())
    assert r.reg.check_upgrade("req:fix-1", tenant_id="tenant-c1", country="SA", target_version="0.4.0",
                               content_digest=D4, publish_id=PID4, schedule_ref=SCHED, actor=FOUNDER,
                               approval=BOUNDARY, expected_version="0.3.0")["status"] == "moved"
    w.release(sid)
    s = w.advance(sid)["schedule"]
    assert (s["state"], s["moves"]["tenant-c1"]["status"]) == ("rolled_back", "rollback_superseded")
    assert r.store.get_pin("tenant-c1", "SA")["version"] == "0.4.0"


def test_the_record_is_written_with_the_pin_or_not_at_all():
    w, r = _wired()
    r.store.fail_commit = True
    with pytest.raises(OSError):
        r.up("req:up-1")
    assert r.store.schedule_moves == {}
    r.store.fail_commit, r.store.lose_answer = False, True  # the write lands, its answer is lost
    assert r.up("req:up-1")["status"] == "moved"
    assert list(r.store.schedule_moves.values()) == [{"fromVersion": "0.2.0", "toVersion": "0.3.0",
                                                      "contentDigest": D3, "pinSeq": 2, "fromSeq": 1}]
    assert r.up("req:up-2", expected="0.3.0")["status"] == "current" and len(r.store.schedule_moves) == 1


def test_a_forward_move_whose_answer_was_lost_is_still_rolled_back():
    w, r = _shared()
    sid, real = w.create()["schedule"]["id"], r.reg.check_upgrade

    def lost(*a, **k):
        real(*a, **k)
        raise TimeoutError("lost answer")

    w.at(1.5)
    r.reg.check_upgrade = lost
    assert w.advance(sid)["schedule"]["moves"]["tenant-c1"]["status"] == "unknown"
    w.rollback(sid)
    assert w.advance(sid)["schedule"]["state"] == "rolled_back"
    assert r.store.get_pin("tenant-c1", "SA")["version"] == "0.2.0"


def test_an_unreadable_record_refuses_and_can_be_tried_again(c):
    real = c.r.store.schedule_move
    c.r.store.schedule_move = lambda key: 1 / 0
    before = c.everything()
    assert c.back() == {"status": "refused", "code": "registry_unavailable", "permanent": False}
    assert c.everything() == before
    c.r.store.schedule_move = real
    assert c.back()["status"] == "moved"


# --- the approval is checked again after the audit entry, just before the pin write (review L1) --------------------

LATE = {
    "a hold is placed": (lambda c: c.s.update(state="held", heldFrom="rolling_back"),
                         lambda c: c.s.update(state="rolling_back", heldFrom=None), "rollback_held"),
    "the approver stops being a founder": (lambda c: c.w.trusted.founders.pop(FDR),
                                           lambda c: c.w.trusted.founders.update({FDR: "EldonsLogic"}), "approval_invalid"),
    "the step-up service goes down": (lambda c: setattr(c.w.stepups, "boom", True),
                                      lambda c: setattr(c.w.stepups, "boom", False), "registry_unavailable"),
}


@pytest.mark.parametrize("name", LATE)
def test_what_changes_during_the_audit_write_still_stops_the_move(c, name):
    change, undo, code = LATE[name]
    st, real = c.r.store, c.r.audit.write
    before = copy.deepcopy([st.pins, st.rows, st.requests, st.uses])

    def slow(audit_id, entry):
        real(audit_id, entry)
        if entry["phase"] == "intent":
            change(c)

    c.r.audit.write = slow
    assert c.back("req:back-1", actor=SVC)["code"] == code
    assert [st.pins, st.rows, st.requests, st.uses] == before
    phases = [e["phase"] for e in c.r.audit.entries.values() if e.get("requestId") == "req:back-1"]
    assert phases == ["intent", "aborted"]
    c.r.audit.write = real
    undo(c)
    assert c.back("req:back-1")["status"] == "moved" and c.pin() == "0.2.0"  # the same request, tried again


def test_a_pin_moved_after_an_aborted_try_has_an_audit_id_with_no_aborted_entry(c):
    """The hold is saved during the audit write, so the step is not: after the release, `advance` sends the same
    mover request id again, also within the same second, and the move gets an audit id of its own."""
    real = c.r.audit.write

    def slow(audit_id, entry):
        real(audit_id, entry)
        if entry["phase"] == "intent":
            c.w.hold(c.sid)

    c.r.audit.write = slow
    refused(c.w.advance, c.sid)
    c.r.audit.write = real
    assert c.pin() == "0.3.0"
    c.w.release(c.sid)
    assert c.w.advance(c.sid)["schedule"]["state"] == "rolled_back" and c.pin() == "0.2.0"
    moved = c.r.store.get_pin("tenant-c1", "SA")["auditId"]
    aborted = [e for e in c.r.audit.entries.values() if e.get("phase") == "aborted"]
    assert len(aborted) == 1 and c.r.audit.entries[moved]["phase"] == "intent"
    assert aborted[0]["requestId"] == c.r.audit.entries[moved]["requestId"]  # the same request, sent again
    assert moved.replace("audit:pin-", "audit:pin-abort-") not in c.r.audit.entries


def test_an_overlapping_step_in_the_same_second_does_not_share_the_audit_id_of_a_stopped_try(c):
    """Step a writes its intent, then the sign-in service fails once. Step b starts before a has ended, sends the
    same mover request at the same clock value and moves the pin."""
    real, b, now = c.r.audit.write, [], c.w.now

    def overlap(audit_id, entry):
        real(audit_id, entry)
        if entry["phase"] == "intent" and not b:
            c.w.stepups.boom = True
        elif entry["phase"] == "aborted":
            c.w.stepups.boom = False
            b.append("runs")
            b.append(c.w.advance(c.sid))

    c.r.audit.write = overlap
    refused(c.w.advance, c.sid)  # a's own save loses to b's
    assert b[1]["schedule"]["state"] == "rolled_back" and c.pin() == "0.2.0" and c.w.now == now
    moved = c.r.store.get_pin("tenant-c1", "SA")["auditId"]
    aborted = [e for e in c.r.audit.entries.values() if e.get("phase") == "aborted"]
    assert len(aborted) == 1 and aborted[0]["requestId"] == c.r.audit.entries[moved]["requestId"]
    assert moved.replace("audit:pin-", "audit:pin-abort-") not in c.r.audit.entries


def test_a_retry_that_wins_during_the_audit_write_is_answered_not_refused(c):
    """Two workers with one request id: b ends the whole roll-back while a writes its audit entry."""
    real, won, commits = c.r.audit.write, [], c.r.store.commits

    def slow(audit_id, entry):
        real(audit_id, entry)
        if not won:
            won.append("b runs")
            won.append(c.back("req:back-1"))
            c.s.update(state="rolled_back")

    c.r.audit.write = slow
    assert c.back("req:back-1") == won[1] and won[1]["status"] == "moved"
    assert c.r.store.commits == commits + 1 and c.pin() == "0.2.0"


def test_a_retry_after_a_lost_save_does_not_end_the_roll_back_when_the_company_is_forward_again(c):
    """The pin moved back, the step's result was not saved, and the company was moved to the bad version again."""
    real, puts = c.w.store.put_schedule, []

    def lose_the_second_put(*a):
        puts.append(1)
        if len(puts) == 2:  # the first saves the tenant's intent, the second the step's result
            raise OSError("worker died")
        return real(*a)

    c.w.store.put_schedule = lose_the_second_put
    assert refused(c.w.advance, c.sid) == "PU-031"
    assert c.pin() == "0.2.0"
    c.forward_again()
    s = c.w.advance(c.sid)["schedule"]
    assert (s["state"], s["holdReason"], c.pin()) == ("held", "rollback_failed", "0.3.0")
    assert s["moves"]["tenant-c1"]["refusalCode"] == "approval_used"


# --- one use per schedule and company -----------------------------------------------------------------------------

def test_one_roll_back_moves_every_company_of_the_schedule():
    w, r = _shared()
    r.reg.set_row("req:row-tenant-c2", tenant_id="tenant-c2", country="SA", site_class="production",
                  cohort="canary", schedule_ref=SCHED, actor=SVC)
    r.store.seed_pin("tenant-c2", "SA", "sa", "0.2.0", r.store.get_pin("tenant-c1", "SA")["contentDigest"],
                     PID["0.2.0"])
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    w.advance(sid)
    w.rollback(sid)
    s = w.advance(sid)["schedule"]
    assert s["state"] == "rolled_back"
    for t in ("tenant-c1", "tenant-c2"):
        assert (s["moves"][t]["status"], r.store.get_pin(t, "SA")["version"]) == ("rolled_back", "0.2.0")


def test_a_later_schedule_can_roll_the_same_company_back_again(c):
    assert c.w.advance(c.sid)["schedule"]["state"] == "rolled_back"
    later = c.w.create(cohorts=c.w.cohorts(canary=(100, 130), general=(202, 226)))["schedule"]["id"]
    c.w.at(101)
    c.w.advance(later)
    assert c.pin() == "0.3.0"
    c.w.rollback(later)
    assert c.w.advance(later)["schedule"]["state"] == "rolled_back" and c.pin() == "0.2.0"


# --- where a refused roll-back leaves the market (review M2, L2: the README's known limits) -------------------------

def test_a_removed_approver_leaves_the_roll_back_open_and_the_market_blocked(c):
    c.w.trusted.founders.pop(FDR)
    assert refused(c.w.advance, c.sid) == "PU-013"
    assert c.w.store.schedules[c.sid]["state"] == "rolling_back"
    later = c.w.cohorts(canary=(100, 130), general=(202, 226))
    assert refused(c.w.create, cohorts=later, actor=staff(FDR2)) == "PU-023"
    assert refused(c.w.rollback, c.sid, actor=staff(FDR2)) == "PU-020"


def test_a_tenant_forward_again_after_its_roll_back_holds_at_every_release(c):
    assert c.back()["status"] == "moved"  # the schedule was not saved: its record still says `moved`
    c.forward_again()
    for _ in range(2):
        s = c.w.advance(c.sid)["schedule"]
        assert (s["state"], s["holdReason"], c.pin()) == ("held", "rollback_failed", "0.3.0")
        assert s["moves"]["tenant-c1"]["refusalCode"] == "approval_used"
        c.w.release(c.sid)
