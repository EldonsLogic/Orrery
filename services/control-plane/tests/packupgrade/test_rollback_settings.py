"""CMP-047, Q-980 (both founders: option A): a roll-back that one company cannot follow, because the older pack does not
allow one of its own settings. That company stays on its version and is named; the others go back, and the market can get
a corrected pack. Real scheduler and registry, fake stores. Fictional data."""
import pytest

from packupgrade.emergency import EmergencyRollback
from packupgrade.pinregistry import _refusal as registry_refusal
from pu_support import D2, D3, FDR, FDR2, World, pack, refused as pu, staff, stamp
from test_cancel_forward import _forward_call_on_its_way
from test_first_pin_and_schedule import Market, left
from test_packupgrade_refusals import _refuse
from test_pinregistry import FOUNDER, PID, idx, refused

D4, PID4 = pack("0.4.0"), "01JD000000000000000000000D"
BLOCKED = "country_pack.upgrade.tenant_rollback_blocked"


def only_newer(*tenants):
    """The settings of `tenants` do not fit 0.2.0; they fit every later version."""
    return lambda tenant, country, pack: tenant not in tenants or pack["version"] != "0.2.0"


@pytest.fixture
def m():
    """Three canary companies on 0.3.0 and a founder's approved roll-back; the settings of t_co_c1 need 0.3.0."""
    m = Market()
    for tenant in ("t_co_c2", "t_co_c3"):
        m.company(tenant, cohort="canary")
        m.r.store.seed_pin(tenant, "SA", "sa", "0.2.0", D2, PID["0.2.0"])
    m.sid = m.w.create()["schedule"]["id"]
    m.w.at(1.5)
    m.w.advance(m.sid)
    assert {m.version(t) for t in ("t_co_c1", "t_co_c2", "t_co_c3")} == {"0.3.0"}
    m.r.settings.accepted = only_newer("t_co_c1")
    m.w.rollback(m.sid)
    return m


def statuses(s):
    return {t: x["status"] for t, x in s["moves"].items()}


def blocked(w):
    return [e for e in w.audit.entries.values() if e["action"] == BLOCKED]


def test_the_company_stays_and_is_named_and_the_others_go_back(m):
    before = m.r.pin("t_co_c1")
    s = m.w.advance(m.sid)["schedule"]
    assert statuses(s) == {"t_co_c1": "rollback_blocked", "t_co_c2": "rolled_back", "t_co_c3": "rolled_back"}
    assert s["moves"]["t_co_c1"]["refusalCode"] == "overrides_not_allowed"
    assert m.r.pin("t_co_c1") == before and m.version("t_co_c2") == m.version("t_co_c3") == "0.2.0"
    assert (s["state"], s["holdReason"], left(m.w, s)) == ("rollback_blocked", None, [])  # ended, no hold, named once
    [e] = blocked(m.w)
    assert (e["tenantId"], e["reasonCode"], e["refusalCode"], e["fromVersion"], e["toVersion"], e["scheduleId"]) == (
        "t_co_c1", "company_settings_not_allowed", "overrides_not_allowed", "0.3.0", "0.2.0", m.sid)
    assert m.w.audit.entries[s["moves"]["t_co_c1"]["rollbackAuditId"]] == e


def test_the_market_gets_a_corrected_pack_at_once_and_the_company_goes_forward_with_it(m):
    m.w.advance(m.sid)
    new = idx(4)
    new["published"].append({"version": "0.4.0", "contentDigest": D4, "publishId": PID4})
    m.r.index.put(new)
    sid = m.w.create("0.4.0", cohorts=m.w.cohorts((2, 4), (5, 9)))["schedule"]["id"]  # not refused PU-023
    m.w.at(2.5)
    s = m.w.advance(sid)["schedule"]
    assert set(statuses(s).values()) == {"moved"} and m.version("t_co_c1") == m.version("t_co_c2") == "0.4.0"


