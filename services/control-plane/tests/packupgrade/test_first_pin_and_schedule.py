"""CMP-047, review of #1008: first pins together with the real scheduler. A market goes on after its accountant changed,
the accountant can stop first pins, and a roll-back names every company that is still on the pack. Fictional data."""
import pytest

from packupgrade import Actor, UpgradeError, session_ref
from packupgrade.emergency import EmergencyRollback
from packupgrade.fakes import FakeRepoPacks
from packupgrade.firstpins import FirstPins
from pu_support import ACC, D1, D2, D3, FDR, HOUR, PACKS, T0, World, refused as pu, staff, stamp
from test_first_pins import WAITING, r  # noqa: F401
from test_pinregistry import FOUNDER, PID, SVC, _wired, refused

ACC2 = "staff:acct-sa-02"
LEFT = "country_pack.upgrade.tenant_left_on_target"


class Market:
    """The real scheduler and the real registry, with first pins."""

    def __init__(self):
        self.w, self.r = _wired()
        self.first = FirstPins(self.r.reg, repo_packs=FakeRepoPacks())

    def company(self, tenant, cohort="general"):
        out = self.r.reg.set_row("req:row-" + tenant, tenant_id=tenant, country="SA", site_class="production",
                                 cohort=cohort, schedule_ref="upgrade:any" if cohort == "canary" else None, actor=FOUNDER if cohort == "canary" else SVC)
        assert out["status"] == "written"

    def pin_first(self, tenant, rid="req:first-1"):
        return self.first.first_pin(rid, tenant_id=tenant, country="SA", actor=SVC)

    def version(self, tenant):
        return self.r.pin(tenant)["version"]

    def completed(self, version, start=0, held=False, **kw):
        """A schedule that ran to its end; its canary window opens one hour after `start`. `held`: the accountant held
        it once before that, and a founder released it."""
        sid = self.w.create(version, cohorts=self.w.cohorts((start + 1, start + 3), (start + 4, start + 8)),
                            **kw)["schedule"]["id"]
        if held:
            self.w.hold(sid, actor=staff(ACC))
            self.w.release(sid)
        for hour in (1.5, 4.5, 8.5):
            self.w.at(start + hour)
            s = self.w.advance(sid)["schedule"]
        assert s["state"] == "completed"
        return sid


# --- a completed schedule that gives nothing never blocks the one that waits (H1) -----------------------------------

@pytest.mark.parametrize("why, code", [("its accountant has left", "approval_invalid"),
                                       ("its step-up can no longer be read", "approval_not_bound"),
                                       ("its settings do not fit", "overrides_not_allowed"),
                                       ("its bytes are damaged", "pack_content_mismatch"),
                                       ("its bytes are gone", "registry_unavailable")])
def test_the_open_schedule_serves_a_company_that_the_completed_one_cannot(r, why, code):  # noqa: F811
    old = r.schedule("0.2.0", days=-30)
    if why == "its accountant has left":
        old["approval"]["approvedBy"] = "staff:acct-old"
    elif why == "its step-up can no longer be read":
        r.reg.stepups.used.pop(old["approval"]["stepUpRef"])
    elif why == "its settings do not fit":
        r.settings.accepted = lambda tenant, country, pack: pack["version"] == "0.3.0"
    else:
        r.packs.packs[D2] = PACKS[D3] if why == "its bytes are damaged" else None
    refused(r.pin_first(tenant="t_co_nc"), code, False)
    s = r.schedule("0.3.0", **WAITING)
    assert r.pin_first(tenant="t_co_nc")["toVersion"] == "0.3.0"
    assert r.pin("t_co_nc")["approval"]["scheduleRef"] == s["id"]


def test_when_neither_schedule_serves_the_company_the_first_reason_is_named(r):  # noqa: F811
    r.schedule("0.2.0", days=-30)["approval"]["approvedBy"] = "staff:acct-old"
    r.schedule("0.3.0", **{**WAITING, "holdReason": "move_failed"})
    refused(r.pin_first(tenant="t_co_nc"), "approval_invalid", False)


