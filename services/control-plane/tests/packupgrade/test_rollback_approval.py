"""CMP-047: a scheduled roll-back moves a pin only with the founder approval stored for that schedule, read again at
the moment of the move (ADR-0093 section 6, Q-655, Q-792). Real scheduler and registry, fake stores. Fictional data."""
import copy

import pytest

from packupgrade import CODES, action_statement
from pu_support import FDR, FDR2, T0, refused, stamp
from test_pinregistry import D3, FOUNDER, PID, SVC, _wired, idx

FIELDS = ("kind", "ref", "approvedBy", "stepUpRef", "reasonRef")


class Case:
    """tenant-c1 was moved from 0.2.0 to 0.3.0 by the schedule, and a founder approved the schedule's roll-back."""

    def __init__(self):
        self.w, self.r = _wired()
        self.r.reg.schedules, self.r.reg.stepups = self.w.store, self.w.stepups
        self.r.reg.trusted = self.w.trusted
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
        return copy.deepcopy([st.pins, st.rows, st.requests, st.uses, self.r.audit.entries, self.w.store.schedules,
                              self.w.store.requests, self.w.audit.entries, self.w.stepups.used])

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
