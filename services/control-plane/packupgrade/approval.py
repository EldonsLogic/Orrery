"""The two approvals stored with a schedule, checked by the registry before a pin moves (CMP-047).

The market accountant's approval of a forward move or a first pin (ADR-0093 section 8, ADR-0152, Q-657): the step-up
was spent on exactly this market, version, content, windows and request (`approval_statement`). `boundary_refusal`
computes that statement again from the record and asks the step-up service what the step-up was spent on. It still
counts when that accountant has left since, within the limits of ADR-0152, question B (`_given_before_leaving`).

The founder's approval of a scheduled roll-back (ADR-0093 section 6, Q-655, Q-792):

One founder approves one roll-back of one schedule: the step-up is spent on a digest of the schedule, the request and
the approval's refs (`action_statement`). The scheduler reads the stored approval again before every roll-back step and
the registry before every pin move. The approval names no tenant or version, so the registry also compares the move
with its own record of what the schedule moved (`pinregistry.py`, `schedule_move`). Read only. The step-up's age was
judged once, when it was spent, and is not judged here. A returned code names the rule that failed, never a value; a
port error propagates."""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone

from packpublish.canon import canonical, digest

TENANT_RE = re.compile(r"t_[a-z0-9][a-z0-9_]{1,59}[a-z0-9]")  # ADR-0099 section 1.1, always the whole string
CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
TIME_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")  # `\d` would take other digits too
FOUNDER_ROLLBACK = ("kind", "ref", "approvedBy", "stepUpRef", "reasonRef")  # the pin contract's `founderRollback`
# move states a roll-back covers: every tenant whose pin may be on the target because of this schedule
ROLL_BACK = ("moved", "moving", "unknown", "rollback_failed", "rollback_unknown")


def moment(s):
    """The UTC time that `s` names, or None when it is not exactly `YYYY-MM-DDTHH:MM:SSZ` in the digits 0 to 9, or names a
    day or an hour that does not exist. Times are compared as this, never as text."""
    try:
        ok = isinstance(s, str) and TIME_RE.fullmatch(s)
        return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) if ok else None
    except ValueError:
        return None


def derive_id(seed: str, tag: str) -> str:
    n = int.from_bytes(hashlib.sha256(f"seshna.packupgrade.{tag}\n{seed}".encode()).digest()[:16], "big")
    return "".join(CROCKFORD[(n >> (5 * i)) & 31] for i in reversed(range(26)))


def schedule_id(request_id) -> str:
    """The id of the schedule that `create` makes for this request."""
    return "upgrade:" + derive_id(request_id, "upgrade")


def approval_statement(country, target_version, content_digest, publish_id, windows, approval_ref, request_id) -> str:
    """The digest the market accountant's step-up approves at create: the exact schedule and request. The party
    that issues the step-up challenge computes it too, so the accountant attests to this schedule only."""
    return digest(canonical({"op": "upgrade_approval", "country": country, "target": target_version,
                             "contentDigest": content_digest, "publishId": publish_id, "cohorts": windows,
                             "approvalRef": approval_ref, "requestId": request_id}))


def accountant_boundary(s) -> dict:
    """The three fields the pin contract takes, from the schedule itself."""
    return {"kind": "accountant_boundary", "ref": s["approval"]["ref"], "scheduleRef": s["id"]}


def _given_before_leaving(a, market, *, stepups, trusted) -> bool:
    """Whether approval `a` was given by a former accountant of `market` before that person left (ADR-0152, question B):
    the signed list gives the end, and the verified time of the step-up is earlier. The dates in the schedule say nothing:
    the accountant did not sign them. A signer list that cannot name former accountants names none."""
    read = getattr(trusted, "former_accountant", None)
    end = moment(read(market, a["approvedBy"])) if read is not None else None
    given = moment(stepups.verify(a["stepUpRef"], a["approvedBy"])) if end is not None else None
    return given is not None and given < end


def boundary_refusal(s, schedule_ref, *, stepups, trusted):
    """None when schedule `s` holds the approval of its market's accountant, given for this schedule and unchanged
    since, else a code. The approver must be that accountant now, or have left after giving it, and never a founder."""
    a = s.get("approval") if isinstance(s, dict) else None
    if not isinstance(a, dict) or a.get("kind") != "accountant_boundary" or not all(
            isinstance(a.get(k), str) for k in ("ref", "approvedBy", "stepUpRef", "requestId")):
        return "approval_missing"
    market, who = s.get("countryCode"), a["approvedBy"]
    if trusted.founder_login(who) or not (trusted.accountant_name(market, who) or _given_before_leaving(
            a, market, stepups=stepups, trusted=trusted)):
        return "approval_invalid"
    statement = approval_statement(s.get("countryCode"), s.get("targetVersion"), s.get("contentDigest"),
                                   s.get("publishId"), s.get("cohorts"), a["ref"], a["requestId"])
    same = s.get("id") == schedule_ref == schedule_id(a["requestId"])
    return None if same and stepups.spent_on(a["stepUpRef"], a["approvedBy"]) == statement else "approval_not_bound"


def _window(s, cohort):
    """The approved window of `cohort` in schedule `s`, or None."""
    return next((c for c in s["cohorts"] if c["cohort"] == cohort), None)