def test_a_market_goes_on_after_its_accountant_changed():
    """The order of the review: the first accountant's schedule is completed, that person leaves, a new company comes,
    and the new accountant's schedule meets it without a pin."""
    m = Market()
    for t in ("t_co_c1", "t_co_g1"):
        m.r.store.seed_pin(t, "SA", "sa", "0.1.0", D1, PID["0.1.0"])
    m.completed("0.2.0")
    m.w.trusted.accountants.clear()
    m.w.trusted.accountants[("SA", ACC2)] = "Second Fictional Accountant"
    m.company("t_co_n")
    refused(m.pin_first("t_co_n"), "approval_invalid", False)
    sid = m.w.create("0.3.0", cohorts=m.w.cohorts((11, 13), (14, 18)), approver=ACC2)["schedule"]["id"]
    m.w.at(11.5)
    m.w.advance(sid)
    m.w.at(14.5)
    assert m.w.advance(sid)["schedule"]["holdReason"] == "tenant_unpinned"
    assert m.pin_first("t_co_n")["toVersion"] == "0.3.0"
    m.w.release(sid)
    m.w.advance(sid)
    m.w.at(18.5)
    assert m.w.advance(sid)["schedule"]["state"] == "completed"
    assert {m.version(t) for t in ("t_co_c1", "t_co_g1", "t_co_n")} == {"0.3.0"}


def test_a_new_accountants_schedule_for_the_same_version_serves_canary_companies_only():
    """What ADR-0152 says of question B (second review of #1008, N4): nothing is moved, so it stops at the canary test."""
    m = Market()
    m.completed("0.3.0")
    m.w.trusted.accountants.clear()
    m.w.trusted.accountants[("SA", ACC2)] = "Second Fictional Accountant"
    m.company("t_co_nc", cohort="canary")
    m.company("t_co_n")
    sid = m.w.create("0.3.0", cohorts=m.w.cohorts((11, 13), (14, 18)), approver=ACC2)["schedule"]["id"]
    m.w.at(11.5)
    assert m.w.advance(sid)["schedule"]["holdReason"] == "tenant_unpinned"
    refused(m.pin_first("t_co_n", "req:first-g"), "approval_invalid", False)
    assert m.pin_first("t_co_nc")["toVersion"] == "0.3.0"
    m.w.release(sid)
    m.w.advance(sid)
    m.w.at(14.5)
    assert m.w.advance(sid)["schedule"]["holdReason"] == "canary_untested"
    refused(m.pin_first("t_co_n", "req:first-g"), "approval_invalid", False)


# --- content that a person stopped later is not handed out by an older schedule (second review, N3) -----------------

STOPPED = [{"state": "rolling_back", "rollback": {}}, {"state": "rolled_back", "rollback": {}},
           {"state": "rollback_blocked", "rollback": {}}, {"state": "held", "holdReason": "staff"},
           {"state": "held", "holdReason": "rollback_failed", "rollback": {}}]


@pytest.mark.parametrize("stop", STOPPED)
def test_an_older_completed_schedule_gives_no_content_that_was_stopped_later(r, stop):  # noqa: F811
    r.schedule("0.3.0", days=-30)
    later = r.schedule("0.3.0", request="req:create-again", days=-5, **stop)
    refused(r.pin_first(), "content_stopped", False)
    assert r.pin("t_co_n") is None and r.store.commits == 0
    later.update(state="scheduled", holdReason=None, rollback=None)
    assert r.pin_first()["toVersion"] == "0.3.0"


@pytest.mark.parametrize("other", [
    {"days": -40, "stoppedAt": stamp(T0 - 35 * 24 * HOUR)}, {"version": "0.2.0"}, {"countryCode": "AE"}, {"state": "held", "holdReason": "move_failed", "rollback": None}])
def test_what_was_stopped_earlier_or_elsewhere_changes_nothing(r, other):  # noqa: F811
    r.schedule("0.3.0", days=-30)
    r.schedule(**{"version": "0.3.0", "request": "req:create-again", "days": -5, "state": "rolled_back", "rollback": {},
                  **other})
    assert r.pin_first()["toVersion"] == "0.3.0"


@pytest.mark.parametrize("stopped, code", [({"stoppedAt": stamp(T0 - 2 * 24 * HOUR)}, "content_stopped"),
                                           ({"stoppedAt": stamp(T0 - 5 * 24 * HOUR)}, "content_stopped"),
                                           ({}, "content_stopped"),
                                           ({"stoppedAt": stamp(T0 - 6 * 24 * HOUR)}, None)])
