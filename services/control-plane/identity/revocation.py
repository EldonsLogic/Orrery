"""Who may end sessions, suspend or remove members, change their roles and suspend a tenant (ADR-0118, Q-149, Q-155).

Each method takes the caller's verified claims and checks them itself, so no route has to. Own sessions are free.
Every other act needs the right role and a single-use step-up ticket for exactly this act (`bindings.py`): all checks,
then the ticket, then all checks again, then the write. A refusal before the ticket costs no code; what changed while
identity answered writes nothing and the ticket stays spent. Anything that cannot be read refuses. A write on a
member or on another staff account asks once more, in the same step, whether the caller is still signed in. The record
goes to the log of the caller's own company, never to one that the call names."""
import re
import secrets
from contextlib import contextmanager

from .audit import ALLOW, DENY
from .bindings import (MEMBER_REMOVE, MEMBER_SUSPEND, ROLE_GRANT, ROLE_REMOVE, SESSION_REVOKE, STAFF_ROLE_REMOVE,
                       STAFF_SESSION_REVOKE, TENANT_APPROVE, TENANT_REQUEST, member_act_digest, role_change_digest,
                       staff_role_digest, staff_session_digest, tenant_change_digest, tenant_request_digest)
from .errors import IdentityError
from .models import (OPEN_TENANT, MembershipStatus, Realm, StaffChangeStatus, TenantChange,
                     TenantState, TenantStatus)
from .policy import (RoleInfo, defined_roles, fit_to_change, forms_of, has_admin_rights, is_company_owner,
                     is_company_owner_or_admin, is_owner, resolve_roles, role_requires_mfa)
from .reason import MAX_REASON_LEN, reason_ok
from .repository import AUDITED
from .tokens import own_tenant

REVOKE_REASONS = frozenset({"compromise", "logout", "admin"})
MIN_SUSPENSION_REASON = 10  # characters; at most MAX_REASON_LEN
TENANT_CHANGE_TTL = 24 * 3600  # a pending suspension or lift expires after a day, like a staff change
_STAFF_ROLE = re.compile(r"[a-z0-9_]{1,64}")  # one spelling, however a role store compares names
RESTRICTED_STAFF_ROLE = "platform_admin"  # guards staff links, the founder flag (Q-450) and tenant suspension