def forward_refusal(s, approval, *, tenant_id, country, target_version, content_digest, publish_id, expected_version,
                    cohort, now):
    """None when schedule `s` (its approval already checked by `boundary_refusal`) is running, asks for exactly this
    pin move, and the window of `cohort`, the one in the company's registry row, is open at `now`; else a code. The
    windows are a part of what the accountant approved. The scheduler stores that it is about to move the tenant before
    it calls the registry: a call without that record is refused. The canary test and the soak are judged by the
    scheduler alone."""
    moves = s.get("moves")
    m = moves.get(tenant_id) if isinstance(moves, dict) else None
    if approval != accountant_boundary(s) or not isinstance(m, dict) or m.get("status") != "moving" \
            or m.get("fromVersion") != expected_version or (country, target_version, content_digest, publish_id) != (
                s.get("countryCode"), s.get("targetVersion"), s.get("contentDigest"), s.get("publishId")):
        return "approval_not_bound"
    window = _window(s, cohort)
    if window is None:
        return "approval_not_bound"
    if s.get("state") != "scheduled":
        return "schedule_held" if s.get("state") == "held" else "schedule_ended"
    start, end, at = moment(window["start"]), moment(window["end"]), moment(now)
    if None in (start, end, at):
        return "approval_not_bound"
    return "window_not_open" if at < start else "window_ended" if at >= end else None


def mover_id(schedule_ref, tenant_id, attempt, direction) -> str:
    """The id of the one request the scheduler makes for this company and attempt: `up` moves it, `back` rolls it back."""
    return "pinmove:" + derive_id(f"{schedule_ref}\n{tenant_id}\n{attempt}", direction)


def cancel_refusal(s, approval, *, request_id, schedule_ref, tenant_id, country, target_version, content_digest,
                   publish_id, expected_version):
    """None when the stored schedule `s` has recorded exactly this forward request for this company, else a code. It
    judges nothing again: not the approval, the schedule's state, the cohort or its window. Any of them may have changed
    since the request, and a roll-back needs its answer then too."""
    moves = s.get("moves") if isinstance(s, dict) else None
    m = moves.get(tenant_id) if isinstance(moves, dict) else None
    same = isinstance(m, dict) and s.get("id") == schedule_ref and approval == accountant_boundary(s) \
        and request_id == mover_id(schedule_ref, tenant_id, m.get("attempt"), "up") \
        and (country, target_version, content_digest, publish_id, expected_version) == (
            s.get("countryCode"), s.get("targetVersion"), s.get("contentDigest"), s.get("publishId"), m.get("fromVersion"))
    return None if same else "move_not_recorded"


def gives_first_version(s, *, tenant_id, country, cohort, now) -> bool:
    """Whether schedule `s` may give this company its first version (ADR-0152): it names the company's market and
    cohort, and either it is completed, or it waits for exactly this: the scheduler reached this cohort, found a company
    without a pin and held (`tenant_unpinned`), this company is on the cohort's list and its window is still open."""
    window = _window(s, cohort)
    if s["countryCode"] != country or window is None:
        return False
    listed = tenant_id in s["rosters"].get(cohort, {}).get("tenants", ())
    waits = s["state"] == "held" and s["holdReason"] == "tenant_unpinned" and listed
    return s["state"] == "completed" or (waits and window["start"] <= now < window["end"])


def action_statement(op, schedule_id, request_id, **refs) -> str:
    """The digest a founder's step-up approves for one release or roll-back of one schedule (single use)."""
    return digest(canonical({"op": f"{op}_approval", "schedule": schedule_id, "requestId": request_id, **refs}))


def emergency_statement(tenant_id, country, from_version, to_version, reason_ref, approval_ref, request_id) -> str:
    """The digest a founder's step-up approves for a roll-back without a schedule (Q-948): one company, one market, both
    versions, one request."""
    return digest(canonical({"op": "emergency_rollback_approval", "tenantId": tenant_id, "countryCode": country,
                             "from": from_version, "to": to_version, "reasonRef": reason_ref,
                             "approvalRef": approval_ref, "requestId": request_id}))


def founder_rollback(stored: dict) -> dict:
    """Exactly the five fields the pin contract takes, from the schedule's roll-back record."""
    return {k: stored[k] for k in FOUNDER_ROLLBACK}


def approval_refusal(s, schedule_id, *, stepups, trusted):
    """None when schedule `s` holds a founder approval given for this schedule and unchanged since, else a code. The
    statement is computed again from the record and compared with what the step-up service says this founder's step-up
    was spent on, never with the record's own `statementDigest`: whoever changes the record can change that too.
    `approval_invalid` says one thing only: a founder gave this approval, and is no longer a founder (Q-947)."""
    a = s.get("rollback") if isinstance(s, dict) else None
    if not isinstance(a, dict) or a.get("kind") != "founder_rollback" or not all(
            isinstance(a.get(k), str) for k in (*FOUNDER_ROLLBACK, "requestId")):
        return "approval_missing"
    statement = action_statement("rollback", schedule_id, a["requestId"], reasonRef=a["reasonRef"],
                                 approvalRef=a["ref"])
    if stepups.spent_on(a["stepUpRef"], a["approvedBy"]) != statement:
        return "approval_not_bound"
    return None if trusted.founder_login(a["approvedBy"]) else "approval_invalid"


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


def open_schedule_refusal(s, leaves):
    """Code or None: may a company leave version `leaves` without a schedule while `s` is its market's open one? Not
    while `s` still moves companies to that version: it would count the company as tested, or move it forward again. A
    roll-back that runs or holds is no obstacle, unless a person has put the hold on it. Asked by `emergency.py`, and by
    the pin store again inside the write."""
    if s["targetVersion"] != leaves or s["state"] == "rolling_back":
        return None
    if s["state"] != "held" or s.get("heldFrom") != "rolling_back":
        return "in_open_schedule"
    return "rollback_held" if s.get("holdReason") == "staff" else None
