"""CMP-059, Sam's recheck of #527 at 000c8f08: a `moving`/`sent` record whose abort failed is never blocked or rolled
back on a guess; when the earlier version is no longer allowed and the pin is not on the target, the roll-back holds
`rollback_outcome_unknown` (Medium, and the second-model read of the fix); a reconciliation of an undispatched intent
has its own audit action and id, so retrying the same advance never rewrites a committed audit entry (Medium).
Fictional data."""
import copy

import pytest

from packpublish.fakes import FakeAuditStore
from packupgrade import UpgradeError
from pu_support import HOUR, T0, World, index


class ContractAudit(FakeAuditStore):
    """Like the real AuditStore (packupgrade README open item 1): a second write of one id is a retry only when the
    body matches ignoring `at`; any other body is refused."""

    def write(self, audit_id, entry):
        old = self.entries.get(audit_id)
        if old is not None:
            strip = lambda e: {k: v for k, v in e.items() if k != "at"}  # noqa: E731
            if strip(old) != strip(entry):
                raise ValueError("same audit id, different body")
            return
        super().write(audit_id, entry)


def _world():
    w = World()
    w.registry.rows[:] = [r for r in w.registry.rows if r["tenantId"] != "tenant-c2"]
    w.audit = w.sched.audit = ContractAudit()
    return w


def _clock_jumps_after_save(w, dispatch):
    """After the save that stores the tenant `moving` with `dispatch`, the clock is past the canary window end."""
    real = w.sched._save

    def save(s):
        real(s)
        if any(m["status"] == "moving" and m.get("dispatch") == dispatch for m in s["moves"].values()):
            w.now = T0 + 3 * HOUR

    w.sched._save = save
    return real


def _abort_audit_fails(w):
    real = w.sched._audit

    def audit(audit_id, entry):
        if entry["action"].endswith("tenant_move_aborted"):
            raise OSError("audit store down")
        return real(audit_id, entry)

    w.sched._audit = audit
    return real


def _sent_record_left(w):
    """The `sent` save crosses the window end, then the abort audit fails: the record stays `moving`/`sent` and the
    mover was never called. From here the registry cannot say what became of the request."""
    sid = w.create()["schedule"]["id"]
    w.at(2.9)
    real_save, real_audit = _clock_jumps_after_save(w, "sent"), _abort_audit_fails(w)
    with pytest.raises(UpgradeError):
        w.advance(sid)
    w.sched._save, w.sched._audit = real_save, real_audit
    m = w.store.schedules[sid]["moves"]["tenant-c1"]
    assert (m["status"], m["dispatch"]) == ("moving", "sent") and w.mover.calls == []
    w.mover.cancel_down = {"tenant-c1"}
    return sid


def _held_outcome_unknown(w, sid, out):
    s = out["schedule"]
    assert s["state"] == "held" and s["holdReason"] == "rollback_outcome_unknown"
    assert s["moves"]["tenant-c1"]["status"] == "moving"  # never rolled_back, never blocked on a pin read alone
    assert [c for c in w.mover.calls if c["op"] == "rollback"] == []
    hold = [e for e in w.audit.entries.values() if e.get("reasonCode") == "rollback_outcome_unknown"]
    assert hold and hold[-1]["tenants"] == ["tenant-c1"]
    acts = w.actions()
    assert not any(a.endswith(("tenant_rollback_reconciled", "tenant_rollback_blocked", "tenant_rollback_superseded"))
                   for a in acts)


def test_a_sent_record_whose_abort_failed_holds_for_a_founder_instead_of_blocking_or_rolling_back():
    """Second-model read of #527: a pin read is not authoritative for a forward call that may still be in flight.
    Only the registry can settle it; without its answer the roll-back holds `rollback_outcome_unknown`."""
    w = _world()
    sid = _sent_record_left(w)
    w.index.indexes["SA"] = index(withdrawn=("0.2.0",))  # the roll-back target is no longer allowed
    w.rollback(sid)
    out = w.advance(sid)
    assert [c["op"] for c in w.mover.calls] == ["cancel"] and w.mover.pins["tenant-c1"] == "0.2.0"
    _held_outcome_unknown(w, sid, out)


def test_a_forward_move_that_lands_while_the_registry_is_silent_is_never_recorded_as_rolled_back():
    w = _world()
    sid = _sent_record_left(w)
    w.index.indexes["SA"] = index(withdrawn=("0.2.0",))
    w.rollback(sid)
    out = w.advance(sid)
    w.mover.pins["tenant-c1"] = "0.3.0"  # the in-flight forward call lands
    _held_outcome_unknown(w, sid, out)
    w.mover.cancel_down.clear()
    w.release(sid)  # the registry answers now, and the pin is on the target: blocked there, 0.2.0 is withdrawn
    out = w.advance(sid)
    assert out["schedule"]["state"] == "rollback_blocked"
    assert out["schedule"]["moves"]["tenant-c1"]["status"] == "rollback_blocked"


