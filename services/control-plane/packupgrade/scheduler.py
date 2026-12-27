"""Tenant upgrade scheduling for a published country pack version (CMP-053, Tier 3 compliance).

create (market accountant boundary approval, Q-657) -> advance per cohort window (canary, then general) ->
completed; hold (founder or market accountant) and release (founder) of a running or rolling-back schedule; roll-back
(one founder, fresh step-up, reason, Q-655) moves every tenant this schedule moved back to the version it came from
while that version is still allowed. At most one schedule per market is open at a time.

Rules: a schedule names a market and a published version only, never a tenant list or a value; cohorts come from
the registry rows, never from the caller (CMP39-T49). Every state change and every tenant pin move is audited
before it happens; a failed audit write refuses it (Q-656). Any move that fails, a cohort window that closes with
tenants left, a registry row that does not match, a tenant already above the target, or a target that is no longer
allowed holds the schedule, audited with the Actor of the call that hit it (staff or service). Step-ups are
verified through the StepUpVerifier port (the verified authTime, never the caller's); the accountant's approval
step-up is bound to the exact schedule it approves (a statement digest) and is single use; a founder's release or
roll-back step-up is spent the same way (hold only verifies). A target whose publish id has an open follow-up
stops at the canary cohort (ADR-0071 section 4, Q-657); every other schedule names canary, then general (CMP-059,
Q-761). Audit entries of tenant moves go to the platform security stream only; this port never writes a tenant
audit. Pins are written only by the registry's pin mover (CMP-047, `check_upgrade`); this module never writes a
pin, a registry row or the floor.
Design: ADR-0071 section 3.2 (Proposed), ADR-0093 (Proposed, PR #520) for the scheduling rules, and
contracts/country-pack-store.md assumption 14 of CMP-047 (check_upgrade)."""
from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

from packpublish.canon import REF_RE, SUBJECT_RE, canonical, digest, semver

from .approval import (ROLL_BACK, TENANT_RE, accountant_boundary, action_statement, approval_refusal,
                       approval_statement, derive_id as _derive_id, founder_rollback, moment, mover_id,
                       schedule_id as _schedule_id)
from .errors import UpgradeError

STEP_UP_SECONDS = 300
MARKETS = ("SA", "AE", "EG", "QA")
# Minimum soak (ADR-0093 section 2.1, CMP-059). The canary window lasts at least 24 h. `general` starts at least 72 h
# after it ends, and moves no tenant before 72 h after the latest canary landing (`landedAt`; a call in flight at the
# window end can land after it). 72 h always overlap working time in every market, public holidays aside.
# A change needs an ADR amendment.
MIN_CANARY_SECONDS = 86400
MIN_CANARY_GAP_SECONDS = 259200
COHORTS = ("canary", "general")  # rollout order; the registry row schema's cohort enum
REFUSAL_CODE_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}\Z")
# Mover refusal codes that may end a roll-back tenant `rollback_blocked` (final) when marked permanent: target causes
# only (ADR-0093 section 6: target not allowed, or the version the tenant is on does not allow going back to it). Every
# other refusal but the one below, permanent or not, holds `rollback_failed`, so a fix and a release clear it.
ROLLBACK_BLOCKING_CODES = frozenset({"target_not_allowed", "outside_compatibility_range", "migration_required"})
# The registry's refusal when the older version does not allow one of the company's own settings. The company could change
# the setting, so it is not permanent, but a roll-back does not wait for that (Q-980, option A).
ROLLBACK_SETTINGS_CODE = "overrides_not_allowed"
DONE = ("moved", "current")
# at most one schedule per market is in one of these states (the store enforces it on every write)
OPEN = ("scheduled", "held", "rolling_back")
UNREAD = object()


@dataclass(frozen=True)
class Actor:
    """Who acts. It must be built from verified claims (the caller's authenticated session or service credential);
    no port here re-verifies `kind` or `token_id`. The `token_id` of a session is `session_ref` of its id."""
    subject: str  # staff-realm or service subject (never an email)
    token_id: str
    kind: str = "staff"  # "staff" or "service"


def session_ref(token_id: str) -> str:
    """Identity's token id (`jti`) as the `ref` that actors, records and the contract need. Identity's ids can begin with
    `-` or `_`, a `ref` cannot: the bare id would refuse about one session in 32. The publisher writes the same form in
    `packpublish/workflow.py` (`Actor.token_ref`, WEB-050). Its `Actor` takes the bare id, the one here the formed one."""
    _check(isinstance(token_id, str) and token_id != "", "PU-001")
    return "jti:" + token_id


def _check(cond, code):
    if not cond:
        raise UpgradeError(code)


