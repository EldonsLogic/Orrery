"""CMP-047, Q-948: one company goes back to an older version without a schedule, on a founder's fresh approval for
exactly that company, market and both versions, which counts once. Real registry, fake stores. All data is fictional."""
import json

import pytest

from packupgrade.approval import emergency_statement
from packupgrade.emergency import EmergencyRollback
from packupgrade.fakes import FakeRepoPacks
from packupgrade.firstpins import FirstPins
from pu_support import ACC, D3, FDR, FDR2, HOUR, OTHER, T0, pack, staff, stamp
from test_first_pins import schema_errors
from test_live_checks import nothing_written, world
from test_pinregistry import FOUNDER, PID, SCHED, SVC, Reg, _wired, idx, refused

CALL = {"tenant_id": "tenant-c1", "country": "SA", "from_version": "0.3.0", "to_version": "0.2.0",
        "reason_ref": "reason:em-01", "approval_ref": "appr:em-01", "request_id": "req:em-1"}


class Emergency(Reg):
    """tenant-c1 is on 0.3.0 and has a problem there."""

    def __init__(self):
        super().__init__()
        self.store.seed_pin("tenant-c1", "SA", "sa", "0.3.0", D3, PID["0.3.0"])
        self.sign()

    def sign(self, ref="stepup:em-1", subject=FDR, age=10, statement=None):
        self.reg.stepups.add(ref, subject, stamp(self.reg.clock() - age), statement)

    def go(self, rid="req:em-1", tenant="tenant-c1", country="SA", to="0.2.0", expected="0.3.0", step_up="stepup:em-1",
           reason="reason:em-01", approval="appr:em-01", actor=FOUNDER):
        return EmergencyRollback(self.reg).roll_back(
            rid, tenant_id=tenant, country=country, to_version=to, expected_version=expected, step_up_ref=step_up,
            reason_ref=reason, approval_ref=approval, actor=actor)

    def schedule(self, state, target="0.3.0", **more):
        self.reg.schedules.schedules[SCHED] = {"id": SCHED, "countryCode": "SA", "targetVersion": target, "state": state,
                                               "contentDigest": D3, "createdAt": stamp(T0), "moves": {}, **more}


@pytest.fixture
def r():
    return Emergency()


def signed_again(index):
    """The older version was published again under a new publish id."""
    index["published"][1]["publishId"] = PID["0.3.0"][:-1] + "E"
    return index


def version(r, tenant="tenant-c1"):
    return r.store.get_pin(tenant, "SA")["version"]


def stopped(r, out, code, permanent):
    """Refused before the founder's approval was spent."""
    refused(out, code, permanent)
    assert r.reg.stepups.used == {}


def test_a_founder_takes_one_company_back_without_a_schedule(r):
    out = r.go()
    assert (out["status"], out["fromVersion"], out["toVersion"], version(r)) == ("moved", "0.3.0", "0.2.0", "0.2.0")
    pin, entry = r.store.get_pin("tenant-c1", "SA"), r.audit.entries[out["auditId"]]
    assert pin["changeKind"] == "rollback" and pin["approval"] == {
        "kind": "founder_rollback", "ref": "appr:em-01", "approvedBy": FDR, "stepUpRef": "stepup:em-1",
        "reasonRef": "reason:em-01"}
    assert (entry["action"], entry["actor"]["subject"], entry["approval"], entry["scheduleRef"]) == (
        "country_pack.pin.rollback", FDR, pin["approval"], None)
    assert r.reg.stepups.spent_on("stepup:em-1", FDR) == emergency_statement(**CALL)
    assert r.store.events[-1]["data"]["change_kind"] == "rollback" and FDR not in json.dumps(r.store.events)
    assert schema_errors(r, "tenant-c1") == [] and version(r, "tenant-g1") == "0.2.0"


@pytest.mark.parametrize("change, code", [
    ({"actor": SVC}, "actor_not_allowed"), ({"actor": {**FOUNDER, "subject": OTHER}}, "actor_not_allowed"),
    ({"actor": {**FOUNDER, "subject": ACC}}, "actor_not_allowed"), ({"reason": None}, "input_invalid"),
    ({"reason": ""}, "input_invalid"), ({"approval": None}, "input_invalid"), ({"step_up": None}, "input_invalid"),
    ({"to": "0.3.0"}, "input_invalid"), ({"to": "0.4.0"}, "input_invalid"), ({"country": "XX"}, "input_invalid"),
    ({"expected": None}, "input_invalid")])
def test_it_takes_a_founder_a_reason_and_an_older_version(r, change, code):
    before = world(r)
    stopped(r, r.go(**change), code, True)
    nothing_written(r, before)