def test_it_counts_when_the_stop_happened_not_when_its_schedule_was_created(r, stopped, code):  # noqa: F811
    """Third review of #1008. The older of two schedules is stopped; the newer one, created 5 days ago, asks. In the same
    second, or without a time, the stop counts as later. A stop before the newer approval does not count."""
    r.schedule("0.3.0", days=-30, state="rolled_back", rollback={}, **stopped)
    r.schedule("0.3.0", request="req:create-again", days=-5)
    if code:
        refused(r.pin_first(), code, False)
    else:
        assert r.pin_first()["toVersion"] == "0.3.0"


def test_rolling_back_the_older_of_two_completed_schedules_stops_the_newer_one_too():
    """The same through the real scheduler: a canary company that was left behind lets the second schedule complete."""
    m = Market()
    older = m.completed("0.3.0")
    m.company("t_co_c9", cohort="canary")
    m.r.store.seed_pin("t_co_c9", "SA", "sa", "0.2.0", D2, PID["0.2.0"])
    newer = m.completed("0.3.0", start=10)
    m.company("t_co_n")
    m.w.rollback(older)
    s = m.w.advance(older)["schedule"]
    assert (s["state"], left(m.w, s)) == ("rollback_blocked", ["t_co_c9"])
    assert m.w.store.last_completed("SA", "general")["id"] == newer
    refused(m.pin_first("t_co_n"), "content_stopped", False)
    assert m.r.pin("t_co_n") is None


def two_completed(**kw):
    """An older and a newer schedule of one content, both completed, and a company that waits for its first version."""
    m = Market()
    older = m.completed("0.3.0", **kw)
    m.company("t_co_c9", cohort="canary")
    m.r.store.seed_pin("t_co_c9", "SA", "sa", "0.2.0", D2, PID["0.2.0"])
    newer = m.completed("0.3.0", start=10)
    m.company("t_co_n")
    return m, older, m.w.store.schedules[newer]


def test_a_roll_back_writes_its_own_time_over_that_of_an_earlier_hold():
    """Fourth review of #1008. The older schedule was held and released long before the newer one was approved, so the
    time of that hold must not stand for the roll-back."""
    m, older, newer = two_completed(held=True)
    assert m.w.store.schedules[older]["stoppedAt"] < newer["createdAt"]
    assert m.w.rollback(older)["schedule"]["stoppedAt"] == stamp(m.w.now)
    refused(m.pin_first("t_co_n"), "content_stopped", False)


@pytest.mark.parametrize("cohorts", [["canary"], ["general"], ["canary", "general"]])
def test_a_clock_that_was_set_back_never_hides_a_roll_back(cohorts):
    """The newer schedule is there already, so the stop is later, whatever the clock says now."""
    m, older, newer = two_completed()
    newer["cohorts"] = [c for c in newer["cohorts"] if c["cohort"] in cohorts]
    m.w.at(-5)
    s = m.w.rollback(older)["schedule"]
    assert s["stoppedAt"] == newer["createdAt"] > stamp(m.w.now)
    assert m.w.store.stopped_after(newer["id"]) is True


def test_a_schedule_approved_while_the_clock_is_behind_an_earlier_stop_gives_no_first_version():
    """It looks older than the stop. The safe answer stands until a schedule is approved after that time."""
    m = Market()
    old = m.completed("0.3.0")
    m.w.rollback(old)
    assert m.w.advance(old)["schedule"]["state"] == "rolled_back"
    m.w.at(-20)
    m.completed("0.3.0", start=-20)
    m.company("t_co_n")
    refused(m.pin_first("t_co_n"), "content_stopped", False)
    m.company("t_co_c9", cohort="canary")
    m.r.store.seed_pin("t_co_c9", "SA", "sa", "0.2.0", D2, PID["0.2.0"])
    m.w.at(20)
    sid = m.w.create("0.3.0", cohorts=m.w.cohorts((21, 23), (24, 28)))["schedule"]["id"]
    for hour in (21.5, 24.5):
        m.w.at(hour)
        s = m.w.advance(sid)["schedule"]
    assert (s["state"], s["holdReason"]) == ("held", "tenant_unpinned")  # it waits for this company
    assert m.pin_first("t_co_n", rid="req:first-2")["status"] == "moved"


