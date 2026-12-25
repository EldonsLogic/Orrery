"""CMP-047, Q-948: one company goes back to an older version without a schedule, on a founder's fresh approval for
exactly that company, market and both versions, which counts once. Real registry, fake stores. All data is fictional."""
import json

import pytest

from packupgrade.approval import emergency_statement
from packupgrade.emergency import EmergencyRollback
from packupgrade.fakes import FakeRepoPacks
from packupgrade.firstpins import FirstPins
from packupgrade.pinregistry import pin_origin_key, schedule_move_key
from pu_support import ACC, D2, D3, FDR, FDR2, HOUR, OTHER, T0, pack, staff, stamp
from test_first_pins import schema_errors
from test_live_checks import nothing_written, world
from test_pinregistry import CD, FOUNDER, PID, SCHED, SVC, Reg, _wired, idx, refused
from test_rollback_moved_pin import _moved_by_a_schedule, _rolled_back

CALL = {"tenant_id": "t_co_c1", "country": "SA", "from_version": "0.3.0", "to_version": "0.2.0",
        "reason_ref": "reason:em-01", "approval_ref": "appr:em-01", "request_id": "req:em-1"}


class Emergency(Reg):
    """t_co_c1 is on 0.3.0 and has a problem there."""

    def __init__(self):
        super().__init__()
        self.store.seed_pin("t_co_c1", "SA", "sa", "0.3.0", D3, PID["0.3.0"])
        self.sign()

    def sign(self, ref="stepup:em-1", subject=FDR, age=10, statement=None):
        self.reg.stepups.add(ref, subject, stamp(self.reg.clock() - age), statement)

    def go(self, rid="req:em-1", tenant="t_co_c1", country="SA", to="0.2.0", expected="0.3.0", step_up="stepup:em-1",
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


def version(r, tenant="t_co_c1"):
    return r.store.get_pin(tenant, "SA")["version"]


def content(r, digest, tenant="t_co_c1"):
    """The company's current pin has this content, in the store's history too."""
    r.store.pins[(tenant, "SA")]["contentDigest"] = r.store.history[(tenant, "SA")][-1]["contentDigest"] = digest


def stopped(r, out, code, permanent):
    """Refused before the founder's approval was spent."""
    refused(out, code, permanent)
    assert r.reg.stepups.used == {}


def test_a_founder_takes_one_company_back_without_a_schedule(r):
    out = r.go()
    assert (out["status"], out["fromVersion"], out["toVersion"], version(r)) == ("moved", "0.3.0", "0.2.0", "0.2.0")
    pin, entry = r.store.get_pin("t_co_c1", "SA"), r.audit.entries[out["auditId"]]
    assert pin["changeKind"] == "rollback" and pin["approval"] == {
        "kind": "founder_rollback", "ref": "appr:em-01", "approvedBy": FDR, "stepUpRef": "stepup:em-1",
        "reasonRef": "reason:em-01"}
    assert (entry["action"], entry["actor"]["subject"], entry["approval"], entry["scheduleRef"]) == (
        "country_pack.pin.rollback", FDR, pin["approval"], None)
    assert r.reg.stepups.spent_on("stepup:em-1", FDR) == emergency_statement(**CALL)
    assert r.store.events[-1]["data"]["change_kind"] == "rollback" and FDR not in json.dumps(r.store.events)
    assert schema_errors(r, "t_co_c1") == [] and version(r, "t_co_g1") == "0.2.0"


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


@pytest.mark.parametrize("other", [{"tenant_id": "t_co_g1"}, {"country": "AE"}, {"from_version": "0.4.0"},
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
    r.store.seed_pin("t_co_c1", "SA", "sa", "0.3.0", D3, PID["0.3.0"])  # later the company moves forward again
    refused(r.go(), "approval_used", True)
    refused(r.go(rid="req:em-2"), "approval_used", True)  # a new request with the same sign-in
    assert version(r) == "0.3.0" and r.store.commits == 1
    r.sign("stepup:em-3")
    assert r.go(rid="req:em-3", step_up="stepup:em-3")["status"] == "moved"


def test_the_store_itself_remembers_the_use(r):
    r.go()
    r.store.requests.clear()
    r.store.seed_pin("t_co_c1", "SA", "sa", "0.3.0", D3, PID["0.3.0"])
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
    content(r, pack("0.3.0", note="other", **policy))
    stopped(r, r.go(), code, True)


def test_the_companys_own_settings_must_fit(r):
    r.settings.answers["t_co_c1"] = False
    stopped(r, r.go(), "overrides_not_allowed", False)


def test_a_company_that_is_elsewhere_stays_there(r):
    stopped(r, r.go(tenant="t_co_g1", expected="0.3.0", to="0.1.0"), "pin_changed", False)
    assert r.go(tenant="t_co_g1")["status"] == "current"
    stopped(r, r.go(tenant="t_co_g1", actor=SVC), "actor_not_allowed", True)  # a service gets no answer at all
    assert r.reg.stepups.used == {}  # nothing to do, so the approval is not spent


def test_a_draft_is_not_rolled_back(r):
    r.reg.set_row("req:row-s", tenant_id="t_co_s", country="SA", site_class="sandbox", cohort="general", actor=SVC)
    first = FirstPins(r.reg, repo_packs=FakeRepoPacks({"packId": "sa", "countryCode": "SA", "version": "0.3.0"}))
    first.repo_pin("req:repo-1", tenant_id="t_co_s", country="SA", version="0.3.0", actor=FOUNDER,
                   approval={"kind": "repo_draft", "ref": "review:pr-0001"})
    stopped(r, r.go(tenant="t_co_s"), "pin_not_store", True)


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


def test_a_version_that_a_person_took_back_elsewhere_is_the_founders_decision(r):
    """ADR-0093 section 6: it is still published and allowed, so nothing but the founder's own approval decides."""
    r.schedule("rolled_back", target="0.2.0", contentDigest=D2, stoppedAt=stamp(T0))
    assert r.go()["status"] == "moved" and version(r) == "0.2.0"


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
    r.store.seed_pin("t_co_c1", "SA", "sa", "0.3.0", D3, PID["0.3.0"])  # not the pin that the schedule wrote
    w.rollback(sid)
    assert w.advance(sid)["schedule"]["holdReason"] == "rollback_failed"
    su = w.step_up(subject=FDR2)
    out = EmergencyRollback(r.reg).roll_back(
        "req:em-1", tenant_id="t_co_c1", country="SA", to_version="0.2.0", expected_version="0.3.0",
        step_up_ref=su["ref"], reason_ref="reason:em-01", approval_ref="appr:em-01",
        actor={**FOUNDER, "subject": FDR2})
    assert out["status"] == "moved"
    w.release(sid)
    s = w.advance(sid)["schedule"]
    assert (s["state"], s["moves"]["t_co_c1"]["status"]) == ("rolled_back", "rolled_back")
    assert r.store.get_pin("t_co_c1", "SA")["approval"]["approvedBy"] == FDR2 and w.store.open_schedule("SA") is None


def test_a_later_roll_back_of_the_finished_schedule_finds_the_company_already_back():
    w, r = _wired()
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    w.advance(sid)
    w.store.schedules[sid]["state"] = "completed"
    su = w.step_up(subject=FDR)
    assert EmergencyRollback(r.reg).roll_back(
        "req:em-1", tenant_id="t_co_c1", country="SA", to_version="0.2.0", expected_version="0.3.0",
        step_up_ref=su["ref"], reason_ref="reason:em-01", approval_ref="appr:em-01", actor=FOUNDER)["status"] == "moved"
    w.rollback(sid, actor=staff(FDR2))
    assert w.advance(sid)["schedule"]["state"] == "rolled_back" and r.store.get_pin("t_co_c1", "SA")["pinSeq"] == 3


# --- only a version that the company has had (review of #1050, Medium) -------------------------------------------------

def new_company(r, version="0.3.0", site="production"):
    """t_co_n, whose first version was `version`."""
    r.reg.set_row("req:row-n", tenant_id="t_co_n", country="SA", site_class=site, cohort="general", actor=SVC)
    if version:
        r.store.seed_pin("t_co_n", "SA", "sa", version, CD[version], PID[version])


def never_live(had):
    """The whole answer: a code and the versions, no sentence. The screen has the words, in both languages."""
    return {"status": "refused", "code": "version_never_live", "permanent": True, "versionsHad": had}


def test_a_company_never_goes_back_to_a_version_it_was_never_on(r):
    """The case of the review: the company's first version is 0.3.0, and 0.2.0 is published and allowed."""
    new_company(r)
    before = world(r)
    assert r.go(tenant="t_co_n") == never_live([])
    nothing_written(r, before)
    assert r.reg.stepups.used == {}


def test_the_refusal_names_the_versions_it_had_with_their_dates(r):
    new_company(r, "0.1.0")
    r.store.seed_pin("t_co_n", "SA", "sa", "0.1.0", CD["0.1.0"], PID["0.1.0"])  # had twice: the first date counts
    r.store.history[("t_co_n", "SA")][1]["changedAt"] = "2030-02-02T00:00:00Z"
    r.store.seed_pin("t_co_n", "SA", "sa", "0.3.0", D3, PID["0.3.0"])
    assert r.go(tenant="t_co_n") == never_live([{"version": "0.1.0", "liveFrom": "2030-01-01T00:00:00Z"}])
    content(r, pack("0.3.0", note="from 0.1.0"), "t_co_n")
    assert r.go(tenant="t_co_n", to="0.1.0")["status"] == "moved"


def test_the_same_version_number_with_other_content_does_not_count(r):
    index = idx(4)
    index["published"][1]["contentDigest"] = pack("0.2.0", note="published again with other content")
    r.index.put(index)
    assert r.go() == never_live([{"version": "0.2.0", "liveFrom": "2030-01-01T00:00:00Z"}])


def test_a_draft_of_that_version_does_not_count(r):
    new_company(r, None, site="sandbox")
    first = FirstPins(r.reg, repo_packs=FakeRepoPacks({"packId": "sa", "countryCode": "SA", "version": "0.2.0"}))
    assert first.repo_pin("req:repo-1", tenant_id="t_co_n", country="SA", version="0.2.0", actor=FOUNDER,
                          approval={"kind": "repo_draft", "ref": "review:pr-0001"})["status"] == "moved"
    r.store.seed_pin("t_co_n", "SA", "sa", "0.3.0", D3, PID["0.3.0"])
    assert r.go(tenant="t_co_n") == never_live([])


@pytest.mark.parametrize("history", ["down", None, [], ["no pin"], "the last is missing", "the first is missing"])
def test_without_a_clear_history_nothing_moves(r, history):
    def pin_history(tenant_id, country):
        if history == "down":
            raise OSError("store down")
        kept = {"the last is missing": slice(0, -1), "the first is missing": slice(1, None)}
        return r.store.history[(tenant_id, country)][kept[history]] if isinstance(history, str) else history

    r.store.pin_history = pin_history
    before = world(r)
    stopped(r, r.go(), "registry_unavailable", False)
    nothing_written(r, before)


@pytest.mark.parametrize("at, wrong", [
    (0, {"tenantId": "t_co_g1"}), (0, {"countryCode": "AE"}), (0, {"packId": "ae"}), (0, {"packId": None}),
    (0, {"pinSeq": 2}), (-1, {"auditId": "audit:another"}), (-1, {"contentDigest": D2}), (-1, {"version": "0.2.9"})])
def test_a_history_that_is_not_this_companys_up_to_now_moves_nothing(r, at, wrong):
    """Second review of #1050: a pin of another company, market or pack in it, a number twice, or an end that is not
    the current pin."""
    r.store.history[("t_co_c1", "SA")][at].update(wrong)
    before = world(r)
    stopped(r, r.go(), "registry_unavailable", False)
    nothing_written(r, before)


def test_a_draft_of_another_pack_in_the_history_is_no_obstacle(r):
    """A sandbox company may have tried a draft of another pack before its first signed version."""
    new_company(r, None, site="sandbox")
    first = FirstPins(r.reg, repo_packs=FakeRepoPacks({"packId": "sa_trial", "countryCode": "SA", "version": "0.1.0"}))
    assert first.repo_pin("req:repo-1", tenant_id="t_co_n", country="SA", version="0.1.0", actor=FOUNDER,
                          approval={"kind": "repo_draft", "ref": "review:pr-0001"})["status"] == "moved"
    for v in ("0.2.0", "0.3.0"):
        r.store.seed_pin("t_co_n", "SA", "sa", v, CD[v], PID[v])
    assert r.go(tenant="t_co_n")["status"] == "moved"


@pytest.mark.parametrize("read", ["approval_used", "schedule_move", "pin_history"])
def test_a_read_that_fails_costs_no_sign_in(r, read):
    """The founder's step-up is spent last, after every read."""
    setattr(r.store, read, lambda *a: 1 / 0)
    before = world(r)
    stopped(r, r.go(), "registry_unavailable", False)
    nothing_written(r, before)


# --- an earlier schedule's roll-back after it (review of #1050, Low) --------------------------------------------------

def back(w, r, to, expected, rid="req:em-1"):
    out = EmergencyRollback(r.reg).roll_back(
        rid, tenant_id="t_co_c1", country="SA", to_version=to, expected_version=expected,
        step_up_ref=w.step_up(subject=FDR)["ref"], reason_ref="reason:em-01", approval_ref="appr:em-01", actor=FOUNDER)
    assert (out["status"], out["toVersion"]) == ("moved", to)


@pytest.mark.parametrize("before", ["nothing", "a later schedule that was rolled back"])
@pytest.mark.parametrize("to", ["0.3.0", "0.2.0"])
def test_an_earlier_schedule_still_rolls_back_after_an_emergency(before, to):
    """0.2.0 to 0.3.0 by the first schedule, on to 0.4.0 by the second, back by an emergency. Then the first is rolled
    back: the company stands on its move again (or is already where it goes back to)."""
    w, r = _wired()
    first = _moved_by_a_schedule(w, r, "0.3.0", 1)
    if before != "nothing":
        _rolled_back(w, _moved_by_a_schedule(w, r, "0.4.0", 200))
    _moved_by_a_schedule(w, r, "0.4.0", 400)
    back(w, r, to, "0.4.0")
    _rolled_back(w, first)
    assert version(r) == "0.2.0"


def test_a_move_that_was_undone_does_not_count_again():
    """The first schedule's move was undone, then another one led to 0.4.0. The company is back on 0.3.0 by the
    emergency, not by the first schedule, so an approval for that schedule does not move it. A founder can."""
    w, r = _wired()
    first = _moved_by_a_schedule(w, r, "0.3.0", 1)
    back(w, r, "0.2.0", "0.3.0")
    _moved_by_a_schedule(w, r, "0.4.0", 200)
    back(w, r, "0.3.0", "0.4.0", "req:em-2")
    w.rollback(first)
    s = w.advance(first)["schedule"]
    assert (s["state"], s["moves"]["t_co_c1"]["refusalCode"], version(r)) == ("held", "approval_not_bound", "0.3.0")
    back(w, r, "0.2.0", "0.3.0", "req:em-3")
    w.release(first)
    assert w.advance(first)["schedule"]["state"] == "rolled_back"


def test_an_earlier_schedule_also_rolls_back_after_a_schedules_and_an_emergency_roll_back():
    """0.1.0 to 0.2.0 to 0.3.0 to 0.4.0 by three schedules. The last is rolled back, an emergency undoes the second, and
    the first still finds its own move."""
    w, r = _wired()
    r.store.seed_pin("t_co_c1", "SA", "sa", "0.1.0", CD["0.1.0"], PID["0.1.0"])
    first = _moved_by_a_schedule(w, r, "0.2.0", 1)
    _moved_by_a_schedule(w, r, "0.3.0", 200)
    _rolled_back(w, _moved_by_a_schedule(w, r, "0.4.0", 400))
    back(w, r, "0.2.0", "0.3.0")
    w.rollback(first)
    s = w.advance(first)["schedule"]
    assert (s["moves"]["t_co_c1"]["status"], version(r)) == ("rolled_back", "0.1.0")
    assert (s["state"], list(s["leftOnTarget"])) == ("rollback_blocked", ["t_co_g1"])  # it was always on 0.2.0


@pytest.mark.parametrize("damage", [None, {"fromSeq": 3}, {"fromSeq": "2"}, {"fromSeq": None}, {"pinSeq": 9},
                                    {"contentDigest": D2}, {"toVersion": "0.5.0"}, {"fromVersion": "0.2.0"}])
def test_a_damaged_record_of_a_move_gives_no_origin(damage):
    w, r = _wired()
    _moved_by_a_schedule(w, r, "0.3.0", 1)
    second = _moved_by_a_schedule(w, r, "0.4.0", 200)
    key = schedule_move_key(second, "t_co_c1", "SA")
    assert r.store.schedule_moves[key]["fromSeq"] == 2 and r.store.schedule_moves[key]["pinSeq"] == 3
    r.store.schedule_moves[key] = damage and {**r.store.schedule_moves[key], **damage}
    back(w, r, "0.3.0", "0.4.0")
    assert pin_origin_key("t_co_c1", "SA") not in r.store.schedule_moves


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


def test_a_schedule_that_is_created_at_the_same_moment_wins_or_comes_after():
    """Two at once: the emergency stands just before its write, and the accountant's new schedule for the version that
    the company leaves is stored. The store looks again inside the write (`ports.py`), so the two never cross."""
    w, r = _wired()
    _moved_by_a_schedule(w, r, "0.3.0", 1)
    su = w.step_up(subject=FDR)
    call = dict(tenant_id="t_co_c1", country="SA", to_version="0.2.0", expected_version="0.3.0",
                step_up_ref=su["ref"], reason_ref="reason:em-01", approval_ref="appr:em-01", actor=FOUNDER)
    windows, made = w.cohorts(canary=(200, 230), general=(302, 326)), []
    r.store.on_commit = lambda: made.append(w.create("0.3.0", cohorts=windows)["schedule"]["id"])
    refused(EmergencyRollback(r.reg).roll_back("req:em-1", **call), "pin_changed", False)
    assert made and version(r) == "0.3.0" and r.store.uses == set()
    refused(EmergencyRollback(r.reg).roll_back("req:em-1", **call), "in_open_schedule", False)  # now it says why
    w.rollback(made[0])
    w.advance(made[0])
    assert w.store.open_schedule("SA") is None
    assert EmergencyRollback(r.reg).roll_back("req:em-1", **call)["status"] == "moved"  # the other order
    assert w.create("0.3.0", cohorts=windows)["schedule"]["state"] == "scheduled"


def test_two_founders_at_the_same_moment_move_the_company_once(r):
    r.reg.trusted.founders[FDR2] = "sayegh9"
    r.sign("stepup:em-2", FDR2)
    second = []
    r.store.on_commit = lambda: second.append(r.go(rid="req:em-2", step_up="stepup:em-2",
                                                   actor={**FOUNDER, "subject": FDR2}))
    refused(r.go(), "pin_changed", False)
    assert second[0]["status"] == "moved" and r.store.commits == 1
    assert r.store.get_pin("t_co_c1", "SA")["approval"]["approvedBy"] == FDR2
    assert r.go()["status"] == "current"


def test_another_change_of_the_company_wins_the_race(r):
    r.store.on_commit = lambda: r.store.rows[("t_co_c1", "SA")].update(rowSeq=9)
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


@pytest.mark.parametrize("path", ["without a schedule", "of a schedule"])
def test_without_its_audit_entry_no_company_goes_back(r, path):
    """The entry comes first on both ways back, and the same request works when it can be written again."""
    go = r.go if path == "without a schedule" else lambda: r.back("req:back-1")
    before, r.audit.fail = world(r), True
    refused(go(), "audit_failed", False)
    r.audit.fail = False
    nothing_written(r, before)
    assert version(r) == "0.3.0" and go()["status"] == "moved" and version(r) == "0.2.0"
