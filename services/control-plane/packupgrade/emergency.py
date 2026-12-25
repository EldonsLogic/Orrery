"""One company goes back to an older version of its country pack without a schedule (CMP-047, Q-948, ADR-0093, 6).

For one company with a problem, and for a scheduled roll-back that holds because something else moved a company. A
founder approves it with a fresh step-up that was spent on exactly this company, market, both versions, reason and
request (`emergency_statement`), and it counts once. Everything else is as in `PinRegistry.rollback`: the older version
must still be allowed, the version the company leaves must let it go back, its settings must fit, and all writes go
through the registry's one audited pin write. The approval is stored in the pin. The company goes back only to a
version that it has had, by the store's own history of its pins.

The host builds `actor` from the verified session, never from a field of the request. `reason_ref` and `approval_ref` are
checked for their form only; whether they exist is checked with the real stores (CMP-054)."""
from __future__ import annotations

from packpublish.canon import canonical, digest, semver

from .approval import emergency_statement, open_schedule_refusal
from .errors import UpgradeError
from .pinregistry import (COUNTRIES, REF_RE, SEMVER_RE, TENANT_RE, _full, _int, _need, _read, _refusal, _Refused,
                          pin_origin_key, schedule_move_key)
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
            history = _history(reg.store, pin)
            _was_live(history, entry)
            pack = reg._older_pack(pin, to_version, entry)
            use = digest(canonical({"op": "emergency_rollback_use", "stepUpRef": step_up_ref}))
            _need(not _read(reg.store.approval_used, use), "approval_used")
            stands_on = _stands_on_again(reg, history, pin, to_version)
            self._spend(step_up_ref, founder, statement)
            return reg._commit(request_id, fp, row, pin, "rollback", changed_by,
                               reg._signed(pack, entry["contentDigest"], entry["publishId"], idx), approval,
                               "emergency_rollback", approval_use=use, recheck=again, leaves=expected_version,
                               schedule_move=stands_on)
        except _Refused as e:
            return {**_refusal(e.code), **e.more}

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
    """`open_schedule_refusal` for the market's open schedule. Its own roll-back comes first: it takes back every company
    it moved, and any other can go back this way after that."""
    open_id = _read(schedules.open_schedule, country)
    code = None if open_id is None else _read(lambda: open_schedule_refusal(schedules.get_schedule(open_id), leaves))
    _need(code is None, code)


def _history(store, pin) -> list:
    """Every pin the company has had in this market, oldest first, up to `pin`, the current one. One that cannot be
    read, has a gap, holds a pin of another company, market or pack, or ends elsewhere refuses. A draft may be of
    another pack: it counts for nothing here."""
    pins = _read(store.pin_history, pin["tenantId"], pin["countryCode"])
    _need(isinstance(pins, list) and all(isinstance(p, dict) for p in pins)
          and [(p.get("tenantId"), p.get("countryCode"), p.get("pinSeq")) for p in pins] == [
              (pin["tenantId"], pin["countryCode"], n) for n in range(1, pin["pinSeq"] + 1)]
          and all(p.get("packId") == pin["packId"] for p in pins if p.get("source") != "repo")
          and pins[-1] == pin, "registry_unavailable")
    return pins


def _was_live(history, entry) -> None:
    """The company has had exactly this signed version and content. A draft from the code does not count. The refusal
    names the older signed versions it has had, each with the time it first got them."""
    had = _read(lambda: [(p["version"], p["contentDigest"], p["changedAt"]) for p in history
                         if p["source"] == "store"])
    if (entry["version"], entry["contentDigest"]) in [h[:2] for h in had]:
        return
    first = {}
    for version, content, at in had:
        if _read(semver, version) < _read(semver, history[-1]["version"]):
            first.setdefault((version, content), {"version": version, "liveFrom": at})
    raise _Refused("version_never_live", versionsHad=list(first.values()))


def _stands_on_again(reg, history, pin, to_version):
    """The `schedule_move` to store with the new pin, or None. When the company leaves the pin of one schedule's move
    and goes back to where that move came from, it stands on the move before it again. An earlier schedule can then
    still roll back its own move, as after `PinRegistry.rollback`."""
    tenant_id, country = pin["tenantId"], pin["countryCode"]
    origin = reg._origin(pin)
    ref = _read(lambda: history[origin - 1]["approval"].get("scheduleRef"))
    made = _read(reg.store.schedule_move, schedule_move_key(ref, tenant_id, country)) if ref else None
    if not isinstance(made, dict) or not _int(made.get("fromSeq")) or made["fromSeq"] >= origin or made != {
            "fromVersion": to_version, "toVersion": pin["version"], "contentDigest": pin.get("contentDigest"),
            "pinSeq": origin, "fromSeq": made["fromSeq"]}:
        return None
    return pin_origin_key(tenant_id, country), {"pinSeq": pin["pinSeq"] + 1, "origin": made["fromSeq"]}
