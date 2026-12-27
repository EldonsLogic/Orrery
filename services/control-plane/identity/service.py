"""Sessions and tokens for customers and staff (ADR-0007 items 3, 6, 7, 10).

`mfa_satisfied` and `auth_time` are the outcome of authentication, supplied by
the authenticator (the identity provider chosen in the spike), never by the
end user's request. Every decision is audited; every failure denies.
One exception: the repeated check of an open stream that says yes is counted by
the caller, who hands in the number (`record_repeated`, ADR-0097 item 11)."""

import hashlib
import json
import re
import secrets
import threading
from contextlib import contextmanager

from .audit import ALLOW, DENY, AuditLog
from .errors import IdentityError
from .models import (OPEN_TENANT, Channel, Clock, Membership, MembershipStatus,
                     PrincipalKind, Realm, RefreshRecord, StaffChange, StaffChangeStatus,
                     TenantStatus, TokenPair, VerifiedWorkload)
from .policy import RoleInfo, is_owner, mfa_required, resolve_roles, role_requires_mfa
from .repository import AUDITED, Repository
from .tokens import MAX_TTL, AccessClaims, RealmConfig, check_live, decode, encode

# a closed tenant has no way back; suspending it would make it liftable (#673 review F1)
CLOSED_TENANT = frozenset({TenantStatus.DELETED, TenantStatus.EXPORTED})

DEFAULT_REFRESH_TTL = 12 * 3600
MAX_SESSION_AGE = 7 * 24 * 3600  # a refresh family never outlives this after sign-in
REVOKE_REASONS = frozenset({"compromise", "logout", "admin"})
SERVICE_ROLES = frozenset({"evidence_reader", "hold_issuer"})  # Q-490: all a service may hold
STAFF_CHANGE_TTL = 24 * 3600  # a pending staff change expires after a day
STAFF_CHANGE_LEASE = 60  # an `applying` claim older than this may be reclaimed (PLT-048)
STAFF_CHANGE_ACTIONS = frozenset({"link", "unlink", "founder"})
RESTRICTED_STAFF_ROLE = "platform_admin"  # guards staff links and the founder flag (Q-450)
STEP_UP_MAX_AGE = 300  # admin-kind changes need an MFA sign-in this recent (ADR-0007 item 6)
MFA_FOR_ALL_ACTION = "tenant.mfa_for_all"  # the step-up action an MFA-for-all ticket is bound to
STAFF_REQUEST_ACTION = "staff.change.request"  # target: `staff_a` of the change
STAFF_APPROVE_ACTION = "staff.change.approve"  # target: the change id


