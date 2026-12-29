"""CMP-047: the scheduler reads the mover's `permanent` flag (ADR-0093 section 6, Refusals). A roll-back move
refused permanently for a target cause (`ROLLBACK_BLOCKING_CODES`) ends the tenant `rollback_blocked` (final), and so
does one for the company's own settings (Q-980, `test_rollback_settings.py`); any other roll-back refusal holds `rollback_failed` and a release retries it. A forward refusal is recorded with its flag
and code and, permanent or not, holds `move_failed`; a founder's release makes a new attempt (ADR-0093 section 10
runbook). A refusal on a same-id retry of an ambiguous record (`moving`, `unknown`) leaves it `unknown`, so a
roll-back still asks the registry what became of it. Fictional data."""
import pytest

from packupgrade.pinregistry import _refusal as registry_refusal
from pu_support import World


def _refuse(w, op, tenant, refusal):
    """Make the mover refuse `op` for `tenant` with `refusal` (its answer, as the registry would send it)."""
    real = getattr(w.mover, op)

    def refusing(request_id, **kw):
        if kw["tenant_id"] == tenant:
            w.mover.calls.append({"op": op, "requestId": request_id, "tenantId": tenant})
            return dict(refusal) if isinstance(refusal, dict) else refusal
        return real(request_id, **kw)

    setattr(w.mover, op, refusing)
    return real


def _calls(w, op, tenant):
    return [c["requestId"] for c in w.mover.calls if c["op"] == op and c["tenantId"] == tenant]


def _forward_refused(refusal, status="failed"):
    w = World()
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    _refuse(w, "check_upgrade", "t_co_c1", refusal)
    s = w.advance(sid)["schedule"]
    assert s["state"] == "held" and s["holdReason"] == "move_failed"
    assert s["moves"]["t_co_c1"]["status"] == status
    return w, sid, s


PERMANENT = {"status": "refused", "code": "target_not_allowed", "permanent": True}


def test_a_permanent_forward_refusal_is_recorded_and_retried_after_release():
    """ADR-0093 section 10 runbook: a founder fixes the cause and releases, and the tenant is tried again."""
    w, sid, s = _forward_refused(PERMANENT)
    m = s["moves"]["t_co_c1"]
    assert m["permanent"] is True and m["refusalCode"] == "target_not_allowed"
    hold = [e for e in w.audit.entries.values() if e.get("reasonCode") == "move_failed"]
    assert hold[-1]["tenantId"] == "t_co_c1" and hold[-1]["permanent"] is True
    w.release(sid)
    s = w.advance(sid)["schedule"]
    ids = _calls(w, "check_upgrade", "t_co_c1")
    assert len(ids) == 2 and ids[0] != ids[1]  # a new attempt with a new mover request id
    assert s["moves"]["t_co_c1"]["attempt"] == 2


def test_after_the_window_closes_a_refused_tenant_holds_cohort_incomplete():
    w, sid, _ = _forward_refused(PERMANENT)
    w.release(sid)
    w.at(3.5)  # the canary window has closed with t_co_c1 not moved
    s = w.advance(sid)["schedule"]
    assert s["state"] == "held" and s["holdReason"] == "cohort_incomplete"


@pytest.mark.parametrize("answer", [registry_refusal("actor_not_allowed"), registry_refusal("pin_changed"),
                                    {"status": "weird"}])
def test_a_refusal_on_a_same_id_retry_of_a_lost_answer_keeps_the_tenant_unknown(answer):
    """Attempt 1 moved the pin but its answer was lost (`unknown`). The retry reuses the request id and is refused
    (for example before the registry looks up the replay): that says nothing about attempt 1, so the record stays
    `unknown`; a roll-back asks the registry, which knows that attempt 1 landed, and moves the tenant back."""
    w = World()
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    w.mover.boom_after.add("t_co_c1")
    s = w.advance(sid)["schedule"]
    assert s["moves"]["t_co_c1"]["status"] == "unknown" and w.mover.pins["t_co_c1"] == "0.3.0"
    w.release(sid)
    _refuse(w, "check_upgrade", "t_co_c1", answer)
    s = w.advance(sid)["schedule"]
    ids = _calls(w, "check_upgrade", "t_co_c1")
    assert ids[0] == ids[-1]  # the same attempt, the same request id
    m = s["moves"]["t_co_c1"]
    assert m["status"] == "unknown" and "permanent" not in m
    assert s["state"] == "held" and s["holdReason"] == "move_failed"
    w.rollback(sid)
    s = w.advance(sid)["schedule"]
    assert s["moves"]["t_co_c1"]["status"] == "rolled_back" and w.mover.pins["t_co_c1"] == "0.2.0"


def test_a_permanently_refused_tenant_is_not_rolled_back():
    w, sid, _ = _forward_refused(PERMANENT)
    w.rollback(sid)
    s = w.advance(sid)["schedule"]
    assert _calls(w, "rollback", "t_co_c1") == [] and s["moves"]["t_co_c1"]["status"] == "failed"


@pytest.mark.parametrize("refusal", [
    {"status": "refused", "code": "pin_changed", "permanent": False},
    {"status": "refused", "code": "pin_changed"},  # missing flag: today's behaviour
    {"status": "refused", "code": "pin_changed", "permanent": "true"},  # non-bool: today's behaviour
    {"status": "refused", "code": "pin_changed", "permanent": 1},
])
def test_a_transient_or_unflagged_forward_refusal_is_tried_again_after_release(refusal):
    w, sid, s = _forward_refused(refusal)
    assert s["moves"]["t_co_c1"].get("permanent") is False
    w.release(sid)
    w.advance(sid)
    ids = _calls(w, "check_upgrade", "t_co_c1")
    assert len(ids) == 2 and ids[0] != ids[1]  # a new attempt with a new mover request id


