"""Registry pin writer: the control plane's owner of the pin-side fields (CMP-047, Tier 3 compliance).

Contract: contracts/country-pack-store.md 0.5.0 assumption 14 (ADR-0094, Proposed) and the pin, registry row and
floor schemas. It is the `PinMover` and `Registry` the scheduler (CMP-053) calls, and the only writer of a tenant's
registry row, its store pin and the per-country floor. The loader reads them and writes none.

Rules: every write is audited first and refused when the audit write fails; every write is a compare-and-set on the
row's `rowSeq` (pins), `rowSeq` (rows) or `floorSeq` (floors), so a lost update is refused, never applied. A move
re-reads the row, the pin, the floor and the newest verified index live; a missing or malformed floor or an index
older than the floor refuses (`registry_unavailable`, fail closed). A refusal means nothing was written; when a
write's outcome cannot be known the call raises, so the caller records it as unknown, never as a refusal.
Refusals carry a fixed code and `permanent` (the same call can never pass: outside the published, allowed set, an
approval or actor that is not allowed, a target below the current pin) or transient (store, audit or a lost race).
Callers: the scheduler service subjects named at construction or a founder (trusted signers); never a tenant member.
It never computes a tax value and carries no customer data beyond the tenant id.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone

from packpublish.canon import canonical, digest, semver

REF_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,255}")
SUBJECT_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:@-]{0,127}")
TENANT_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
SEMVER_RE = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(-[0-9A-Za-z.-]+)?(\+[0-9A-Za-z.-]+)?")
DIGEST_RE = re.compile(r"sha256:[0-9a-f]{64}")
PUBLISH_RE = re.compile(r"[0-9A-HJKMNP-TV-Z]{26}")
COUNTRIES = ("SA", "AE", "EG", "QA")
SITE_CLASSES = ("sandbox", "test", "production")
COHORTS = ("canary", "general")
TRANSIENT = {"registry_unavailable", "audit_failed", "pin_changed", "row_changed", "floor_changed"}
ROLLBACK_KEYS = {"kind", "ref", "approvedBy", "stepUpRef", "reasonRef"}


class _Refused(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _need(cond, code):
    if not cond:
        raise _Refused(code)


def _full(rx, x) -> bool:
    return isinstance(x, str) and rx.fullmatch(x) is not None


def _read(fn, *a):
    """A failed read refuses (nothing has been written yet)."""
    try:
        return fn(*a)
    except Exception:
        raise _Refused("registry_unavailable") from None


def _refusal(code) -> dict:
    return {"status": "refused", "code": code, "permanent": code not in TRANSIENT}


class PinRegistry:
    def __init__(self, *, store, index, audit, trusted, key_env, scheduler_subjects, clock):
        self.store, self.index, self.audit, self.trusted = store, index, audit, trusted
        self.key_env, self.services, self.clock = key_env, frozenset(scheduler_subjects), clock

    # --- reads (the scheduler's Registry and PinMover read side) ----------------------------------------------

    def cohort_rows(self, country, cohort):
        """Registry rows of one market and cohort, from the registry only (CMP39-T49). Store errors raise."""
        return [r for r in self.store.list_rows(country) if r.get("cohort") == cohort and r.get("countryCode") == country]

    def current_version(self, tenant_id, country):
        pin = self.store.get_pin(tenant_id, country)
        return None if pin is None else pin["version"]

    # --- helpers -------------------------------------------------------------------------------------------------

    def _actor(self, actor) -> dict:
        """`changedBy` for an allowed actor: a named scheduler service, or a founder (staff)."""
        _need(isinstance(actor, dict) and _full(SUBJECT_RE, actor.get("subject"))
              and _full(REF_RE, actor.get("tokenId")), "actor_not_allowed")
        kind, subject = actor.get("kind"), actor["subject"]
        if kind == "service":
            _need(subject in self.services, "actor_not_allowed")
        else:
            _need(kind == "staff" and _read(self.trusted.founder_login, subject) is not None, "actor_not_allowed")
        return {"actorKind": kind, "subject": subject, "tokenId": actor["tokenId"]}

    def _now(self) -> str:
        return datetime.fromtimestamp(self.clock(), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    @staticmethod
    def _audit_id(request_id, op) -> str:
        return "audit:pin-" + hashlib.sha256(f"seshna.pinregistry.{op}\n{request_id}".encode()).hexdigest()[:32]

    def _audit(self, audit_id, entry):
        try:
            self.audit.write(audit_id, {**entry, "at": self._now()})
        except Exception:
            raise _Refused("audit_failed") from None

    def _index(self, country) -> tuple:
        """The newest verified index and the floor, checked together (fail closed)."""
        floor = _read(self.store.get_floor, country, self.key_env)
        _need(isinstance(floor, dict) and isinstance(floor.get("minIndexSeq"), int)
              and not isinstance(floor["minIndexSeq"], bool) and floor["minIndexSeq"] >= 1
              and _full(DIGEST_RE, floor.get("indexDigest")), "registry_unavailable")
        raw = _read(self.index.latest_index, country)
        _need(isinstance(raw, bytes), "registry_unavailable")
        try:
            idx = json.loads(raw)
            ok = (idx["countryCode"] == country and idx["keyEnv"] == self.key_env
                  and isinstance(idx["indexSeq"], int) and idx["indexSeq"] >= floor["minIndexSeq"]
                  and (idx["indexSeq"] != floor["minIndexSeq"] or digest(raw) == floor["indexDigest"])
                  and all(isinstance(idx[k], list) for k in ("published", "withdrawn", "followUpOpen"))
                  and _full(SEMVER_RE, idx["floor"]))
        except Exception:
            ok = False
        _need(ok, "registry_unavailable")
        return idx

    @staticmethod
    def _allowed(idx, version):
        """The published entry when the version is published, not withdrawn and at or above the index floor."""
        hit = next((e for e in idx["published"] if isinstance(e, dict) and e.get("version") == version), None)
        if hit is None or any(isinstance(w, dict) and w.get("version") == version for w in idx["withdrawn"]) \
                or semver(version) < semver(idx["floor"]):
            return None
        return hit

    def _replay(self, request_id, fingerprint):
        prior = _read(self.store.get_request, request_id)
        if prior is None:
            return None
        _need(prior[0] == fingerprint, "request_reused")
        return prior[1]

    def _state(self, tenant_id, country):
        row = _read(self.store.get_row, tenant_id, country)
        _need(isinstance(row, dict) and row.get("tenantId") == tenant_id and row.get("countryCode") == country,
              "row_missing")
        pin = _read(self.store.get_pin, tenant_id, country)
        _need(isinstance(pin, dict), "pin_missing")
        _need(row.get("pinSeq") == pin.get("pinSeq") and _full(SEMVER_RE, pin.get("version")), "registry_unavailable")
        return row, pin

    def _commit(self, request_id, fingerprint, tenant_id, country, row, pin, kind, changed_by, idx, entry,
                approval, from_version, op) -> dict:
        audit_id = self._audit_id(request_id, op)
        seq = pin["pinSeq"] + 1
        new_pin = {"v": 1, "typ": "country_pack_pin", "tenantId": tenant_id, "source": "store",
                   "countryCode": country, "packId": pin["packId"], "version": entry["version"],
                   "contentDigest": entry["contentDigest"], "publishId": entry["publishId"],
                   "indexSeqAtPin": idx["indexSeq"], "pinSeq": seq, "changeKind": kind, "changedBy": changed_by,
                   "approval": dict(approval), "changedAt": self._now(), "auditId": audit_id}
        new_row = {k: v for k, v in row.items() if k != "scheduleRef"}  # scheduleRef belongs to a cohort change
        new_row.update(pinSeq=seq, rowSeq=row["rowSeq"] + 1, changedBy=changed_by, changedAt=new_pin["changedAt"],
                       auditId=audit_id)
        result = {"status": "moved", "fromVersion": from_version, "pinSeq": seq, "auditId": audit_id}
        self._audit(audit_id, {"action": f"country_pack.pin.{kind}", "tenantId": tenant_id, "countryCode": country,
                               "fromVersion": from_version, "toVersion": entry["version"], "pinSeq": seq,
                               "requestId": request_id, "approval": dict(approval), "actor": changed_by})
        try:
            self.store.commit_pin(tenant_id, country, row["rowSeq"], new_row, new_pin, request_id, fingerprint, result)
        except Exception:
            # the write may have committed with its answer lost: only a stored request proves it did; when the
            # re-read fails too the outcome is unknown and this raises (never a refusal that might be wrong)
            prior = self.store.get_request(request_id)
            if prior is not None and prior[0] == fingerprint:
                return prior[1]
            raise _Refused("pin_changed") from None
        return result

    # --- moves ---------------------------------------------------------------------------------------------------

    def check_upgrade(self, request_id, *, tenant_id, country, target_version, content_digest, publish_id,
                      schedule_ref, actor, approval, expected_version=None) -> dict:
        """Forward move to a published, allowed version, only from `expected_version` when given (compare-and-set
        in the same write). Approval: the pin's `accountantBoundary`, bound to `schedule_ref`."""
        try:
            _need(_full(REF_RE, request_id) and _full(TENANT_RE, tenant_id) and country in COUNTRIES
                  and _full(SEMVER_RE, target_version) and _full(DIGEST_RE, content_digest)
                  and _full(PUBLISH_RE, publish_id) and _full(REF_RE, schedule_ref)
                  and (expected_version is None or _full(SEMVER_RE, expected_version)), "input_invalid")
            changed_by = self._actor(actor)
            _need(isinstance(approval, dict) and set(approval) == {"kind", "ref", "scheduleRef"}
                  and approval["kind"] == "accountant_boundary" and _full(REF_RE, approval["ref"])
                  and approval["scheduleRef"] == schedule_ref, "approval_invalid")
            fp = digest(canonical({"op": "upgrade", "tenantId": tenant_id, "countryCode": country,
                                   "version": target_version, "contentDigest": content_digest,
                                   "publishId": publish_id, "approval": approval, "expected": expected_version}))
            replay = self._replay(request_id, fp)
            if replay is not None:
                return replay
            row, pin = self._state(tenant_id, country)
            idx = self._index(country)
            entry = self._allowed(idx, target_version)
            _need(entry is not None and entry.get("contentDigest") == content_digest
                  and entry.get("publishId") == publish_id, "target_not_allowed")
            _need(publish_id not in idx["followUpOpen"] or row.get("cohort") == "canary", "follow_up_open")
            cur = pin["version"]
            if cur == target_version and pin.get("contentDigest") == content_digest:
                return {"status": "current", "fromVersion": cur, "pinSeq": pin["pinSeq"], "auditId": pin["auditId"]}
            _need(expected_version is None or cur == expected_version, "pin_changed")
            _need(semver(target_version) >= semver(cur), "target_below_pin")
            kind = "republish" if cur == target_version else "upgrade"
            return self._commit(request_id, fp, tenant_id, country, row, pin, kind, changed_by, idx, entry,
                                approval, cur, "upgrade")
        except _Refused as e:
            return _refusal(e.code)

    def rollback(self, request_id, *, tenant_id, country, to_version, expected_version, schedule_ref, approval,
                 actor) -> dict:
        """Move back to an older, still allowed version, only from `expected_version` (a newer move is never
        undone). Approval: exactly the pin's five `founderRollback` fields, `approvedBy` a founder. The step-up's age
        is judged by the scheduler before it spends it (ADR-0093 section 6), not here."""
        try:
            _need(_full(REF_RE, request_id) and _full(TENANT_RE, tenant_id) and country in COUNTRIES
                  and _full(SEMVER_RE, to_version) and _full(SEMVER_RE, expected_version)
                  and _full(REF_RE, schedule_ref) and semver(to_version) < semver(expected_version), "input_invalid")
            changed_by = self._actor(actor)
            _need(isinstance(approval, dict) and set(approval) == ROLLBACK_KEYS
                  and approval["kind"] == "founder_rollback"
                  and all(_full(REF_RE, approval[k]) for k in ("ref", "stepUpRef", "reasonRef"))
                  and _full(SUBJECT_RE, approval["approvedBy"])
                  and _read(self.trusted.founder_login, approval["approvedBy"]) is not None, "approval_invalid")
            fp = digest(canonical({"op": "rollback", "tenantId": tenant_id, "countryCode": country,
                                   "version": to_version, "expected": expected_version, "scheduleRef": schedule_ref,
                                   "approval": approval}))
            replay = self._replay(request_id, fp)
            if replay is not None:
                return replay
            row, pin = self._state(tenant_id, country)
            idx = self._index(country)
            entry = self._allowed(idx, to_version)
            _need(entry is not None, "target_not_allowed")
            cur = pin["version"]
            if cur == to_version:
                return {"status": "current", "fromVersion": cur, "pinSeq": pin["pinSeq"], "auditId": pin["auditId"]}
            _need(cur == expected_version, "pin_changed")
            return self._commit(request_id, fp, tenant_id, country, row, pin, "rollback", changed_by, idx, entry,
                                approval, cur, "rollback")
        except _Refused as e:
            return _refusal(e.code)

    # --- registry rows and the floor --------------------------------------------------------------------------

    def set_row(self, request_id, *, tenant_id, country, site_class, cohort, actor, schedule_ref=None) -> dict:
        """Write a tenant's registry row (site class and cohort). A cohort change, or a first `canary` row, needs
        the CMP-038 schedule ref; a production row never leaves production; moving a row to production needs a
        current store pin. The pin itself is never set here."""
        try:
            _need(_full(REF_RE, request_id) and _full(TENANT_RE, tenant_id) and country in COUNTRIES
                  and site_class in SITE_CLASSES and cohort in COHORTS
                  and (schedule_ref is None or _full(REF_RE, schedule_ref)), "input_invalid")
            changed_by = self._actor(actor)
            prior = _read(self.store.get_row, tenant_id, country)
            if prior is None:
                _need(cohort != "canary" or schedule_ref is not None, "cohort_change_needs_schedule")
            else:
                _need(prior.get("tenantId") == tenant_id and prior.get("countryCode") == country, "registry_unavailable")
                _need(prior["siteClass"] != "production" or site_class == "production", "production_site_class_locked")
                _need(cohort == prior["cohort"] or schedule_ref is not None, "cohort_change_needs_schedule")
                if site_class == "production" and prior["siteClass"] != "production" and "pinSeq" in prior:
                    pin = _read(self.store.get_pin, tenant_id, country)
                    _need(isinstance(pin, dict) and pin.get("source") == "store", "unsigned_repo_pack")
            audit_id = self._audit_id(request_id, "row")
            row = {"v": 1, "typ": "country_pack_registry_row", "tenantId": tenant_id, "countryCode": country,
                   "siteClass": site_class, "cohort": cohort, "rowSeq": (prior["rowSeq"] + 1) if prior else 1,
                   "changedBy": changed_by, "changedAt": self._now(), "auditId": audit_id}
            if prior and "pinSeq" in prior:
                row["pinSeq"] = prior["pinSeq"]
            if schedule_ref is not None:
                row["scheduleRef"] = schedule_ref
            self._audit(audit_id, {"action": "country_pack.registry_row", "tenantId": tenant_id,
                                   "countryCode": country, "siteClass": site_class, "cohort": cohort,
                                   "rowSeq": row["rowSeq"], "requestId": request_id, "actor": changed_by})
            try:
                self.store.put_row(tenant_id, country, prior["rowSeq"] if prior else 0, row)
            except Exception:
                raise _Refused("row_changed") from None
            return {"status": "written", "rowSeq": row["rowSeq"], "auditId": audit_id}
        except _Refused as e:
            return _refusal(e.code)

    def raise_floor(self, request_id, *, country, min_index_seq, actor) -> dict:
        """Raise the floor to the verified index at `min_index_seq`; its `indexDigest` is computed here from that
        index's payload bytes, never taken from a caller. Never lowers; the same seq is a no-op."""
        try:
            _need(_full(REF_RE, request_id) and country in COUNTRIES and isinstance(min_index_seq, int)
                  and not isinstance(min_index_seq, bool) and min_index_seq >= 1, "input_invalid")
            changed_by = self._actor(actor)
            raw = _read(self.index.index_at, country, min_index_seq)
            try:
                idx = json.loads(raw) if isinstance(raw, bytes) else None
                ok = idx is not None and idx["countryCode"] == country and idx["keyEnv"] == self.key_env \
                    and idx["indexSeq"] == min_index_seq
            except Exception:
                ok = False
            _need(ok, "index_missing")
            index_digest = digest(raw)
            prior = _read(self.store.get_floor, country, self.key_env)
            if prior is not None:
                _need(min_index_seq >= prior["minIndexSeq"], "floor_lowered")
                if min_index_seq == prior["minIndexSeq"]:
                    _need(index_digest == prior["indexDigest"], "floor_equivocation")
                    return {"status": "current", "floorSeq": prior["floorSeq"], "auditId": prior["auditId"]}
            audit_id = self._audit_id(request_id, "floor")
            floor = {"v": 1, "typ": "country_pack_floor", "countryCode": country, "keyEnv": self.key_env,
                     "minIndexSeq": min_index_seq, "indexDigest": index_digest,
                     "floorSeq": (prior["floorSeq"] + 1) if prior else 1, "changedBy": changed_by,
                     "changedAt": self._now(), "auditId": audit_id}
            self._audit(audit_id, {"action": "country_pack.floor", "countryCode": country, "keyEnv": self.key_env,
                                   "minIndexSeq": min_index_seq, "indexDigest": index_digest,
                                   "floorSeq": floor["floorSeq"], "requestId": request_id, "actor": changed_by})
            try:
                self.store.put_floor(country, self.key_env, prior["floorSeq"] if prior else 0, floor)
            except Exception:
                raise _Refused("floor_changed") from None
            return {"status": "written", "floorSeq": floor["floorSeq"], "auditId": audit_id}
        except _Refused as e:
            return _refusal(e.code)