def test_one_company_that_goes_back_alone_does_not_stop_the_version_for_others():
    """ADR-0093 section 6: when the version itself is bad, its schedule is rolled back too."""
    m = Market()
    m.completed("0.3.0")
    m.r.reg.stepups.add("stepup:em-1", FDR, stamp(m.r.reg.clock()))
    out = EmergencyRollback(m.r.reg).roll_back(
        "req:em-1", tenant_id="t_co_c1", country="SA", to_version="0.2.0", expected_version="0.3.0",
        step_up_ref="stepup:em-1", reason_ref="reason:em-01", approval_ref="appr:em-01", actor=FOUNDER)
    assert (out["status"], m.version("t_co_c1")) == ("moved", "0.2.0")
    m.company("t_co_n")
    assert m.pin_first("t_co_n")["status"] == "moved" and m.version("t_co_n") == "0.3.0"


def test_a_hold_with_a_clock_that_was_set_back_keeps_the_time_of_the_roll_back():
    m, older, newer = two_completed()
    stopped_at = m.w.rollback(older)["schedule"]["stoppedAt"]
    m.w.at(-5)
    assert m.w.hold(older, actor=staff(ACC))["schedule"]["stoppedAt"] == stopped_at
    refused(m.pin_first("t_co_n"), "content_stopped", False)


@pytest.mark.parametrize("damage", ["down", "no time"])
def test_a_roll_back_that_cannot_read_the_newer_schedule_costs_no_sign_in(damage):
    m, older, newer = two_completed()
    if damage == "down":
        m.w.store.last_completed = lambda *a: 1 / 0
    else:
        newer["createdAt"] = None
    su = m.w.step_up(subject=FDR)
    assert pu(m.w.rollback, older, step_up=su) == "PU-031"
    assert su["ref"] not in m.w.stepups.used and m.w.store.schedules[older]["state"] == "completed"


def test_a_stop_during_the_audit_write_stops_the_first_pin_too(r):  # noqa: F811
    r.schedule("0.3.0", days=-30)
    real = r.audit.write

    def slow(audit_id, entry):
        r.audit.write = real
        real(audit_id, entry)
        r.schedule("0.3.0", request="req:create-again", days=-5, state="held", holdReason="staff")

    r.audit.write = slow
    refused(r.pin_first(), "content_stopped", False)
    assert r.pin("t_co_n") is None


@pytest.mark.parametrize("answer", ["down", None, "no"])
def test_without_a_clear_answer_about_a_stop_there_is_no_first_pin(r, answer):  # noqa: F811
    r.schedule("0.3.0")

    def stopped_after(schedule_id):
        if answer == "down":
            raise OSError("store down")
        return answer

    r.reg.schedules.stopped_after = stopped_after
    refused(r.pin_first(), "registry_unavailable" if answer == "down" else "content_stopped", False)


def test_the_accountants_stop_and_the_roll_back_reach_the_older_schedule_of_the_same_version():
    m = Market()
    m.completed("0.3.0")
    m.company("t_co_n")
    sid = m.w.create("0.3.0", cohorts=m.w.cohorts((11, 13), (14, 18)))["schedule"]["id"]
    assert m.w.hold(sid, actor=staff(ACC))["schedule"]["stoppedAt"] == stamp(m.w.now)
    refused(m.pin_first("t_co_n"), "content_stopped", False)
    m.w.rollback(sid)
    s = m.w.advance(sid)["schedule"]
    assert (s["state"], left(m.w, s)) == ("rollback_blocked", ["t_co_c1", "t_co_g1"])
    refused(m.pin_first("t_co_n"), "content_stopped", False)
    assert m.r.pin("t_co_n") is None


# --- the accountant can stop first pins (L1) ------------------------------------------------------------------------

def waiting():
    """A schedule that stopped by itself, because one canary company has no pin."""
    m = Market()
    m.company("t_co_a", cohort="canary")
    sid = m.w.create()["schedule"]["id"]
    m.w.at(1.5)
    assert m.w.advance(sid)["schedule"]["holdReason"] == "tenant_unpinned"
    return m, sid