def test_a_company_that_cannot_go_back_does_not_keep_a_later_batch_from_going_back(m):
    m.w.sched.batch = 1
    states = [m.w.advance(m.sid)["schedule"]["state"] for _ in range(3)]
    assert states == ["rolling_back", "rolling_back", "rollback_blocked"]
    assert m.version("t_co_c2") == m.version("t_co_c3") == "0.2.0" and m.version("t_co_c1") == "0.3.0"


@pytest.mark.parametrize("answer", [None, "no", 0, 1, OSError("settings down")])
def test_without_a_clear_no_the_company_is_not_given_up(m, answer):
    """Only a plain `False` says that the settings do not fit. Anything else holds the roll-back, and a release tries
    the company again."""
    def unclear(tenant, country, pack):
        if tenant != "t_co_c1":
            return True
        if isinstance(answer, Exception):
            raise answer
        return answer

    m.r.settings.accepted = unclear
    s = m.w.advance(m.sid)["schedule"]
    assert (s["state"], s["holdReason"], s["moves"]["t_co_c1"]["status"]) == (
        "held", "rollback_failed", "rollback_failed")
    assert s["moves"]["t_co_c1"]["refusalCode"] == "registry_unavailable" and blocked(m.w) == []
    assert m.version("t_co_c2") == "0.2.0"
    m.r.settings.accepted = lambda *a: True
    m.w.release(m.sid)
    s = m.w.advance(m.sid)["schedule"]
    assert (s["state"], m.version("t_co_c1")) == ("rolled_back", "0.2.0")


def test_a_company_whose_audit_entry_fails_does_not_end(m):
    real = m.w.audit.write

    def failing(audit_id, entry):
        if entry["action"] == BLOCKED:
            raise OSError("audit down")
        real(audit_id, entry)

    m.w.audit.write = failing
    assert pu(m.w.advance, m.sid) == "PU-030"
    s = m.w.store.get_schedule(m.sid)
    assert s["state"] == "rolling_back" and s["moves"]["t_co_c1"]["status"] == "moved"
    m.w.audit.write = real
    s = m.w.advance(m.sid)["schedule"]
    assert s["state"] == "rollback_blocked" and s["moves"]["t_co_c1"]["status"] == "rollback_blocked"
    assert m.version("t_co_c3") == "0.2.0"


def test_a_company_whose_forward_answer_was_lost_is_named_too():
    m = Market()
    real = m.r.reg.check_upgrade

    def lost(*a, **kw):
        real(*a, **kw)
        raise OSError("answer lost")

    m.r.reg.check_upgrade = lost
    sid = m.w.create()["schedule"]["id"]
    m.w.at(1.5)
    assert statuses(m.w.advance(sid)["schedule"]) == {"t_co_c1": "unknown"} and m.version("t_co_c1") == "0.3.0"
    m.r.settings.accepted = only_newer("t_co_c1")
    m.w.rollback(sid)
    s = m.w.advance(sid)["schedule"]
    assert (s["state"], statuses(s)) == ("rollback_blocked", {"t_co_c1": "rollback_blocked"})


@pytest.mark.parametrize("answer, status", [
    (registry_refusal("overrides_not_allowed"), "rollback_blocked"),
    ({"status": "weird", "code": "overrides_not_allowed"}, "rollback_unknown"),
    ({"code": "overrides_not_allowed"}, "rollback_unknown"),
    (registry_refusal("pack_content_mismatch"), "rollback_failed"),
    (registry_refusal("registry_unavailable"), "rollback_failed")])
def test_only_the_registrys_own_refusal_for_the_settings_ends_a_company(answer, status):
    w = World()
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    w.advance(sid)
    w.rollback(sid)
    _refuse(w, "rollback", "t_co_c1", answer)
    s = w.advance(sid)["schedule"]
    assert statuses(s) == {"t_co_c1": status, "t_co_c2": "rolled_back"}
    assert s["state"] == ("rollback_blocked" if status == "rollback_blocked" else "held")


