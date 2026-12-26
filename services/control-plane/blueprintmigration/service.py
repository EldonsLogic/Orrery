"""The control plane's grant issuer, verifier and runner for migrating a frozen Blueprint revision (BPL-047, Q-87;
ADR-0117 Proposed).

`migrate()` (services/blueprint/migrate) refuses a frozen revision unless it gets an `OperatorGrant` and a
`grant_verifier` that returns exactly True. This module is the only code outside the migrate package that builds a
grant, and its verifier is the real one. The service reads and writes the tenant's stored revision itself, through
the document store fixed at construction: no caller-supplied document, build state, content or result is trusted.

- issue(staff, support grant, tenant, Blueprint id, revision, target): a verified, live staff-realm human session
  (active, current session version, MFA), an owner-approved support grant for the tenant with scope
  `blueprint.migrate` (the tenant binding), the `blueprint_migrator` staff role and a single-use step-up ticket bound
  to this session, tenant, support grant, revision, content hash and target (`stepup.py`, SEC-026, ADR-0047 F2; a
  fresh sign-in pays for nothing). Every input is validated before the ticket is spent, and the person, the support
  grant and the role are asked for again after it. A refusal after the support grant binds the caller to the tenant
  writes one `grant_issue_denied` event per sign-in and code. The revision is loaded from the store; its build state
  must be a known pre-live frozen state and its content sha256 is recorded. Then `grant_issue_requested` is audited
  (the grant's `audit_ref`, `aud:<tenant>:<seq>:<hash>`, names it; `step_up_ref` names the ticket by the first 16 hex
  characters of its SHA-256), the issue record is stored, and `grant_issued` is audited. The target must be above the
  stored version. If `grant_issued` cannot be written the record is voided and the ticket stays spent (the operator
  enters a new code); if the void fails too, no verifier accepts the grant, because it needs the `grant_issued` event.
- verify (private `_verifier`, the `grant_verifier` migrate_stored hands to migrate(); there is no public verifier,
  so a grant is only ever run on the stored revision): the same live staff session re-checked now, the support grant,
  the role, at most `GRANT_TTL` since it was paid for, the issue record equal to the grant and bound to this tenant,
  the `grant_issue_requested` event present and unchanged and the `grant_issued` event present; then `grant_used` is
  audited (read it as "use attempted": a record-store failure after it leaves the grant unspent) and the grant spent
  once by compare-and-set. Any doubt or error gives False; it never raises.
- migrate_stored(staff, support grant, tenant, grant): loads the stored revision again, checks it still has the
  recorded content hash, runs `migrate()` with this service's verifier and saves the result only if the stored
  revision still has that hash (a conditional write): `save_requested` with the content hash is audited first, then
  the document is stored, then `saved`. A document write that raises is read back: if the stored content is the
  result it counts as stored; if it cannot be read the record stays in `saving` with a `save_outcome_unknown` event
  (SEC-008 reconcile). A failed document or audit write before the store leaves the grant spent but
  unsaved; calling migrate_stored again with the same grant and session resumes (the same stored content migrates to
  the same result) and saves.

Errors are `MigrationGrantError` (codes in its docstring); messages carry no document content. The grant is not a
token: an exact copy is as good as the original inside one process, so the boundary is the staff session the verifier
is built with plus single use. Stores are ports; `fakes.py` holds the in-memory ones (SEC-008 is real). The Blueprint
package is found through `sys.path` (a real import path is needed before any route, SEC-008).
"""
from __future__ import annotations

import copy
import dataclasses
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from identity.mfa.stepup import ticket_ref
from identity.models import PrincipalKind, Realm
from identity.tokens import AccessClaims, check_live

from .stepup import issue_binding

try:
    import migrate as _migrate_pkg  # noqa: F401
except ImportError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "blueprint"))
from migrate import OperatorGrant, migrate  # noqa: E402
from migrate.core import PRE_LIVE_FROZEN, _grant_problem, parse_version  # noqa: E402

