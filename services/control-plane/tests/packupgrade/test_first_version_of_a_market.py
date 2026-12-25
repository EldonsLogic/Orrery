"""CMP-047, Q-971 (ADR-0152, question A): in a market where nobody has a version yet, first pins are the canary test,
within three limits, and a market goes on after a missed window. Real scheduler, real registry, fictional data."""
import pytest

from packupgrade import scheduler
from packupgrade.approval import accountant_boundary
from pu_support import D2, D3, FDR, HOUR, T0, refused as pu, stamp
from test_first_pin_and_schedule import Market
from test_pinregistry import FOUNDER, PID, SVC, idx, refused


class NewMarket(Market):
    """No company of the market has ever had a version: tenant-c1 is a canary company, tenant-g1 a general one."""

    def __init__(self):
        super().__init__()
        self.r.store.pins.clear()
        self.r.store.history.clear()
        for row in self.r.store.rows.values():
            row.pop("pinSeq", None)

    def canary(self, start=0, pin=("tenant-c1",), windows=None):
        """A schedule up to the moment when its canary companies `pin` have got their first pin and it knows that."""
        self.w.at(start)
        sid = self.w.create(cohorts=windows or self.w.cohorts((start + 1, start + 3), (start + 4, start + 8)))[
            "schedule"]["id"]
        self.w.at(start + 1.5)
        if pin:
            assert self.w.advance(sid)["schedule"]["holdReason"] == "tenant_unpinned"
            for t in pin:
                assert self.pin_first(t, f"req:first-{t}-{start}")["toVersion"] == "0.3.0"
            self.w.release(sid)
        self.w.advance(sid)
        return sid

    def advance_at(self, sid, hour):
        self.w.at(hour)
        s = self.w.advance(sid)["schedule"]
        return s["state"], s["holdReason"]

    def edit(self, tenant="tenant-c1", history=True, **change):
        """Change the company's pin where it is stored, with or without its record in the history."""
        self.r.store.pins[(tenant, "SA")].update(change)
        if history:
            self.r.store.history[(tenant, "SA")][-1].update(change)


OPEN_FOR_GENERAL = ("held", "tenant_unpinned")  # the canary test is passed: the schedule asks for tenant-g1's first pin
CLOSED = ("held", "canary_untested")


def test_the_first_version_of_a_market_reaches_the_general_companies():
    m = NewMarket()
    sid = m.canary()
    assert m.w.store.schedules[sid]["moves"]["tenant-c1"]["status"] == "current"  # nothing was moved
    assert m.advance_at(sid, 3.5) == ("scheduled", None)  # the canary window is closed, general is not due
    refused(m.pin_first("tenant-g1", "req:early"), "no_approved_version", False)
    assert m.advance_at(sid, 4.5) == OPEN_FOR_GENERAL
    assert m.pin_first("tenant-g1", "req:first-g")["toVersion"] == "0.3.0"
    m.w.release(sid)
    m.w.advance(sid)
    assert m.w.store.ever_completed("SA") is False
    assert m.advance_at(sid, 8.5) == ("completed", None)
    assert m.w.store.ever_completed("SA") is True and m.w.store.ever_completed("AE") is False


# --- limit 1: only the market's first signed version ----------------------------------------------------------------

def test_a_market_that_ever_completed_a_schedule_is_not_new():
    """Also when that schedule was rolled back later."""
    m = NewMarket()
    old = m.w.create()["schedule"]["id"]
    done = {**m.w.store.get_schedule(old), "state": "completed", "seq": 2}
    m.w.store.put_schedule(old, 1, done, None, None, None)
    m.w.store.put_schedule(old, 2, {**done, "state": "rolled_back", "rollback": {},
                                     "stoppedAt": stamp(T0 - 1), "seq": 3}, None, None, None)
    assert m.advance_at(m.canary(), 4.5) == CLOSED
    assert m.r.pin("tenant-g1") is None


@pytest.mark.parametrize("version, content", [("0.2.0", D2), ("0.3.0", D2)])
@pytest.mark.parametrize("now", [True, False])
def test_a_market_where_a_company_ever_had_another_signed_version_is_not_new(version, content, now):
    m = NewMarket()
    m.r.store.seed_pin("tenant-g1", "SA", "sa", version, content, PID["0.2.0"])
    if not now:  # only the history says it: the company is on the new version today
        m.r.store.seed_pin("tenant-g1", "SA", "sa", "0.3.0", D3, PID["0.3.0"])
    assert m.advance_at(m.canary(), 4.5) == CLOSED