def test_the_accountant_stops_first_pins_of_a_schedule_that_waits():
    m, sid = waiting()
    out = m.w.hold(sid, actor=staff(ACC))
    s = out["schedule"]
    assert (s["state"], s["holdReason"], s["heldFrom"]) == ("held", "staff", "scheduled")
    entry = m.w.audit.entries[out["auditId"]]
    assert (entry["reasonCode"], entry["heldFor"], entry["actor"]["subject"]) == ("staff", "tenant_unpinned", ACC)
    refused(m.pin_first("t_co_a"), "no_approved_version", False)
    assert pu(m.w.hold, sid) == "PU-020"  # one staff hold is enough
    m.w.release(sid, actor=staff(FDR))
    assert m.w.advance(sid)["schedule"]["holdReason"] == "tenant_unpinned"
    assert m.pin_first("t_co_a")["status"] == "moved"


def test_a_hold_during_the_audit_write_stops_the_first_pin():
    m, sid = waiting()
    real = m.r.audit.write

    def slow(audit_id, entry):
        m.r.audit.write = real
        real(audit_id, entry)
        m.w.hold(sid, actor=staff(ACC))

    m.r.audit.write = slow
    refused(m.pin_first("t_co_a"), "no_approved_version", False)
    assert m.r.pin("t_co_a") is None


def test_a_hold_for_another_reason_is_not_replaced():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.mover.fail.add("t_co_c1")
    w.at(1.5)
    assert w.advance(sid)["schedule"]["holdReason"] == "move_failed"
    assert pu(w.hold, sid) == "PU-020" and w.store.get_schedule(sid)["holdReason"] == "move_failed"


# --- a roll-back never says that a pack is gone while a company is on it (H2) ----------------------------------------

def left(w, s):
    """The companies a finished roll-back names, each with its own audit entry."""
    for tenant, audit_id in s["leftOnTarget"].items():
        entry = w.audit.entries[audit_id]
        assert (entry["action"], entry["tenantId"], entry["toVersion"], entry["scheduleId"]) == (
            LEFT, tenant, s["targetVersion"], s["id"])
    assert w.actions().count(LEFT) == len(s["leftOnTarget"])
    return sorted(s["leftOnTarget"])


def test_a_roll_back_names_the_company_that_got_its_first_pin_while_the_schedule_waited():
    m, sid = waiting()
    assert m.pin_first("t_co_a")["toVersion"] == "0.3.0"
    m.w.rollback(sid)
    s = m.w.advance(sid)["schedule"]
    assert (s["state"], s["moves"], left(m.w, s), m.version("t_co_a")) == ("rollback_blocked", {}, ["t_co_a"], "0.3.0")
    assert m.w.store.open_schedule("SA") is None  # the market is free for a corrected version


def test_a_roll_back_names_the_company_that_got_its_first_pin_after_the_schedule_was_completed():
    m = Market()
    sid = m.completed("0.3.0")
    m.company("t_co_n")
    assert m.pin_first("t_co_n")["toVersion"] == "0.3.0"
    m.w.rollback(sid)
    s = m.w.advance(sid)["schedule"]
    assert (s["state"], left(m.w, s)) == ("rollback_blocked", ["t_co_n"])
    assert [s["moves"][t]["status"] for t in ("t_co_c1", "t_co_g1")] == ["rolled_back"] * 2
    assert [m.version(t) for t in ("t_co_c1", "t_co_g1", "t_co_n")] == ["0.2.0", "0.2.0", "0.3.0"]


def rolling_back(on=()):
    """A roll-back that has only its last step to do; the companies `on` are on the target by some other way."""
    w = World()
    w.mover.pins.update({t: "0.3.0" for t in on})
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    w.advance(sid)
    w.rollback(sid)
    return w, sid


@pytest.mark.parametrize("on", [["t_co_g2"], ["t_co_c2", "t_co_g1"]])
def test_every_company_on_the_target_is_named_whatever_put_it_there(on):
    """One the schedule never reached, and one that was already on the version when its turn came."""
    w, sid = rolling_back(on)
    s = w.advance(sid)["schedule"]
    assert (s["state"], left(w, s), w.mover.pins["t_co_c1"]) == ("rollback_blocked", on, "0.2.0")


def test_a_roll_back_that_left_nobody_ends_rolled_back():
    w, sid = rolling_back()
    s = w.advance(sid)["schedule"]
    assert (s["state"], left(w, s)) == ("rolled_back", [])