def _digest(*shown) -> str:
    """What a step-up ticket is bound to: SHA-256 (hex) over the compact UTF-8 JSON array of
    `shown` (separators `,` and `:`, raw UTF-8). The client mints the ticket with it from what
    the person sees; the service computes it again from its own rows."""
    raw = json.dumps(shown, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def tenant_mfa_digest(tenant_id, enabled) -> str:
    """The setting the owner agrees to: `["tenant.mfa_for_all/v1", tenant_id, enabled]`."""
    return _digest("tenant.mfa_for_all/v1", tenant_id, enabled)


def staff_request_digest(action, staff_a, staff_b, flag) -> str:
    """The change a staff member asks for: `["staff.change.request/v1", action, staff_a, staff_b,
    flag]`; `staff_b` is `""` and `flag` the new value for a founder change, `flag` is false for a link."""
    return _digest("staff.change.request/v1", action, staff_a, staff_b, flag)


def staff_change_digest(change) -> str:
    """The request the approver is shown: `["staff.change.approve/v1", change_id, action, staff_a,
    staff_b, flag, requested_by, requested_at, expires_at, requester_session]` (times and the session
    version are integers)."""
    return _digest("staff.change.approve/v1", change.change_id, change.action, change.staff_a, change.staff_b,
                   change.flag, change.requested_by, change.requested_at, change.expires_at,
                   change.requester_session)


def secret_hash(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


class IdentityService:
    def __init__(self, *, repo: Repository, customer: RealmConfig, staff: RealmConfig,
                 roles, audit: AuditLog, clock: Clock, refresh_ttl: int = DEFAULT_REFRESH_TTL,
                 staff_roles=None, workload_issuers=frozenset(), notifier=None):
        if (customer.realm is not Realm.CUSTOMER or staff.realm is not Realm.STAFF
                or customer.issuer == staff.issuer or customer.audience == staff.audience
                or not _is_int(refresh_ttl) or not 0 < refresh_ttl <= MAX_SESSION_AGE):
            raise IdentityError("IDN-051")
        self.repo, self.customer, self.staff = repo, customer, staff
        self.roles, self.audit, self.clock = roles, audit, clock
        self.refresh_ttl = refresh_ttl
        # Staff role store: `staff_roles_for(staff_id)` -> frozenset of role names.
        # None means restricted staff changes are refused (Q-450, fail closed).
        self.staff_roles = staff_roles
        # Issuers whose workload credentials are trusted for service tokens (Q-490).
        # Empty means no service token can be issued (fail closed).
        self.workload_issuers = frozenset(workload_issuers)
        # Called with a dict on each staff change request and apply, so the founders
        # hear about it; a failure is audited and never blocks the change.
        self.notifier = notifier
        # `MfaService.redeem_step_up`, set once the MFA service exists (it is built
        # from this one). None means every ticket-gated change is refused (IDN-064).
        # A plain attribute like `repo`, `roles` and `audit`: in-process code can swap
        # any of them, so a set-once guard here would protect nothing (PR #832 L3).
        self.step_up_redeemer = None
        self._apply_lock = threading.Lock()  # serialises staff change applies (one process)

    # -- shared helpers -------------------------------------------------
    def now(self) -> int:
        t = self.clock()
        if not _is_int(t):
            raise IdentityError("IDN-051")
        return t

    @contextmanager
    def decision(self, action, realm: Realm, subject, tenant, detail: str = ""):
        """Audit allow on success, deny with the reason code on any failure."""
        ctx = {}  # a caller may set "subject" once a token has been verified
        try:
            yield ctx
        except Exception as err:
            if ctx.get("no_deny"):
                raise  # the caller wrote its own non-deny record (unknown outcome, ADR-0110)
            subject = ctx.get("subject", subject)
            code = err.code if isinstance(err, IdentityError) else "ERROR"
            why = err.reason if isinstance(err, IdentityError) else ""
            # first, because the audit cuts a long detail at its end
            shown = f"reason={why} {detail}".rstrip() if why else detail
            self.audit.record(at=self.clock(), action=action, decision=DENY, code=code,
                              realm=realm.value, subject=subject, tenant=tenant, detail=shown)
            raise
        if ctx.get("recorded"):
            return  # the caller wrote this allow itself, inside its lock (ADR-0110 step 4)
        self.audit.record(at=self.clock(), action=action, decision=ALLOW, code="OK",
                          realm=realm.value, subject=ctx.get("subject", subject), tenant=tenant, detail=detail)

    def active_membership(self, person_id, tenant_id) -> Membership:
        person = self.repo.get_person(person_id)
        if person is None or not person.active:
            raise IdentityError("IDN-010")
        tenant = self.repo.get_tenant(tenant_id)
        if tenant is None or tenant.status not in OPEN_TENANT:
            raise IdentityError("IDN-011")
        m = self.repo.get_membership(person_id, tenant_id)
        if m is None or m.status is not MembershipStatus.ACTIVE:
            raise IdentityError("IDN-009")
        return m

    def caller_roles(self, caller: AccessClaims, tenant_id: str) -> tuple:
        """Roles of a verified customer caller in that tenant, from the resolver."""
        check_live(caller, self.now())  # sealed, inside nbf/exp (Q-152)
        if caller.realm is not Realm.CUSTOMER or caller.tenant != tenant_id:
            raise IdentityError("IDN-006")
        m = self.active_membership(caller.subject, tenant_id)
        if m.session_version != caller.session_version:
            raise IdentityError("IDN-009")
        return resolve_roles(self.roles, tenant_id, caller.subject)

    # -- customer tokens ------------------------------------------------
    def _entry_check(self, person_id, tenant_id, mfa_satisfied) -> Membership:
        m = self.active_membership(person_id, tenant_id)
        roles = resolve_roles(self.roles, tenant_id, person_id)
        tenant = self.repo.get_tenant(tenant_id)
        person = self.repo.get_person(person_id)
        if mfa_required(roles, tenant_mfa_for_all=tenant.mfa_for_all,
                        membership_flag=m.mfa_required):
            if not (mfa_satisfied is True and person.mfa_enrolled):
                raise IdentityError("IDN-013")
        return m

    def _mint(self, m: Membership, mfa: bool, auth_time: int, family_id: str, now: int,
              session_id: str):
        secret = secrets.token_urlsafe(32)
        expires = min(now + self.refresh_ttl, auth_time + MAX_SESSION_AGE)
        # Stored first and atomically refused if the family was revoked meanwhile,
        # so a rotation racing reuse detection never returns a live pair.
        if not self.repo.put_refresh(RefreshRecord(secret_hash(secret), family_id, m.person_id,
                                                   m.tenant_id, m.session_version, mfa,
                                                   auth_time, expires, session_id=session_id)):
            raise IdentityError("IDN-021")
        token, exp = encode(self.customer, subject=m.person_id, tenant=m.tenant_id,
                            session_version=m.session_version, mfa_satisfied=mfa,
                            auth_time=auth_time, now=now, kind=PrincipalKind.HUMAN,
                            session_id=session_id)
        return TokenPair(token, secret, exp)

    def require_step_up(self, claims: AccessClaims) -> None:
        """Fresh MFA sign-in within STEP_UP_MAX_AGE; refresh keeps the old auth_time."""
        check_live(claims, self.now())
        if claims.kind is not PrincipalKind.HUMAN:  # a service or agent never presents one
            raise IdentityError("IDN-070")
        if not claims.mfa_satisfied or self.now() - claims.auth_time > STEP_UP_MAX_AGE:
            raise IdentityError("IDN-013")

    def _spend(self, caller, ticket, action, target, digest) -> None:
        """Spend a single-use step-up ticket bound to exactly this (SEC-026, ADR-0047 F2). Identity's
        own refusal goes out as it is (IDN-065 for the ticket). No redeemer, any other error or any
        answer but None is IDN-064: fail closed."""
        try:
            paid = (self.step_up_redeemer is not None
                    and self.step_up_redeemer(caller, ticket, action, target, digest) is None)
        except IdentityError:
            raise
        except Exception:
            paid = False
        if not paid:
            raise IdentityError("IDN-064")

    def step_up_available(self, claims: AccessClaims) -> bool:
        """Non-consuming check that `require_step_up` would pass now (Q-541, Q-544).
        A hint only, never an authorisation check: it reads the time window, not
        whether the session is still valid. Gates use `MfaService.redeem_step_up`."""
        try:
            self.require_step_up(claims)
        except IdentityError:
            return False
        return True

    def issue_customer_token(self, person_id, tenant_id, *, mfa_satisfied, auth_time) -> TokenPair:
        """One token for one tenant (workspace). Switching workspace calls this again."""
        with self.decision("token.issue", Realm.CUSTOMER, person_id, tenant_id):
            now = self.now()
            if not _is_int(auth_time) or auth_time > now or now - auth_time > MAX_SESSION_AGE:
                raise IdentityError("IDN-008")
            m = self._entry_check(person_id, tenant_id, mfa_satisfied)
            return self._mint(m, mfa_satisfied is True, auth_time, secrets.token_urlsafe(16), now,
                              secrets.token_urlsafe(16))

    def verify_customer_token(self, token, tenant_id, *, repeated: bool = False) -> AccessClaims:
        """`tenant_id` is the tenant this request is for (from the subdomain). `repeated`: an open stream asks again
        about the token it was opened with. The check is the same and a refusal is recorded as always; a yes is not
        recorded here, the caller counts it and hands the number to `record_repeated` (ADR-0097 item 11)."""
        with self.decision("token.verify", Realm.CUSTOMER, None, tenant_id) as ctx:
            claims = decode(token, self.customer, now=self.now(), tenant=tenant_id)
            ctx["subject"] = claims.subject
            m = self.active_membership(claims.subject, tenant_id)
            if m.session_version != claims.session_version:
                raise IdentityError("IDN-009")
            ctx["recorded"] = repeated is True
            return claims

    def record_repeated(self, tenant_id, person_id, *, screen, minute, count) -> None:
        """One record for the repeated checks of a person on a screen in one minute that said yes. `minute` is its
        first second. Several records may name the same minute (one per stream): added up for one screen, they are the number of
        that screen. Never add up two screens: a stream that shows both hands in the same checks under each."""
        if not (isinstance(screen, str) and re.fullmatch(r"[a-z_]{1,32}", screen) and _is_int(minute)
                and minute >= 0 and minute % 60 == 0 and _is_int(count) and count > 0):
            raise IdentityError("IDN-051")
        self.audit.record(at=self.now(), action="token.verify.repeated", decision=ALLOW, code="OK",
                          realm=Realm.CUSTOMER.value, subject=person_id, tenant=tenant_id,
                          detail=f"screen={screen} minute={minute} count={count}")

    def refresh(self, refresh_token, tenant_id) -> TokenPair:
        """Rotate: each refresh token works once. A second use revokes the family."""
        with self.decision("token.refresh", Realm.CUSTOMER, None, tenant_id):
            if not isinstance(refresh_token, str) or not 0 < len(refresh_token) <= 256:
                raise IdentityError("IDN-020")
            h = secret_hash(refresh_token)
            rec = self.repo.get_refresh(h)
            if (rec is None or rec.tenant_id != tenant_id or rec.revoked
                    or self.repo.is_family_revoked(rec.family_id)):
                raise IdentityError("IDN-020")
            if rec.used or not self.repo.mark_refresh_used(h):
                self.repo.revoke_family(rec.family_id)
                raise IdentityError("IDN-021")
            now = self.now()
            if rec.expires_at <= now:
                raise IdentityError("IDN-020")
            m = self._entry_check(rec.person_id, tenant_id, rec.mfa_satisfied)
            if m.session_version != rec.session_version:
                self.repo.revoke_family(rec.family_id)
                raise IdentityError("IDN-009")
            if not rec.session_id:  # a record without the stable id is not trusted
                raise IdentityError("IDN-020")
            return self._mint(m, rec.mfa_satisfied, rec.auth_time, rec.family_id, now,
                              rec.session_id)

    # -- revocation (internal control-plane calls; callers authorise first) --
    def _bump(self, m: Membership, **fields) -> bool:
        """Field-only bump on the current row (SEC-026, ADR-0047 N2): a stale read
        never undoes a concurrent suspension. False if the row is gone."""
        return self.repo.bump_membership_session(m.person_id, m.tenant_id, **fields)

    def _bump_all(self, memberships) -> None:
        """Bump every row even if one is busy; raise IDN-075 at the end, so one busy
        row never spares the others. A row gone meanwhile has no session left."""
        busy = False
        for m in memberships:
            try:
                self._bump(m)
            except IdentityError as err:
                if err.code != "IDN-075":
                    raise
                busy = True
        if busy:
            raise IdentityError("IDN-075")

    def revoke_sessions(self, person_id, tenant_id, reason: str) -> None:
        with self.decision("session.revoke", Realm.CUSTOMER, person_id, tenant_id, reason):
            if reason not in REVOKE_REASONS:
                raise IdentityError("IDN-034")
            m = self.repo.get_membership(person_id, tenant_id)
            if m is None or not self._bump(m):
                raise IdentityError("IDN-009")

    def end_person_sessions(self, person_id, reason: str = "mfa_change") -> None:
        """Every session of the person in every tenant ends: refresh families are
        tombstoned and each membership's session version is bumped (SEC-005: a
        factor was added or removed, so earlier sessions no longer match)."""
        with self.decision("session.revoke_all", Realm.CUSTOMER, person_id, None, reason):
            members = self.repo.memberships_for_person(person_id)
            for m in members:
                for family_id in self.repo.families_for(person_id, m.tenant_id):
                    self.repo.revoke_family(family_id)
            self._bump_all(members)

    def suspend_membership(self, person_id, tenant_id) -> None:
        with self.decision("membership.suspend", Realm.CUSTOMER, person_id, tenant_id):
            m = self.repo.get_membership(person_id, tenant_id)
            if m is None or not self._bump(m, status=MembershipStatus.SUSPENDED):
                raise IdentityError("IDN-009")

    def remove_membership(self, person_id, tenant_id) -> None:
        """Keeps the session high-water mark so a re-admission starts above every
        old token, and tombstones every refresh family of the membership. IDN-075
        means not removed (the row stayed busy): the refresh families are already
        revoked, access tokens live until expiry; retry the removal."""
        with self.decision("membership.remove", Realm.CUSTOMER, person_id, tenant_id):
            if self.repo.get_membership(person_id, tenant_id) is None:
                raise IdentityError("IDN-009")
            for family_id in self.repo.families_for(person_id, tenant_id):
                self.repo.revoke_family(family_id)
            # delete only the row whose version was recorded, so a bump that lands
            # in between is counted in the high-water mark (#651 review)
            if not self.repo.remove_membership_recording_version(person_id, tenant_id):
                raise IdentityError("IDN-009")

    def next_session_version(self, person_id, tenant_id) -> int:
        """Session version for a new membership: above any version used before."""
        hw = self.repo.get_session_high_water(person_id, tenant_id)
        if not _is_int(hw) or hw < 0:
            raise IdentityError("IDN-051")
        return hw + 1

    def suspend_tenant(self, tenant_id) -> None:
        """ADR-0007 consequences: suspension blocks issuance and bumps every session.
        A missing, deleted or exported tenant is refused (IDN-011) and left as it is:
        suspended is a state a tenant can come back from, closed ones are not.
        IDN-075 (the row stayed busy) means the tenant is NOT suspended and no
        session was ended: retry the suspension at once."""
        with self.decision("tenant.suspend", Realm.CUSTOMER, None, tenant_id):
            # field-only write on the current row (SEC-026, ADR-0047 N2)
            if not self.repo.set_tenant_fields(tenant_id, refuse_from=CLOSED_TENANT,
                                               status=TenantStatus.SUSPENDED):
                raise IdentityError("IDN-011")
            self._bump_all(self.repo.memberships_for_tenant(tenant_id))

    # -- MFA on role grant and tenant-wide MFA ----------------------------
    def check_role_grant(self, person_id, tenant_id, role: RoleInfo) -> None:
        """Call before the tenant assigns `role`. An MFA-mandatory role needs an
        enrolled person; the membership is flagged and sessions are bumped so
        tokens issued without MFA stop working at once."""
        with self.decision("role.grant", Realm.CUSTOMER, person_id, tenant_id):
            if not isinstance(role, RoleInfo):
                raise IdentityError("IDN-012")
            m = self.active_membership(person_id, tenant_id)
            if role_requires_mfa(role):
                if not self.repo.get_person(person_id).mfa_enrolled:
                    raise IdentityError("IDN-014")
                if not self._bump(m, mfa_required=True):
                    raise IdentityError("IDN-009")  # the membership went meanwhile

    def set_tenant_mfa_for_all(self, caller: AccessClaims, tenant_id, enabled: bool,
                               step_up_ticket=None) -> None:
        """Owner only. `step_up_ticket` comes from `MfaService.step_up_for(caller, code,
        MFA_FOR_ALL_ACTION, tenant_id, tenant_mfa_digest(tenant_id, enabled))` and is
        spent once, after the role check (SEC-026, ADR-0047 F2): a missing, reused,
        expired or otherwise bound ticket is IDN-065 and changes nothing."""
        with self.decision("tenant.mfa_for_all", Realm.CUSTOMER,
                           getattr(caller, "subject", None), tenant_id):
            if not isinstance(enabled, bool):
                raise IdentityError("IDN-034")
            if getattr(caller, "kind", None) is not PrincipalKind.HUMAN:
                raise IdentityError("IDN-070")  # defence in depth: never trust the redeemer alone
            if not is_owner(self.caller_roles(caller, tenant_id)):
                raise IdentityError("IDN-015")
            self._spend(caller, step_up_ticket, MFA_FOR_ALL_ACTION, tenant_id,
                        tenant_mfa_digest(tenant_id, enabled))
            if not self.repo.set_tenant_fields(tenant_id, mfa_for_all=enabled):
                raise IdentityError("IDN-011")
            if enabled:
                self._bump_all(self.repo.memberships_for_tenant(tenant_id))

    # -- staff realm -----------------------------------------------------
    def issue_staff_token(self, staff_id, *, mfa_satisfied, auth_time) -> TokenPair:
        """Staff tokens carry no tenant; tenant access needs a support grant."""
        with self.decision("token.issue", Realm.STAFF, staff_id, None):
            now = self.now()
            if not _is_int(auth_time) or auth_time > now or now - auth_time > MAX_SESSION_AGE:
                raise IdentityError("IDN-008")
            staff = self.repo.get_staff(staff_id)
            if staff is None or not staff.active:
                raise IdentityError("IDN-010")
            if staff.kind is not PrincipalKind.HUMAN:  # services use issue_service_token
                raise IdentityError("IDN-070")
            if not (mfa_satisfied is True and staff.mfa_enrolled):
                raise IdentityError("IDN-013")
            token, exp = encode(self.staff, subject=staff_id, tenant=None,
                                session_version=staff.session_version, mfa_satisfied=True,
                                auth_time=auth_time, now=now, kind=PrincipalKind.HUMAN,
                                session_id=secrets.token_urlsafe(16))
            return TokenPair(token, None, exp)

    def issue_service_token(self, staff_id, *, workload: VerifiedWorkload, auth_time) -> TokenPair:
        """Staff-realm token for a non-human service (Q-490). `workload` is the outcome
        of the authenticator's workload-credential check, never request input: it must
        name this account's workload, come from a trusted issuer and not be expired.
        No MFA, no refresh; short-lived, kind `service`. Every issue is audited with
        the workload id."""
        wid = getattr(workload, "workload_id", None)
        with self.decision("token.issue_service", Realm.STAFF, staff_id, None,
                           f"workload={wid if isinstance(wid, str) else '-'}"):
            now = self.now()
            if not _is_int(auth_time) or auth_time > now or now - auth_time > MAX_TTL:
                raise IdentityError("IDN-008")
            staff = self.repo.get_staff(staff_id)
            if staff is None or not staff.active:
                raise IdentityError("IDN-010")
            if staff.kind is not PrincipalKind.SERVICE:
                raise IdentityError("IDN-070")
            if (not isinstance(workload, VerifiedWorkload) or not _is_int(workload.expires_at)
                    or not isinstance(workload.workload_id, str) or not workload.workload_id
                    or workload.issuer not in self.workload_issuers):
                raise IdentityError("IDN-013", "workload_not_trusted")
            if workload.expires_at <= now:
                raise IdentityError("IDN-013", "workload_expired")
            if not staff.workload_id or workload.workload_id != staff.workload_id:
                raise IdentityError("IDN-013", "workload_not_this_account")
            token, exp = encode(self.staff, subject=staff_id, tenant=None,
                                session_version=staff.session_version, mfa_satisfied=False,
                                auth_time=auth_time, now=now, kind=PrincipalKind.SERVICE,
                                session_id=secrets.token_urlsafe(16),
                                max_exp=workload.expires_at)
            return TokenPair(token, None, exp)

    def staff_roles_of(self, staff_id) -> frozenset:
        """Staff roles from the role store. A service account may hold only
        SERVICE_ROLES: any other role is refused (Q-490), fail closed."""
        if self.staff_roles is None:
            raise IdentityError("IDN-071", "no_staff_role_store")
        try:
            names = self.staff_roles.staff_roles_for(staff_id)
        except Exception:
            raise IdentityError("IDN-071", "staff_role_store_error") from None
        if not isinstance(names, frozenset):
            raise IdentityError("IDN-071", "staff_role_store_bad_value")
        staff = self.repo.get_staff(staff_id)
        if staff is None:
            raise IdentityError("IDN-071", "staff_record_missing")  # roles of no account: fail closed
        if staff.kind is PrincipalKind.SERVICE and not names <= SERVICE_ROLES:
            raise IdentityError("IDN-071", "service_role_not_allowed")
        return names

    def _verify_staff_any(self, token, kind: PrincipalKind) -> AccessClaims:
        """A staff-realm token of the expected kind. The kind is checked inside the
        same audited decision, so a wrong-kind token records one deny and no allow.
        Gateway routes use `verify_staff_human_token`; services use `verify_service_token`."""
        with self.decision("token.verify", Realm.STAFF, None, None) as ctx:
            claims = decode(token, self.staff, now=self.now(), tenant=None)
            ctx["subject"] = claims.subject
            staff = self.repo.get_staff(claims.subject)
            if staff is None or not staff.active:
                raise IdentityError("IDN-010")
            if staff.kind is not claims.kind:
                raise IdentityError("IDN-070")
            if staff.session_version != claims.session_version:
                raise IdentityError("IDN-009")
            if claims.kind is PrincipalKind.HUMAN and not claims.mfa_satisfied:
                raise IdentityError("IDN-009")
            if claims.kind is not kind:
                raise IdentityError("IDN-070", "service_token_on_human_route"
                                    if kind is PrincipalKind.HUMAN else "human_token_on_service_route")
            return claims

    def verify_staff_human_token(self, token) -> AccessClaims:
        """What the gateway uses by default for staff routes: a verified staff token
        whose kind is human. A service token is refused here (IDN-070)."""
        return self._verify_staff_any(token, PrincipalKind.HUMAN)

    def verify_service_token(self, token) -> AccessClaims:
        """For service-to-service calls only: a verified staff token whose kind is
        service. A human token is refused (IDN-070)."""
        return self._verify_staff_any(token, PrincipalKind.SERVICE)

    def revoke_staff_sessions(self, staff_id) -> None:
        with self.decision("session.revoke", Realm.STAFF, staff_id, None):
            # one field on the current row: a concurrent staff change cannot undo it
            if not self.repo.bump_staff_session(staff_id):
                raise IdentityError("IDN-010")

    # -- verified kind, staff links, founder, channel lookup (PLT-034) ---------
    def require_human(self, claims: AccessClaims) -> AccessClaims:
        """For a human decision (Q-431, Q-450): live claims whose verified kind is
        human. Services and agents are refused."""
        check_live(claims, self.now())
        if claims.kind is not PrincipalKind.HUMAN:
            raise IdentityError("IDN-070")
        return claims

    def _restricted_caller(self, caller: AccessClaims, *, founder_ok: bool = False):
        """A live staff human with MFA and the `platform_admin` role (or, when `founder_ok`,
        an active founder). Refused when no staff role store is configured (fail closed,
        Q-450). The act itself is paid with a single-use ticket (`_spend`); a fresh sign-in
        pays for nothing."""
        self.require_human(caller)
        if caller.realm is not Realm.STAFF:
            raise IdentityError("IDN-006")
        if caller.mfa_satisfied is not True:
            raise IdentityError("IDN-013")
        me = self.repo.get_staff(caller.subject)
        if (me is None or not me.active or me.session_version != caller.session_version
                or me.kind is not PrincipalKind.HUMAN):
            raise IdentityError("IDN-009")
        if founder_ok and me.founder is True:
            return me
        if RESTRICTED_STAFF_ROLE not in self.staff_roles_of(caller.subject):
            raise IdentityError("IDN-071", "not_platform_admin")
        return me

    # Restricted staff changes use dual control (Q-450, Q-451, Q-456): a platform_admin
    # requests, a different platform_admin or an active founder approves, and the
    # founders are told on request and on apply. Each of the two people spends their own
    # single-use step-up ticket for their own step (SEC-026, ADR-0047 F2), after every other
    # check: a missing, reused, expired or otherwise bound ticket is IDN-065 and changes
    # nothing. Identity may answer late, so every check is made again after the payment; what
    # changed in between writes nothing and the ticket stays spent.
    def request_staff_link(self, caller, staff_a, staff_b, step_up_ticket=None) -> str:
        return self._request_change(caller, "link", staff_a, staff_b, False, step_up_ticket)

    def request_staff_unlink(self, caller, staff_a, staff_b, step_up_ticket=None) -> str:
        return self._request_change(caller, "unlink", staff_a, staff_b, False, step_up_ticket)

    def request_founder_change(self, caller, staff_id, founder: bool, step_up_ticket=None) -> str:
        return self._request_change(caller, "founder", staff_id, "", founder, step_up_ticket)

    def _request_change(self, caller, action, staff_a, staff_b, flag, ticket) -> str:
        """`ticket` comes from `MfaService.step_up_for(caller, code, STAFF_REQUEST_ACTION, staff_a,
        staff_request_digest(action, staff_a, staff_b, flag))`."""
        with self.decision(f"staff.{action}.request", Realm.STAFF,
                           getattr(caller, "subject", None), None,
                           f"action={action} staff_a={staff_a} staff_b={staff_b} flag={flag}"):
            def check():
                self._restricted_caller(caller)
                self._validate_change(action, staff_a, staff_b, flag, caller.subject)
            check()
            self._spend(caller, ticket, STAFF_REQUEST_ACTION, staff_a,
                        staff_request_digest(action, staff_a, staff_b, flag))
            check()
            now = self.now()
            change = StaffChange(secrets.token_urlsafe(16), action, staff_a, staff_b, flag,
                                 caller.subject, now, now + STAFF_CHANGE_TTL,
                                 requester_session=caller.session_version)
            self.repo.put_change(change)
            self._notify(change, "requested")
            return change.change_id

    def _requester_counts(self, change, code) -> None:
        """Two people decide, so the one who asked must still count when the other approves:
        an active human with the role, and no session ended since. The store asks for the
        account and the sessions again inside the write."""
        if (self.repo.requester_row(change) is None
                or RESTRICTED_STAFF_ROLE not in self.staff_roles_of(change.requested_by)):
            raise IdentityError(code, "requester_no_longer_counts")

    def _approvable(self, caller, change_id) -> tuple:
        """Every check of an approval except its ticket: (request, clock, settle, reclaim)."""
        me = self._restricted_caller(caller, founder_ok=True)
        change = self.repo.get_change(change_id) if isinstance(change_id, str) else None
        now = self.now()
        if change is None:
            raise IdentityError("IDN-073")
        if change.status is StaffChangeStatus.APPLIED and change.notice_pending is not True:
            raise IdentityError("IDN-076")  # already applied and announced
        # Applied, but the applied record or notice is not known to be out (the
        # approver's outcome was unknown, ADR-0110): a caller who passes the
        # approver checks settles it, then is told the request is closed.
        settle = change.status is StaffChangeStatus.APPLIED and change.notice_pending is True
        # A request left `applying` (store failure, process stop) is reclaimed
        # once its lease has run out (PLT-048). It was never applied: the apply
        # and the `applied` mark are one write.
        reclaim = (change.status is StaffChangeStatus.APPLYING and _is_int(change.claimed_at)
                   and change.claimed_at + STAFF_CHANGE_LEASE <= now)
        if not settle and (change.expires_at <= now or (
                change.status is not StaffChangeStatus.PENDING and not reclaim)):
            raise IdentityError("IDN-073")
        if caller.subject == change.requested_by:
            raise IdentityError("IDN-071", "approver_is_requester")
        if caller.subject in (change.staff_a, change.staff_b):
            raise IdentityError("IDN-071", "approver_is_target")
        # An account of the same person (linked in either direction, through a
        # chain, or sharing a verified channel) is not a second approver: not for
        # the requester, not for either party. A lookup failure fails closed.
        if any(self._same_person(caller.subject, other) for other in
               (change.requested_by, change.staff_a, change.staff_b)):
            raise IdentityError("IDN-071", "approver_linked_to_party")
        if not settle:
            self._requester_counts(change, "IDN-073")
            self._validate_change(change.action, change.staff_a, change.staff_b,
                                  change.flag, change.requested_by)
            if (change.action == "founder" and self.repo.any_founder_ever()
                    and me.founder is not True):
                # Once a founder has ever existed (active or not) only an active
                # founder may make or remove one (Q-451). Bootstrap is only the
                # case where no founder row exists at all (ADR-0085).
                raise IdentityError("IDN-071", "founder_needs_founder_approval")
        return change, now, settle, reclaim

    def approve_staff_change(self, caller, change_id, step_up_ticket=None) -> None:
        """`step_up_ticket` comes from `MfaService.step_up_for(caller, code, STAFF_APPROVE_ACTION,
        change_id, staff_change_digest(change))`. Settling an applied change costs one too."""
        with self.decision("staff.change.approve", Realm.STAFF,
                           getattr(caller, "subject", None), None, str(change_id)) as ctx:
            with self._apply_lock:  # an apply that is running now ends first: then it is "already applied"
                shown = staff_change_digest(self._approvable(caller, change_id)[0])
            self._spend(caller, step_up_ticket, STAFF_APPROVE_ACTION, change_id, shown)
            # One apply at a time, and no lock while identity answers: every check is made
            # again inside the lock, so a stale approver or a concurrent un-found cannot act
            # on old state. The notice and the clearing of `notice_pending` also happen
            # inside it.
            with self._apply_lock:
                change, now, settle, reclaim = self._approvable(caller, change_id)
                if staff_change_digest(change) != shown:  # not the request that was paid for
                    raise IdentityError("IDN-073")
                if settle:
                    self._settle_or_unknown(ctx, change, caller.subject)
                    ctx["no_deny"] = True  # the settle record stands in; nothing was approved now
                    raise IdentityError("IDN-076", "settled")
                # Claim (pending, or a lapsed applying claim) -> applying by this
                # approver now, with a fresh random claim id; compare-and-set on the
                # status and the old claim. The loser of a race, or a stale approver,
                # gets IDN-073 and applies nothing.
                claimed = self.repo.transition_change(
                    change_id, change.status,
                    {"status": StaffChangeStatus.APPLYING, "claimed_by": caller.subject,
                     "claimed_at": now, "claim_id": secrets.token_urlsafe(16)},
                    {"claimed_by": change.claimed_by, "claimed_at": change.claimed_at,
                     "claim_id": change.claim_id})
                if claimed is None:
                    raise IdentityError("IDN-073")
                try:
                    if reclaim:
                        self.audit.record(at=self.clock(), action="staff.change.reclaimed",
                                          decision=ALLOW, code="OK", realm=Realm.STAFF.value,
                                          subject=caller.subject, tenant=None,
                                          detail=f"change={change.change_id} "
                                                 f"claimed_by={change.claimed_by}")
                    # audited before the state changes: if the record cannot be
                    # written, nothing is applied and the request goes back to pending
                    self.audit.record(at=self.clock(), action="staff.change.apply_intent",
                                      decision=ALLOW, code="OK", realm=Realm.STAFF.value,
                                      subject=caller.subject, tenant=None,
                                      detail=self._change_detail(change, caller.subject))
                    done = self._apply_change(claimed, caller.subject)
                except BaseException as err:
                    # Apply and mark are one write, so a hand-back to pending that
                    # succeeds proves nothing was applied.
                    handed_back = self._hand_back(claimed)
                    state, cur = (("not_applied", None) if handed_back
                                  else self._outcome(claimed, caller.subject))
                    if state == "not_applied":
                        self._record(DENY, "staff.change.apply_failed", caller.subject,
                                     f"change={change.change_id}",
                                     err.code if isinstance(err, IdentityError) else "ERROR")
                        if isinstance(err, Exception) and not handed_back:
                            raise IdentityError("IDN-073") from None  # another claim holds it
                        raise
                    if state == "unknown":
                        # Not known either way (same outage): never a deny. A later
                        # approve call settles it or reclaims it after the lease.
                        self._record(ALLOW, "staff.change.apply_outcome_unknown", caller.subject,
                                     f"change={change.change_id}", "IDN-074")
                        ctx["no_deny"] = True
                        if isinstance(err, Exception):
                            raise IdentityError("IDN-074", "apply_outcome_unknown") from None
                        raise
                    # The write committed but its reply was lost: the change is live and
                    # marked applied. Never a deny: record, notify, clear the flag last.
                    if not isinstance(err, Exception):
                        try:
                            self._settle(cur, caller.subject)
                        except Exception:
                            pass  # flag left set: a later approve call settles it
                        raise  # an interrupt or shutdown: let it through
                    self._settle_or_unknown(ctx, cur, caller.subject)
                    return
                if done is None:
                    # None is "not this claim's row any more": another approver reclaimed it,
                    # or this claim's own write already committed (a store that retried
                    # after a lost reply). Read which before answering.
                    state, cur = self._outcome(claimed, caller.subject)
                    if state == "unknown":
                        self._record(ALLOW, "staff.change.apply_outcome_unknown", caller.subject,
                                     f"change={change.change_id}", "IDN-074")
                        ctx["no_deny"] = True
                        raise IdentityError("IDN-074", "apply_outcome_unknown")
                    if state == "not_applied":
                        raise IdentityError("IDN-073")  # nothing applied here
                    done = cur
                self._finish(ctx, done, caller.subject)

    def _finish(self, ctx, done: StaffChange, approver) -> None:
        """Normal path, inside the apply lock, once this claim's write is applied: write the
        `staff.change.approve` allow, send the founder notice, clear `notice_pending` last.
        The change is live, so nothing from here on is a deny: a failed record or send
        leaves the flag set and answers IDN-074, and the next approve call settles it."""
        ctx["no_deny"] = True
        try:
            self.audit.record(at=self.clock(), action="staff.change.approve", decision=ALLOW,
                              code="OK", realm=Realm.STAFF.value, subject=approver, tenant=None,
                              detail=str(done.change_id))
        except Exception:
            raise IdentityError("IDN-074", "applied_record_unwritten") from None
        ctx["recorded"] = True
        if not self._notify(done, "applied"):
            raise IdentityError("IDN-074", "notice_not_sent")
        self._clear_notice(done)  # a failure leaves the flag: a later call settles it again

    def _record(self, decision, action, subject, detail, code="OK") -> None:
        try:
            self.audit.record(at=self.clock(), action=action, decision=decision, code=code,
                              realm=Realm.STAFF.value, subject=subject, tenant=None, detail=detail)
        except Exception:
            pass  # same outage: the caller still sees the original outcome

    def _settle(self, change: StaffChange, settler) -> None:
        """An applied change whose applied record or notice is not known to be out.
        One durable order: write `applied_late` (raises if it cannot be written), notify
        (raises if the send failed), then clear `notice_pending` last. Any step that fails
        leaves the flag set, so a later call repeats the whole settle: a duplicate notice
        is possible; a missing one lasts only until the next approve call (no sweep).
        Raises if the clear fails with a store error."""
        self.audit.record(at=self.clock(), action="staff.change.applied_late", decision=ALLOW,
                          code="OK", realm=Realm.STAFF.value, subject=settler, tenant=None,
                          detail=f"change={change.change_id} approved_by={change.approved_by} "
                                 f"settled_by={settler}")
        if not self._notify(change, "applied"):
            raise IdentityError("IDN-074", "notice_not_sent")
        self.repo.transition_change(
            change.change_id, StaffChangeStatus.APPLIED,
            {"status": StaffChangeStatus.APPLIED, "notice_pending": False},
            {"notice_pending": True, "claim_id": change.claim_id})

    def _settle_or_unknown(self, ctx, change: StaffChange, settler) -> None:
        try:
            self._settle(change, settler)
        except Exception:
            ctx["no_deny"] = True  # the change is live: never a deny, never plain success
            raise IdentityError("IDN-074", "settle_incomplete") from None

    def _clear_notice(self, change: StaffChange) -> None:
        try:
            self.repo.transition_change(
                change.change_id, StaffChangeStatus.APPLIED,
                {"status": StaffChangeStatus.APPLIED, "notice_pending": False},
                {"notice_pending": True, "claim_id": change.claim_id})
        except Exception:
            pass

    def _hand_back(self, claimed: StaffChange) -> bool:
        """applying (this claim) -> pending. True only if that write succeeded."""
        try:
            return self.repo.transition_change(
                claimed.change_id, StaffChangeStatus.APPLYING,
                {"status": StaffChangeStatus.PENDING, "claimed_by": None, "claimed_at": None,
                 "claim_id": None},
                {"claimed_by": claimed.claimed_by, "claimed_at": claimed.claimed_at,
                 "claim_id": claimed.claim_id}) is not None
        except Exception:
            return False

    def _outcome(self, claimed: StaffChange, approver) -> tuple:
        """After an apply error and a failed hand-back, or an apply that returned None:
        ("applied", row) if this claim's
        write committed; ("not_applied", None) if the row shows another state (another
        claim holds it, or it is pending), so this claim wrote nothing; ("unknown", None)
        if the read fails or the row is still `applying` under this claim."""
        try:
            cur = self.repo.get_change(claimed.change_id)
        except Exception:
            return "unknown", None
        if cur is None:
            return "unknown", None
        if cur.claim_id == claimed.claim_id:
            if cur.status is StaffChangeStatus.APPLIED and cur.approved_by == approver:
                return "applied", cur
            if cur.status is StaffChangeStatus.APPLYING:
                return "unknown", None
        return "not_applied", None

    def _human_group(self, start) -> tuple:
        """(staff ids, verified channels, linked customer person ids) of one person's
        link group: links walked in both directions (a record that lists this one counts
        too), transitively. A linked record that cannot be read fails closed."""
        seen, channels, persons, todo = set(), set(), set(), [start]
        while todo:
            cur = todo.pop()
            if cur in seen:
                continue
            row = self.repo.get_staff(cur) if isinstance(cur, str) and cur else None
            if row is None:
                raise IdentityError("IDN-071", "link_lookup_failed")
            seen.add(cur)
            channels.update(c.normalised() for c in row.verified_channels)
            persons.update(row.linked_person_ids)
            todo.extend(row.linked_staff_ids)
            todo.extend(self.repo.staff_linking_to(cur))
        return frozenset(seen), frozenset(channels), frozenset(persons)

    def _group_with_persons(self, start) -> tuple:
        """`_human_group` plus the verified channels of the linked customer persons
        (PR #629 review item 1). A linked person with no record fails closed."""
        ids, channels, persons = self._human_group(start)
        channels = set(channels)
        for pid in persons:
            person = self.repo.get_person(pid) if isinstance(pid, str) and pid else None
            if person is None:
                raise IdentityError("IDN-071", "link_lookup_failed")
            channels.update(c.normalised() for c in person.verified_channels)
        return ids, frozenset(channels), persons

    def same_human_as_any(self, staff_id, others) -> bool:
        """PLT-047: what the review-queue decision and the feature-flag approval ask at
        decision time. True when the staff account `staff_id` may be the same human as
        any id in `others`: a staff account whose link group meets this one's (links in
        either direction, through chains), shares a verified channel with it or lists
        the same customer person; or a customer person the group lists or who holds one
        of the group's verified channels. An id with neither a staff nor a person record
        (an agent id, an external ref) has nothing to compare and is not a match here;
        callers compare ids themselves. The verified channels of every customer person a
        group links count as the group's own; a linked person that cannot be read fails
        closed. An id that names both a staff and a person record is compared as both.
        Accepted residual (ADR-0085: the group walks links, not channels): a staff
        account found only through a shared channel is not walked on, so the persons
        and accounts it links are not added to the group. A bad input, a missing or
        dangling record, or any store error raises IDN-071 (`link_lookup_failed`):
        the caller refuses."""
        try:
            if (not isinstance(staff_id, str) or not staff_id
                    or not isinstance(others, (tuple, list, frozenset, set))
                    or not all(isinstance(o, str) and o for o in others)):
                raise IdentityError("IDN-071", "link_lookup_failed")
            ids, channels, persons = self._group_with_persons(staff_id)
            for other in others:
                if other in ids or other in persons:
                    return True
                # staff ids and person ids are separate stores: one id may name a
                # record in each, so both are compared (PR #629 partner review, Medium 1)
                if self.repo.get_staff(other) is not None:
                    o_ids, o_ch, o_persons = self._group_with_persons(other)
                    if ids & o_ids or channels & o_ch or persons & o_persons:
                        return True
                person = self.repo.get_person(other)
                if person is not None and channels & {c.normalised() for c in person.verified_channels}:
                    return True
            return False
        except Exception:
            raise IdentityError("IDN-071", "link_lookup_failed") from None

    def _same_person(self, x, y) -> bool:
        """True when x and y may be one human, by the same rule as the review-queue and
        feature-flag gates (`same_human_as_any`: link groups meet, a shared verified
        channel, linked customer persons and their channels). A lookup failure raises."""
        if not y:
            return False
        return self.same_human_as_any(x, (y,)) is not False

    def _change_detail(self, c: StaffChange, approver) -> str:
        """Structured audit detail: action, parties, requester, approver and, for a
        founder change, the transition."""
        # requester and approver first: the audit detail is cut at a fixed length
        parts = [f"action={c.action}", f"requested_by={c.requested_by}", f"approved_by={approver}",
                 f"change={c.change_id}", f"staff_a={c.staff_a}"]
        if c.action == "founder":
            cur = self.repo.get_staff(c.staff_a)
            parts.append(f"founder={bool(cur and cur.founder)}->{c.flag}")
        else:
            parts.append(f"staff_b={c.staff_b}")
        return " ".join(parts)

    def _apply_change(self, claimed: StaffChange, approver):
        # only the changed field, on the current rows (a concurrent revocation or other
        # write is kept), both link sides and the applied mark in one transaction
        return self.repo.apply_staff_change(claimed, approver, AUDITED)

    def _validate_change(self, action, staff_a, staff_b, flag, requester) -> None:
        if action not in STAFF_CHANGE_ACTIONS:
            raise IdentityError("IDN-071", "unknown_action")
        if action == "founder":
            staff = self.repo.get_staff(staff_a) if isinstance(staff_a, str) else None
            if staff is None:
                raise IdentityError("IDN-010")
            if (not isinstance(flag, bool) or self._same_person(requester, staff_a)
                    or staff.kind is not PrincipalKind.HUMAN
                    or (flag is True and not staff.active)):
                raise IdentityError("IDN-071", "founder_target_not_allowed")
            if flag is False and staff.founder and self._founder_ids() == (staff_a,):
                raise IdentityError("IDN-071", "last_founder")
            return
        self._linkable(staff_a, staff_b)

    def _notify(self, change: StaffChange, event: str) -> bool:
        """Send the founder notice. False (and a `staff.change.notify` deny, best effort)
        if the send failed; never raises."""
        try:
            founders = tuple(sorted(s for s in self._founder_ids()))
            if self.notifier is not None:
                self.notifier({"event": event, "action": change.action,
                               "change_id": change.change_id, "staff_a": change.staff_a,
                               "staff_b": change.staff_b, "requested_by": change.requested_by,
                               "approved_by": change.approved_by, "recipients": founders})
            return True
        except Exception:
            self._record(DENY, "staff.change.notify", None, change.change_id, "ERROR")
            return False

    def _founder_ids(self):
        return self.repo.founder_ids()

    def _linkable(self, staff_a, staff_b):
        a = self.repo.get_staff(staff_a) if isinstance(staff_a, str) else None
        b = self.repo.get_staff(staff_b) if isinstance(staff_b, str) else None
        if a is None or b is None:
            raise IdentityError("IDN-010")
        if (staff_a == staff_b or a.kind is not PrincipalKind.HUMAN
                or b.kind is not PrincipalKind.HUMAN):
            raise IdentityError("IDN-071", "link_target_not_allowed")
        return a, b

    def linked_staff_ids(self, staff_id) -> frozenset:
        """What the review-queue host reads (Q-480). Unknown staff is IDN-010: the
        caller treats that as no decision (fail closed)."""
        staff = self.repo.get_staff(staff_id) if isinstance(staff_id, str) else None
        if staff is None:
            raise IdentityError("IDN-010")
        return staff.linked_staff_ids

    def is_founder(self, staff_id) -> bool:
        staff = self.repo.get_staff(staff_id) if isinstance(staff_id, str) else None
        return bool(staff is not None and staff.active and staff.founder is True)

    def staff_for_channel(self, channel: Channel) -> tuple:
        """Staff ids that hold this verified channel, active or not (Q-444): an input
        to the review-queue conflict check. Internal call; the caller authorises.
        Every lookup is audited (kind of channel and hit count, never the address)."""
        kind = getattr(channel, "kind", None)
        with self.decision("staff.channel_lookup", Realm.STAFF, None, None,
                           f"channel={kind if isinstance(kind, str) else '-'}"):
            if not isinstance(channel, Channel):
                raise IdentityError("IDN-072")
            return self.repo.staff_by_channel(channel.normalised())

    def staff_sharing_channels_with_person(self, person_id) -> tuple:
        with self.decision("staff.channel_lookup_person", Realm.STAFF, None, None,
                           f"person={person_id if isinstance(person_id, str) else '-'}"):
            person = self.repo.get_person(person_id) if isinstance(person_id, str) else None
            if person is None:
                raise IdentityError("IDN-010")
            found = set()
            for ch in person.verified_channels:
                found.update(self.repo.staff_by_channel(ch.normalised()))
            return tuple(sorted(found))
