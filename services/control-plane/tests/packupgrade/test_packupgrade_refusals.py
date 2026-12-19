"""CMP-047: the scheduler reads the mover's `permanent` flag (ADR-0093 section 6, Refusals). A permanent refusal is
never tried again: a forward move holds the market on every advance without a new mover call, and a roll-back move
ends the tenant `rollback_blocked` (final). A transient refusal, or a missing or non-bool flag, keeps today's
behaviour: hold, and a founder's release makes a new attempt. Fictional data."""
import pytest

from pu_support import World


def _refuse(w, op, tenant, refusal):
    """Make the mover refuse `op` for `tenant` with `refusal` (its answer, as the registry would send it)."""
    real = getattr(w.mover, op)

    def refusing(request_id, **kw):
        if kw["tenant_id"] == tenant:
            w.mover.calls.append({"op": op, "requestId": request_id, "tenantId": tenant})
            return dict(refusal)
        return real(request_id, **kw)

    setattr(w.mover, op, refusing)
    return real


def _calls(w, op, tenant):
    return [c["requestId"] for c in w.mover.calls if c["op"] == op and c["tenantId"] == tenant]


def _forward_refused(refusal):
    w = World()
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    _refuse(w, "check_upgrade", "tenant-c1", refusal)
    s = w.advance(sid)["schedule"]
    assert s["state"] == "held" and s["holdReason"] == "move_failed"
    assert s["moves"]["tenant-c1"]["status"] == "failed"
    return w, sid, s


PERMANENT = {"status": "refused", "code": "target_not_allowed", "permanent": True}


def test_a_permanent_forward_refusal_is_recorded_and_never_tried_again():
    w, sid, s = _forward_refused(PERMANENT)
    m = s["moves"]["tenant-c1"]
    assert m["permanent"] is True and m["refusalCode"] == "target_not_allowed"
    hold = [e for e in w.audit.entries.values() if e.get("reasonCode") == "move_failed"]
    assert hold[-1]["tenantId"] == "tenant-c1" and hold[-1]["permanent"] is True
    assert len(_calls(w, "check_upgrade", "tenant-c1")) == 1
    w.release(sid)
    s = w.advance(sid)["schedule"]
    assert s["state"] == "held" and s["holdReason"] == "move_failed"  # the market stays held: roll back or fix
    assert len(_calls(w, "check_upgrade", "tenant-c1")) == 1  # no new attempt, no new mover call
    assert s["moves"]["tenant-c1"]["attempt"] == 1 and s["moves"]["tenant-c1"]["permanent"] is True


def test_a_permanently_refused_tenant_is_not_rolled_back():
    w, sid, _ = _forward_refused(PERMANENT)
    w.rollback(sid)
    s = w.advance(sid)["schedule"]
    assert _calls(w, "rollback", "tenant-c1") == [] and s["moves"]["tenant-c1"]["status"] == "failed"


@pytest.mark.parametrize("refusal", [
    {"status": "refused", "code": "pin_changed", "permanent": False},
    {"status": "refused", "code": "pin_changed"},  # missing flag: today's behaviour
    {"status": "refused", "code": "pin_changed", "permanent": "true"},  # non-bool: today's behaviour
    {"status": "refused", "code": "pin_changed", "permanent": 1},
    {"status": "weird", "permanent": True},  # the flag counts only on a refusal
])
def test_a_transient_or_unflagged_forward_refusal_is_tried_again_after_release(refusal):
    w, sid, s = _forward_refused(refusal)
    assert s["moves"]["tenant-c1"].get("permanent") is False
    w.release(sid)
    w.advance(sid)
    ids = _calls(w, "check_upgrade", "tenant-c1")
    assert len(ids) == 2 and ids[0] != ids[1]  # a new attempt with a new mover request id


def _rolling_back():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    s = w.advance(sid)["schedule"]
    assert {s["moves"][t]["status"] for t in ("tenant-c1", "tenant-c2")} == {"moved"}
    w.rollback(sid)
    return w, sid


def test_a_permanent_roll_back_refusal_ends_the_tenant_blocked_and_frees_the_market():
    w, sid = _rolling_back()
    _refuse(w, "rollback", "tenant-c1", {"status": "refused", "code": "rollback_target_not_allowed",
                                         "permanent": True})
    s = w.advance(sid)["schedule"]
    m = s["moves"]["tenant-c1"]
    assert m["status"] == "rollback_blocked" and m["refusalCode"] == "rollback_target_not_allowed"
    assert w.mover.pins["tenant-c1"] == "0.3.0"  # the pin stays on the target, visible
    assert s["moves"]["tenant-c2"]["status"] == "rolled_back"
    assert s["state"] == "rollback_blocked" and s.get("holdReason") is None  # final, no hold
    blocked = [e for e in w.audit.entries.values()
               if e["action"].endswith("tenant_rollback_blocked") and e["tenantId"] == "tenant-c1"]
    assert blocked and blocked[-1]["reasonCode"] == "rollback_refused_permanent"
    assert blocked[-1]["refusalCode"] == "rollback_target_not_allowed"
    assert len(_calls(w, "rollback", "tenant-c1")) == 1


@pytest.mark.parametrize("refusal", [
    {"status": "refused", "code": "pin_changed", "permanent": False},
    {"status": "refused", "code": "pin_changed"},
    {"status": "refused", "code": "pin_changed", "permanent": "yes"},
    {"status": "weird", "permanent": True},
])
def test_a_transient_or_unflagged_roll_back_refusal_holds_and_is_retried_after_release(refusal):
    w, sid = _rolling_back()
    real = _refuse(w, "rollback", "tenant-c1", refusal)
    s = w.advance(sid)["schedule"]
    assert s["state"] == "held" and s["holdReason"] == "rollback_failed"
    assert s["moves"]["tenant-c1"]["status"] == "rollback_failed"
    w.mover.rollback = real
    w.release(sid)
    s = w.advance(sid)["schedule"]
    assert s["moves"]["tenant-c1"]["status"] == "rolled_back" and s["state"] == "rolled_back"
    assert s["moves"]["tenant-c1"]["rollbackAttempt"] == 2


def test_a_refusal_code_that_is_not_a_plain_code_is_not_stored():
    w, sid, s = _forward_refused({"status": "refused", "code": "x" * 200 + "\n", "permanent": True})
    assert s["moves"]["tenant-c1"]["permanent"] is True and s["moves"]["tenant-c1"]["refusalCode"] is None