@pytest.mark.parametrize("sign", [{"age": 301}, {"age": -1}, {"subject": FDR2}, {"ref": "stepup:unknown"}])
def test_the_sign_in_is_fresh_and_the_founders_own(r, sign):
    r.reg.stepups.refs.clear()
    r.sign(**sign)
    before = world(r)
    stopped(r, r.go(), "step_up_invalid", True)
    nothing_written(r, before)


@pytest.mark.parametrize("verified", ["", "yesterday", 5, "2030-13-45T99:00:00Z"])
def test_a_sign_in_without_a_clear_time_is_not_fresh(r, verified):
    r.reg.stepups.refs["stepup:em-1"] = (FDR, verified)
    stopped(r, r.go(), "step_up_invalid", True)


def test_without_an_answer_of_the_identity_service_nothing_moves(r):
    r.reg.stepups.boom = True
    stopped(r, r.go(), "registry_unavailable", False)
    r.reg.stepups.boom = False
    assert r.go()["status"] == "moved"


@pytest.mark.parametrize("other", [{"tenant_id": "tenant-g1"}, {"country": "AE"}, {"from_version": "0.4.0"},
                                   {"to_version": "0.1.0"}, {"reason_ref": "reason:other"},
                                   {"approval_ref": "appr:other"}, {"request_id": "req:other"}])
def test_an_approval_for_anything_else_does_not_count(r, other):
    """The founder signed for another company, market, version, reason or request."""
    r.sign(statement=emergency_statement(**{**CALL, **other}))
    before = world(r)
    stopped(r, r.go(), "step_up_invalid", True)
    nothing_written(r, before)


def test_the_approval_counts_once(r):
    out = r.go()
    assert r.go() == out and r.store.commits == 1  # the same request again: the same answer
    r.store.seed_pin("tenant-c1", "SA", "sa", "0.3.0", D3, PID["0.3.0"])  # later the company moves forward again
    refused(r.go(), "approval_used", True)
    refused(r.go(rid="req:em-2"), "approval_used", True)  # a new request with the same sign-in
    assert version(r) == "0.3.0" and r.store.commits == 1
    r.sign("stepup:em-3")
    assert r.go(rid="req:em-3", step_up="stepup:em-3")["status"] == "moved"


def test_the_store_itself_remembers_the_use(r):
    r.go()
    r.store.requests.clear()
    r.store.seed_pin("tenant-c1", "SA", "sa", "0.3.0", D3, PID["0.3.0"])
    refused(r.go(), "approval_used", True)
    assert version(r) == "0.3.0"


def test_a_request_id_that_was_used_for_something_else_is_refused(r):
    r.go()
    refused(r.go(reason="reason:other"), "request_reused", True)


@pytest.mark.parametrize("change", [{"withdrawn": ("0.2.0",)}, {"floor": "0.3.0"}])
def test_only_a_version_that_is_still_allowed(r, change):
    r.index.put(idx(4, **change))
    stopped(r, r.go(), "target_not_allowed", True)


@pytest.mark.parametrize("policy, code", [({"migration": True}, "migration_required"),
                                          ({"low": "0.2.5"}, "outside_compatibility_range")])
def test_the_version_that_the_company_leaves_must_let_it_go_back(r, policy, code):
    r.store.pins[("tenant-c1", "SA")]["contentDigest"] = pack("0.3.0", note="other", **policy)
    stopped(r, r.go(), code, True)


def test_the_companys_own_settings_must_fit(r):
    r.settings.answers["tenant-c1"] = False
    stopped(r, r.go(), "overrides_not_allowed", False)


def test_a_company_that_is_elsewhere_stays_there(r):
    stopped(r, r.go(tenant="tenant-g1", expected="0.3.0", to="0.1.0"), "pin_changed", False)
    assert r.go(tenant="tenant-g1")["status"] == "current"
    stopped(r, r.go(tenant="tenant-g1", actor=SVC), "actor_not_allowed", True)  # a service gets no answer at all
    assert r.reg.stepups.used == {}  # nothing to do, so the approval is not spent


def test_a_draft_is_not_rolled_back(r):
    r.reg.set_row("req:row-s", tenant_id="tenant-s", country="SA", site_class="sandbox", cohort="general", actor=SVC)
    first = FirstPins(r.reg, repo_packs=FakeRepoPacks({"packId": "sa", "countryCode": "SA", "version": "0.3.0"}))
    first.repo_pin("req:repo-1", tenant_id="tenant-s", country="SA", version="0.3.0", actor=SVC,
                   approval={"kind": "repo_draft", "ref": "review:pr-0001"})
    stopped(r, r.go(tenant="tenant-s"), "pin_not_store", True)


# --- beside a schedule -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("state, more", [("scheduled", {}), ("scheduled", {"heldFrom": "rolling_back"}), ("held", {"heldFrom": "scheduled", "holdReason": "staff"}),
                                         ("held", {"heldFrom": "scheduled", "holdReason": "move_failed"})])