class Revocation:
    """The part of `IdentityService` that takes access away."""

    def _pay(self, check, caller, ticket, action, target, digest):
        """Checks, ticket, checks again; the answer of the last check."""
        check()
        self._spend(caller, ticket, action, target, digest)
        return check()

    # -- customer sessions and members ---------------------------------------------------
    def _bump_all(self, memberships, **fields) -> None:
        """Bump every row even if one is busy or cannot be written, so that one never spares the others; the first
        error is raised at the end. A row gone meanwhile has no session left."""
        failed = None
        for m in memberships:
            try:
                self._bump(m, **fields)
            except Exception as err:
                failed = failed or err
        if failed is not None:
            raise failed

    def _end_person_sessions(self, person_id, reason: str = "mfa_change", ended: list | None = None) -> None:
        """Every session of the person in every tenant ends, one tenant after the other, and a step that fails spares
        nothing else: the first error is raised at the end. The time is marked on the person before anything else, one
        row for all tenants, so the invites they sent end also where the sessions do not and where the tenants cannot be
        listed. Only for "logout" it counts as signing out everywhere too. `ended` gets each tenant whose sessions have
        ended.
        No caller check: only for `end_own_sessions` and for `MfaService` after a factor change (SEC-005)."""
        with self.decision("session.revoke_all", Realm.CUSTOMER, person_id, None, reason):
            invites_left = ()
            mark = self.repo.mark_signed_out if reason == "logout" else self.repo.end_invites
            if self._failure(lambda: mark(person_id, self.now)):
                invites_left = ("invites",)  # each row below ends them as well; they are left where that fails too
            failed = [self._end_sessions_in(m, reason, invites_left, [] if ended is None else ended)
                      for m in self.repo.memberships_for_person(person_id)]
            for err in filter(None, failed):
                raise err

    @staticmethod
    def _failure(step) -> Exception | None:
        try:
            step()
        except Exception as err:
            return err
        return None

    def _end_sessions_in(self, m, reason, invites_left, ended) -> Exception | None:
        """The write on the membership ends access and refresh tokens; the refresh families from before are tombstoned
        as well. If the write fails, the log of this tenant says what is left there: its owners can end it. No line where
        the person is paused or the tenant suspended: no session works there, and the line would only say that they are
        signed in to another tenant. None for a success either, for the same reason: the platform log has it.
        The answer: the first error."""
        families = []  # listed before the write, so that a sign-in right after it keeps its own
        unlisted = self._failure(lambda: families.extend(self.repo.families_for(m.person_id, m.tenant_id)))
        kept = self._failure(lambda: self._bump(m, end_invites=True))
        not_ended = [self._failure(lambda: self.repo.revoke_family(f)) for f in families]
        refresh = next(filter(None, (unlisted, *not_ended)), None)
        if kept is None:
            ended.append(m.tenant_id)
        elif not isinstance(self._failure(lambda: self.active_membership(m.person_id, m.tenant_id)), IdentityError):
            left = ",".join(("access", *(("refresh",) if refresh else ()), *invites_left))
            self._failure(lambda: self.audit.record(
                at=self.clock(), action="session.revoke_all", decision=DENY, realm=Realm.CUSTOMER.value,
                code=kept.code if isinstance(kept, IdentityError) else "ERROR", subject=m.person_id, tenant=m.tenant_id,
                detail=f"reason={reason} left={left}"))
        return kept or refresh

    def end_own_sessions(self, caller) -> None:
        """Sign out everywhere: every session of the caller in every tenant, this one too. The invites they sent
        end with it. A session from before the last time, which could not be ended then, does not do it again (IDN-009).
        IDN-094 if it did not succeed everywhere, with what is left to do; `left=` in the log of the tenant where it
        failed. That answer goes to the platform log: the log of the caller's own tenant says what happened there, and
        nothing about another one."""
        with self.decision("session.revoke_own", Realm.CUSTOMER, getattr(caller, "subject", None),
                           own_tenant(caller)) as ctx:
            self.require_human(caller)
            self._live_member(caller, caller.tenant)
            if self.repo.signed_out_since(self.repo.get_person(caller.subject), caller.auth_time):
                raise IdentityError("IDN-009", "signed_out_everywhere")
            ended = []
            failed = self._failure(lambda: self._end_person_sessions(caller.subject, "logout", ended))
            if failed is not None:
                ctx["tenant"] = None
                if caller.tenant in ended:  # the line that it gets when nothing fails
                    self._failure(lambda: self.audit.record(
                        at=self.clock(), action="session.revoke_own", decision=ALLOW, realm=Realm.CUSTOMER.value,
                        code="OK", subject=caller.subject, tenant=caller.tenant))
                raise IdentityError("IDN-094", failed.code if isinstance(failed, IdentityError) else "ERROR")

    def _may_act_on(self, caller, person_id, tenant_id, *, leaving=False, giving=()):
        """An owner or admin of this tenant, for a member of it; only an owner for an owner or for `giving`
        an owner role. Someone who is `leaving` may act on themselves whatever their role. The answer: is the
        member an owner?
        The caller's role, and that of an owner who stays, holds for the whole company: the store names the kind
        of scope and not which branch, so a narrower role covers nobody else for sure (ADR-0159). A target with a
        role of no stated scope is refused, and so is `giving` one: nobody could act on that person afterwards."""
        self.require_human(caller)
        roles = self.caller_roles(caller, tenant_id)
        alone = leaving and caller.subject == person_id
        if not is_company_owner_or_admin(roles) and not alone:
            raise IdentityError("IDN-080")
        if caller.mfa_satisfied is not True:
            raise IdentityError("IDN-013")
        if not isinstance(person_id, str) or self.repo.get_membership(person_id, tenant_id) is None:
            raise IdentityError("IDN-083")
        target = resolve_roles(self.roles, tenant_id, person_id)
        if not all(r.scope_type for r in (*target, *giving)):
            raise IdentityError("IDN-012", "role_scope_missing")
        if is_owner((*target, *giving)) and not is_company_owner(roles) and not alone:  # an owner role of any scope
            raise IdentityError("IDN-081")
        return is_owner(target)

    def _other_owners(self, tenant_id, person_id) -> dict | None:
        """The other owners of the whole company, person id -> the names of the roles that make them one; None if
        none of them can sign in. Asked here so a refusal costs no code, and decided by the store inside the write,
        so two owners who remove each other cannot both pass. A member whose roles cannot be read does not count,
        and if nobody else does, that refuses (IDN-012): they may be the owner who stays, and may leave next."""
        others, unread = {}, None
        for m in self.repo.memberships_for_tenant(tenant_id):
            try:
                if m.person_id != person_id:
                    others[m.person_id] = frozenset(
                        r.name for r in resolve_roles(self.roles, tenant_id, m.person_id) if is_company_owner((r,)))
            except IdentityError as err:
                unread = err
        if self.repo.has_active_member(tenant_id, others):
            return others
        if unread is not None:
            raise unread
        return None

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
            if not self.repo.bump_membership_session(person_id, tenant_id, None if me == person_id else caller,
                                                     end_invites=reason == "compromise"):  # a stolen account's too
                raise IdentityError("IDN-083")

    def suspend_membership(self, caller, person_id, tenant_id, step_up_ticket=None) -> None:
        with self._ending(MEMBER_SUSPEND, caller, person_id):
            owners = self._pay_to_end(MEMBER_SUSPEND, caller, person_id, tenant_id, step_up_ticket)
            if not self.repo.bump_membership_session(person_id, tenant_id, caller, owners, end_invites=True,
                                                     status=MembershipStatus.SUSPENDED):
                raise IdentityError("IDN-083")

    def remove_membership(self, caller, person_id, tenant_id, step_up_ticket=None) -> None:
        """An owner or admin removes a member, or any member leaves on their own: the same ticket, with
        their own id. Keeps the session high-water mark so a re-admission starts above every
        old token, and tombstones every refresh family of the membership, all in the one write that
        deletes the row. IDN-075 (the row stayed busy), a late IDN-082 (the other owner went at the same
        moment) or a late IDN-009 (the caller did) means not removed, and nothing has changed for them."""
        with self._ending(MEMBER_REMOVE, caller, person_id):
            owners = self._pay_to_end(MEMBER_REMOVE, caller, person_id, tenant_id, step_up_ticket)
            if not self.repo.remove_membership_recording_version(person_id, tenant_id, caller, owners,
                                                                 at=self.now):
                raise IdentityError("IDN-083")

    def _ending(self, action, caller, person_id):
        return self.decision(action, Realm.CUSTOMER, getattr(caller, "subject", None), own_tenant(caller),
                             f"person={person_id}")

    def _pay_to_end(self, action, caller, person_id, tenant_id, ticket):
        """The answer: the other owners, for the write. It asks for them also when the member is no owner: they may
        become the only one before it. None if no other owner can sign in: only somebody who is no owner goes then,
        asked once more after that, because the last owner may just have made them one and left."""
        def check():
            an_owner = self._may_act_on(caller, person_id, tenant_id, leaving=action == MEMBER_REMOVE)
            owners = self._other_owners(tenant_id, person_id)
            if owners is None and (an_owner or is_owner(resolve_roles(self.roles, tenant_id, person_id))):
                raise IdentityError("IDN-082")
            return owners
        return self._pay(check, caller, ticket, action, person_id, member_act_digest(action, tenant_id, person_id))

    # -- roles in a tenant: asked right before the tenant's role store is written ----------------
    # An owner or an admin of the whole company starts; the second person approves in the role store (ADR-0194). For a
    # role with admin rights one of the two is an owner. These checks do not see who approves: they refuse if no owner
    # could take part, and that one did is for the role store, `policy.check_role_change_people`.
    # Never for oneself, neither giving nor taking (ADR-0060 item 6). `role` is the tenant's own definition from that
    # store, and both checks compare it. The ticket is `ROLE_GRANT` or `ROLE_REMOVE`, the person id and
    # `role_change_digest(...)`.
    def _judge_as_the_store_will(self, caller, person_id, tenant_id, role, *, last_owner="IDN-091") -> dict | None:
        """The role in both its forms (`forms_of`), so that no session ends for a change that the store would refuse
        whoever approves. An owner starts if one of them is an owner role (IDN-081). If one has admin rights, an owner who
        can sign in is there, to start or to approve; whose owner role is being taken does not count. The answer: those
        owners."""
        forms = forms_of(self.roles, tenant_id, role, resolve_roles(self.roles, tenant_id, person_id))
        if is_owner(forms) and not is_company_owner(self.caller_roles(caller, tenant_id)):
            raise IdentityError("IDN-081")
        if not any(map(has_admin_rights, forms)):
            return None
        owners = self._other_owners(tenant_id, person_id)
        if owners is None:
            raise IdentityError(last_owner)
        return owners

    def check_role_grant(self, caller, person_id, tenant_id, role: RoleInfo, step_up_ticket=None) -> None:
        """An owner or admin gives a role; only an owner gives an owner role. A role that needs MFA needs an
        enrolled person: the membership is flagged and its sessions end, so tokens without MFA stop at once.
        Any other role changes nothing on the row, but the store asks for the caller all the same."""
        with self._role_change(ROLE_GRANT, caller, person_id, role) as name_it:
            strong = role_requires_mfa(role)

            def check():
                self._may_act_on(caller, person_id, tenant_id, giving=(role,))
                if role not in defined_roles(self.roles, tenant_id):
                    raise IdentityError("IDN-012", "role_not_defined")  # it could hide that it is an owner role
                name_it()
                self._judge_as_the_store_will(caller, person_id, tenant_id, role)
                self.active_membership(person_id, tenant_id)
                if strong and not self.repo.get_person(person_id).mfa_enrolled:
                    raise IdentityError("IDN-014")
            self._pay(check, caller, step_up_ticket, ROLE_GRANT, person_id,
                      role_change_digest(ROLE_GRANT, tenant_id, person_id, role))
            counts = ({"owner_roles_ending": lambda names: names - {role.name}} if is_company_owner((role,)) else {})
            if not (self.repo.bump_membership_session(person_id, tenant_id, caller, mfa_required=True, **counts)
                    if strong else self.repo.confirm_membership(person_id, tenant_id, caller)):
                raise IdentityError("IDN-083")

    def check_role_removal(self, caller, person_id, tenant_id, role: RoleInfo, step_up_ticket=None) -> None:
        """An owner or admin takes a role somebody else holds; an owner role of the whole company only while another
        such owner who can sign in stays. The person's sessions in this tenant end, and the open invites they sent: which
        role gives the right to invite, identity cannot see, so it ends them with every role. The role store is written after
        this, so the same write notes the role on their row (`owner_roles_ending`): from now on it makes them no
        owner who stays, for anyone, until it is given again; another such role of theirs still does. An owner role
        for a part of the company never did, so it is neither noted nor cleared. The orders of acts that the note
        does not cover are in ADR-0118 ("The last owner")."""
        with self._role_change(ROLE_REMOVE, caller, person_id, role) as name_it:
            def check():
                self._may_act_on(caller, person_id, tenant_id)
                if role not in resolve_roles(self.roles, tenant_id, person_id):
                    raise IdentityError("IDN-012")  # another definition could hide that it is the owner role
                name_it()
                if is_company_owner((role,)):  # the write asks for the owners who stay
                    return self._judge_as_the_store_will(caller, person_id, tenant_id, role, last_owner="IDN-082")
                self._judge_as_the_store_will(caller, person_id, tenant_id, role)
                return None
            owners = self._pay(check, caller, step_up_ticket, ROLE_REMOVE, person_id,
                               role_change_digest(ROLE_REMOVE, tenant_id, person_id, role))
            ending = {"owner_roles_ending": lambda names: names | {role.name}} if owners is not None else {}
            if not self.repo.bump_membership_session(person_id, tenant_id, caller, owners, end_invites=True, **ending):
                raise IdentityError("IDN-083")

    @contextmanager
    def _role_change(self, action, caller, person_id, role):
        """The log names a role only if it is one of the company's own: before the checks, so that a refusal says which
        role was meant, or once a check has matched it, which is what the answer is for. Any other name is the
        caller's text. The company asked is the one whose log it is, never the one that the call names."""
        with self._ending(action, caller, person_id) as ctx:
            def name_it():
                ctx["detail"] = f"person={person_id} role={role.name} scope={role.scope_type}"
            mine = own_tenant(caller)
            if mine and fit_to_change(role) and self._answer(lambda: role in defined_roles(self.roles, mine)):
                name_it()
            if getattr(caller, "subject", None) == person_id:
                raise IdentityError("IDN-090")
            if not fit_to_change(role):
                raise IdentityError("IDN-012")
            yield name_it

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

    def remove_staff_role(self, caller, staff_id, role, step_up_ticket=None) -> None:
        """Take a staff role away and end that person's sessions, so nothing they started before can still count
        (`requester_row`). One `platform_admin` with a ticket (`STAFF_ROLE_REMOVE`, the staff id,
        `staff_role_digest`). `platform_admin` itself is refused: it takes two people and leaves at least two, which
        is not built (ADR-0118). A role store without `remove_staff_role` refuses (Q-225 (b)).

        The sessions end first, in the write that asks whether the caller still counts: the role store cannot ask,
        so nothing goes there for somebody who does not. They end once more after it, or a sign-in in between would
        stay. The log gets the intent before, and afterwards what really happened: once the role store was asked, an
        incomplete result is IDN-074 and says so, never a plain refusal. A second call is safe."""
        me, detail = getattr(caller, "subject", None), f"staff={staff_id} role={role}"
        with self.decision("staff.role.remove", Realm.STAFF, me, None, detail) as ctx:
            def check():
                self._restricted_caller(caller)
                if not isinstance(staff_id, str) or self.repo.get_staff(staff_id) is None:
                    raise IdentityError("IDN-010")
                if isinstance(role, str) and role.replace("_", "") == RESTRICTED_STAFF_ROLE.replace("_", ""):
                    raise IdentityError("IDN-071", "needs_two_people")
                if (not isinstance(role, str) or not _STAFF_ROLE.fullmatch(role)
                        or not callable(getattr(self.staff_roles, "remove_staff_role", None))):
                    raise IdentityError("IDN-071", "staff_role_not_removable")
            self._pay(check, caller, step_up_ticket, STAFF_ROLE_REMOVE, staff_id, staff_role_digest(staff_id, role))
            self.audit.record(at=self.clock(), action="staff.role.remove_intent", decision=ALLOW, code="OK",
                              realm=Realm.STAFF.value, subject=me, tenant=None, detail=detail)
            if not self.repo.bump_staff_session(staff_id, caller):
                raise IdentityError("IDN-010")
            ctx["no_deny"] = True
            self._answer(lambda: self.staff_roles.remove_staff_role(staff_id, role))  # an error may still have done it
            # the service's own step: what was allowed is finished, also if the caller went meanwhile
            ended = self._answer(lambda: self.repo.bump_staff_session(staff_id, None))
            left = self._answer(lambda: role in self.staff_roles_of(staff_id))
            if ended is not True or left is not False:
                word = {True: "yes", False: "no"}
                self._record(DENY if left else ALLOW, "staff.role.remove_outcome", me,
                             f"role_left={word.get(left, 'unknown')} sessions_ended={word.get(ended, 'unknown')} "
                             f"{detail}", "IDN-074")
                raise IdentityError("IDN-074")
            try:
                self.audit.record(at=self.clock(), action="staff.role.remove", decision=ALLOW, code="OK",
                                  realm=Realm.STAFF.value, subject=me, tenant=None, detail=detail)
            except Exception:
                raise IdentityError("IDN-074") from None
            ctx["recorded"] = True

    @staticmethod
    def _answer(ask):
        """What `ask` answers, or None if it fails."""
        try:
            return ask()
        except Exception:
            return None

    # -- tenant suspension: two staff admins, and the same two-person rule to lift it ------------
    def request_tenant_suspension(self, caller, tenant_id, reason, step_up_ticket=None) -> str:
        """`reason`: 10 to 500 characters. The approver reads and signs it (`waiting_tenant_changes`); it goes
        into the platform log, never into the tenant's."""
        reason = reason.strip() if isinstance(reason, str) else ""
        ok = len(reason) <= MAX_REASON_LEN and reason_ok(reason, MIN_SUSPENSION_REASON)
        return self._request_tenant_change(caller, tenant_id, True, reason if ok else None, step_up_ticket)

    def request_tenant_lift(self, caller, tenant_id, step_up_ticket=None) -> str:
        return self._request_tenant_change(caller, tenant_id, False, "", step_up_ticket)

    def waiting_tenant_changes(self, caller) -> tuple:
        """What is left to do for a platform admin, oldest first: requests that a second admin can still approve,
        with their reason, and carried-out ones whose result record is missing (`unlogged`); approving such a one
        again writes it. If that cannot be told for one of them, the list is refused, not shortened."""
        with self.decision("tenant.change.list", Realm.STAFF, getattr(caller, "subject", None), None):
            self._restricted_caller(caller)
            return tuple(c for c in self.repo.tenant_changes_waiting(self.now()) if c.unlogged or self._stands(c))

    def _check_stands(self, change) -> None:
        """The person who asked still counts, and the company was not suspended, reopened or closed since."""
        self._requester_counts(change, "IDN-085")
        if self._changeable(change.tenant_id, change.suspend).suspension_seq != change.seq:
            raise IdentityError("IDN-085", "suspended_or_lifted_since")

    def _stands(self, change) -> bool:
        try:
            self._check_stands(change)
        except IdentityError as err:
            if err.code not in ("IDN-084", "IDN-085"):
                raise
            return False
        return True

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

    def _request_tenant_change(self, caller, tenant_id, suspend, reason, ticket) -> str:
        """`ticket`: `TENANT_REQUEST`, the tenant id, `tenant_request_digest(tenant_id, suspend, reason)`."""
        action = "tenant.suspend.request" if suspend else "tenant.lift.request"
        with self.decision(action, Realm.STAFF, getattr(caller, "subject", None), None, f"tenant={tenant_id}") as ctx:
            def check():
                self._restricted_caller(caller)
                if reason is None:
                    raise IdentityError("IDN-089")
                return self._changeable(tenant_id, suspend)
            tenant = self._pay(check, caller, ticket, TENANT_REQUEST, tenant_id,
                               tenant_request_digest(tenant_id, suspend, reason))
            now = self.now()
            change = TenantChange(secrets.token_urlsafe(16), tenant_id, suspend, tenant.suspension_seq,
                                  caller.subject, now, now + TENANT_CHANGE_TTL, caller.session_version, reason=reason)
            ctx["detail"] = f"tenant={tenant_id} change={change.change_id}"
            # the line first: no request waits for a second admin without one
            self.audit.record(at=self.clock(), action=action, decision=ALLOW, code="OK", realm=Realm.STAFF.value,
                              subject=caller.subject, tenant=None, detail=ctx["detail"], reason=reason)
            try:
                self.repo.put_tenant_change(change)
            except IdentityError:
                raise  # nothing was written
            except Exception:  # it may be saved, and a second admin could approve it: never logged as a refusal
                ctx["no_deny"] = True
                self._record(ALLOW, f"{action}.outcome_unknown", caller.subject, ctx["detail"], "IDN-087")
                raise IdentityError("IDN-087") from None
            ctx["recorded"] = True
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
        self._check_stands(change)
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
        """The result: the platform log with both staff ids and the reason, the tenant's own log with the
        role only (Q-455) and, for a suspension, that its open invites have ended. One that fails does not stop
        the other, and stays noted on the change until it is written: a record may be there twice, but is not
        lost. IDN-087 while one is missing."""
        act, who = self._tenant_act(change, change.approved_by)
        records = {"platform": (change.approved_by, None, who + late, change.reason),
                   "tenant": (RESTRICTED_STAFF_ROLE, change.tenant_id,
                              "open_invites=ended" if change.suspend else "", "")}
        missing = []
        for log in change.unlogged:
            subject, tenant, detail, reason = records[log]
            try:
                self.audit.record(at=self.clock(), action=act, decision=ALLOW, code="OK", realm=Realm.STAFF.value,
                                  subject=subject, tenant=tenant, detail=detail, reason=reason)
            except Exception:
                missing.append(log)
        try:
            self.repo.note_tenant_change_logs(change, tuple(missing))
        except Exception:
            pass  # still noted as missing: the next approve call writes it once more
        if missing:
            raise IdentityError("IDN-087")
