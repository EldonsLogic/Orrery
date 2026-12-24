"""One company goes back to an older version of its country pack without a schedule (CMP-047, Q-948, ADR-0093, 6).

For one company with a problem, and for a scheduled roll-back that holds because something else moved a company. A
founder approves it with a fresh step-up that was spent on exactly this company, market, both versions, reason and
request (`emergency_statement`), and it counts once. Everything else is as in `PinRegistry.rollback`: the older version
must still be allowed, the version the company leaves must let it go back, its settings must fit, and all writes go
through the registry's one audited pin write. The approval is stored in the pin."""
from __future__ import annotations

from packpublish.canon import canonical, digest, semver

from .approval import emergency_statement
from .errors import UpgradeError
from .pinregistry import COUNTRIES, REF_RE, SEMVER_RE, TENANT_RE, _full, _need, _read, _refusal, _Refused
from .scheduler import STEP_UP_SECONDS, _secs


class EmergencyRollback:
    def __init__(self, registry):
        self.reg = registry

    def roll_back(self, request_id, *, tenant_id, country, to_version, expected_version, step_up_ref, reason_ref,
                  approval_ref, actor) -> dict:
        """Answers as `PinRegistry.rollback`. The same request again gives the same answer, until the company is on
        `expected_version` again (`approval_used`). `current` spends nothing. A refused or lost try can be repeated with
        the same request while the step-up is fresh."""
        try:
            _need(all(_full(REF_RE, x) for x in (request_id, step_up_ref, reason_ref, approval_ref))
                  and _full(TENANT_RE, tenant_id) and country in COUNTRIES and _full(SEMVER_RE, to_version)
                  and _full(SEMVER_RE, expected_version) and semver(to_version) < semver(expected_version),
                  "input_invalid")
            reg, changed_by = self.reg, self.reg._actor(actor)
            _need(changed_by["actorKind"] == "staff", "actor_not_allowed")
            founder = changed_by["subject"]
            approval = {"kind": "founder_rollback", "ref": approval_ref, "approvedBy": founder,
                        "stepUpRef": step_up_ref, "reasonRef": reason_ref}
            statement = emergency_statement(tenant_id, country, expected_version, to_version, reason_ref, approval_ref,
                                            request_id)
            fp = digest(canonical({"op": "emergency_rollback", "statement": statement, "approval": approval}))
            replay = reg._replay(request_id, fp)
            if replay is not None:
                _need(_read(reg.current_version, tenant_id, country) != expected_version, "approval_used")
                return replay

            def rules():
                """The newest index and the older version in it; read again just before the write."""
                _need(_read(reg.trusted.founder_login, founder) is not None, "actor_not_allowed")
                _no_forward_schedule(reg.schedules, country, expected_version)
                idx = reg._index(country)
                entry = reg._allowed(idx, to_version)
                _need(entry is not None, "target_not_allowed")
                return idx, entry

            def again():
                newest, now = rules()
                _need(now == entry, "target_not_allowed")
                return newest

            row, pin = reg._state(tenant_id, country)
            if pin["version"] == to_version:
                return {"status": "current", "fromVersion": to_version, "pinSeq": pin["pinSeq"],
                        "auditId": pin["auditId"]}
            _need(pin["version"] == expected_version, "pin_changed")
            idx, entry = rules()
            pack = reg._older_pack(pin, to_version, entry)
            use = digest(canonical({"op": "emergency_rollback_use", "stepUpRef": step_up_ref}))
            _need(not _read(reg.store.approval_used, use), "approval_used")
            self._spend(step_up_ref, founder, statement)
            return reg._commit(request_id, fp, row, pin, "rollback", changed_by,
                               reg._signed(pack, entry["contentDigest"], entry["publishId"], idx), approval,
                               "emergency_rollback", approval_use=use, recheck=again)
        except _Refused as e:
            return _refusal(e.code)

    def _spend(self, ref, founder, statement):
        """The step-up is the founder's own, at most 300 s old by the identity service's time, and spent on exactly this
        statement. Last of all checks, so a refusal costs no sign-in and no slow read comes after the age."""
        try:
            age = self.reg.clock() - _secs(_read(self.reg.stepups.verify, ref, founder))
        except UpgradeError:
            raise _Refused("step_up_invalid") from None
        _need(0 <= age <= STEP_UP_SECONDS, "step_up_invalid")
        _need(_read(self.reg.stepups.consume, ref, founder, statement) is True, "step_up_invalid")


def _no_forward_schedule(schedules, country, leaves) -> None:
    """Not beside a schedule that still moves companies to the version this company leaves: it would count the company
    as tested, or move it forward again. Its own roll-back comes first: it takes back every company it moved, and any
    other can go back this way after that. A roll-back that runs or holds is no obstacle, unless a person has put the
    hold on it."""
    open_id = _read(schedules.open_schedule, country)
    if open_id is None:
        return
    target, state, held_from, reason = _read(lambda: [schedules.get_schedule(open_id).get(k) for k in (
        "targetVersion", "state", "heldFrom", "holdReason")])
    if target != leaves or state == "rolling_back":
        return
    _need(state == "held" and held_from == "rolling_back", "in_open_schedule")
    _need(reason != "staff", "rollback_held")