def test_a_draft_in_the_past_of_a_company_is_not_an_earlier_signed_version():
    m = NewMarket()
    m.r.store.seed_pin("tenant-c1", "SA", "sa", "0.1.0", None, None)
    m.edit(source="repo")
    m.r.store.rows[("tenant-c1", "SA")]["siteClass"] = "sandbox"
    m.company("tenant-c2", cohort="canary")
    assert m.pin_first("tenant-c1", "req:early")["status"] == "refused"
    sid = m.canary(pin=("tenant-c2",))
    assert m.pin_first("tenant-c1", "req:late")["status"] == "refused"  # the schedule does not wait for it
    assert m.advance_at(sid, 4.5) == OPEN_FOR_GENERAL


def test_a_schedule_that_serves_canary_companies_only_stays_closed():
    """An urgent first version. Completing it would make the market not new, and its general companies would never get
    this version."""
    m = NewMarket()
    m.r.index.put({**idx(4), "followUpOpen": [PID["0.3.0"]]})
    sid = m.canary(windows=m.w.cohorts()[:1])
    assert m.advance_at(sid, 3.5) == CLOSED


# --- limit 2: only pins that the registry itself made under this schedule -------------------------------------------

OTHERS = [{"changeKind": "upgrade"}, {"publishId": PID["0.2.0"]},
          {"approval": {"kind": "accountant_boundary", "ref": "approval:boundary-01", "scheduleRef": "upgrade:other"}},
          {"changedAt": stamp(T0 + HOUR - 1)}, {"changedAt": stamp(T0 + 3 * HOUR)}]


@pytest.mark.parametrize("change", OTHERS)
def test_a_pin_that_is_not_the_first_one_of_this_schedule_and_window_does_not_count(change):
    m = NewMarket()
    sid = m.canary()
    m.edit(**change)
    assert m.advance_at(sid, 4.5) == CLOSED


def test_another_approval_reference_does_not_count():
    m = NewMarket()
    sid = m.canary()
    m.edit(approval={"kind": "accountant_boundary", "ref": "approval:other", "scheduleRef": sid})
    assert m.advance_at(sid, 4.5) == CLOSED


@pytest.mark.parametrize("damage", ["no record", "another time", "a gap"])
def test_a_pin_that_only_looks_like_the_registrys_own_stops_the_step(damage):
    """Every field is right, but the registry's own history does not hold this pin."""
    m = NewMarket()
    sid = m.canary()
    if damage == "no record":
        m.r.store.history.clear()
    elif damage == "another time":
        m.edit(history=False, changedAt=stamp(T0 + HOUR))
    else:
        m.edit(pinSeq=2)
        m.r.store.rows[("tenant-c1", "SA")]["pinSeq"] = 2
    m.w.at(4.5)
    assert pu(m.w.advance, sid) == "PU-031"
    assert m.w.store.get_schedule(sid)["state"] == "scheduled" and m.r.pin("tenant-g1") is None


def test_the_schedule_record_alone_proves_nothing():
    """The record says that the company is done; the registry has no pin of this schedule for it."""
    m = NewMarket()
    m.r.store.seed_pin("tenant-c1", "SA", "sa", "0.3.0", D3, PID["0.3.0"])
    assert m.advance_at(m.canary(pin=()), 4.5) == CLOSED


def test_every_canary_company_must_be_done_also_with_first_pins():
    m = NewMarket()
    m.company("tenant-c2", cohort="canary")
    sid = m.canary(pin=("tenant-c1", "tenant-c2"))
    m.w.store.schedules[sid]["moves"].pop("tenant-c2")
    assert m.w.sched._canary_tested(m.w.store.get_schedule(sid), {"tenant-c1": T0}) is False
    assert m.advance_at(sid, 4.5) == ("held", "cohort_incomplete")


@pytest.mark.parametrize("read", ["ever_completed", "first_pins"])
@pytest.mark.parametrize("answer", ["down", "no", 0, [], {"tenant-c1": None}, {"tenant-c1": "soon"},
                                    {"tenant-c1": "2030-03-17T19:99:00Z"}, {"tenant-c1": "2030-03-17T1٩:00:00Z"},
                                    {"tenant-g1": "2030-02-30T00:00:00Z"}])