MIGRATOR_ROLE = "blueprint_migrator"
SUPPORT_SCOPE = "blueprint.migrate"
ISSUED, USED, SAVING, SAVED, VOID = "issued", "used", "saving", "saved", "void"
GRANT_TTL = 300  # seconds from the payment in which a grant may be run, or a stopped run taken up again
_MAX_ID = 200
_PREFIX = "blueprint.migration."


class MigrationGrantError(Exception):
    """MGV-001 caller is not a live staff human with MFA; MGV-002 no approved support grant for this staff member,
    tenant and scope; MGV-003 the migrator role is missing (or the role store failed); MGV-004 no step-up ticket for
    exactly this grant (missing, used, expired, for something else), or the grant is older than `GRANT_TTL`; MGV-005 bad
    input, or the stored revision is missing or not a pre-live frozen revision; MGV-006 audit write failed; MGV-007 grant
    record or document store failed; MGV-010 the run does not match a grant this service issued (stored content changed,
    grant refused or already saved, migration or content refused)."""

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
    source_sha256: str
    issued_at: int
    step_up_ref: str
    status: str = ISSUED


def _sha256(doc: Any) -> str:
    raw = json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _issue_payload(rec: GrantRecord) -> dict:
    return {"action": _PREFIX + "grant_issue_requested", "operator": rec.operator,
            "session_sha256": hashlib.sha256(rec.session_id.encode("utf-8")).hexdigest(),
            "auth_time": rec.auth_time, "support_grant_id": rec.support_grant_id, "blueprint_id": rec.blueprint_id,
            "revision": rec.revision, "from_version": rec.from_version, "target_version": rec.target_version,
            "previous_build_state": rec.previous_build_state, "source_sha256": rec.source_sha256,
            "issued_at": rec.issued_at, "step_up_ref": rec.step_up_ref}


