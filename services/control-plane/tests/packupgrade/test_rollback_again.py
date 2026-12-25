"""CMP-047, Q-947: another founder approves the rest of a running roll-back when the founder who approved it is no
longer one. Real scheduler and registry, fake stores. All data is fictional."""
import copy

import pytest

from packupgrade import CODES
from pu_support import ACC, D2, FDR, FDR2, OTHER, SVC as SERVICE, refused, staff
from test_pinregistry import FOUNDER, PID, SCHED, SVC, _wired
from test_rollback_approval import STORED, Case

LEFT = "approver is no longer a founder"


class Again(Case):
    """tenant-c1 and tenant-c2 were moved by the schedule; its roll-back runs, one company in each step."""

    def __init__(self):
        self.w, self.r = _wired()
        assert self.r.reg.set_row("req:row-c2", tenant_id="tenant-c2", country="SA", site_class="production",
                                  cohort="canary", schedule_ref=SCHED, actor=FOUNDER)["status"] == "written"
        self.r.store.seed_pin("tenant-c2", "SA", "sa", "0.2.0", D2, PID["0.2.0"])
        self.sid = self.w.create()["schedule"]["id"]
        self.w.at(1.5)
        self.w.advance(self.sid)
        self.w.rollback(self.sid)
        self.w.sched.batch = 1

    @property
    def s(self):
        return self.w.store.schedules[self.sid]  # the stored record itself: tests change it in place

    def leave(self):
        self.w.trusted.founders.pop(FDR)

    def again(self, actor=None, step_up=None, reason="reason:founder-left", approval="approval:rollback-02", rid=None):
        actor = actor or staff(FDR2)
        return self.w.sched.approve_rollback_again(
            rid or self.w.rid("again"), self.sid, actor=actor, reason_ref=reason, approval_ref=approval,
            step_up=self.w.bind(step_up or self.w.step_up(), actor.subject))

    def approver(self, tenant):
        pin = self.r.store.get_pin(tenant, "SA")
        return pin["version"], pin["approval"].get("approvedBy")


@pytest.fixture
def c():
    return Again()


def unchanged(c, call, code):
    before = c.everything()
    assert refused(call) == code
    assert c.everything() == before


def test_the_other_founder_approves_the_rest_and_the_market_is_free(c):
    c.w.advance(c.sid)
    assert c.approver("tenant-c1") == ("0.2.0", FDR)
    c.leave()
    assert refused(c.w.advance, c.sid) == "PU-013"
    assert c.again()["schedule"]["state"] == "rolling_back"
    s = c.w.advance(c.sid)["schedule"]
    assert s["state"] == "rolled_back" and c.w.store.open_schedule("SA") is None
    assert (c.approver("tenant-c1"), c.approver("tenant-c2")) == (("0.2.0", FDR), ("0.2.0", FDR2))


def test_the_new_approval_and_its_audit_entry_say_who_why_and_what_they_replace(c):
    c.leave()
    su = c.w.step_up()
    out = c.again(rid="req:again-1", step_up=su)
    a, e = c.s["rollback"], c.w.audit.entries[out["auditId"]]
    assert (a["kind"], a["ref"], a["approvedBy"], a["reasonRef"], a["requestId"]) == (
        "founder_rollback", "approval:rollback-02", FDR2, "reason:founder-left", "req:again-1")
    assert c.w.stepups.spent_on(a["stepUpRef"], FDR2) == a["statementDigest"]
    assert (e["action"], e["actor"]["subject"], e["reasonRef"], e["approvalRef"], e["replaces"]) == (
        "country_pack.upgrade.rollback_again", FDR2, "reason:founder-left", "approval:rollback-02",
        {"approvalRef": "approval:rollback-01", "approvedBy": FDR})
    assert c.again(rid="req:again-1", step_up=su) == {**out, "replayed": True}


@pytest.mark.parametrize("who", [FDR, FDR2])
def test_an_approval_that_still_counts_is_never_replaced(c, who):
    unchanged(c, lambda: c.again(staff(who)), "PU-020")


@pytest.mark.parametrize("actor", [staff(FDR), staff(ACC), staff(OTHER), SERVICE])
def test_only_a_founder_of_today_approves_again(c, actor):
    c.leave()
    unchanged(c, lambda: c.again(actor), "PU-011")