def test_without_a_clear_answer_nothing_goes_on(read, answer):
    m = NewMarket()
    sid = m.canary()

    def bad(*a):
        if answer == "down":
            raise OSError("store down")
        return answer

    setattr(m.w.store if read == "ever_completed" else m.r.reg, read, bad)
    m.w.at(4.5)
    assert pu(m.w.advance, sid) == "PU-031"
    assert m.w.store.get_schedule(sid)["state"] == "scheduled" and m.r.pin("tenant-g1") is None


def test_the_registry_gives_the_first_pins_of_one_schedule_and_one_market():
    m = NewMarket()
    m.company("tenant-c2", cohort="canary")
    sid = m.canary(pin=("tenant-c1", "tenant-c2"))
    before = dict(m.r.audit.entries)
    ask = ("0.3.0", D3, PID["0.3.0"], accountant_boundary(m.w.store.get_schedule(sid)))
    assert m.r.reg.first_pins("SA", *ask) == dict.fromkeys(("tenant-c1", "tenant-c2"), stamp(T0 + 1.5 * HOUR))
    assert m.r.reg.first_pins("AE", *ask) == {}
    assert m.r.reg.first_pins("SA", "0.2.0", D2, *ask[2:]) is None
    m.r.store.rows[("tenant-g1", "SA")]["cohort"] = "generl"
    with pytest.raises(ValueError):
        m.r.reg.first_pins("SA", *ask)
    assert m.r.audit.entries == before  # read only


# --- limit 3: 72 hours from the latest of these pins, and clocks that jump ------------------------------------------

def test_the_wait_counts_from_the_latest_first_pin():
    m = NewMarket()
    s = m.w.store.get_schedule(m.canary())
    pins = {"tenant-c1": T0 + HOUR, "tenant-c2": T0 + 2 * HOUR}
    due = T0 + 2 * HOUR + scheduler.MIN_CANARY_GAP_SECONDS
    assert m.w.sched._soaked(s, due, pins) is True and m.w.sched._soaked(s, due - 1, pins) is False


@pytest.mark.parametrize("ahead, counts_from", [(1, 2.5), (-0.4, 1.5)])
def test_when_the_two_clocks_differ_the_later_time_counts(ahead, counts_from):
    """The registry's clock runs ahead of the scheduler's, or behind it."""
    m = NewMarket()
    m.r.reg.clock = lambda: m.w.now + int(ahead * HOUR)
    s = m.w.store.get_schedule(m.canary())
    assert m.w.sched._first_pins(s) == {"tenant-c1": T0 + int(counts_from * HOUR)}


@pytest.mark.real_soak
def test_the_real_72_hours_hold_when_an_answer_came_late():
    """The canary window is 25 hours, general starts 72 hours after it, but the registry answered 4 hours after its end."""
    m = NewMarket()
    sid = m.w.create(cohorts=m.w.cohorts((1, 26), (98, 130)))["schedule"]["id"]
    m.w.at(2)
    m.w.advance(sid)
    assert m.pin_first("tenant-c1")["status"] == "moved"
    m.w.release(sid)
    real = m.r.reg.check_upgrade

    def slow(*a, **k):
        m.w.at(30)
        return real(*a, **k)

    m.r.reg.check_upgrade = slow
    m.w.advance(sid)
    assert m.advance_at(sid, 98) == ("scheduled", None)
    m.w.at(101)
    refused(m.pin_first("tenant-g1", "req:first-g"), "no_approved_version", False)
    m.w.now = T0 + 102 * HOUR - 1
    assert m.w.advance(sid)["schedule"]["state"] == "scheduled"
    assert m.advance_at(sid, 102) == OPEN_FOR_GENERAL


def test_a_clock_that_was_set_back_opens_nothing():
    m = NewMarket()
    sid = m.canary()
    assert m.advance_at(sid, 0.5) == ("scheduled", None)  # before the canary window
    refused(m.pin_first("tenant-g1", "req:back"), "no_approved_version", False)
    assert m.advance_at(sid, 4.5) == OPEN_FOR_GENERAL


def test_a_record_without_the_time_of_the_answer_does_not_count():
    m = NewMarket()
    sid = m.canary()
    m.w.store.schedules[sid]["moves"]["tenant-c1"].pop("landedAt")
    assert m.advance_at(sid, 4.5) == CLOSED


