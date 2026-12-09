"""The control plane's grant issuer and verifier for migrating a frozen Blueprint revision (BPL-047, Q-87).

`migrate()` (services/blueprint/migrate) refuses a frozen revision unless it gets an `OperatorGrant` and a
`grant_verifier` that returns exactly True. This module is the only code outside the migrate package that builds a
grant, and its verifier is the real one:

- issue: a verified, live staff-realm human session (active, current session version, MFA), an owner-approved
  support grant for the tenant with scope `blueprint.migrate` (the tenant binding: the grant record is keyed to that
  tenant, never to a caller-chosen one), the `blueprint_migrator` staff role, a fresh step-up that is spent (one
  sign-in issues one grant), a revision in a known pre-live frozen state, and an audit event written first. The
  grant's `audit_ref` names that event (`aud:<tenant>:<seq>:<event hash>`) and keys the issue record.
- verify: the same live staff session (same session id and sign-in) re-checked now, the support grant, the role, a
  step-up still fresh, the issue record equal to the grant and bound to this tenant, the audit event present and
  unchanged, and single use by compare-and-set. Any doubt or error gives False; it never raises.
- save: a migrated document is stored only after the verifier spent its grant, once per grant: a
  `blueprint.migration.save_requested` audit event with the content hash is written first (a failed write stores
  nothing), then the document, then `blueprint.migration.saved`. A failed document write records
  `blueprint.migration.save_failed` and leaves the grant spent but unsaved, so the save may be retried.

Errors are `MigrationGrantError` with codes MGV-001 to MGV-010; messages carry no document content. The grant is
not a token: an exact copy is as good as the original inside one process, so the boundary is the staff session the
verifier is built with plus single use. Stores are ports; `fakes.py` holds the in-memory ones (SEC-008 is real).
"""
from __future__ import annotations

import copy
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from identity.models import PrincipalKind, Realm
from identity.tokens import AccessClaims, check_live

try:
    import migrate  # noqa: F401
except ImportError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "blueprint"))
from migrate import MigrationResult, OperatorGrant  # noqa: E402
from migrate.core import PRE_LIVE_FROZEN  # noqa: E402

MIGRATOR_ROLE = "blueprint_migrator"
SUPPORT_SCOPE = "blueprint.migrate"
ISSUED, USED, SAVING, SAVED = "issued", "used", "saving", "saved"
_MAX_ID = 200