def test_a_forward_move_still_holds_when_the_settings_do_not_fit():
    """Q-980 is about a roll-back only: forward, the company keeps its older version and a person decides."""
    m = Market()
    m.r.settings.answers["t_co_c1"] = False
    sid = m.w.create()["schedule"]["id"]
    m.w.at(1.5)
    s = m.w.advance(sid)["schedule"]
    assert (s["state"], s["holdReason"], statuses(s)) == ("held", "move_failed", {"t_co_c1": "failed"})
    assert m.version("t_co_c1") == "0.2.0"


@pytest.mark.parametrize("why, version, held, status, code", [
    ("the registry gives no answer", "0.2.0", "rollback_outcome_unknown", "unknown", None),
    ("the move never happened", "0.2.0", None, "cancelled", None),
    ("somebody else put the company on the target", "0.3.0", "rollback_failed", "rollback_failed",
     "approval_not_bound")])
def test_settings_end_a_company_only_after_the_registry_has_settled_its_lost_move(why, version, held, status, code):
    """The settings of the company do not fit the older pack, and the answer to its forward move was lost. The registry's
    word on that move comes first, and the settings count only for a move that this schedule made."""
    w, r, sid, _ = _forward_call_on_its_way()
    r.settings.accepted = only_newer("t_co_c1")
    if version == "0.3.0":
        r.store.seed_pin("t_co_c1", "SA", "sa", "0.3.0", D3, PID["0.3.0"])
    if why == "the registry gives no answer":
        r.reg.cancel_upgrade = lambda *a, **k: None
    w.rollback(sid)
    s = w.advance(sid)["schedule"]
    assert (s["state"], statuses(s)) == ("held" if held else "rolled_back", {"t_co_c1": status})
    assert held is None or s["holdReason"] == held
    assert s["moves"]["t_co_c1"].get("refusalCode") == code and blocked(w) == []
    assert r.pin()["version"] == version


def test_a_founder_takes_the_company_back_alone_only_once_its_settings_fit(m):
    """Q-980 and Q-948 together: the way back for one company asks for the same settings, and a refusal costs no
    sign-in."""
    m.w.advance(m.sid)
    m.r.reg.stepups.add("stepup:em-1", FDR, stamp(m.r.reg.clock() - 10))

    def alone():
        return EmergencyRollback(m.r.reg).roll_back(
            "req:em-1", tenant_id="t_co_c1", country="SA", to_version="0.2.0", expected_version="0.3.0",
            step_up_ref="stepup:em-1", reason_ref="reason:em-01", approval_ref="appr:em-01", actor=FOUNDER)

    refused(alone(), "overrides_not_allowed", False)
    assert m.version("t_co_c1") == "0.3.0" and "stepup:em-1" not in m.r.reg.stepups.used
    m.r.settings.accepted = lambda *a: True
    assert alone()["status"] == "moved" and m.version("t_co_c1") == "0.2.0"


def test_another_founders_approval_of_the_rest_does_not_ask_the_blocked_company_again(m):
    """Q-980 and Q-947 together: the company has ended, and only the others are still to move."""
    m.w.sched.batch = 1
    m.w.advance(m.sid)
    m.w.trusted.founders.pop(FDR)
    assert pu(m.w.advance, m.sid) == "PU-013"
    again = staff(FDR2)
    m.w.sched.approve_rollback_again(m.w.rid("again"), m.sid, actor=again, step_up=m.w.bind(m.w.step_up(), FDR2),
                                     reason_ref="reason:rest-01", approval_ref="approval:rest-01")
    m.r.settings.accepted = lambda *a: True  # it would fit now, but its end is final
    for _ in range(2):
        s = m.w.advance(m.sid)["schedule"]
    assert (s["state"], statuses(s)) == ("rollback_blocked", {
        "t_co_c1": "rollback_blocked", "t_co_c2": "rolled_back", "t_co_c3": "rolled_back"})
    assert m.version("t_co_c1") == "0.3.0" and m.version("t_co_c2") == m.version("t_co_c3") == "0.2.0"