def test_a_company_that_ended_blocked_is_not_named_twice():
    w, sid = rolling_back()
    w.index.indexes["SA"]["floor"] = "0.3.0"  # no way back to 0.2.0
    s = w.advance(sid)["schedule"]
    assert (s["state"], s["moves"]["t_co_c1"]["status"], left(w, s)) == ("rollback_blocked", "rollback_blocked", [])


@pytest.mark.parametrize("answer", ["down", None, "t_co_g2", [None], ["tenant g2"]])
def test_without_a_clear_answer_the_roll_back_does_not_end(answer):
    w, sid = rolling_back(["t_co_g2"])
    real = w.registry.companies_on

    def bad(*a):
        if answer == "down":
            raise OSError("registry down")
        return answer

    w.registry.companies_on = bad
    assert pu(w.advance, sid) == "PU-031" and w.store.get_schedule(sid)["state"] == "rolling_back"
    w.registry.companies_on = real
    s = w.advance(sid)["schedule"]
    assert (s["state"], left(w, s), w.mover.pins["t_co_c1"]) == ("rollback_blocked", ["t_co_g2"], "0.2.0")


def test_the_registry_answers_from_every_pin_of_the_market(r):  # noqa: F811
    """Exactly this signed content, in both cohorts; not a draft, another version or another content."""
    r.schedule("0.3.0")
    for n, t in enumerate(("t_co_n", "t_co_nc")):
        assert r.pin_first(rid=f"req:first-{n}", tenant=t)["status"] == "moved"
    r.pin_repo()
    assert r.reg.companies_on("SA", "0.3.0", D3) == ["t_co_n", "t_co_nc"]
    assert r.reg.companies_on("SA", "0.2.0", D2) == ["t_co_c1", "t_co_g1"]
    assert r.reg.companies_on("SA", "0.3.0", D2) == r.reg.companies_on("SA", "0.2.0", D3) == []
    assert r.reg.companies_on("AE", "0.3.0", D3) == [] and r.pin("t_co_s")["version"] == "0.1.0"


@pytest.mark.parametrize("where, change", [("rows", {"cohort": "generl"}), ("rows", {"pinSeq": 9}),
                                           ("pins", {"source": "stroe"})])
def test_a_damaged_record_is_never_read_as_nobody_left(r, where, change):  # noqa: F811
    getattr(r.store, where)[("t_co_g1", "SA")].update(change)
    with pytest.raises(Exception):
        r.reg.companies_on("SA", "0.3.0", D3)


# --- a session id that begins with `-` or `_` ------------------------------------------------------------------------

@pytest.mark.parametrize("first", ["-", "_"])
def test_a_person_whose_session_id_begins_with_a_dash_or_an_underscore_can_act(first):
    """Identity's ids are URL-safe base64, a contract `ref` begins with a letter or a digit."""
    raw, m = first + "kX3vT9qLr0aBcDeFgHiJw", Market()
    ref = session_ref(raw)
    me = {"kind": "staff", "subject": FDR, "tokenId": ref}
    sid = m.w.create(actor=Actor(FDR, ref))["schedule"]["id"]
    assert m.w.hold(sid, actor=Actor(ACC, ref))["schedule"]["state"] == "held"
    assert m.w.release(sid, actor=Actor(FDR, ref))["schedule"]["state"] == "scheduled"
    m.w.at(1.5)
    assert m.w.advance(sid, actor=Actor(FDR, ref))["schedule"]["moves"]["t_co_c1"]["status"] == "moved"
    assert m.r.pin("t_co_c1")["changedBy"]["tokenId"] == ref == "jti:" + raw
    assert m.r.reg.set_row("req:row-new", tenant_id="t_co_new", country="SA", site_class="sandbox",
                           cohort="general", actor=me)["status"] == "written"
    assert {e["actor"]["tokenId"] for e in m.w.audit.entries.values()} == {ref}
    with pytest.raises(UpgradeError) as e:
        m.w.create(actor=Actor(FDR, raw))  # the bare id: this is what the form is for
    assert e.value.code == "PU-001"
    refused(m.r.reg.raise_floor("req:floor-raw", country="SA", min_index_seq=3, actor={**me, "tokenId": raw}),
            "actor_not_allowed", True)


@pytest.mark.parametrize("nothing", [None, "", 7])
def test_without_a_session_id_there_is_no_reference(nothing):
    with pytest.raises(UpgradeError) as e:
        session_ref(nothing)
    assert e.value.code == "PU-001"
