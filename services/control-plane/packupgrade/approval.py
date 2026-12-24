"""The founder approval stored with a scheduled roll-back (CMP-047; ADR-0093 section 6, Q-655, Q-792).

One founder approves one roll-back of one schedule: the step-up is spent on a digest of the schedule, the request and
the approval's refs (`action_statement`). The scheduler reads the stored approval again before every roll-back step and
the registry before every pin move. The approval names no tenant or version, so the registry also compares the move
with its own record of what the schedule moved (`pinregistry.py`, `schedule_move`). Read only. The step-up's age was
judged once, when it was spent, and is not judged here. A returned code names the rule that failed, never a value; a
port error propagates."""
from __future__ import annotations

from packpublish.canon import canonical, digest

FOUNDER_ROLLBACK = ("kind", "ref", "approvedBy", "stepUpRef", "reasonRef")  # the pin contract's `founderRollback`
# move states a roll-back covers: every tenant whose pin may be on the target because of this schedule
ROLL_BACK = ("moved", "moving", "unknown", "rollback_failed", "rollback_unknown")


def action_statement(op, schedule_id, request_id, **refs) -> str:
    """The digest a founder's step-up approves for one release or roll-back of one schedule (single use)."""
    return digest(canonical({"op": f"{op}_approval", "schedule": schedule_id, "requestId": request_id, **refs}))


def founder_rollback(stored: dict) -> dict:
    """Exactly the five fields the pin contract takes, from the schedule's roll-back record."""
    return {k: stored[k] for k in FOUNDER_ROLLBACK}


def approval_refusal(s, schedule_id, *, stepups, trusted):
    """None when schedule `s` holds a founder approval given for this schedule and unchanged since, else a code. The
    statement is computed again from the record and compared with what the step-up service says this founder's step-up
    was spent on, never with the record's own `statementDigest`: whoever changes the record can change that too."""
    a = s.get("rollback") if isinstance(s, dict) else None
    if not isinstance(a, dict) or a.get("kind") != "founder_rollback" or not all(
            isinstance(a.get(k), str) for k in (*FOUNDER_ROLLBACK, "requestId")):
        return "approval_missing"
    if not trusted.founder_login(a["approvedBy"]):
        return "approval_invalid"
    statement = action_statement("rollback", schedule_id, a["requestId"], reasonRef=a["reasonRef"],
                                 approvalRef=a["ref"])
    return None if stepups.spent_on(a["stepUpRef"], a["approvedBy"]) == statement else "approval_not_bound"


def move_refusal(s, approval, *, tenant_id, country, to_version, expected_version):
    """None when schedule `s` (its approval already checked by `approval_refusal`) names this one pin move, else a
    code. It compares with the schedule record only, which could have been changed after the approval."""
    moves = s.get("moves")
    m = moves.get(tenant_id) if isinstance(moves, dict) else None
    if approval != founder_rollback(s["rollback"]) or s.get("countryCode") != country \
            or s.get("targetVersion") != expected_version or not isinstance(m, dict) \
            or m.get("fromVersion") != to_version or m.get("status") not in (*ROLL_BACK, "rolled_back"):
        return "approval_not_bound"
    if s.get("state") == "held":
        return "rollback_held"
    return "approval_used" if s.get("state") != "rolling_back" or m["status"] == "rolled_back" else None