def test_not_while_a_schedule_still_moves_companies_to_that_version(r, state, more):
    """The schedule would count the company as tested, or move it forward again. Its own roll-back is the way."""
    r.schedule(state, **more)
    before = world(r)
    stopped(r, r.go(), "in_open_schedule", False)
    nothing_written(r, before)


def test_a_schedule_for_a_newer_version_is_no_obstacle(r):
    r.schedule("scheduled", target="0.4.0")
    assert r.go()["status"] == "moved"


def test_a_hold_that_a_person_put_on_the_roll_back_counts_here_too(r):
    r.schedule("held", heldFrom="rolling_back", holdReason="staff")
    stopped(r, r.go(), "rollback_held", False)
    r.schedule("rolling_back", heldFrom=None, holdReason=None)
    assert r.go()["status"] == "moved"


@pytest.mark.parametrize("damage", [lambda s: s.open_schedule, lambda s: s.get_schedule])
def test_an_unreadable_schedule_stops_it(r, damage):
    r.schedule("rolling_back")
    name = damage(r.reg.schedules).__name__
    setattr(r.reg.schedules, name, lambda *a: 1 / 0)
    stopped(r, r.go(), "registry_unavailable", False)


def test_it_ends_a_roll_back_that_is_held_because_someone_else_moved_the_company():
    """The case of the review of #930: the schedule may not touch a pin that is not its own, so its roll-back holds."""
    w, r = _wired()
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    w.advance(sid)
    r.store.seed_pin("tenant-c1", "SA", "sa", "0.3.0", D3, PID["0.3.0"])  # not the pin that the schedule wrote
    w.rollback(sid)
    assert w.advance(sid)["schedule"]["holdReason"] == "rollback_failed"
    su = w.step_up(subject=FDR2)
    out = EmergencyRollback(r.reg).roll_back(
        "req:em-1", tenant_id="tenant-c1", country="SA", to_version="0.2.0", expected_version="0.3.0",
        step_up_ref=su["ref"], reason_ref="reason:em-01", approval_ref="appr:em-01",
        actor={**FOUNDER, "subject": FDR2})
    assert out["status"] == "moved"
    w.release(sid)
    s = w.advance(sid)["schedule"]
    assert (s["state"], s["moves"]["tenant-c1"]["status"]) == ("rolled_back", "rolled_back")
    assert r.store.get_pin("tenant-c1", "SA")["approval"]["approvedBy"] == FDR2 and w.store.open_schedule("SA") is None


def test_a_later_roll_back_of_the_finished_schedule_finds_the_company_already_back():
    w, r = _wired()
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    w.advance(sid)
    w.store.schedules[sid]["state"] = "completed"
    su = w.step_up(subject=FDR)
    assert EmergencyRollback(r.reg).roll_back(
        "req:em-1", tenant_id="tenant-c1", country="SA", to_version="0.2.0", expected_version="0.3.0",
        step_up_ref=su["ref"], reason_ref="reason:em-01", approval_ref="appr:em-01", actor=FOUNDER)["status"] == "moved"
    w.rollback(sid, actor=staff(FDR2))
    assert w.advance(sid)["schedule"]["state"] == "rolled_back" and r.store.get_pin("tenant-c1", "SA")["pinSeq"] == 3


# --- just before the write -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("change, code, permanent", [
    (lambda r: r.reg.trusted.founders.pop(FDR), "actor_not_allowed", True),
    (lambda r: r.index.put(idx(4, withdrawn=("0.2.0",))), "target_not_allowed", True),
    (lambda r: r.index.put(signed_again(idx(4))), "target_not_allowed", True),
    (lambda r: r.schedule("scheduled"), "in_open_schedule", False)])
def test_what_changes_during_the_audit_write_still_stops_it(r, change, code, permanent):
    real = r.audit.write

    def slow(audit_id, entry):
        real(audit_id, entry)
        if entry["phase"] == "intent":
            change(r)

    r.audit.write = slow
    refused(r.go(), code, permanent)
    assert version(r) == "0.3.0" and r.store.commits == 0 and r.store.uses == set()
    assert [e["phase"] for e in r.audit.entries.values() if e.get("requestId") == "req:em-1"] == ["intent", "aborted"]


def test_another_change_of_the_company_wins_the_race(r):
    r.store.on_commit = lambda: r.store.rows[("tenant-c1", "SA")].update(rowSeq=9)
    refused(r.go(), "pin_changed", False)
    assert version(r) == "0.3.0" and r.store.uses == set()


def test_a_lost_answer_is_looked_up_and_an_unknown_one_raises(r):
    r.store.lose_answer = True
    assert r.go()["status"] == "moved"
    r2 = Emergency()
    r2.store.fail_commit = True
    with pytest.raises(OSError):
        r2.go()
    r2.store.fail_commit = False
    assert r2.go()["status"] == "moved"  # the same request again, inside the five minutes