def _rolling_back():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    s = w.advance(sid)["schedule"]
    assert {s["moves"][t]["status"] for t in ("t_co_c1", "t_co_c2")} == {"moved"}
    w.rollback(sid)
    return w, sid


def test_a_permanent_roll_back_refusal_ends_the_tenant_blocked_and_frees_the_market():
    w, sid = _rolling_back()
    _refuse(w, "rollback", "t_co_c1", registry_refusal("target_not_allowed"))
    s = w.advance(sid)["schedule"]
    m = s["moves"]["t_co_c1"]
    assert m["status"] == "rollback_blocked" and m["refusalCode"] == "target_not_allowed"
    assert w.mover.pins["t_co_c1"] == "0.3.0"  # the pin stays on the target, visible
    assert s["moves"]["t_co_c2"]["status"] == "rolled_back"
    assert s["state"] == "rollback_blocked" and s.get("holdReason") is None  # final, no hold
    blocked = [e for e in w.audit.entries.values()
               if e["action"].endswith("tenant_rollback_blocked") and e["tenantId"] == "t_co_c1"]
    assert blocked and blocked[-1]["reasonCode"] == "rollback_refused_permanent"
    assert blocked[-1]["refusalCode"] == "target_not_allowed"
    assert len(_calls(w, "rollback", "t_co_c1")) == 1


@pytest.mark.parametrize("refusal", [
    {"status": "refused", "code": "pin_changed", "permanent": False},
    {"status": "refused", "code": "pin_changed"},
    {"status": "refused", "code": "pin_changed", "permanent": "yes"},
    # permanent per the registry, but about the caller or setup, not the target: a fix and a release clear them
    registry_refusal("actor_not_allowed"),
    registry_refusal("approval_invalid"),
    registry_refusal("input_invalid"),
    registry_refusal("request_reused"),
    {"status": "refused", "code": "some_new_code", "permanent": True},  # unknown code: hold, never final
    {"status": "refused", "code": "target_not_allowed", "permanent": False},  # allow-listed but not permanent
])
def test_a_transient_or_unflagged_roll_back_refusal_holds_and_is_retried_after_release(refusal):
    w, sid = _rolling_back()
    real = _refuse(w, "rollback", "t_co_c1", refusal)
    s = w.advance(sid)["schedule"]
    assert s["state"] == "held" and s["holdReason"] == "rollback_failed"
    assert s["moves"]["t_co_c1"]["status"] == "rollback_failed"
    assert s["moves"]["t_co_c1"]["refusalCode"] == refusal.get("code")
    hold = [e for e in w.audit.entries.values() if e.get("reasonCode") == "rollback_failed"]
    assert hold[-1]["refusalCodes"] == {"t_co_c1": refusal.get("code")}
    w.mover.rollback = real
    w.release(sid)
    s = w.advance(sid)["schedule"]
    assert s["moves"]["t_co_c1"]["status"] == "rolled_back" and s["state"] == "rolled_back"
    assert s["moves"]["t_co_c1"]["rollbackAttempt"] == 2 and "refusalCode" not in s["moves"]["t_co_c1"]


STRANGE = [{"status": "weird", "permanent": True}, {}, "moved", {"status": None, "code": "target_not_allowed"}]


@pytest.mark.parametrize("answer", STRANGE)
def test_a_forward_answer_that_is_neither_a_move_nor_a_refusal_is_an_unknown_outcome(answer):
    """Only `refused` says that the pin did not move (review of #843, Low 5): the same request is asked again."""
    w, sid, s = _forward_refused(answer, status="unknown")
    assert "permanent" not in s["moves"]["t_co_c1"]
    w.release(sid)
    w.advance(sid)
    ids = _calls(w, "check_upgrade", "t_co_c1")
    assert len(ids) == 2 and ids[0] == ids[1]


@pytest.mark.parametrize("answer", STRANGE)
def test_a_roll_back_answer_that_is_neither_a_move_nor_a_refusal_is_an_unknown_outcome(answer):
    w, sid = _rolling_back()
    real = _refuse(w, "rollback", "t_co_c1", answer)
    s = w.advance(sid)["schedule"]
    assert (s["holdReason"], s["moves"]["t_co_c1"]["status"]) == ("rollback_failed", "rollback_unknown")
    w.mover.rollback = real
    w.release(sid)
    s = w.advance(sid)["schedule"]
    assert (s["state"], s["moves"]["t_co_c1"]["rollbackAttempt"]) == ("rolled_back", 1)


def test_the_hold_of_a_refused_move_names_its_code():
    w, sid, _ = _forward_refused(PERMANENT)
    hold = [e for e in w.audit.entries.values() if e.get("reasonCode") == "move_failed"]
    assert (hold[-1]["refusalCode"], hold[-1]["permanent"]) == (PERMANENT["code"], True)


def test_a_refusal_code_that_is_not_a_plain_code_is_not_stored():
    w, sid, s = _forward_refused({"status": "refused", "code": "x" * 200 + "\n", "permanent": True})
    assert s["moves"]["t_co_c1"]["permanent"] is True and s["moves"]["t_co_c1"]["refusalCode"] is None
