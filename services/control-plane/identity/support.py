"""Staff just-in-time support grants (ADR-0007 item 7; PLT-019 and SEC-008 build
the screens). A staff member requests access to one tenant with a reason, scope
and duration. An owner or admin of the whole company approves it; an owner or admin of
any part of it can end it early. Each needs a single-use step-up ticket bound to that
grant (SEC-026, ADR-0047 F2).
The grant expires on its own, and a suspension of the tenant ends every request and
visit from before it: the lift brings none back (ADR-0118). Staff never approve, and
nobody approves a grant for themselves. Every step lands in the tenant-visible audit."""

import hashlib
import json
import re
import secrets
import unicodedata
from typing import Callable, Optional

from .errors import IdentityError
from .models import OPEN_TENANT, GrantStatus, PrincipalKind, Realm, SupportGrant, TenantState
from .policy import is_company_owner_or_admin, is_owner_or_admin
from .service import STEP_UP_MAX_AGE, IdentityService  # noqa: F401 (re-exported)
from .tokens import AccessClaims, check_live, log_place, own_tenant

MAX_SUPPORT_SECONDS = 4 * 3600
MAX_REASON_LEN = 500
PENDING_TTL = 24 * 3600  # a request not approved within this is dead (Q-154)
MAX_PENDING = 5  # unexpired pending requests per staff member and tenant (IDN-045)
APPROVE_ACTION = "support.approve"  # the step-up action an approval ticket must be bound to
REVOKE_ACTION = "support.revoke"  # the step-up action a revoke ticket must be bound to
# A reason holds only what the approver can read (M1, SEC-026): letters, marks,
# numbers, punctuation, symbols, the plain and the non-breaking space, and the
# marks used in ordinary Arabic typing (ZWNJ, ZWJ, LRM, RLM, ALM). Every other
# format, control, separator, private-use, surrogate or unassigned character is refused.
_REASON_CATEGORIES = ("L", "M", "N", "P", "S")
_REASON_EXTRA = frozenset("\u0020\u00a0\u200c\u200d\u200e\u200f\u061c")
# default-ignorable characters outside the format class and blank glyphs: they
# render as nothing or as an empty box
_INVISIBLE = frozenset(map(chr, [0x034F, 0x115F, 0x1160, 0x17B4, 0x17B5, 0x3164, 0xFFA0,
                                 0x2800, 0xFFFC, 0x13441, 0x13442, 0x16FE4, 0x1D159,
                                 *range(0x180B, 0x1810), *range(0xFE00, 0xFE10),
                                 *range(0xE0100, 0xE01F0)]))
_SCOPE_ITEM = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")  # a plain permission id


def support_grant_digest(grant: SupportGrant) -> str:
    """SHA-256 (hex) of what the approver is shown and agrees to: the grant id, the
    staff member, the tenant, the reason, the scope, the request time and the
    duration. The client computes it from the grant it displays, to mint the
    ticket; `approve` recomputes it from the stored grant, never from the caller.

    Exact encoding: the JSON array
    `["support.grant/v1", grant_id, staff_id, tenant_id, reason, [scope...],
    requested_at, duration]` with no whitespace (separators `,` and `:`), non-ASCII
    text written as raw UTF-8 (`ensure_ascii=False`), the scope items sorted by code
    point, `requested_at` and `duration` as JSON integers; the hash is over the UTF-8
    bytes. A fixed example with Arabic text is pinned in
    `tests/identity/test_sec026_stepup_approvals.py::test_digest_fixed_vector`."""
    body = ["support.grant/v1", grant.grant_id, grant.staff_id, grant.tenant_id, grant.reason,
            sorted(grant.scope), grant.requested_at, grant.duration]
    raw = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _reason_ok(text: str) -> bool:
    """`text` (already stripped) is made only of characters the approver can see,
    plus spaces and the Arabic typing marks in `_REASON_EXTRA`, and holds at least
    one visible letter, number, punctuation mark or symbol. So no control, bidi
    override, tag, zero-width space, line or paragraph separator, private-use,
    surrogate (the digest stays computable) or unassigned character gets through."""
    first = next((ch for ch in text if ch not in _REASON_EXTRA), "")
    if first and unicodedata.category(first)[0] == "M":
        return False  # a leading mark would join the text shown before the reason
    visible = False
    for ch in text:
        if ch in _REASON_EXTRA:
            continue
        cat = unicodedata.category(ch)
        if cat[0] not in _REASON_CATEGORIES or ch in _INVISIBLE:
            return False
        visible = visible or cat[0] != "M"
    return visible


def _pending_live(grant, now) -> bool:
    return grant.requested_at + PENDING_TTL > now


def _staff_claims(claims, now) -> AccessClaims:
    check_live(claims, now)
    if claims.realm is not Realm.STAFF:
        raise IdentityError("IDN-006")
    return claims