def test_a_window_in_other_digits_makes_no_schedule():
    """It would sort after every real time, and a first pin compares the window as it is stored."""
    m = NewMarket()
    windows = m.w.cohorts()
    windows[1]["end"] = "٢٠٣٠" + windows[1]["end"][4:]
    assert pu(m.w.create, cohorts=windows) == "PU-002"


# --- a missed window ------------------------------------------------------------------------------------------------

def missed():
    """The only canary company has its pin, but the schedule was released after the window had closed."""
    m = NewMarket()
    sid = m.w.create()["schedule"]["id"]
    m.w.at(1.5)
    m.w.advance(sid)
    assert m.pin_first("tenant-c1")["status"] == "moved"
    m.w.at(3.5)
    m.w.release(sid)
    assert m.advance_at(sid, 3.5) == ("held", "cohort_incomplete")
    return m, sid


def test_a_closed_window_is_never_opened_again():
    m, sid = missed()
    m.company("tenant-c9", cohort="canary")
    m.w.release(sid)
    assert m.advance_at(sid, 3.6) == ("held", "cohort_incomplete")
    refused(m.pin_first("tenant-c9", "req:late"), "no_approved_version", False)
    assert m.r.pin("tenant-c9") is None


def test_a_market_goes_on_after_a_missed_window_although_every_canary_company_has_its_pin():
    m, sid = missed()
    m.w.rollback(sid)
    s = m.w.advance(sid)["schedule"]
    assert (s["state"], list(s["leftOnTarget"])) == ("rollback_blocked", ["tenant-c1"])
    again = m.canary(start=10, pin=())  # the pin of the earlier schedule never counts
    assert m.advance_at(again, 14.5) == CLOSED
    m.w.rollback(again)
    m.w.advance(again)
    m.company("tenant-c9", cohort="canary")
    last = m.canary(start=20, pin=("tenant-c9",))
    assert m.w.sched._first_pins(m.w.store.get_schedule(last)) == {"tenant-c9": T0 + int(21.5 * HOUR)}
    assert m.advance_at(last, 24.5) == OPEN_FOR_GENERAL
    assert m.pin_first("tenant-g1", "req:first-g")["toVersion"] == "0.3.0"


def test_two_schedules_at_the_same_time():
    """The second is refused while the first is open. A first pin asked for under the first never lands under the next."""
    m = NewMarket()
    sid = m.w.create()["schedule"]["id"]
    assert pu(m.w.create) == "PU-023"
    m.w.at(1.5)
    m.w.advance(sid)
    real, new = m.r.audit.write, []

    def slow(audit_id, entry):
        m.r.audit.write = real
        real(audit_id, entry)
        m.w.rollback(sid)
        m.w.advance(sid)
        m.w.at(1.55)
        new.append(m.w.create(cohorts=m.w.cohorts((1.6, 3), (4, 8)))["schedule"]["id"])
        m.w.at(1.7)
        assert m.w.advance(new[0])["schedule"]["holdReason"] == "tenant_unpinned"

    m.r.audit.write = slow
    refused(m.pin_first("tenant-c1"), "no_approved_version", False)
    assert m.r.pin("tenant-c1") is None
    assert m.pin_first("tenant-c1", "req:first-2")["status"] == "moved"
    assert m.r.pin("tenant-c1")["approval"]["scheduleRef"] == new[0]


# --- naming a canary company is a founder's act ---------------------------------------------------------------------

def name(m, tenant, actor, cohort="canary", site="production"):
    return m.r.reg.set_row("req:name-" + tenant, tenant_id=tenant, country="SA", site_class=site, cohort=cohort,
                           schedule_ref="upgrade:any", actor=actor)


@pytest.mark.parametrize("tenant", ["tenant-new", "tenant-g1"])
def test_only_a_founder_makes_a_company_a_canary_company(tenant):
    m = NewMarket()
    rows, audits = dict(m.r.store.rows), len(m.r.audit.entries)
    refused(name(m, tenant, SVC), "actor_not_allowed", True)
    assert m.r.store.rows == rows and len(m.r.audit.entries) == audits
    assert name(m, tenant, FOUNDER)["status"] == "written"
    row = m.r.store.rows[(tenant, "SA")]
    assert (row["cohort"], row["changedBy"]["subject"]) == ("canary", FDR)


def test_the_service_still_writes_the_other_rows():
    m = NewMarket()
    assert name(m, "tenant-new", SVC, cohort="general")["status"] == "written"
    assert name(m, "tenant-c1", SVC)["status"] == "written"  # it is a canary company already
