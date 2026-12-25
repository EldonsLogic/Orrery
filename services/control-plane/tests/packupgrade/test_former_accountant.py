"""CMP-047, Q-972 (ADR-0152, question B): the approval of an accountant who has left still counts, within the limits.
Real scheduler, real registry, fictional data."""
import pytest

from packpublish.fakes import FakeTrustedSigners
from pu_support import ACC, D1, FDR, HOUR, T0, stamp
from test_first_pin_and_schedule import ACC2, Market
from test_pinregistry import PID, refused

LEFT_AT = stamp(T0 + 10 * HOUR)


def gone(m):
    m.w.trusted.accountants.clear()
    m.w.trusted.accountants[("SA", ACC2)] = "Second Fictional Accountant"


def after():
    """A completed schedule whose accountant left later, and a new company without a version."""
    m = Market()
    sid = m.completed("0.3.0")
    gone(m)
    m.w.trusted.former[("SA", ACC)] = LEFT_AT
    m.company("tenant-n")
    return m, m.w.store.schedules[sid]


def test_a_new_company_gets_the_version_that_a_former_accountant_approved():
    m, s = after()
    assert m.pin_first("tenant-n")["toVersion"] == "0.3.0"
    assert m.r.pin("tenant-n")["approval"]["scheduleRef"] == s["id"]


@pytest.mark.parametrize("listed", [True, False])
def test_a_running_schedule_goes_on_only_when_the_list_names_its_accountant(listed):
    m = Market()
    sid = m.w.create()["schedule"]["id"]
    gone(m)
    if listed:
        m.w.trusted.former[("SA", ACC)] = stamp(m.w.now + 1)
    m.w.at(1.5)
    s = m.w.advance(sid)["schedule"]
    assert (s["holdReason"], m.version("tenant-c1")) == ((None, "0.3.0") if listed else ("move_failed", "0.2.0"))
    assert s["moves"]["tenant-c1"].get("refusalCode") == (None if listed else "approval_invalid")


def spent_at(m, s):
    return m.w.stepups.refs[s["approval"]["stepUpRef"]][1]


REFUSED = {
    "revoked": lambda m, s: m.w.trusted.revoked.add(("SA", ACC)),
    "on neither list": lambda m, s: m.w.trusted.former.clear(),
    "another market": lambda m, s: m.w.trusted.former.update({("AE", ACC): m.w.trusted.former.pop(("SA", ACC))}),
    "approved after the end": lambda m, s: m.w.trusted.former.update({("SA", ACC): stamp(T0 - HOUR)}),
    "approved at the end": lambda m, s: m.w.trusted.former.update({("SA", ACC): spent_at(m, s)}),
    "a founder": lambda m, s: m.w.trusted.founders.update({ACC: "EldonsLogic"}),
    "no readable step-up": lambda m, s: setattr(m.w.stepups, "verify", lambda ref, subject: None),
    "a step-up without a proper time": lambda m, s: setattr(m.w.stepups, "verify", lambda ref, subject: "2030"),
    "an end that is only a day": lambda m, s: m.w.trusted.former.update({("SA", ACC): "2031-01-01"}),
    "an end in Arabic-Indic digits": lambda m, s: m.w.trusted.former.update({("SA", ACC): "٢٠٢٠-01-01T00:00:00Z"}),
    "an end in full-width digits": lambda m, s: m.w.trusted.former.update({("SA", ACC): "２０２０-01-01T00:00:00Z"}),
    "an end on a day that does not exist": lambda m, s: m.w.trusted.former.update({("SA", ACC): "2031-02-30T00:00:00Z"}),
    "an end at an hour that does not exist": lambda m, s: m.w.trusted.former.update({("SA", ACC): "2031-01-01T99:99:99Z"}),
    "a step-up on a day that does not exist": lambda m, s: setattr(
        m.w.stepups, "verify", lambda ref, subject: "2030-02-30T00:00:00Z"),
    "an end that is no text": lambda m, s: m.w.trusted.former.update({("SA", ACC): 2 ** 40}),
}


@pytest.mark.parametrize("why", REFUSED)
def test_outside_the_limits_the_approval_gives_nothing(why):
    m, s = after()
    REFUSED[why](m, s)
    refused(m.pin_first("tenant-n"), "approval_invalid", False)
    assert m.r.pin("tenant-n") is None


def test_the_time_is_the_step_up_never_the_date_in_the_schedule():
    m, s = after()
    m.w.trusted.former[("SA", ACC)] = stamp(T0 - HOUR)
    s["createdAt"] = stamp(T0 - 48 * HOUR)
    refused(m.pin_first("tenant-n"), "approval_invalid", False)


@pytest.mark.parametrize("down", ["verify", "former_accountant"])
def test_a_read_that_fails_refuses_for_now(down):
    m, s = after()
    setattr(m.w.stepups if down == "verify" else m.w.trusted, down, lambda *a: 1 / 0)
    refused(m.pin_first("tenant-n"), "registry_unavailable", False)
    assert m.r.pin("tenant-n") is None


def test_a_signer_list_that_cannot_name_former_accountants_gives_nothing():
    """The partner's list and its loader have no such part yet."""
    m, s = after()
    m.r.reg.trusted = FakeTrustedSigners(m.w.trusted.accountants, m.w.trusted.founders)
    refused(m.pin_first("tenant-n"), "approval_invalid", False)


def test_a_changed_schedule_is_refused_as_before():
    m, s = after()
    s["cohorts"][1]["end"] = stamp(T0 + 9 * HOUR)
    refused(m.pin_first("tenant-n"), "approval_not_bound", False)


def test_the_former_accountant_can_approve_nothing_new():
    m, s = after()
    for t in ("tenant-c1", "tenant-g1"):
        m.r.store.seed_pin(t, "SA", "sa", "0.1.0", D1, PID["0.1.0"])
    with pytest.raises(Exception) as e:
        m.w.create("0.3.0", cohorts=m.w.cohorts((11, 13), (14, 18)))
    assert e.value.code == "PU-011" and FDR in m.w.trusted.founders