class MigrationGrantService:
    def __init__(self, *, identity, support, audit, records, documents, step_up=None, registry=None,
                 validate_result: bool = True):
        """`documents` is the tenant document store (get and save); `step_up` is `MfaService.redeem_step_up` (claims,
        ticket, action, target, digest), without it no grant is issued (MGV-004); `registry` and `validate_result` are
        passed to migrate() (None: the migrate package's registry)."""
        self._step_up = step_up
        self._idn, self._support, self._audit, self._records = identity, support, audit, records
        self._documents, self._registry, self._validate = documents, registry, validate_result

    # --- checks shared by every call -----------------------------------------------------------------------------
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

    def _pay(self, staff: AccessClaims, ticket, binding: tuple) -> str:
        """Spend a single-use ticket bound to exactly `binding` and return its log reference. No redeemer, a refusal,
        an error, or any answer but None is MGV-004."""
        try:
            ref = ticket_ref(ticket)
            if ref is not None and self._step_up is not None and self._step_up(staff, ticket, *binding) is None:
                return ref
        except Exception:
            pass
        raise MigrationGrantError("MGV-004")

    def _clock(self) -> int:
        try:
            return self._idn.now()
        except Exception:
            raise MigrationGrantError("MGV-001") from None  # no clock, no live session

    def _in_time(self, rec: GrantRecord) -> bool:
        return 0 <= self._clock() - rec.issued_at < GRANT_TTL

    def _caller(self, staff, support_grant_id, tenant_id) -> AccessClaims:
        staff = self._staff(staff)
        self._bound(staff, support_grant_id, tenant_id)
        self._role(staff)
        return staff

    def _append(self, tenant_id: str, payload: dict) -> Any:
        try:
            return self._audit.append(tenant_id, payload)
        except Exception:
            raise MigrationGrantError("MGV-006") from None

    def _load(self, tenant_id: str, blueprint_id: str, revision: int) -> dict:
        try:
            doc = self._documents.get(tenant_id, blueprint_id, revision)
        except Exception:
            raise MigrationGrantError("MGV-007") from None
        meta = doc.get("meta") if isinstance(doc, dict) else None
        if (not isinstance(meta, dict) or meta.get("id") != blueprint_id or type(meta.get("revision")) is not int
                or meta["revision"] != revision):
            raise MigrationGrantError("MGV-005")
        try:
            return copy.deepcopy(doc)
        except Exception:  # RecursionError on a very deep document, or a value that cannot be copied
            raise MigrationGrantError("MGV-005") from None

    def _deny(self, staff: AccessClaims, support_grant_id, tenant_id: str, code: str) -> None:
        """One `grant_issue_denied` event per sign-in and code, only once the support grant has bound the caller to
        this tenant (so no unbound caller writes to a tenant's chain). Best effort: the refusal stands either way."""
        try:
            if self._records.note_denial((staff.subject, staff.auth_time, code)) is True:
                self._audit.append(tenant_id, {"action": _PREFIX + "grant_issue_denied", "operator": staff.subject,
                                               "auth_time": staff.auth_time, "support_grant_id": support_grant_id,
                                               "code": code})
        except Exception:
            pass

    # --- issue ---------------------------------------------------------------------------------------------------
    def issue(self, staff, support_grant_id: str, tenant_id: str, blueprint_id: str, revision: int,
              target_version: str, step_up_ticket=None) -> OperatorGrant:
        """A grant to migrate the tenant's stored revision to `target_version`. `step_up_ticket` is minted for
        `issue_binding` of the same arguments and the revision shown. Raises MigrationGrantError only."""
        staff = self._staff(staff)
        self._bound(staff, support_grant_id, tenant_id)
        try:
            source, start, state = self._issuable(staff, tenant_id, blueprint_id, revision, target_version)
            ref = self._pay(staff, step_up_ticket, issue_binding(
                tenant_id, support_grant_id, blueprint_id, revision, start, target_version, state, source))
            # identity may answer late: everything is asked again before any write, the revision too
            self._caller(staff, support_grant_id, tenant_id)
            if self._issuable(staff, tenant_id, blueprint_id, revision, target_version) != (source, start, state):
                raise MigrationGrantError("MGV-005")
            now = self._clock()
        except MigrationGrantError as e:
            self._deny(staff, support_grant_id, tenant_id, e.code)
            raise
        rec = GrantRecord("", tenant_id, staff.subject, staff.session_id, staff.auth_time, support_grant_id,
                          blueprint_id, revision, target_version, start, state, source, now, ref)
        event = self._append(tenant_id, _issue_payload(rec))
        rec = dataclasses.replace(rec, audit_ref=f"aud:{tenant_id}:{event.seq}:{event.event_hash}")
        try:
            grant = OperatorGrant(operator=staff.subject, step_up=True, audit_ref=rec.audit_ref,
                                  blueprint_id=blueprint_id, revision=revision, target_version=target_version)
        except Exception:
            raise MigrationGrantError("MGV-005") from None
        try:
            stored = self._records.put_new(rec)
        except Exception:
            stored = False
        if stored is not True:  # the request event then names no record, so no verifier accepts it
            raise MigrationGrantError("MGV-007")
        try:
            self._append(tenant_id, {"action": _PREFIX + "grant_issued", "grant_audit_ref": rec.audit_ref})
        except MigrationGrantError:
            self._move(rec.audit_ref, ISSUED, VOID)
            raise
        return grant

    def _issuable(self, staff, tenant_id, blueprint_id, revision, target_version) -> tuple:
        """The checks after the tenant binding: role, inputs and the stored revision. Returns (source sha256, start
        version, build state); raises MigrationGrantError. Nothing is written and no ticket is spent."""
        self._role(staff)
        if type(revision) is not int or revision < 1 or type(blueprint_id) is not str \
                or not 0 < len(blueprint_id) <= _MAX_ID or parse_version(target_version) is None:
            raise MigrationGrantError("MGV-005")
        try:  # every rule the grant type applies, before any write
            grant_problem = _grant_problem(_Draft(staff.subject, True, "aud:x", blueprint_id, revision,
                                                  target_version))
        except Exception:
            grant_problem = "invalid"
        if grant_problem:
            raise MigrationGrantError("MGV-005")
        doc = self._load(tenant_id, blueprint_id, revision)
        meta = doc["meta"]
        state, start = meta.get("buildState"), meta.get("schemaVersion")
        if (not isinstance(state, str) or state not in PRE_LIVE_FROZEN or parse_version(start) is None
                or parse_version(target_version) <= parse_version(start)):
            raise MigrationGrantError("MGV-005")  # a target at or below the stored version migrates nothing
        try:
            return _sha256(doc), start, state
        except Exception:
            raise MigrationGrantError("MGV-005") from None

    # --- verify --------------------------------------------------------------------------------------------------
    def _verifier(self, staff, support_grant_id, tenant_id, resume: bool) -> Callable[[Any], bool]:
        """The `grant_verifier` migrate_stored hands to migrate(), bound to this staff session, support grant and
        tenant; it spends the grant once. Private: a public verifier would let a caller run migrate() on its own
        document and spend the grant there. `resume`: accept a grant migrate_stored already spent but did not save,
        without spending it again."""
        def verify(grant: Any) -> bool:
            try:
                return self._verify(staff, support_grant_id, tenant_id, grant, resume)
            except Exception:
                return False
        return verify

    def _record(self, grant, staff, support_grant_id, tenant_id):
        rec = self._records.get(grant.audit_ref)
        ok = (isinstance(rec, GrantRecord) and rec.audit_ref == grant.audit_ref and rec.tenant_id == tenant_id
              and rec.operator == grant.operator == staff.subject and rec.session_id == staff.session_id
              and rec.auth_time == staff.auth_time and rec.support_grant_id == support_grant_id
              and (rec.blueprint_id, rec.revision, rec.target_version) == (
                  grant.blueprint_id, grant.revision, grant.target_version))
        return rec if ok else None

    def _verify(self, staff, support_grant_id, tenant_id, grant, resume) -> bool:
        if type(grant) is not OperatorGrant or grant.step_up is not True:
            return False
        staff = self._caller(staff, support_grant_id, tenant_id)
        rec = self._record(grant, staff, support_grant_id, tenant_id)
        if rec is None or rec.status != (USED if resume else ISSUED) or not self._in_time(rec):
            return False
        prefix, ref_tenant, seq, digest = grant.audit_ref.split(":")
        if prefix != "aud" or ref_tenant != tenant_id or not seq.isdigit():
            return False
        events = self._audit.read(tenant_id)  # verifies the chain and its anchor; raises on tampering
        idx = int(seq)
        if idx >= len(events) or events[idx].event_hash != digest or events[idx].payload() != _issue_payload(rec):
            return False
        issued = {"action": _PREFIX + "grant_issued", "grant_audit_ref": grant.audit_ref}
        if not any(e.payload() == issued for e in events[idx + 1:]):
            return False  # issue did not finish (the record could not be voided either)
        if resume:
            return True
        self._append(tenant_id, {"action": _PREFIX + "grant_used", "operator": staff.subject,
                                 "grant_audit_ref": grant.audit_ref})
        return self._records.transition(grant.audit_ref, ISSUED, USED) is True

    # --- run and save --------------------------------------------------------------------------------------------
    def migrate_stored(self, staff, support_grant_id: str, tenant_id: str, grant: Any) -> dict:
        """Migrate the tenant's stored revision named by `grant` and store the result. Returns a copy of what was
        stored. Raises MigrationGrantError. The save is conditional on the stored revision still having the content
        hash the grant recorded; a revision changed during the run is not overwritten (MGV-010). MGV-006 or MGV-007
        before the document write means nothing was stored and a second call resumes. Two exceptions: MGV-007 after
        the write (the record could not move to `saved`) and MGV-006 at the last step (the `saved` event could not be
        written) mean the document IS stored; the trail then holds `save_requested` with no `saved`, and SEC-008 needs
        a reconcile path for both."""
        staff = self._caller(staff, support_grant_id, tenant_id)
        if type(grant) is not OperatorGrant:
            raise MigrationGrantError("MGV-010")
        try:
            rec = self._record(grant, staff, support_grant_id, tenant_id)
        except Exception:
            raise MigrationGrantError("MGV-007") from None
        if rec is None or rec.status not in (ISSUED, USED):
            raise MigrationGrantError("MGV-010")  # not this session's grant, void, or saved already
        if not self._in_time(rec):
            raise MigrationGrantError("MGV-004")
        doc = self._load(tenant_id, rec.blueprint_id, rec.revision)
        try:
            same = _sha256(doc) == rec.source_sha256
        except Exception:
            same = False
        if not same:
            raise MigrationGrantError("MGV-010")  # the stored revision changed since the grant was issued
        result = migrate(doc, rec.target_version, allow_non_draft=grant,
                         grant_verifier=self._verifier(staff, support_grant_id, tenant_id, rec.status == USED),
                         registry=self._registry, validate_result=self._validate)
        if not result.ok or result.grant is not grant or result.requires_reapproval is not True:
            raise MigrationGrantError("MGV-010")
        try:  # copy and hash before the record moves, so a value JSON cannot hold leaves the grant usable
            stored = copy.deepcopy(result.blueprint)
            content = _sha256(stored)
        except Exception:
            raise MigrationGrantError("MGV-010") from None
        try:
            claimed = self._records.transition(grant.audit_ref, USED, SAVING)
        except Exception:
            raise MigrationGrantError("MGV-007") from None
        if claimed is not True:
            raise MigrationGrantError("MGV-010")  # a concurrent save holds it
        payload = {"operator": staff.subject, "grant_audit_ref": grant.audit_ref, "blueprint_id": rec.blueprint_id,
                   "revision": rec.revision, "from_version": rec.from_version, "to_version": rec.target_version,
                   "previous_build_state": rec.previous_build_state, "source_sha256": rec.source_sha256,
                   "content_sha256": content}
        try:
            self._append(tenant_id, {"action": _PREFIX + "save_requested", **payload})
        except MigrationGrantError:
            self._move(grant.audit_ref, SAVING, USED)
            raise
        try:  # only if the stored revision still has the content this run started from
            written = self._documents.save(tenant_id, rec.blueprint_id, rec.revision, stored,
                                           expected_sha256=rec.source_sha256)
        except Exception:  # the write may have committed before the error (a lost acknowledgement): read it back
            try:
                now = self._documents.get(tenant_id, rec.blueprint_id, rec.revision)
                now_sha = _sha256(now)
            except Exception:  # outcome unknown: stay in `saving` for the reconcile path (SEC-008)
                try:
                    self._audit.append(tenant_id, {"action": _PREFIX + "save_outcome_unknown", **payload})
                except Exception:
                    pass
                raise MigrationGrantError("MGV-007") from None
            written = True if now_sha == content else None
        if written is not True:
            self._move(grant.audit_ref, SAVING, USED)
            try:
                self._audit.append(tenant_id, {"action": _PREFIX + "save_failed", **payload,
                                               "reason": "store_failed" if written is None else "revision_changed"})
            except Exception:
                pass  # save_requested without saved already shows the save did not finish
            raise MigrationGrantError("MGV-007" if written is None else "MGV-010")
        try:
            done = self._records.transition(grant.audit_ref, SAVING, SAVED)
        except Exception:
            done = False
        if done is not True:  # stored; the record stays in `saving` (SEC-008 needs a reconcile path for it)
            try:
                self._audit.append(tenant_id, {"action": _PREFIX + "saved", **payload})
            except Exception:
                pass
            raise MigrationGrantError("MGV-007")
        self._append(tenant_id, {"action": _PREFIX + "saved", **payload})  # MGV-006 here means stored (see docstring)
        return copy.deepcopy(stored)

    def _move(self, audit_ref: str, frm: str, to: str) -> None:
        """Best-effort status move after a failure. Its own failure is swallowed, because the original error is the
        one to report; the record then stays where it was (for `saving`, SEC-008 needs a reconcile path)."""
        try:
            self._records.transition(audit_ref, frm, to)
        except Exception:
            pass


@dataclass(frozen=True)
class _Draft:
    """The grant's fields, checked with the grant type's own rules before anything is written."""
    operator: str
    step_up: bool
    audit_ref: str
    blueprint_id: str
    revision: int
    target_version: str


__all__ = ["MIGRATOR_ROLE", "SUPPORT_SCOPE", "GrantRecord", "MigrationGrantError", "MigrationGrantService"]