def _port(code, fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except UpgradeError:
        raise
    except Exception:
        raise UpgradeError(code) from None


def _closed(fn):
    """Any unexpected exception from a public call is a refusal, never a crash or a partial result."""
    def wrapper(*a, **k):
        try:
            return fn(*a, **k)
        except UpgradeError:
            raise
        except Exception:
            raise UpgradeError("PU-001") from None
    wrapper.__name__, wrapper.__doc__ = fn.__name__, fn.__doc__
    return wrapper


def _stamp(t: int) -> str:
    return datetime.fromtimestamp(t, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _secs(s) -> int:
    t = moment(s)
    _check(t is not None, "PU-002")
    return int(t.timestamp())


def _ref(x) -> bool:
    return isinstance(x, str) and bool(REF_RE.match(x))


def _refusal(r) -> tuple:
    """(permanent, code) of a mover answer (ADR-0093 section 6, Refusals). Permanent only for a `refused` answer whose
    `permanent` is exactly True; a missing or non-bool flag, or any other answer, is transient (retried after a
    release, as before CMP-047). The code is kept only when it is a plain code, else None."""
    if not isinstance(r, dict):
        return False, None
    code = r.get("code")
    return (r.get("status") == "refused" and r.get("permanent") is True,
            code if isinstance(code, str) and REFUSAL_CODE_RE.match(code) else None)


def _blocked_reason(r):
    """Why the refused roll-back `r` ends its tenant `rollback_blocked` (the audit's `reasonCode`), else None: hold."""
    permanent, code = _refusal(r)
    if permanent and code in ROLLBACK_BLOCKING_CODES:
        return "rollback_refused_permanent"
    if code == ROLLBACK_SETTINGS_CODE and r.get("status") == "refused":
        return "company_settings_not_allowed"
    return None


def _who(a: Actor) -> dict:
    return {"kind": a.kind, "subject": a.subject, "tokenId": a.token_id}


class UpgradeScheduler:
    def __init__(self, *, trusted, audit, store, index, registry, mover, stepups,
                 clock: Callable[[], int], service_subjects=("svc:pack-scheduler",), batch: int = 50):
        self.trusted, self.audit, self.store, self.index, self.stepups = trusted, audit, store, index, stepups
        self.registry, self.mover, self.clock = registry, mover, clock
        self.services, self.batch = frozenset(service_subjects), batch

    # checks ------------------------------------------------------------------------------------------------
    def _request(self, request_id, actor):
        _check(_ref(request_id) and isinstance(actor, Actor) and actor.kind in ("staff", "service")
               and isinstance(actor.subject, str) and SUBJECT_RE.match(actor.subject) and _ref(actor.token_id), "PU-001")

    def _replay(self, request_id, fp):
        prior = _port("PU-031", self.store.get_request, request_id)
        if prior is None:
            return None
        _check(prior[0] == fp, "PU-040")
        return {**prior[1], "replayed": True}

    def _founder(self, actor) -> bool:
        return actor.kind == "staff" and bool(_port("PU-031", self.trusted.founder_login, actor.subject))

    def _accountant(self, market, subject) -> bool:
        name = _port("PU-031", self.trusted.accountant_name, market, subject)
        return isinstance(name, str) and bool(name.strip()) and not _port("PU-031", self.trusted.founder_login, subject)

    def _fresh(self, step_up, subject, not_theirs="PU-012"):
        """The step-up must be one the identity service verified for `subject` (else `not_theirs`), and its verified
        authTime, never the caller's, must be at most 300 s old (else PU-012)."""
        _check(isinstance(step_up, dict) and set(step_up) == {"ref", "authTime"} and _ref(step_up["ref"])
               and moment(step_up["authTime"]) is not None, "PU-012")
        verified = _port("PU-012", self.stepups.verify, step_up["ref"], subject)
        _check(moment(verified) is not None, not_theirs)
        _check(0 <= self.clock() - _secs(verified) <= STEP_UP_SECONDS, "PU-012")

    def _load(self, schedule_id) -> dict:
        _check(_ref(schedule_id), "PU-001")
        s = _port("PU-031", self.store.get_schedule, schedule_id)
        _check(isinstance(s, dict), "PU-022")
        return s

    def _target_entry(self, country, version):
        """The published index entry for the version, or None when it is not allowed (absent, withdrawn, below
        the floor)."""
        raw = _port("PU-031", self.index.latest_index, country)
        if raw is None:
            return None, None
        idx = _port("PU-031", json.loads, raw)
        if idx.get("countryCode") != country:
            return None, idx
        hit = next((e for e in idx["published"] if e["version"] == version), None)
        if hit is None or any(w["version"] == version for w in idx["withdrawn"]) \
                or semver(version) < semver(idx["floor"]):
            return None, idx
        return hit, idx

    def _no_tenant_above(self, country, target_version):
        """Refuse (PU-021) a target below the newest version any tenant of the market is pinned to."""
        top = semver(target_version)
        for c in COHORTS:
            rows = _port("PU-031", self.registry.cohort_rows, country, c)
            _check(self._rows_ok(rows, country, c), "PU-031")
            for r in rows:
                cur = _port("PU-031", self.mover.current_version, r["tenantId"], country)
                if cur is not None:
                    _check(_port("PU-031", semver, cur) <= top, "PU-021")

    def _cohorts(self, cohorts) -> list:
        _check(isinstance(cohorts, list) and 0 < len(cohorts) <= len(COHORTS), "PU-002")
        out, last_end, now = [], None, self.clock()
        for c in cohorts:
            _check(isinstance(c, dict) and set(c) == {"cohort", "start", "end"} and c["cohort"] in COHORTS, "PU-002")
            start, end = _secs(c["start"]), _secs(c["end"])
            _check(now <= start < end and (last_end is None or start >= last_end), "PU-002")
            out.append({"cohort": c["cohort"], "start": c["start"], "end": c["end"]})
            last_end = end
        names = [c["cohort"] for c in out]
        _check(len(set(names)) == len(names) and names == sorted(names, key=COHORTS.index), "PU-002")
        _check(names[0] == "canary", "PU-002")  # a canary cohort is mandatory (ADR-0093 section 2, Q-761, CMP-059)
        # a canary that is too short, or followed at once by general, tests nothing (ADR-0093 section 2.1)
        _check(_secs(out[0]["end"]) - _secs(out[0]["start"]) >= MIN_CANARY_SECONDS, "PU-002")
        _check(len(out) < 2 or _secs(out[1]["start"]) - _secs(out[0]["end"]) >= MIN_CANARY_GAP_SECONDS, "PU-002")
        return out

    # writes -------------------------------------------------------------------------------------------------
    def _audit(self, audit_id, entry):
        _port("PU-030", self.audit.write, audit_id, entry)

    def _save(self, s):
        """Intermediate compare-and-set write (no request record). A hold or roll-back committed since the
        schedule was loaded makes it fail, so nothing further moves."""
        seq = s["seq"]
        s["seq"] = seq + 1
        _port("PU-031", self.store.put_schedule, s["id"], seq, s, None, None, None)

    def _commit(self, s, expected_seq, request_id, fp, result):
        _port("PU-031", self.store.put_schedule, s["id"], expected_seq, s, request_id, fp, result)
        return copy.deepcopy(result)

    def _no_other_open(self, s):
        """Refuse (PU-023) while another schedule of the same market is open."""
        other = _port("PU-031", self.store.open_schedule, s["countryCode"])
        _check(other is None or other == s["id"], "PU-023")

    def _commit_opening(self, s, expected_seq, request_id, fp, result):
        """Commit a write that leaves `s` open. The store refuses it atomically when another schedule of the
        market is open; that race is reported as PU-023, any other failure as PU-031."""
        try:
            return self._commit(s, expected_seq, request_id, fp, result)
        except UpgradeError:
            self._no_other_open(s)
            raise

    def _transition(self, s, request_id, actor, to_state, action, **extra) -> str:
        """Audit a schedule-level state change first, then apply it to `s` in memory. Returns the audit id."""
        audit_id = "audit:" + _derive_id(request_id, f"upgrade.{action}.{s['seq']}")
        self._audit(audit_id, {"action": f"country_pack.upgrade.{action}", "at": _stamp(self.clock()),
                               "scheduleId": s["id"], "countryCode": s["countryCode"],
                               "targetVersion": s["targetVersion"], "fromState": s["state"], "toState": to_state,
                               **extra, "actor": _who(actor)})
        s["state"] = to_state
        s["auditIds"].append(audit_id)
        return audit_id

    # 1. create ----------------------------------------------------------------------------------------------
    @_closed
    def create(self, request_id: str, *, country: str, target_version: str, cohorts: list, actor: Actor,
               approval: dict) -> dict:
        """approval: {signerId, ref, stepUp: {ref, authTime}} from the market accountant (Q-657); the step-up must be
        verified as the signer's own (else PU-011), so a founder cannot sign for the accountant. The actor is a
        founder or that accountant. Returns {schedule, auditId, replayed}."""
        self._request(request_id, actor)
        _check(country in MARKETS and isinstance(target_version, str), "PU-001")
        _check(isinstance(approval, dict) and set(approval) == {"signerId", "ref", "stepUp"}
               and isinstance(approval["signerId"], str) and SUBJECT_RE.match(approval["signerId"])
               and _ref(approval["ref"]), "PU-001")
        _check(isinstance(cohorts, list), "PU-002")
        fp = digest(canonical({"op": "create", "country": country, "target": target_version, "cohorts": cohorts,
                               "actor": _who(actor), "approval": approval}))
        done = self._replay(request_id, fp)  # before the time checks: a late retry replays, it is not refused
        if done:
            return done
        windows = self._cohorts(cohorts)
        _check(self._accountant(country, approval["signerId"]), "PU-011")
        _check(self._founder(actor) or (actor.kind == "staff" and self._accountant(country, actor.subject)), "PU-011")
        _check(approval["signerId"] != actor.subject or not self._founder(actor), "PU-011")
        self._fresh(approval["stepUp"], approval["signerId"], not_theirs="PU-011")
        hit, idx = self._target_entry(country, target_version)
        _check(hit is not None, "PU-021")
        # an empty canary cohort would pass vacuously and let `general` move every tenant untested
        canary_rows = _port("PU-031", self.registry.cohort_rows, country, "canary")
        _check(self._rows_ok(canary_rows, country, "canary"), "PU-031")
        _check(len(canary_rows) > 0, "PU-002")
        # canary, then general; a target with an open follow-up names canary only (ADR-0093 section 2,
        # ADR-0071 section 4, Q-657, Q-761, CMP-059)
        wanted = ["canary"] if hit["publishId"] in idx["followUpOpen"] else list(COHORTS)
        _check([w["cohort"] for w in windows] == wanted, "PU-002")
        self._no_tenant_above(country, target_version)
        now = self.clock()
        _check(_port("PU-031", self.store.open_schedule, country) is None, "PU-023")
        # after every check, so a create refused by a check keeps the step-up; it approves this schedule only, once.
        # A failure in the audit or schedule write below leaves it spent: retry with the same request id.
        statement = approval_statement(country, target_version, hit["contentDigest"], hit["publishId"], windows,
                                       approval["ref"], request_id)
        _check(_port("PU-011", self.stepups.consume, approval["stepUp"]["ref"], approval["signerId"], statement) is True,
               "PU-011")
        s = {"v": 1, "typ": "country_pack_upgrade_schedule", "id": _schedule_id(request_id),
             "countryCode": country, "targetVersion": target_version, "contentDigest": hit["contentDigest"],
             "publishId": hit["publishId"], "indexSeqAtSchedule": idx["indexSeq"], "cohorts": windows,
             "approval": {"kind": "accountant_boundary", "ref": approval["ref"], "approvedBy": approval["signerId"],
                          "stepUpRef": approval["stepUp"]["ref"], "requestId": request_id,
                          "statementDigest": statement},
             "createdBy": _who(actor), "createdAt": _stamp(now), "state": None, "holdReason": None, "heldFrom": None,
             "stoppedAt": None, "rollback": None, "moves": {}, "rosters": {}, "lateJoiners": {}, "leftOnTarget": {}, "auditIds": [],
             "seq": 0}
        audit_id = self._transition(s, request_id, actor, "scheduled", "schedule",
                                    cohorts=copy.deepcopy(windows), approvalRef=approval["ref"])
        s["seq"] = 1
        return self._commit_opening(s, 0, request_id, fp, {"schedule": s, "auditId": audit_id, "replayed": False})

    # 2. hold, release, roll-back ----------------------------------------------------------------------------
    def _staff_change(self, request_id, schedule_id, actor, step_up, op, refs: dict, allowed_states, who):
        self._request(request_id, actor)
        _check(all(_ref(v) for v in refs.values()), "PU-001")
        fp = digest(canonical({"op": op, "schedule": schedule_id, "actor": _who(actor), "stepUp": step_up, **refs}))
        done = self._replay(request_id, fp)
        if done:
            return None, done
        s = self._load(schedule_id)
        _check(s["state"] in allowed_states, "PU-020")
        _check(who(s), "PU-011")
        self._fresh(step_up, actor.subject)
        return s, fp

    def _spend(self, step_up, actor, statement) -> str:
        """Spend a verified founder step-up on one release or roll-back (after every check, before the writes; a
        failed write is retried with the same request id). Hold stays verify-only: stopping moves is never harder."""
        _check(_port("PU-012", self.stepups.consume, step_up["ref"], actor.subject, statement) is True, "PU-012")
        return statement

    @_closed
    def hold(self, request_id: str, schedule_id: str, *, actor: Actor, step_up: dict, reason_ref: str) -> dict:
        """A founder or the market accountant stops all further moves, forward or back, until a founder releases it.
        It also replaces the schedule's own `tenant_unpinned` hold, because companies get first pins under that one
        (ADR-0152)."""
        s, fp = self._staff_change(request_id, schedule_id, actor, step_up, "hold", {"reasonRef": reason_ref},
                                   ("scheduled", "rolling_back", "held"), lambda s: self._founder(actor) or (
                                       actor.kind == "staff" and self._accountant(s["countryCode"], actor.subject)))
        if s is None:
            return fp
        _check(s["state"] != "held" or s["holdReason"] == "tenant_unpinned", "PU-020")
        seq, held_from, was = s["seq"], s["state"], {}
        if held_from == "held":
            held_from, was = s["heldFrom"], {"heldFor": s["holdReason"]}
        audit_id = self._transition(s, request_id, actor, "held", "hold", reasonRef=reason_ref, reasonCode="staff",
                                    **was)
        s.update(holdReason="staff", heldFrom=held_from, seq=seq + 1,
                 stoppedAt=max(_stamp(self.clock()), s.get("stoppedAt") or ""))  # never earlier than a stop before it
        return self._commit(s, seq, request_id, fp, {"schedule": s, "auditId": audit_id, "replayed": False})

    @_closed
    def release(self, request_id: str, schedule_id: str, *, actor: Actor, step_up: dict, reason_ref: str) -> dict:
        """One founder with a fresh step-up; the schedule goes back to the state it was held from (a held roll-back
        stays a roll-back) and refused tenants are tried again on the next advance (a new attempt; a tenant whose
        outcome is unknown repeats the same attempt)."""
        s, fp = self._staff_change(request_id, schedule_id, actor, step_up, "release", {"reasonRef": reason_ref},
                                   ("held",), lambda s: self._founder(actor))
        if s is None:
            return fp
        statement = self._spend(step_up, actor, action_statement("release", s["id"], request_id, reasonRef=reason_ref))
        seq = s["seq"]
        back_to = "rolling_back" if s.get("heldFrom") == "rolling_back" else "scheduled"
        audit_id = self._transition(s, request_id, actor, back_to, "release", reasonRef=reason_ref,
                                    heldFor=s["holdReason"], statementDigest=statement)
        s.update(holdReason=None, heldFrom=None, seq=seq + 1)
        return self._commit(s, seq, request_id, fp, {"schedule": s, "auditId": audit_id, "replayed": False})

    @_closed
    def rollback(self, request_id: str, schedule_id: str, *, actor: Actor, step_up: dict, reason_ref: str,
                 approval_ref: str) -> dict:
        """One founder, fresh step-up, written reason (Q-655). Stops forward moves at once; the next advance moves
        every tenant this schedule moved back to its earlier version, outside any window."""
        s, fp = self._staff_change(request_id, schedule_id, actor, step_up, "rollback",
                                   {"reasonRef": reason_ref, "approvalRef": approval_ref},
                                   ("scheduled", "held", "completed"), lambda s: self._founder(actor))
        if s is None:
            return fp
        _check(s.get("heldFrom") != "rolling_back", "PU-020")  # a held roll-back is released, not re-approved
        self._no_other_open(s)  # a completed schedule is not reopened over a newer open one
        # this stop is later than every completed schedule, also when the clock was set back (`stopped_after`)
        newest = _port("PU-031", lambda: max(["", *(d["createdAt"] for c in COHORTS if (
            d := self.store.last_completed(s["countryCode"], c)))]))
        statement = self._spend(step_up, actor, action_statement("rollback", s["id"], request_id,
                                                                 reasonRef=reason_ref, approvalRef=approval_ref))
        seq = s["seq"]
        audit_id = self._transition(s, request_id, actor, "rolling_back", "rollback", reasonRef=reason_ref,
                                    approvalRef=approval_ref)
        s.update(seq=seq + 1, stoppedAt=max(_stamp(self.clock()), newest),
                 rollback=self._approval(request_id, actor, step_up, reason_ref, approval_ref, statement))
        return self._commit_opening(s, seq, request_id, fp, {"schedule": s, "auditId": audit_id, "replayed": False})

    @staticmethod
    def _approval(request_id, actor, step_up, reason_ref, approval_ref, statement) -> dict:
        return {"kind": "founder_rollback", "ref": approval_ref, "approvedBy": actor.subject,
                "stepUpRef": step_up["ref"], "reasonRef": reason_ref, "requestId": request_id,
                "statementDigest": statement}

    @_closed
    def approve_rollback_again(self, request_id: str, schedule_id: str, *, actor: Actor, step_up: dict,
                               reason_ref: str, approval_ref: str) -> dict:
        """Another founder approves the rest of a running roll-back, when the founder who approved it is no longer one
        (Q-947): fresh step-up and written reason, as for `rollback`. The new approval replaces the stored one for the
        companies that are still to move. An approval that still counts is not replaced (`PU-020`), and a missing or
        changed one is not repaired (`PU-013`). A held roll-back stays held until a founder releases it."""
        s, fp = self._staff_change(request_id, schedule_id, actor, step_up, "rollback_again",
                                   {"reasonRef": reason_ref, "approvalRef": approval_ref},
                                   ("rolling_back", "held"), lambda s: self._founder(actor))
        if s is None:
            return fp
        _check(s["state"] == "rolling_back" or s["heldFrom"] == "rolling_back", "PU-020")
        code = _port("PU-031", approval_refusal, s, schedule_id, stepups=self.stepups, trusted=self.trusted)
        _check(code is not None, "PU-020")
        _check(code == "approval_invalid", "PU-013")
        statement = self._spend(step_up, actor, action_statement("rollback", s["id"], request_id,
                                                                 reasonRef=reason_ref, approvalRef=approval_ref))
        old, seq = s["rollback"], s["seq"]
        audit_id = self._transition(s, request_id, actor, s["state"], "rollback_again", reasonRef=reason_ref,
                                    approvalRef=approval_ref,
                                    replaces={"approvalRef": old["ref"], "approvedBy": old["approvedBy"]})
        for m in s["moves"].values():
            if m["status"] in ROLL_BACK and "rollbackAttempt" in m:
                m["rollbackAttempt"] += 1  # the registry keeps the earlier request id for the earlier approval
        s.update(seq=seq + 1, rollback=self._approval(request_id, actor, step_up, reason_ref, approval_ref, statement))
        return self._commit(s, seq, request_id, fp, {"schedule": s, "auditId": audit_id, "replayed": False})

    # 3. advance (the scheduler tick) ------------------------------------------------------------------------
    @_closed
    def advance(self, request_id: str, schedule_id: str, *, actor: Actor) -> dict:
        """Run one step: roll-back moves when rolling back, else the moves due in the open cohort window. Returns
        {schedule, moved, auditIds, replayed}.

        Before each forward pin move the tenant's intent ("moving", with the version it is on) is written with a
        compare-and-set, so a hold or roll-back that lands meanwhile stops the move, and a tenant whose move
        outcome is unknown is still tracked and rolled back. Mover request ids are stable per tenant and attempt
        (a new attempt only after a known refusal; an `unknown` record repeats its attempt), so a retry replays the registry's earlier result."""
        self._request(request_id, actor)
        _check((actor.kind == "service" and actor.subject in self.services) or actor.kind == "staff", "PU-001")
        fp = digest(canonical({"op": "advance", "schedule": schedule_id, "actor": _who(actor)}))
        done = self._replay(request_id, fp)
        if done:
            return done
        _check(actor.kind == "service" or self._founder(actor), "PU-011")
        s = self._load(schedule_id)
        _check(s["state"] in ("scheduled", "rolling_back"), "PU-020")
        if s["state"] == "rolling_back":  # before anything is written: no approval, no tenant ends a state
            _check(_port("PU-031", approval_refusal, s, schedule_id, stepups=self.stepups,
                         trusted=self.trusted) is None, "PU-013")
        ids, moved = [], []
        self._reconcile_undispatched(s, request_id, actor, ids)
        if s["state"] == "rolling_back":
            self._roll_back_step(s, request_id, actor, ids, moved)
        else:
            self._forward_step(s, request_id, actor, ids, moved)
        seq = s["seq"]
        s["seq"] = seq + 1
        return self._commit(s, seq, request_id, fp,
                            {"schedule": s, "moved": moved, "auditIds": ids, "replayed": False})

    def _auto_hold(self, s, request_id, actor, reason, ids, **extra):
        held_from = s["state"]
        ids.append(self._transition(s, request_id, actor, "held", "hold", reasonCode=reason, **extra))
        s.update(holdReason=reason, heldFrom=held_from)

    @staticmethod
    def _mover_id(s, tenant, direction, attempt):
        return mover_id(s["id"], tenant, attempt, direction)

    def _forward_step(self, s, request_id, actor, ids, moved):
        country = s["countryCode"]
        hit, idx = self._target_entry(country, s["targetVersion"])
        if hit is None or (hit["contentDigest"], hit["publishId"]) != (s["contentDigest"], s["publishId"]):
            return self._auto_hold(s, request_id, actor, "target_not_allowed", ids)
        now = self.clock()
        if not s["cohorts"] or s["cohorts"][0]["cohort"] != "canary":  # a schedule stored before CMP-059
            return self._auto_hold(s, request_id, actor, "canary_missing", ids)
        w = s["cohorts"]  # a stored schedule is re-checked against the soak values too (ADR-0093 section 2.1)
        if _secs(w[0]["end"]) - _secs(w[0]["start"]) < MIN_CANARY_SECONDS or (
                len(w) > 1 and _secs(w[1]["start"]) - _secs(w[0]["end"]) < MIN_CANARY_GAP_SECONDS):
            return self._auto_hold(s, request_id, actor, "soak_too_short", ids)
        first = {}  # the first pins that are the canary test, only for a market's very first version
        for c in s["cohorts"]:
            start, end = _secs(c["start"]), _secs(c["end"])
            if now < start:
                return None  # earlier cohorts are complete; nothing is due yet
            if c["cohort"] != "canary" and hit["publishId"] in idx["followUpOpen"]:
                return self._auto_hold(s, request_id, actor, "follow_up_open", ids)  # stops at canary
            rows = _port("PU-031", self.registry.cohort_rows, country, c["cohort"])
            if not self._rows_ok(rows, country, c["cohort"]):
                return self._auto_hold(s, request_id, actor, "registry_mismatch", ids)
            pending = self._cohort_pending(s, request_id, actor, c["cohort"], [r["tenantId"] for r in rows],
                                           closed=now >= end, ids=ids)
            in_rows = {r["tenantId"] for r in rows}
            missing = sorted(t for t in s["rosters"][c["cohort"]]["tenants"]
                             if t not in in_rows and s["moves"].get(t, {}).get("status") not in DONE)
            if missing:  # a roster tenant that is neither done nor in the answer is never skipped silently
                return self._auto_hold(s, request_id, actor, "registry_mismatch", ids, missingTenants=missing)
            if now >= end:
                if c["cohort"] == "canary" and not s["rosters"]["canary"]["tenants"]:
                    return self._auto_hold(s, request_id, actor, "canary_empty", ids)  # nobody was upgraded first
                if pending:  # a closed window is not reopened; roll-back or a new schedule is the way out
                    return self._auto_hold(s, request_id, actor, "cohort_incomplete", ids)
                unknown = self._landing_unknown(s) if c["cohort"] == "canary" else []
                if unknown:  # a moved canary tenant with no landing time: no proof and no soak start (fail closed)
                    return self._auto_hold(s, request_id, actor, "canary_landing_unknown", ids, tenants=unknown)
                if c["cohort"] == "canary" and not self._canary_tested(s):
                    first = self._first_pins(s)
                if c["cohort"] == "canary" and not self._canary_tested(s, first):
                    return self._auto_hold(s, request_id, actor, "canary_untested", ids)  # nothing was moved first
                continue
            if c["cohort"] != "canary" and pending and not self._soaked(s, now, first):
                return None  # a canary move landed late (a mover call in flight at the window end): wait the full soak
            for tenant in pending[:self.batch]:
                if self.clock() >= end:  # a slow batch never starts a move after its window ends (soak)
                    return None
                failed = self._move(s, request_id, actor, tenant, c["cohort"], ids, moved, end)
                if failed:
                    rec = s["moves"].get(tenant) or {}
                    flag = {k: rec[k] for k in ("permanent", "refusalCode") if failed == "move_failed" and k in rec}
                    return self._auto_hold(s, request_id, actor, failed, ids, tenantId=tenant, **flag)
            return None
        ids.append(self._transition(s, request_id, actor, "completed", "complete"))
        return None

    @staticmethod
    def _landing_unknown(s) -> list:
        """Canary roster tenants stored `moved` without a `landedAt` (a record from before that field, confirmed or
        not): when the pin landed is unknown, so the move neither proves the canary nor starts the soak (ADR-0093
        section 2.1, Sam #527 recheck High). The schedule holds `canary_landing_unknown`; it never falls back to the
        window end."""
        moves = s["moves"]
        return sorted(t for t in s["rosters"]["canary"]["tenants"]
                      if moves.get(t, {}).get("status") == "moved" and type(moves[t].get("landedAt")) is not int)

    @staticmethod
    def _soaked(s, now, first=None) -> bool:
        """`general` may move tenants only `MIN_CANARY_GAP_SECONDS` after the latest canary landing (ADR-0093 section 2.1,
        Sam #527 High). A landing is the time the mover answered (`landedAt`): a call still in flight at the window end
        can land after it, so the window end alone does not bound the soak. A moved record without `landedAt` is held
        before this (`_landing_unknown`); here it fails closed (never soaked). `first`: the first pins that count as the
        test, each with its time (`_first_pins`); the latest of them counts."""
        latest = max((first or {}).values(), default=0)
        for t in s["rosters"]["canary"]["tenants"]:
            m = s["moves"].get(t, {})
            if m.get("status") == "moved":
                at = m.get("landedAt")
                if type(at) is not int:
                    return False
                latest = max(latest, at)
        return now >= latest + MIN_CANARY_GAP_SECONDS if latest else True

    @staticmethod
    def _canary_tested(s, first=None) -> bool:
        """`general` may start only when every canary roster tenant is done and at least one was moved by this
        schedule (ADR-0093 section 2). A tenant already on the target (`current`) tested nothing, and a move counts
        only when `confirmed` is exactly True: False, a missing key (a legacy record) or any other value does not. In a
        market's very first version a first pin counts too (`first`, from `_first_pins`)."""
        tenants = s["rosters"]["canary"]["tenants"]
        statuses = [s["moves"].get(t, {}).get("status") for t in tenants]
        confirmed = any(s["moves"].get(t, {}).get("status") == "moved" and s["moves"][t].get("confirmed") is True
                        for t in tenants)
        return bool(tenants) and all(x in DONE for x in statuses) and (confirmed or bool(first))

    def _first_pins(self, s) -> dict:
        """{canary company: the time its 72 hours start} for the first pins that count as the canary test (ADR-0152,
        question A). Only while the market never completed a schedule and none of its companies ever had another signed
        version; only pins that the registry wrote under this schedule, inside its canary window, and that are still the
        current ones. The registry says so from its own records, never this schedule. The later of the pin's own time and
        the time the registry answered the scheduler counts, so a slow write or a clock that is behind never shortens the
        wait. A schedule for canary companies only opens nothing for `general`, so nothing counts there. Without a clear
        answer the step is refused (`PU-031`)."""
        if len(s["cohorts"]) < 2:
            return {}
        done = _port("PU-031", self.store.ever_completed, s["countryCode"])
        _check(type(done) is bool, "PU-031")
        pins = None if done else _port("PU-031", self.registry.first_pins, s["countryCode"], s["targetVersion"],
                                       s["contentDigest"], s["publishId"], accountant_boundary(s))
        if pins is None:
            return {}
        _check(isinstance(pins, dict) and all(moment(at) is not None for at in pins.values()), "PU-031")
        start, end, out = _secs(s["cohorts"][0]["start"]), _secs(s["cohorts"][0]["end"]), {}
        for t in s["rosters"]["canary"]["tenants"]:
            answered = s["moves"].get(t, {}).get("landedAt")
            if t in pins and start <= _secs(pins[t]) < end and type(answered) is int:
                out[t] = max(_secs(pins[t]), answered)
        return out

    def _cohort_pending(self, s, request_id, actor, cohort, tenants, *, closed, ids) -> list:
        """While the window is open, every tenant seen in the cohort joins its roster. The first advance after the
        window ends closes the roster (when the window was never seen open, the current rows are the roster, so they
        count as left). After that only roster tenants count as left; a tenant that joined later is audited once
        (`tenant_joined_after_window`) and left for the next schedule."""
        r = s["rosters"].get(cohort)
        if r is None or not r["closed"]:
            if closed:
                seen = set(tenants) if r is None else set(r["tenants"])
            else:
                seen = set(tenants) | set(r["tenants"] if r else ())
            r = s["rosters"][cohort] = {"tenants": sorted(seen), "closed": closed}
        roster = set(r["tenants"])
        if closed:
            for t in tenants:
                if t not in roster and t not in s["lateJoiners"]:
                    audit_id = self._tenant_audit(s, request_id, actor, t, "tenant_joined_after_window", 1,
                                                  cohort=cohort, toVersion=s["targetVersion"])
                    ids.append(audit_id)
                    s["lateJoiners"][t] = audit_id
        return [t for t in tenants if t in roster and s["moves"].get(t, {}).get("status") not in DONE]

    @staticmethod
    def _rows_ok(rows, country, cohort) -> bool:
        if not isinstance(rows, list):
            return False
        ok = all(isinstance(r, dict) and isinstance(r.get("tenantId"), str) and TENANT_RE.fullmatch(r["tenantId"])
                 and r.get("countryCode") == country and r.get("cohort") == cohort for r in rows)
        return ok and len({r["tenantId"] for r in rows}) == len(rows)

    @staticmethod
    def _tenant_audit_id(request_id, tenant, action, attempt) -> str:
        """Distinct per request, tenant, action and attempt, so one audit id never carries two bodies."""
        return "audit:" + _derive_id(f"{request_id}\n{tenant}\n{attempt}", f"upgrade.{action}")

    def _tenant_audit(self, s, request_id, actor, tenant, action, attempt, **extra) -> str:
        audit_id = self._tenant_audit_id(request_id, tenant, action, attempt)
        self._audit(audit_id, {"action": f"country_pack.upgrade.{action}", "at": _stamp(self.clock()),
                               "scheduleId": s["id"], "countryCode": s["countryCode"], "tenantId": tenant,
                               "attempt": attempt, **extra, "actor": _who(actor)})
        return audit_id

    def _move(self, s, request_id, actor, tenant, cohort, ids, moved, end):
        """One forward move. Returns None when done, else the hold reason. The window end is checked again after
        the pin read and again after the intent is saved, just before the mover is called: a slow read, audit or
        save never lets a move start after the window ended (ADR-0093 section 2.1, Sam #527 High)."""
        m = s["moves"].get(tenant)
        before = copy.deepcopy(m)
        if m is None or m["status"] == "failed":  # new attempt: only after a known refusal (no move)
            cur = _port("PU-031", self.mover.current_version, tenant, s["countryCode"])
            if cur is None:
                return "tenant_unpinned"  # nothing to move from: a person decides, never a guess
            _check(isinstance(cur, str), "PU-031")
            if _port("PU-031", semver, cur) > semver(s["targetVersion"]):
                return "tenant_ahead"  # never a downgrade: the mover is not asked
            if self.clock() >= end:
                return None  # the read ended the window: nothing is written, nothing is moved
            m = {"cohort": cohort, "fromVersion": cur, "attempt": (m["attempt"] + 1) if m else 1}
        audit_id = self._tenant_audit(s, request_id, actor, tenant, "tenant_move", m["attempt"],
                                      fromVersion=m["fromVersion"], toVersion=s["targetVersion"], cohort=cohort)
        ids.append(audit_id)
        # `dispatch` says whether the mover may have been called: "intent" is saved first and means it provably was
        # not (a later advance undoes it, `_reconcile_undispatched`); "sent" is saved just before the call and means
        # it may have been. `prior` is the earlier record, restored on an abort (Sam #527 Medium).
        s["moves"][tenant] = {**m, "status": "moving", "auditId": audit_id, "dispatch": "intent", "prior": before}
        self._save(s)  # intent first: tracked even if the outcome is lost; a concurrent hold stops it here
        if self.clock() >= end:  # the audit or save ran past the window: undo the intent, never call the mover
            return self._abort_move(s, request_id, actor, tenant, m, before, ids, cohort)
        s["moves"][tenant]["dispatch"] = "sent"
        self._save(s)  # from here the mover may be called: a record that says so is rolled back like any other
        if self.clock() >= end:  # this save ran past the window: the mover is still not called
            return self._abort_move(s, request_id, actor, tenant, m, before, ids, cohort)
        r = self._forward_call(self.mover.check_upgrade, s, actor, tenant, m)
        s["moves"][tenant].pop("prior", None)
        landed = self.clock()  # the mover has answered: the pin landed no later than now (soak is counted from here)
        status = r.get("status") if isinstance(r, dict) else None
        entry = s["moves"][tenant]
        unconfirmed = status == "current" and entry["fromVersion"] != s["targetVersion"]
        if unconfirmed:
            # the pin reached the target after this schedule recorded it on an older version: a lost answer, or a
            # move by someone else. Track it as moved so a roll-back covers it, but never count it as a canary test.
            ids.append(self._tenant_audit(s, request_id, actor, tenant, "tenant_move_unconfirmed", entry["attempt"],
                                          fromVersion=entry["fromVersion"], toVersion=s["targetVersion"],
                                          cohort=cohort))
            status = "moved"
        if status in DONE:
            entry.update(status=status, pinSeq=r.get("pinSeq"), pinAuditId=r.get("auditId"), landedAt=landed)
            entry.pop("prior", None)
            if unconfirmed:
                entry["confirmed"] = False
            else:
                if status == "moved":  # positive confirmation: the mover itself moved the pin from an older version
                    entry["confirmed"] = True
                    moved.append(tenant)
            return None
        permanent, refusal_code = _refusal(r)
        if status != "refused" or (before is not None and before["status"] in ("moving", "unknown")):
            # unknown: may have moved, so it is rolled back. So may an answer that is neither a move nor a refusal. A
            # refusal on a same-id retry of an ambiguous record says nothing about the earlier attempt (the registry
            # can refuse before it looks up the replay), so it stays unknown and a roll-back asks the registry.
            entry["status"] = "unknown"
        else:
            entry.update(status="failed", permanent=permanent, refusalCode=refusal_code)
        return "move_failed"

    def _forward_call(self, call, s, actor, tenant, m):
        """The one forward request of this attempt, for the mover's `check_upgrade` or `cancel_upgrade`; None when it
        gave no answer. `expected_version` makes the move a compare-and-set (CMP-047)."""
        try:
            return call(self._mover_id(s, tenant, "up", m["attempt"]), tenant_id=tenant, country=s["countryCode"],
                        target_version=s["targetVersion"], content_digest=s["contentDigest"],
                        publish_id=s["publishId"], schedule_ref=s["id"], actor=_who(actor),
                        approval=accountant_boundary(s), expected_version=m["fromVersion"])
        except Exception:
            return None

    def _abort_move(self, s, request_id, actor, tenant, m, before, ids, cohort):
        """The window ended before the mover was called: restore the tenant's earlier record and audit it."""
        # an earlier 'moving' or 'unknown' attempt may have landed: then nothing says the move is undone
        doubtful = before is not None and before["status"] in ("moving", "unknown")
        if before is None:
            del s["moves"][tenant]
        else:
            s["moves"][tenant] = before
        ids.append(self._tenant_audit(s, request_id, actor, tenant, "tenant_move_aborted", m["attempt"],
                                      fromVersion=m["fromVersion"], toVersion=s["targetVersion"], cohort=cohort,
                                      reasonCode="window_ended_outcome_unknown" if doubtful else "window_ended"))
        self._save(s)
        return None

    def _reconcile_undispatched(self, s, request_id, actor, ids):
        """A record still `moving` with dispatch `intent` is a move whose abort audit or restore write failed: the
        mover was never called (the `sent` mark is saved before the call). Undo it before anything else acts on it,
        so a hold, a roll-back or a canary test never rests on a move that did not happen. The tenant's earlier
        record is restored, so a genuinely ambiguous earlier attempt (`moving`, `unknown`) stays eligible. A record
        without the field is from before this check and is treated as sent."""
        changed = False
        for tenant, m in sorted(s["moves"].items()):
            if m.get("status") == "moving" and m.get("dispatch") == "intent":
                prior = m.get("prior")
                # its own action, so its audit id never equals an abort entry the same request already committed
                ids.append(self._tenant_audit(s, request_id, actor, tenant, "tenant_move_reconciled", m["attempt"],
                                              fromVersion=m["fromVersion"], toVersion=s["targetVersion"],
                                              cohort=m["cohort"], reasonCode="dispatch_not_made"))
                if prior is None:
                    del s["moves"][tenant]
                else:
                    s["moves"][tenant] = prior
                changed = True
        if changed:
            self._save(s)

    def _roll_back_step(self, s, request_id, actor, ids, moved):
        """Each tenant ends rolled_back, cancelled (its forward move never happened), rollback_superseded (its pin is
        on neither version, or it has no pin: something else moved it) or rollback_blocked (the earlier version is no
        longer allowed, the mover refused permanently for a target cause, ROLLBACK_BLOCKING_CODES, or the earlier
        version does not allow the company's own settings, ROLLBACK_SETTINGS_CODE: it stays on the target and is
        named, the others go back). Any other refusal or a lost answer holds the schedule, so a roll-back never
        retries without a person (a founder's release resumes it).
        The schedule ends rolled_back, or rollback_blocked (final, visible) when any company of the market is still on
        the target, also one that this schedule never moved, such as a first pin (`_left_on_target`).
        A tenant whose forward outcome is unconfirmed (moving, unknown) ends nothing until the registry has settled
        that request: landed, or cancelled for good. Without its answer the schedule holds rollback_outcome_unknown
        (ADR-0093 section 6).
        Tenants with a confirmed forward outcome come first, and a tenant that only holds (outcome unknown or pin
        unreadable) does not use a batch slot, so an unresolved tenant never keeps a confirmed one from rolling back
        (Sam #527 Low)."""
        todo = sorted((t for t, m in s["moves"].items() if m["status"] in ROLL_BACK),
                      key=lambda t: (s["moves"][t]["status"] in ("moving", "unknown"), t))
        allowed, failed, refusals, outcome_unknown, acted = {}, False, {}, [], 0
        for tenant in todo:
            if acted >= self.batch:
                break
            m = s["moves"][tenant]
            if m["status"] == "rollback_failed" or "rollbackAttempt" not in m:
                m["rollbackAttempt"] = m.get("rollbackAttempt", 0) + 1  # a new attempt only after a known refusal
            attempt, back_to = m["rollbackAttempt"], m["fromVersion"]
            if back_to not in allowed:  # the earlier version may have been withdrawn or fallen below the floor
                hit, idx = self._target_entry(s["countryCode"], back_to)
                _check(idx is not None, "PU-031")  # no index is an outage, never a reason to block for good
                allowed[back_to] = hit is not None
            pin_known = False
            if m["status"] in ("moving", "unknown"):
                # The forward call may have moved the pin, or may still be on its way. The registry settles it, and a
                # cancelled request can never land later, so what follows is a fact. No answer: a founder decides.
                r = self._forward_call(self.mover.cancel_upgrade, s, actor, tenant, m)
                settled = r.get("status") if isinstance(r, dict) else None
                if settled == "landed":
                    m["status"] = "moved"
                elif settled == "cancelled":
                    try:
                        pin = self.mover.current_version(tenant, s["countryCode"])
                    except Exception:
                        pin = UNREAD
                    if pin is UNREAD or not (pin is None or isinstance(pin, str)):
                        failed = True  # unreadable: hold (`rollback_failed`), a release retries the read
                        continue
                    if pin == back_to:
                        audit_id = self._tenant_audit(s, request_id, actor, tenant, "tenant_move_cancelled", attempt,
                                                      fromVersion=back_to, toVersion=s["targetVersion"])
                        ids.append(audit_id)
                        m.update(status="cancelled", rollbackAuditId=audit_id)
                        acted += 1
                        continue
                    pin_known = True
                else:
                    outcome_unknown.append(tenant)
                    refusals[tenant] = _refusal(r)[1]  # why there is no answer: an outage, or a wrong service name
                    continue
            acted += 1  # from here the tenant ends a state or the mover is called
            m.pop("refusalCode", None)  # of an earlier try
            if not allowed[back_to] and not (pin_known and pin != s["targetVersion"]):  # never "blocked" off the target
                audit_id = self._tenant_audit(s, request_id, actor, tenant, "tenant_rollback_blocked", attempt,
                                              fromVersion=s["targetVersion"], toVersion=back_to,
                                              reasonCode="rollback_target_not_allowed")
                ids.append(audit_id)
                m.update(status="rollback_blocked", rollbackAuditId=audit_id)
                continue
            if not pin_known:
                try:
                    pin = self.mover.current_version(tenant, s["countryCode"])
                except Exception:
                    pin = UNREAD  # the mover's own expected-version guard still decides
            if pin is None or (isinstance(pin, str) and pin not in (s["targetVersion"], back_to)):
                audit_id = self._tenant_audit(s, request_id, actor, tenant, "tenant_rollback_superseded", attempt,
                                              fromVersion=s["targetVersion"], toVersion=back_to, pinVersion=pin)
                ids.append(audit_id)
                m.update(status="rollback_superseded", rollbackAuditId=audit_id)
                continue
            audit_id = self._tenant_audit(s, request_id, actor, tenant, "tenant_rollback", attempt,
                                          fromVersion=s["targetVersion"], toVersion=back_to,
                                          approvalRef=s["rollback"]["ref"])
            ids.append(audit_id)
            m["rollbackAuditId"] = audit_id
            self._save(s)  # intent first, like a forward move: a hold that lands meanwhile stops the next one
            try:
                r = self.mover.rollback(self._mover_id(s, tenant, "back", attempt), tenant_id=tenant,
                                        country=s["countryCode"], to_version=back_to, schedule_ref=s["id"],
                                        expected_version=s["targetVersion"], actor=_who(actor),
                                        approval=founder_rollback(s["rollback"]))
            except Exception:
                r = None
            status = r.get("status") if isinstance(r, dict) else None
            refusal_code = _refusal(r)[1]
            if status in DONE:  # current: the pin is already on the earlier version
                m.update(status="rolled_back", rollbackAuditId=audit_id)
                moved.append(tenant)
            elif _blocked_reason(r):
                # a target cause that no fix can change, or the company's own settings: the tenant ends blocked
                # (audited, final) and never keeps the others or the market waiting
                blocked_id = self._tenant_audit(s, request_id, actor, tenant, "tenant_rollback_blocked", attempt,
                                                fromVersion=s["targetVersion"], toVersion=back_to,
                                                reasonCode=_blocked_reason(r), refusalCode=refusal_code)
                ids.append(blocked_id)
                m.update(status="rollback_blocked", rollbackAuditId=blocked_id, refusalCode=refusal_code)
            else:
                m.update(status="rollback_failed" if status == "refused" else "rollback_unknown",
                         rollbackAuditId=audit_id, refusalCode=refusal_code)
                failed, refusals[tenant] = True, refusal_code
        if outcome_unknown:  # a founder reconciles with the registry; nothing is recorded as a fact before that
            return self._auto_hold(s, request_id, actor, "rollback_outcome_unknown", ids, tenants=outcome_unknown,
                                   refusalCodes=refusals)
        if failed:
            return self._auto_hold(s, request_id, actor, "rollback_failed", ids, refusalCodes=refusals)
        if not any(m["status"] in ROLL_BACK for m in s["moves"].values()):
            self._left_on_target(s, request_id, actor, ids)
            blocked = s["leftOnTarget"] or any(m["status"] == "rollback_blocked" for m in s["moves"].values())
            end = "rollback_blocked" if blocked else "rolled_back"
            ids.append(self._transition(s, request_id, actor, end, end))
        return None

    def _left_on_target(self, s, request_id, actor, ids):
        """Names every company that is still on the target although this roll-back has nothing left to move, each with
        its own audit entry: a company that got its first pin from this pack, or that another schedule moved. One that
        ended `rollback_blocked` has its entry already. Without a clear answer nothing ends (`PU-031`)."""
        on = _port("PU-031", self.registry.companies_on, s["countryCode"], s["targetVersion"], s["contentDigest"])
        _check(isinstance(on, list) and all(isinstance(t, str) and TENANT_RE.fullmatch(t) for t in on), "PU-031")
        s["leftOnTarget"] = {}
        for tenant in sorted(on):
            if s["moves"].get(tenant, {}).get("status") != "rollback_blocked":
                s["leftOnTarget"][tenant] = self._tenant_audit(s, request_id, actor, tenant, "tenant_left_on_target", 1,
                                                               toVersion=s["targetVersion"])
        ids.extend(s["leftOnTarget"].values())