@pytest.mark.parametrize("pin", [None, "0.1.0"])
def test_an_unconfirmed_record_with_no_pin_or_a_third_version_holds_not_blocked(pin):
    w = _world()
    sid = _sent_record_left(w)
    if pin is None:
        del w.mover.pins["tenant-c1"]
    else:
        w.mover.pins["tenant-c1"] = pin
    w.index.indexes["SA"] = index(withdrawn=("0.2.0",))
    w.rollback(sid)
    _held_outcome_unknown(w, sid, w.advance(sid))


def test_a_sent_record_that_did_land_still_ends_blocked_when_the_earlier_version_is_withdrawn():
    w = _world()
    sid = _sent_record_left(w)
    w.mover.pins["tenant-c1"] = "0.3.0"  # an outcome the record cannot rule out: the pin is on the target
    w.mover.cancel_down.clear()
    w.index.indexes["SA"] = index(withdrawn=("0.2.0",))
    w.rollback(sid)
    out = w.advance(sid)
    assert out["schedule"]["state"] == "rollback_blocked"
    assert out["schedule"]["moves"]["tenant-c1"]["status"] == "rollback_blocked"


def test_an_unreadable_pin_holds_the_roll_back_instead_of_blocking_an_unreconciled_record():
    w = _world()
    sid = _sent_record_left(w)
    w.index.indexes["SA"] = index(withdrawn=("0.2.0",))
    w.rollback(sid)
    w.mover.cancel_down.clear()
    real = w.mover.current_version

    def down(*a, **k):
        raise OSError("registry down")

    w.mover.current_version = down
    out = w.advance(sid)
    assert out["schedule"]["state"] == "held" and out["schedule"]["holdReason"] == "rollback_failed"
    assert out["schedule"]["moves"]["tenant-c1"]["status"] == "moving"  # still unreconciled, never blocked
    w.mover.current_version = real
    w.release(sid)  # readable now, and the request is cancelled: the tenant never left 0.2.0
    s = w.advance(sid)["schedule"]
    assert (s["state"], s["moves"]["tenant-c1"]["status"]) == ("rolled_back", "cancelled")


def test_retrying_the_same_advance_after_a_committed_abort_audit_and_a_failed_restore_never_reuses_its_audit_id():
    """The abort audit commits and the restore write fails, leaving `moving`/`intent`. Retrying the same advance
    request reconciles it under its own audit action and id; the committed `window_ended` entry is untouched."""
    w = _world()
    sid = w.create()["schedule"]["id"]
    w.at(2.9)
    real_save = _clock_jumps_after_save(w, "intent")
    real_audit = w.sched._audit

    def audit(audit_id, entry):
        real_audit(audit_id, entry)
        if entry["action"].endswith("tenant_move_aborted"):
            w.store.fail_put = True  # the restore write after the committed abort audit fails

    w.sched._audit = audit
    rid = w.rid("adv")
    with pytest.raises(UpgradeError):
        w.advance(sid, rid=rid)
    w.sched._save, w.sched._audit, w.store.fail_put = real_save, real_audit, False
    m = w.store.schedules[sid]["moves"]["tenant-c1"]
    assert (m["status"], m["dispatch"]) == ("moving", "intent") and w.mover.calls == []
    aborted = {i: copy.deepcopy(e) for i, e in w.audit.entries.items() if e["action"].endswith("tenant_move_aborted")}
    assert [e["reasonCode"] for e in aborted.values()] == ["window_ended"]
    out = w.advance(sid, rid=rid)  # the same request again: never PU-030
    assert "tenant-c1" not in out["schedule"]["moves"] and out["schedule"]["holdReason"] == "cohort_incomplete"
    assert {i: e for i, e in w.audit.entries.items() if e["action"].endswith("tenant_move_aborted")} == aborted
    rec = [e for e in w.audit.entries.values() if e["action"].endswith("tenant_move_reconciled")]
    assert [e["reasonCode"] for e in rec] == ["dispatch_not_made"]


# Sam #527 fix-check (Medium): with the earlier version still allowed, an unconfirmed forward move is never ended on a
# pin read or on the roll-back call's `current` answer while the forward outcome is unresolved.

@pytest.mark.parametrize("pin", ["0.2.0", "0.1.0", None])
def test_an_unconfirmed_record_with_an_allowed_earlier_version_holds_until_the_registry_answers(pin):
    w = _world()
    sid = _sent_record_left(w)
    if pin is None:
        del w.mover.pins["tenant-c1"]
    else:
        w.mover.pins["tenant-c1"] = pin
    w.rollback(sid)
    out = w.advance(sid)
    _held_outcome_unknown(w, sid, out)
    assert w.store.schedules[sid]["state"] == "held"


def test_an_unconfirmed_move_that_lands_later_is_rolled_back_after_a_release():
    w = _world()
    sid = _sent_record_left(w)
    w.rollback(sid)
    _held_outcome_unknown(w, sid, w.advance(sid))
    w.mover.pins["tenant-c1"] = "0.3.0"  # the in-flight forward call lands while the schedule is held
    w.mover.cancel_down.clear()
    w.release(sid)
    out = w.advance(sid)
    assert out["schedule"]["state"] == "rolled_back"
    assert out["schedule"]["moves"]["tenant-c1"]["status"] == "rolled_back" and w.mover.pins["tenant-c1"] == "0.2.0"