class MigrationGrantError(Exception):
    """MGV-001 caller is not a live staff human with MFA; MGV-002 no approved support grant for this staff member,
    tenant and scope; MGV-003 the migrator role is missing (or the role store failed); MGV-004 step-up not fresh or
    already spent; MGV-005 not a pre-live frozen revision or a bad target; MGV-006 audit write failed; MGV-007 grant
    or document store failed; MGV-010 the save does not match a grant this verifier spent."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class GrantRecord:
    audit_ref: str
    tenant_id: str
    operator: str
    session_id: str
    auth_time: int
    support_grant_id: str
    blueprint_id: str
    revision: int
    target_version: str
    from_version: str
    previous_build_state: str
    status: str = ISSUED


def _sha256(doc: dict) -> str:
    raw = json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _issue_payload(rec: GrantRecord) -> dict:
    return {"action": "blueprint.migration.grant_issued", "operator": rec.operator,
            "session_sha256": hashlib.sha256(rec.session_id.encode("utf-8")).hexdigest(),
            "auth_time": rec.auth_time, "support_grant_id": rec.support_grant_id, "blueprint_id": rec.blueprint_id,
            "revision": rec.revision, "from_version": rec.from_version, "target_version": rec.target_version,
            "previous_build_state": rec.previous_build_state}


class MigrationGrantService:
    def __init__(self, *, identity, support, audit, records):
        self._idn, self._support, self._audit, self._records = identity, support, audit, records

    # --- checks shared by issue, verify and save ---------------------------------------------------------------
    def _staff(self, claims) -> AccessClaims:
        try:
            if not isinstance(claims, AccessClaims):
                raise MigrationGrantError("MGV-001")
            check_live(claims, self._idn.now())
            staff = self._idn.repo.get_staff(claims.subject)
            if (claims.realm is not Realm.STAFF or claims.tenant is not None or claims.kind is not PrincipalKind.HUMAN
                    or claims.mfa_satisfied is not True or staff is None or not staff.active
                    or staff.kind is not PrincipalKind.HUMAN or staff.session_version != claims.session_version):
                raise MigrationGrantError("MGV-001")
            return claims
        except MigrationGrantError:
            raise
        except Exception:
            raise MigrationGrantError("MGV-001") from None

    def _bound(self, staff: AccessClaims, support_grant_id, tenant_id) -> None:
        try:
            self._support.check_access(staff, support_grant_id, tenant_id, SUPPORT_SCOPE)
        except Exception:
            raise MigrationGrantError("MGV-002") from None

    def _role(self, staff: AccessClaims) -> None:
        try:
            ok = MIGRATOR_ROLE in self._idn.staff_roles_of(staff.subject)
        except Exception:
            ok = False
        if not ok:
            raise MigrationGrantError("MGV-003")

    def _fresh(self, staff: AccessClaims) -> None:
        try:
            self._idn.require_step_up(staff)
        except Exception:
            raise MigrationGrantError("MGV-004") from None

    def _caller(self, staff, support_grant_id, tenant_id, step_up: bool) -> AccessClaims:
        staff = self._staff(staff)
        self._bound(staff, support_grant_id, tenant_id)
        self._role(staff)
        if step_up:
            self._fresh(staff)
        return staff

    # --- issue ---------------------------------------------------------------------------------------------------
    def issue(self, staff, support_grant_id: str, tenant_id: str, blueprint: Any, target_version: str) -> OperatorGrant:
        """A grant to migrate this one frozen revision of this tenant to `target_version`. Raises MigrationGrantError."""
        staff = self._caller(staff, support_grant_id, tenant_id, step_up=True)
        meta = blueprint.get("meta") if isinstance(blueprint, dict) else None
        meta = meta if isinstance(meta, dict) else {}
        state, bp_id, rev, start = (meta.get("buildState"), meta.get("id"), meta.get("revision"),
                                    meta.get("schemaVersion"))
        if (not isinstance(state, str) or state not in PRE_LIVE_FROZEN or type(bp_id) is not str
                or not 0 < len(bp_id) <= _MAX_ID or type(rev) is not int or rev < 1 or type(start) is not str
                or type(target_version) is not str or not 0 < len(target_version) <= 32):
            raise MigrationGrantError("MGV-005")
        rec = GrantRecord("", tenant_id, staff.subject, staff.session_id, staff.auth_time, support_grant_id, bp_id,
                          rev, target_version, start, state)
        step_up_key = (staff.subject, staff.session_id, staff.auth_time)
        try:
            spent = self._records.step_up_spent(step_up_key)
        except Exception:
            raise MigrationGrantError("MGV-007") from None
        if spent is not False:
            raise MigrationGrantError("MGV-004")  # this sign-in already issued a grant: no audit event either
        try:
            event = self._audit.append(tenant_id, _issue_payload(rec))  # written first: no record, no grant
        except Exception:
            raise MigrationGrantError("MGV-006") from None
        ref = f"aud:{tenant_id}:{event.seq}:{event.event_hash}"
        rec = GrantRecord(ref, *[getattr(rec, f) for f in GrantRecord.__dataclass_fields__ if f not in (
            "audit_ref", "status")])
        try:
            stored = self._records.put_new(rec, step_up_key)  # the arbiter: a race after the check loses here
        except Exception:
            raise MigrationGrantError("MGV-007") from None
        if stored is not True:  # the event above then names no record, so no verifier accepts it
            raise MigrationGrantError("MGV-004")
        return OperatorGrant(operator=staff.subject, step_up=True, audit_ref=ref, blueprint_id=bp_id, revision=rev,
                             target_version=target_version)

    # --- verify --------------------------------------------------------------------------------------------------
    def verifier(self, staff, support_grant_id: str, tenant_id: str) -> Callable[[Any], bool]:
        """The `grant_verifier` for migrate(): bound to this staff session, support grant and tenant."""
        def verify(grant: Any) -> bool:
            try:
                return self._verify(staff, support_grant_id, tenant_id, grant)
            except Exception:
                return False
        return verify

    def _matches(self, rec, grant, staff, support_grant_id, tenant_id) -> bool:
        return (isinstance(rec, GrantRecord) and rec.audit_ref == grant.audit_ref and rec.tenant_id == tenant_id
                and rec.operator == grant.operator == staff.subject and rec.session_id == staff.session_id
                and rec.auth_time == staff.auth_time and rec.support_grant_id == support_grant_id
                and (rec.blueprint_id, rec.revision, rec.target_version) == (
                    grant.blueprint_id, grant.revision, grant.target_version))

    def _verify(self, staff, support_grant_id, tenant_id, grant) -> bool:
        if type(grant) is not OperatorGrant or grant.step_up is not True:
            return False
        staff = self._caller(staff, support_grant_id, tenant_id, step_up=True)
        rec = self._records.get(grant.audit_ref)
        if not self._matches(rec, grant, staff, support_grant_id, tenant_id) or rec.status != ISSUED:
            return False
        prefix, ref_tenant, seq, digest = grant.audit_ref.split(":")
        if prefix != "aud" or ref_tenant != tenant_id or not seq.isdigit():
            return False
        events = self._audit.read(tenant_id)  # verifies the chain and its anchor; raises on tampering
        idx = int(seq)
        if idx >= len(events) or events[idx].event_hash != digest or events[idx].payload() != _issue_payload(rec):
            return False
        return self._records.transition(grant.audit_ref, ISSUED, USED) is True

    # --- save ----------------------------------------------------------------------------------------------------
    def save_migrated(self, staff, support_grant_id: str, tenant_id: str, result: Any, documents) -> None:
        """Store a migrated frozen revision after its grant was spent, once, with an audit event written first.
        Raises MigrationGrantError; after MGV-007 from the document store nothing is stored and a retry may follow."""
        staff = self._caller(staff, support_grant_id, tenant_id, step_up=False)
        grant = getattr(result, "grant", None)
        doc = getattr(result, "blueprint", None)
        meta = doc.get("meta") if isinstance(doc, dict) else None
        if (type(result) is not MigrationResult or not result.ok or type(grant) is not OperatorGrant
                or result.requires_reapproval is not True or not isinstance(meta, dict)
                or meta.get("buildState") != "draft" or meta.get("id") != grant.blueprint_id
                or meta.get("revision") != grant.revision or meta.get("schemaVersion") != grant.target_version
                or result.to_version != grant.target_version):
            raise MigrationGrantError("MGV-010")
        try:
            rec = self._records.get(grant.audit_ref)
        except Exception:
            raise MigrationGrantError("MGV-007") from None
        if (not self._matches(rec, grant, staff, support_grant_id, tenant_id) or rec.status != USED
                or rec.from_version != result.from_version or rec.previous_build_state != result.previous_build_state):
            raise MigrationGrantError("MGV-010")
        try:
            claimed = self._records.transition(grant.audit_ref, USED, SAVING)
        except Exception:
            raise MigrationGrantError("MGV-007") from None
        if claimed is not True:
            raise MigrationGrantError("MGV-010")  # saved already, or a concurrent save holds it
        stored = copy.deepcopy(doc)
        payload = {"operator": staff.subject, "grant_audit_ref": grant.audit_ref, "blueprint_id": grant.blueprint_id,
                   "revision": grant.revision, "from_version": rec.from_version, "to_version": grant.target_version,
                   "previous_build_state": rec.previous_build_state, "content_sha256": _sha256(stored)}
        try:
            self._audit.append(tenant_id, {"action": "blueprint.migration.save_requested", **payload})
        except Exception:
            self._release(grant.audit_ref)
            raise MigrationGrantError("MGV-006") from None
        try:
            documents.save(tenant_id, grant.blueprint_id, grant.revision, stored)
        except Exception:
            self._release(grant.audit_ref)
            try:
                self._audit.append(tenant_id, {"action": "blueprint.migration.save_failed", **payload})
            except Exception:
                pass  # the save_requested event without a saved one already shows the save did not finish
            raise MigrationGrantError("MGV-007") from None
        try:
            self._records.transition(grant.audit_ref, SAVING, SAVED)
            self._audit.append(tenant_id, {"action": "blueprint.migration.saved", **payload})
        except Exception:
            raise MigrationGrantError("MGV-006") from None  # stored; the save_requested event holds its hash

    def _release(self, audit_ref: str) -> None:
        """Back from SAVING to USED after nothing was stored, so the save may be retried."""
        try:
            self._records.transition(audit_ref, SAVING, USED)
        except Exception:
            pass


__all__ = ["MIGRATOR_ROLE", "SUPPORT_SCOPE", "GrantRecord", "MigrationGrantError", "MigrationGrantService"]