@pytest.mark.parametrize("change, code", [
    (lambda c: {"reason": None}, "PU-001"), (lambda c: {"approval": ""}, "PU-001"),
    (lambda c: {"step_up": c.w.step_up(age=301)}, "PU-012"),
    (lambda c: {"step_up": c.w.step_up(subject=FDR)}, "PU-012")])
def test_it_takes_a_reason_and_a_fresh_sign_in_of_that_founder(c, change, code):
    c.leave()
    call = change(c)
    unchanged(c, lambda: c.again(**call), code)


def test_one_sign_in_approves_one_schedule_only(c):
    c.leave()
    su = c.w.bind(c.w.step_up(), FDR2)
    assert c.w.stepups.consume(su["ref"], FDR2, "sha256:" + "11" * 32)  # spent on something else
    unchanged(c, lambda: c.again(step_up=su), "PU-012")


@pytest.mark.parametrize("state, held_from", [("scheduled", None), ("held", "scheduled"), ("completed", None),
                                              ("rolled_back", None), ("rollback_blocked", None)])
def test_it_never_starts_or_reopens_a_roll_back(c, state, held_from):
    c.leave()
    c.s.update(state=state, heldFrom=held_from)
    unchanged(c, c.again, "PU-020")


@pytest.mark.parametrize("name", [n for n in STORED if n != LEFT])
def test_a_missing_or_changed_approval_is_not_repaired(c, name):
    """Both founders allowed this for a founder who left, not for a record that somebody changed."""
    STORED[name][0](c)
    c.leave()
    unchanged(c, c.again, "PU-013")
    assert CODES["PU-013"] == "the roll-back has no valid founder approval for this schedule"


def test_a_hold_stays_until_a_founder_releases_it(c):
    c.w.hold(c.sid, actor=staff(ACC))
    c.leave()
    s = c.again()["schedule"]
    assert (s["state"], s["heldFrom"], s["holdReason"]) == ("held", "rolling_back", "staff")
    assert refused(c.w.advance, c.sid) == "PU-020"
    c.w.release(c.sid, actor=staff(FDR2))
    c.w.advance(c.sid)
    assert c.approver("tenant-c1") == ("0.2.0", FDR2)


@pytest.mark.parametrize("landed", [True, False])
def test_a_call_under_the_old_approval_whose_answer_was_lost_is_settled(c, landed):
    real, sent = c.r.reg.rollback, []

    def lost(*a, **k):
        sent.append((a, k))
        if landed:
            real(*a, **k)
        raise TimeoutError("no answer")

    c.r.reg.rollback = lost
    assert c.w.advance(c.sid)["schedule"]["moves"]["tenant-c1"]["status"] == "rollback_unknown"
    c.r.reg.rollback = real
    c.leave()
    c.again()
    c.w.release(c.sid, actor=staff(FDR2))
    if not landed:  # the old call arrives after the new approval, before the next step
        late = real(*sent[0][0], **sent[0][1])
        assert (late["status"], late["code"], c.pin()) == ("refused", "approval_invalid", "0.3.0")
    c.w.advance(c.sid)
    s = c.w.advance(c.sid)["schedule"]
    assert (s["state"], s["moves"]["tenant-c1"]["status"]) == ("rolled_back", "rolled_back")
    assert c.approver("tenant-c1") == ("0.2.0", FDR if landed else FDR2)


def test_a_move_that_landed_before_the_step_was_saved_is_settled_too(c):
    c.w.store.fail_request_puts = True
    assert refused(c.w.advance, c.sid) == "PU-031"
    c.w.store.fail_request_puts = False
    assert c.approver("tenant-c1") == ("0.2.0", FDR) and c.s["moves"]["tenant-c1"]["status"] == "moved"
    c.leave()
    c.again()
    c.w.advance(c.sid)
    assert c.w.advance(c.sid)["schedule"]["state"] == "rolled_back"


def test_without_its_audit_entry_nothing_is_replaced(c):
    c.leave()
    before = copy.deepcopy(c.s)
    c.w.audit.fail = True
    assert refused(c.again) == "PU-030" and c.s == before


def test_a_step_that_ran_meanwhile_wins(c):
    c.leave()

    def other():
        c.s["seq"] += 1

    c.w.store.on_put = other
    assert refused(c.again) == "PU-031" and c.s["rollback"]["approvedBy"] == FDR
