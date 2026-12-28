"""Who may end sessions, suspend or remove members and suspend a tenant (ADR-0118, Q-149, Q-155).

Each method takes the caller's verified claims and checks them itself, so no route has to. Own sessions are free.
Every other act needs the right role and a single-use step-up ticket for exactly this act (`bindings.py`): all checks,
then the ticket, then all checks again, then the write. A refusal before the ticket costs no code; what changed while
identity answered writes nothing and the ticket stays spent. Anything that cannot be read refuses. A write on another
member or staff account asks once more, in the same step, whether the caller is still signed in. The record goes to
the log of the caller's own company, never to one that the call names."""
import secrets

from .audit import ALLOW, DENY
from .bindings import (MEMBER_REMOVE, MEMBER_SUSPEND, SESSION_REVOKE, STAFF_SESSION_REVOKE, TENANT_APPROVE,
                       TENANT_REQUEST, member_act_digest, staff_session_digest, tenant_change_digest,
                       tenant_request_digest)
from .errors import IdentityError
from .models import (OPEN_TENANT, MembershipStatus, Realm, StaffChangeStatus, TenantChange,
                     TenantState, TenantStatus)
from .policy import is_company_owner, is_company_owner_or_admin, is_owner, resolve_roles
from .repository import AUDITED
from .tokens import own_tenant

REVOKE_REASONS = frozenset({"compromise", "logout", "admin"})
TENANT_CHANGE_TTL = 24 * 3600  # a pending suspension or lift expires after a day, like a staff change
RESTRICTED_STAFF_ROLE = "platform_admin"  # guards staff links, the founder flag (Q-450) and tenant suspension