class SupportGrantService:
    def __init__(self, identity: IdentityService,
                 step_up: Optional[Callable[..., None]] = None):
        """`step_up` is `MfaService.redeem_step_up` (claims, ticket, action, target,
        digest). Without it every approval is refused (IDN-064, fail closed)."""
        self.idn = identity
        self._step_up = step_up

    def _live_staff(self, claims) -> AccessClaims:
        """Re-check the staff identity on every call, even after verify_staff_human_token:
        active, current session version, MFA."""
        claims = _staff_claims(claims, self.idn.now())
        staff = self.idn.repo.get_staff(claims.subject)
        if staff is None or not staff.active:
            raise IdentityError("IDN-010")
        if claims.kind is not PrincipalKind.HUMAN or staff.kind is not PrincipalKind.HUMAN:
            raise IdentityError("IDN-070")  # a service never requests or approves support
        if staff.session_version != claims.session_version or claims.mfa_satisfied is not True:
            raise IdentityError("IDN-009")
        return claims

    def _open_tenant(self, tenant_id) -> TenantState:
        tenant = self.idn.repo.get_tenant(tenant_id) if isinstance(tenant_id, str) else None
        if tenant is None or tenant.status not in OPEN_TENANT:
            raise IdentityError("IDN-011")
        return tenant

    def _log_of(self, caller, grant_id):
        """`log_place` of a decision on a visit; for our staff the company comes from the stored grant, None if
        unknown. A customer's own company is known without a look at the grant."""
        named = isinstance(grant_id, str) and own_tenant(caller) is None
        grant = self.idn.repo.get_grant(grant_id) if named else None
        return log_place(caller, grant.tenant_id if grant else None)

    def _staff_act(self, action, caller, tenant_id):
        """The log record of an act that only our staff may do. A customer who tries it is named in the log of
        their own company; the company in the call hears of our staff only."""
        return self.idn.decision(action, Realm.STAFF, caller.subject if own_tenant(caller) else None,
                                 log_place(caller, tenant_id))

    def request(self, staff: AccessClaims, tenant_id: str, reason: str, scope: frozenset,
                duration: int) -> str:
        with self._staff_act("support.request", staff, tenant_id) as ctx:
            staff = self._live_staff(staff)
            ctx["subject"] = staff.subject
            reason = reason.strip() if isinstance(reason, str) else None
            if (not reason or len(reason) > MAX_REASON_LEN or not _reason_ok(reason)
                    or not isinstance(scope, frozenset) or not scope
                    or not all(isinstance(s, str) and _SCOPE_ITEM.fullmatch(s) for s in scope)
                    or isinstance(duration, bool) or not isinstance(duration, int)
                    or not 0 < duration <= MAX_SUPPORT_SECONDS):
                raise IdentityError("IDN-043")
            tenant = self._open_tenant(tenant_id)
            now = self.idn.now()
            grant_id = secrets.token_urlsafe(16)
            # count and insert in one atomic repository step, so concurrent requests
            # cannot each see room under the cap
            if not self.idn.repo.put_grant_if_under_cap(
                    SupportGrant(grant_id, staff.subject, tenant_id, reason, scope, now, duration,
                                 suspension_seq=tenant.suspension_seq), MAX_PENDING, now, PENDING_TTL):
                raise IdentityError("IDN-045")
            return grant_id

    def approve(self, approver: AccessClaims, grant_id: str,
                step_up_ticket: Optional[str] = None) -> SupportGrant:
        """`approver` is a verified customer token for the grant's tenant.
        `step_up_ticket` comes from `MfaService.step_up_for(approver, code,
        APPROVE_ACTION, grant_id, support_grant_digest(grant))` and is spent here,
        once, after the role checks: a missing, reused, expired or otherwise bound
        ticket is IDN-065 and approves nothing. Every check is made again after it, and the store asks
        inside the write whether the approver is still signed in."""
        with self.idn.decision("support.approve", Realm.CUSTOMER, None,
                               self._log_of(approver, grant_id), grant_id) as ctx:
            now = self.idn.now()
            check_live(approver, now)
            ctx["subject"] = approver.subject
            if approver.realm is not Realm.CUSTOMER:
                raise IdentityError("IDN-041")
            grant = self._approvable(approver, grant_id, now)
            self._spend(approver, step_up_ticket, APPROVE_ACTION, grant)
            now = self.idn.now()  # identity may answer late; one read for the 24 hours and the approval
            self._approvable(approver, grant_id, now)
            # compare-and-set: only a still-PENDING grant can be approved, so a
            # concurrent revoke or approval wins and nothing is extended (Q-153)
            approved = self.idn.repo.transition_grant(
                grant_id, frozenset({GrantStatus.PENDING}),
                {"status": GrantStatus.APPROVED, "approved_by": approver.subject,
                 "approved_at": now, "expires_at": now + grant.duration}, approver)
            if approved is None:
                raise IdentityError("IDN-042")
            self.idn.audit.record(at=now, action="support.granted", decision="allow", code="OK",
                                  realm=Realm.STAFF.value, subject=grant.staff_id,
                                  tenant=grant.tenant_id, detail=grant_id)
            return approved

    def _approvable(self, approver, grant_id, now) -> SupportGrant:
        """Every check of an approval except its ticket. The visit of another company answers as one that does
        not exist."""
        grant = self.idn.repo.get_grant(grant_id)
        if (grant is None or grant.tenant_id != approver.tenant or grant.status is not GrantStatus.PENDING
                or not _pending_live(grant, now)):
            raise IdentityError("IDN-042")
        staff = self.idn.repo.get_staff(grant.staff_id)
        if staff is None or not staff.active:
            raise IdentityError("IDN-010")
        person = self.idn.repo.get_person(approver.subject)
        channels = person.verified_channels if person else frozenset()
        if (approver.subject in staff.linked_person_ids
                or channels & staff.verified_channels):
            raise IdentityError("IDN-041")
        if not is_company_owner_or_admin(self.idn.caller_roles(approver, grant.tenant_id)):
            raise IdentityError("IDN-040")
        if self._open_tenant(grant.tenant_id).suspension_seq != grant.suspension_seq:
            raise IdentityError("IDN-042", "suspended_since")
        return grant

    def _spend(self, claims, ticket, action, grant) -> None:
        """Redeem a step-up ticket bound to `action`, the grant id and the digest
        of the stored grant. No redeemer, or one that returns anything but None
        without raising, is IDN-064 (fail closed)."""
        if self._step_up is None:
            raise IdentityError("IDN-064")
        if self._step_up(claims, ticket, action, grant.grant_id,
                         support_grant_digest(grant)) is not None:
            raise IdentityError("IDN-064")

    def revoke(self, caller: AccessClaims, grant_id: str,
               step_up_ticket: Optional[str] = None) -> None:
        """Any owner or admin role of the company, whatever scope it states or if it states none, ends a grant
        early: a stop, which only takes access away, for good, and changes nothing else. `step_up_ticket` comes from
        `MfaService.step_up_for(caller, code, REVOKE_ACTION, grant_id,
        support_grant_digest(grant))` and is spent once, after the role checks; an
        approval ticket, or any missing, reused or expired one, is IDN-065. The store asks
        inside the write whether the caller is still signed in."""
        with self.idn.decision("support.revoke", Realm.CUSTOMER, None,
                               self._log_of(caller, grant_id), grant_id) as ctx:
            check_live(caller, self.idn.now())  # authenticate before reading the grant
            ctx["subject"] = caller.subject
            if caller.realm is not Realm.CUSTOMER:  # our staff ask a customer to end it
                raise IdentityError("IDN-006")
            grant = self.idn.repo.get_grant(grant_id)
            if (grant is None or grant.tenant_id != caller.tenant  # as in `_approvable`
                    or grant.status is GrantStatus.REVOKED):
                raise IdentityError("IDN-042")
            if not is_owner_or_admin(self.idn.caller_roles(caller, grant.tenant_id)):
                raise IdentityError("IDN-040")
            self._spend(caller, step_up_ticket, REVOKE_ACTION, grant)
            # revoke is terminal and wins any race: from PENDING or APPROVED only.
            # Only the status changes, so a racing approval's fields are kept.
            if self.idn.repo.transition_grant(
                    grant_id, frozenset({GrantStatus.PENDING, GrantStatus.APPROVED}),
                    {"status": GrantStatus.REVOKED}, caller) is None:
                raise IdentityError("IDN-042")

    def check_access(self, staff: AccessClaims, grant_id: str, tenant_id: str,
                     scope_item: str) -> SupportGrant:
        """Call on every staff request to tenant data, after verify_staff_human_token."""
        with self._staff_act("support.access", staff, tenant_id) as ctx:
            staff = self._live_staff(staff)
            ctx["subject"] = staff.subject
            grant = self.idn.repo.get_grant(grant_id)
            if grant is not None and grant.tenant_id == tenant_id:
                ctx["detail"] = grant.grant_id  # its own visit; any other text stays out of the company's log
            tenant = self._open_tenant(tenant_id)
            now = self.idn.now()
            if (grant is None or grant.status is not GrantStatus.APPROVED
                    or grant.staff_id != staff.subject or grant.tenant_id != tenant_id
                    or grant.expires_at is None or grant.expires_at <= now
                    or grant.approved_at is None
                    or grant.approved_at >= grant.requested_at + PENDING_TTL
                    or grant.expires_at > grant.approved_at + min(grant.duration,
                                                                  MAX_SUPPORT_SECONDS)):
                raise IdentityError("IDN-042")
            if grant.suspension_seq != tenant.suspension_seq:
                raise IdentityError("IDN-042", "suspended_since")
            if scope_item not in grant.scope:
                raise IdentityError("IDN-044")
            return grant