class Revocation:
    """The part of `IdentityService` that takes access away."""

    def _pay(self, check, caller, ticket, action, target, digest):
        """Checks, ticket, checks again; the answer of the last check."""
        check()
        self._spend(caller, ticket, action, target, digest)
        return check()

    # -- customer sessions and members ---------------------------------------------------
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

    def _end_person_sessions(self, person_id, reason: str = "mfa_change") -> None:
        """Every session of the person in every tenant ends: refresh families are
        tombstoned and each membership's session version is bumped. No caller check:
        only for `end_own_sessions` and for `MfaService` after a factor change (SEC-005)."""
        with self.decision("session.revoke_all", Realm.CUSTOMER, person_id, None, reason):
            members = self.repo.memberships_for_person(person_id)
            for m in members:
                for family_id in self.repo.families_for(person_id, m.tenant_id):
                    self.repo.revoke_family(family_id)
            self._bump_all(members)

    def end_own_sessions(self, caller) -> None:
        """Sign out everywhere: every session of the caller in every tenant, this one too."""
        with self.decision("session.revoke_own", Realm.CUSTOMER, getattr(caller, "subject", None),
                           own_tenant(caller)):
            self.require_human(caller)
            self._live_member(caller, caller.tenant)
            self._end_person_sessions(caller.subject, "logout")

    def _may_act_on(self, caller, person_id, tenant_id):
        """An owner or admin of this tenant, for a member of it; only an owner for an owner. For an
        owner the answer is the ids of the tenant's other owners, for anyone else None. A member whose
        roles cannot be read does not count as an owner who stays.
        The caller's role, and that of an owner who stays, holds for the whole company: the store names the kind
        of scope and not which branch, so a narrower role covers nobody else for sure (ADR-0159). A target with a
        role of no stated scope is refused."""
        self.require_human(caller)
        roles = self.caller_roles(caller, tenant_id)
        if not is_company_owner_or_admin(roles):
            raise IdentityError("IDN-080")
        if caller.mfa_satisfied is not True:
            raise IdentityError("IDN-013")
        if not isinstance(person_id, str) or self.repo.get_membership(person_id, tenant_id) is None:
            raise IdentityError("IDN-083")
        target = resolve_roles(self.roles, tenant_id, person_id)
        if not all(r.scope_type for r in target):
            raise IdentityError("IDN-012", "role_scope_missing")
        if not is_owner(target):  # of any scope
            return None
        if not is_company_owner(roles):
            raise IdentityError("IDN-081")
        others = set()
        for m in self.repo.memberships_for_tenant(tenant_id):
            try:
                if m.person_id != person_id and is_company_owner(resolve_roles(self.roles, tenant_id, m.person_id)):
                    others.add(m.person_id)
            except IdentityError:
                continue
        return frozenset(others)

    def revoke_sessions(self, caller, person_id, tenant_id, reason: str, step_up_ticket=None) -> None:
        """End a member's sessions in this tenant. One's own cost nothing; someone else's need
        `step_up_for(caller, code, SESSION_REVOKE, person_id, member_act_digest(...))`."""
        me = getattr(caller, "subject", None)
        with self.decision("session.revoke", Realm.CUSTOMER, me, own_tenant(caller),
                           f"reason={reason} person={person_id}"):
            if not isinstance(reason, str) or reason not in REVOKE_REASONS:
                raise IdentityError("IDN-034")
            if me == person_id:
                self.require_human(caller)
                self._live_member(caller, tenant_id)
            else:
                self._pay(lambda: self._may_act_on(caller, person_id, tenant_id), caller, step_up_ticket,
                          SESSION_REVOKE, person_id, member_act_digest(SESSION_REVOKE, tenant_id, person_id, reason))
            if not self.repo.bump_membership_session(person_id, tenant_id, None if me == person_id else caller):
                raise IdentityError("IDN-083")

    def suspend_membership(self, caller, person_id, tenant_id, step_up_ticket=None) -> None:
        with self._ending(MEMBER_SUSPEND, caller, person_id):
            owners = self._pay_to_end(MEMBER_SUSPEND, caller, person_id, tenant_id, step_up_ticket)
            if not self.repo.bump_membership_session(person_id, tenant_id, caller, owners,
                                                     status=MembershipStatus.SUSPENDED):
                raise IdentityError("IDN-083")

    def remove_membership(self, caller, person_id, tenant_id, step_up_ticket=None) -> None:
        """Keeps the session high-water mark so a re-admission starts above every
        old token, and tombstones every refresh family of the membership. IDN-075 (the
        row stayed busy), a late IDN-082 (the other owner went at the same moment) or a late
        IDN-009 (the caller did) means not removed: the refresh families are already revoked,
        access tokens live until expiry."""
        with self._ending(MEMBER_REMOVE, caller, person_id):
            owners = self._pay_to_end(MEMBER_REMOVE, caller, person_id, tenant_id, step_up_ticket)
            for family_id in self.repo.families_for(person_id, tenant_id):
                self.repo.revoke_family(family_id)
            # delete only the row whose version was recorded, so a bump that lands
            # in between is counted in the high-water mark (#651 review)
            if not self.repo.remove_membership_recording_version(person_id, tenant_id, caller, owners):
                raise IdentityError("IDN-083")

    def _ending(self, action, caller, person_id):
        return self.decision(action, Realm.CUSTOMER, getattr(caller, "subject", None), own_tenant(caller),
                             f"person={person_id}")

    def _pay_to_end(self, action, caller, person_id, tenant_id, ticket):
        """The tenant keeps an active owner: asked here so a refusal costs no code, and decided by the
        store inside the write, so two owners who remove each other cannot both pass."""
        def check():
            owners = self._may_act_on(caller, person_id, tenant_id)
            if owners is not None and not self.repo.has_active_member(tenant_id, owners):
                raise IdentityError("IDN-082")
            return owners
        return self._pay(check, caller, ticket, action, person_id, member_act_digest(action, tenant_id, person_id))

    # -- staff sessions ----------------------------------------------------------------------
    def revoke_staff_sessions(self, caller, staff_id, step_up_ticket=None) -> None:
        """One's own cost nothing; another account's need the platform_admin role and a ticket
        (`STAFF_SESSION_REVOKE`, the staff id, `staff_session_digest`)."""
        me = getattr(caller, "subject", None)
        with self.decision("session.revoke", Realm.STAFF, me, None, f"staff={staff_id}"):
            def check():
                self._restricted_caller(caller)
                if not isinstance(staff_id, str) or self.repo.get_staff(staff_id) is None:
                    raise IdentityError("IDN-010")
            if me == staff_id:
                self._live_staff(caller)
            else:
                self._pay(check, caller, step_up_ticket, STAFF_SESSION_REVOKE, staff_id,
                          staff_session_digest(staff_id))
            # one field on the current row: a concurrent staff change cannot undo it
            if not self.repo.bump_staff_session(staff_id, None if me == staff_id else caller):
                raise IdentityError("IDN-010")

    # -- tenant suspension: two staff admins, and the same two-person rule to lift it ------------
    def request_tenant_suspension(self, caller, tenant_id, step_up_ticket=None) -> str:
        return self._request_tenant_change(caller, tenant_id, True, step_up_ticket)

    def request_tenant_lift(self, caller, tenant_id, step_up_ticket=None) -> str:
        return self._request_tenant_change(caller, tenant_id, False, step_up_ticket)

    def _changeable(self, tenant_id, suspend) -> TenantState:
        """Only an open tenant is suspended, only a suspended one is reopened, to the status it had. A
        closed one has no way back; suspending it would make it liftable (#673 review F1)."""
        tenant = self.repo.get_tenant(tenant_id) if isinstance(tenant_id, str) else None
        if tenant is None:
            raise IdentityError("IDN-084", "tenant_unknown")
        if suspend and tenant.status not in OPEN_TENANT:
            raise IdentityError("IDN-084", "tenant_not_open")
        if not suspend and tenant.status is not TenantStatus.SUSPENDED:
            raise IdentityError("IDN-084", "tenant_not_suspended")
        if not suspend and tenant.suspended_from not in OPEN_TENANT:
            raise IdentityError("IDN-084", "status_before_unknown")
        return tenant

    def _request_tenant_change(self, caller, tenant_id, suspend, ticket) -> str:
        """`ticket`: `TENANT_REQUEST`, the tenant id, `tenant_request_digest(tenant_id, suspend)`."""
        with self.decision("tenant.suspend.request" if suspend else "tenant.lift.request", Realm.STAFF,
                           getattr(caller, "subject", None), None, f"tenant={tenant_id}"):
            def check():
                self._restricted_caller(caller)
                return self._changeable(tenant_id, suspend)
            tenant = self._pay(check, caller, ticket, TENANT_REQUEST, tenant_id,
                               tenant_request_digest(tenant_id, suspend))
            now = self.now()
            change = TenantChange(secrets.token_urlsafe(16), tenant_id, suspend, tenant.suspension_seq,
                                  caller.subject, now, now + TENANT_CHANGE_TTL, caller.session_version)
            self.repo.put_tenant_change(change)
            return change.change_id

    def _tenant_change_open_to(self, caller, change_id) -> TenantChange:
        """Every check of an approval except its ticket."""
        self._restricted_caller(caller)
        change = self.repo.get_tenant_change(change_id) if isinstance(change_id, str) else None
        if change is not None and change.status is StaffChangeStatus.APPLIED:
            raise IdentityError("IDN-087" if change.unlogged else "IDN-088")
        if change is None or change.status is not StaffChangeStatus.PENDING or change.expires_at <= self.now():
            raise IdentityError("IDN-085")
        if caller.subject == change.requested_by:
            raise IdentityError("IDN-086", "approver_is_requester")
        if self._same_person(caller.subject, change.requested_by):
            raise IdentityError("IDN-086", "approver_linked_to_requester")
        self._requester_counts(change, "IDN-085")
        if self._changeable(change.tenant_id, change.suspend).suspension_seq != change.seq:
            raise IdentityError("IDN-085", "suspended_or_lifted_since")
        return change

    def approve_tenant_change(self, caller, change_id, step_up_ticket=None) -> None:
        """`step_up_ticket`: `TENANT_APPROVE`, the change id, `tenant_change_digest(change)`. The tenant row and the
        `applied` mark are one write, so one request works once. The platform log gets the intent before the
        write. IDN-087: saved, or perhaps saved, but not fully logged; that is never logged as a refusal. Approving
        it again then writes only the records that are missing (no ticket) and answers IDN-088."""
        me = getattr(caller, "subject", None)
        with self.decision("tenant.change.approve", Realm.STAFF, me, None, f"change={change_id}") as ctx:
            self._finish_tenant_log(ctx, caller, change_id)
            shown = self._tenant_change_open_to(caller, change_id)
            self._spend(caller, step_up_ticket, TENANT_APPROVE, change_id, tenant_change_digest(shown))
            change = self._tenant_change_open_to(caller, change_id)
            if change != shown:
                raise IdentityError("IDN-085", "request_changed")
            act, who = self._tenant_act(change, me)
            self.audit.record(at=self.clock(), action=f"{act}.apply_intent", decision=ALLOW, code="OK",
                              realm=Realm.STAFF.value, subject=me, tenant=None, detail=who)
            if not change.suspend:  # no session from before may live again; a busy row keeps the tenant suspended
                self._bump_all(self.repo.memberships_for_tenant(change.tenant_id))
            try:
                done = self.repo.apply_tenant_change(change, me, AUDITED)
            except IdentityError:
                raise  # nothing was written
            except Exception:
                ctx["no_deny"] = True
                self._record(ALLOW, f"{act}.outcome_unknown", me, who, "IDN-087")
                raise IdentityError("IDN-087") from None
            if done is None:
                raise IdentityError("IDN-085", "suspended_or_lifted_since")
            ctx["no_deny"] = ctx["recorded"] = True
            if change.suspend:
                try:
                    self._bump_all(self.repo.memberships_for_tenant(change.tenant_id))
                except Exception:  # the status alone already blocks every session; the lift ends them first
                    self._record(DENY, "tenant.suspend.sessions", me, who, "IDN-075")
            self._log_tenant_change(done)

    @staticmethod
    def _tenant_act(change, approver) -> tuple:
        return ("tenant.suspend" if change.suspend else "tenant.lift",
                f"tenant={change.tenant_id} requested_by={change.requested_by} approved_by={approver} "
                f"change={change.change_id}")

    def _finish_tenant_log(self, ctx, caller, change_id) -> None:
        """An applied change with a result record missing: write it, for any platform admin."""
        self._restricted_caller(caller)
        change = self.repo.get_tenant_change(change_id) if isinstance(change_id, str) else None
        if change is None or change.status is not StaffChangeStatus.APPLIED or not change.unlogged:
            return
        ctx["no_deny"] = True  # the records stand in; nothing was approved or refused now
        self._log_tenant_change(change, f" logged_by={caller.subject}")
        raise IdentityError("IDN-088")

    def _log_tenant_change(self, change, late="") -> None:
        """The result: the platform log with both staff ids, the tenant's own log with the role only (Q-455).
        One that fails does not stop the other, and stays noted on the change until it is written: a record
        may be there twice, but is not lost. IDN-087 while one is missing."""
        act, who = self._tenant_act(change, change.approved_by)
        records = {"platform": (change.approved_by, None, who + late),
                   "tenant": (RESTRICTED_STAFF_ROLE, change.tenant_id, "")}
        missing = []
        for log in change.unlogged:
            subject, tenant, detail = records[log]
            try:
                self.audit.record(at=self.clock(), action=act, decision=ALLOW, code="OK", realm=Realm.STAFF.value,
                                  subject=subject, tenant=tenant, detail=detail)
            except Exception:
                missing.append(log)
        try:
            self.repo.note_tenant_change_logs(change, tuple(missing))
        except Exception:
            pass  # still noted as missing: the next approve call writes it once more
        if missing:
            raise IdentityError("IDN-087")
