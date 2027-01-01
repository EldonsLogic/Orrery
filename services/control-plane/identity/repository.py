"""Persistence interface and an in-memory implementation for tests only.

No real users may be stored until Q-14 (where the identity store lives) is
answered; the real store arrives with the identity-provider spike. A real
implementation must make `accept_invite` and `mark_refresh_used` atomic
compare-and-set operations, or single use and reuse detection break. Family
revocation is a durable tombstone: `put_refresh` must check it and store in one
atomic step, so a rotation racing reuse detection cannot mint a live token in a
revoked family. `transition_grant` must be one atomic compare-and-set (a
conditional UPDATE or single transaction) that sets only the named fields on the
current row, and asks in the same step whether the person who acts is still signed in;
support grant approve and revoke rely on it. `put_grant_if_under_cap`
must count the live pending requests and insert in one atomic step (a single
transaction or conditional insert), or concurrent requests bypass the cap. A real
store should take `now` from the database clock for these. The session high-water mark per person and tenant must survive
membership removal and never go down. `put_staff` refuses to change `kind` or
`founder` of an existing staff record; only the service's audited methods may,
through `put_staff_audited`. A real store should also enforce this in the database
(a column rule or trigger), since this guard is in the shared base class. The two
staff rows of a link or unlink are written in one transaction. Every staff write is a
compare-and-set on the row the writer read (`_cas_staff`, `_cas_staff_pair`), and a
staff session version never goes down; revocation and the founder and link changes
update only their own field on the current row, so a stale writer cannot undo them.
`transition_change` is an atomic compare-and-set like `transition_grant`. A real store
must also make the service's apply section serial across processes (a row lock or
serialisable transaction over the staff rows and the change); the service lock only
covers one process. PLT-048: `put_staff` compares against the row the caller read
(`expected`), so unrestricted fields such as `verified_channels` are no longer last
writer wins; `set_staff_mfa` derives the factor flag inside the write; and
`apply_staff_change` writes an approved change and its `applied` mark in one
transaction (`_cas_apply`), so a request still `applying` was never applied and can be
reclaimed after the lease, while an applied one is never applied again. A real store
must re-check the last-founder and human-kind rules inside that same transaction (the
service checks them under its process lock) and compare the claim's random
`claim_id`. `put_staff_audited` and `put_staff_pair` also compare against the rows the
caller read (ADR-0110). ADR-0118: a write on somebody else's membership or staff sessions,
on a support grant or on the tenant's second-factor switch checks inside the
same transaction that the person who acts is still signed in, and one that suspends or
removes a member or takes an owner role also that the membership and person of an owner
who stays are active (lock those rows),
and `apply_tenant_change` writes the tenant row and the change row in one transaction.
Who is an owner comes from the tenant's own role store, outside it."""

import secrets
import threading
from abc import ABC, abstractmethod
from dataclasses import replace
from typing import Optional

from .errors import IdentityError
from .models import (OPEN_TENANT, TENANT_CHANGE_LOGS, GrantStatus, Invite, Membership, MembershipStatus,
                     Person, PrincipalKind, RefreshRecord, StaffChange, StaffChangeStatus, StaffIdentity,
                     SupportGrant, TenantChange, TenantState, TenantStatus)


class _AuditedAuthority:
    """Proof that a change to a restricted staff field came through an audited
    service method. Held by the service; not a security boundary against code in
    the same process, a guard against accidental writes."""


AUDITED = _AuditedAuthority()


class Repository(ABC):
    @abstractmethod
    def get_person(self, person_id: str) -> Optional[Person]: ...
    def put_person(self, person: Person) -> None:
        """A new person, or other fields of an existing one. `active` and `mfa_enrolled` of an existing
        row never change here: an import could switch off the last owner of a tenant (ADR-0118). Its `signed_out_at`
        and `invites_ended_at` stay, whatever the import says: only `mark_signed_out`, `end_invites` and
        `revoke_reused_family` write those."""
        cur = self.get_person(person.person_id)
        if cur is not None:
            person = replace(person, signed_out_at=cur.signed_out_at, invites_ended_at=cur.invites_ended_at)
        if cur is not None and (cur.active, cur.mfa_enrolled) != (person.active, person.mfa_enrolled):
            raise IdentityError("IDN-071", "repository_restricted_field")
        if not self._cas_person(cur, person):
            raise IdentityError("IDN-075")
    @abstractmethod
    def get_staff(self, staff_id: str) -> Optional[StaffIdentity]: ...
    @abstractmethod
    def _cas_staff(self, expected: Optional[StaffIdentity], new: StaffIdentity) -> bool:
        """Write `new` only if the stored row still equals `expected` (None: no row
        yet), in one atomic step (a conditional UPDATE or INSERT); False otherwise."""
    @abstractmethod
    def _cas_staff_pair(self, exp_a: StaffIdentity, new_a: StaffIdentity,
                        exp_b: StaffIdentity, new_b: StaffIdentity) -> bool:
        """Both rows in one transaction, each only if it still equals its expected row."""

    # Every staff write is a compare-and-set against the row the guard just read, and
    # a session version never goes down, so a writer holding a stale row can neither
    # undo a revocation nor overwrite a field it did not mean to change (PR #473).
    _CAS_TRIES = 8

    @staticmethod
    def _restricted(cur: StaffIdentity, new: StaffIdentity) -> bool:
        return (cur.kind is not new.kind or cur.founder != new.founder
                or cur.workload_id != new.workload_id or cur.active != new.active
                or cur.linked_staff_ids != new.linked_staff_ids)

    def put_staff(self, staff: StaffIdentity, expected: Optional[StaffIdentity] = None) -> None:
        """Create a staff record (`expected` None), or change an existing one except `kind` and
        `founder`, `workload_id`, `active` and `linked_staff_ids`, which only
        `put_staff_audited` (or, for links, only the two-person link flow) may change. A new record may
        not start as founder or with links. `expected` is the row the caller read and
        changed (PLT-048): the write is a compare-and-set against it, so a writer holding
        an older row cannot overwrite a concurrent change to `verified_channels` or any
        other unrestricted field. A lower session version is refused too."""
        if expected is not None and (not isinstance(expected, StaffIdentity)
                                     or expected.staff_id != staff.staff_id):
            raise IdentityError("IDN-071", "repository_restricted_field")
        if (expected is None and (staff.founder or staff.linked_staff_ids)) or (
                expected is not None and (self._restricted(expected, staff)
                                          or staff.session_version < expected.session_version)):
            raise IdentityError("IDN-071", "repository_restricted_field")
        if not self._cas_staff(expected, staff):
            raise IdentityError("IDN-071", "staff_row_changed")

    def put_staff_audited(self, staff: StaffIdentity, authority,
                          expected: Optional[StaffIdentity] = None) -> None:
        """Audited whole-row write (restricted fields allowed, never links), a
        compare-and-set against `expected`, the row the caller read (None: create)."""
        if authority is not AUDITED:
            raise IdentityError("IDN-071", "repository_restricted_field")
        if expected is not None and (not isinstance(expected, StaffIdentity)
                                     or expected.staff_id != staff.staff_id):
            raise IdentityError("IDN-071", "repository_restricted_field")
        cur = expected
        if (cur.linked_staff_ids if cur is not None else frozenset()) != staff.linked_staff_ids:
            # links change only through the two-row write, so a link is never one-way
            raise IdentityError("IDN-071", "repository_restricted_field")
        if cur is not None and staff.session_version < cur.session_version:
            raise IdentityError("IDN-071", "repository_restricted_field")  # never undo a revocation
        if staff.founder and not staff.active and (cur is None or not cur.founder):
            raise IdentityError("IDN-071", "inactive_founder")  # no founder flag on an inactive row
        if not self._cas_staff(cur, staff):
            raise IdentityError("IDN-071", "staff_row_changed")

    def put_staff_pair(self, first: StaffIdentity, second: StaffIdentity, authority,
                       expected: Optional[tuple] = None) -> None:
        """Both link rows in one transaction, a compare-and-set against `expected`, the
        two rows the caller read (required)."""
        if authority is not AUDITED:
            raise IdentityError("IDN-071", "repository_restricted_field")
        if (not isinstance(expected, tuple) or len(expected) != 2
                or not all(isinstance(e, StaffIdentity) for e in expected)
                or expected[0].staff_id != first.staff_id
                or expected[1].staff_id != second.staff_id):
            raise IdentityError("IDN-071", "repository_restricted_field")
        cur_a, cur_b = expected
        self._check_pair(cur_a, first, cur_b, second)
        if not self._cas_staff_pair(cur_a, first, cur_b, second):
            raise IdentityError("IDN-071", "staff_row_changed")

    @staticmethod
    def _check_pair(cur_a, first, cur_b, second) -> None:
        # a link is symmetric: each side lists the other or neither does, and nothing
        # else in either link set changes
        if (cur_a is None or cur_b is None
                or (second.staff_id in first.linked_staff_ids)
                != (first.staff_id in second.linked_staff_ids)
                or first.linked_staff_ids - {second.staff_id}
                != cur_a.linked_staff_ids - {second.staff_id}
                or second.linked_staff_ids - {first.staff_id}
                != cur_b.linked_staff_ids - {first.staff_id}):
            raise IdentityError("IDN-071", "repository_restricted_field")
        for cur, new in ((cur_a, first), (cur_b, second)):
            if (cur.kind is not new.kind or cur.founder != new.founder
                    or cur.workload_id != new.workload_id or cur.active != new.active
                    or new.session_version < cur.session_version):
                raise IdentityError("IDN-071", "repository_restricted_field")

    def bump_staff_session(self, staff_id: str, actor) -> bool:
        """Revoke every session of this staff account: raise its session version by
        one on the current row, changing nothing else. False if there is no row.
        `actor`: the verified claims of somebody who ends the sessions of another account; the same
        transaction compares their row, and IDN-009 if they no longer count. None, said in words, for one's
        own sessions and for the service's own steps."""
        for _ in range(self._CAS_TRIES):
            cur = self.get_staff(staff_id)
            if cur is None:
                return False
            new = replace(cur, session_version=cur.session_version + 1)
            if actor is None:
                done = self._cas_staff(cur, new)
            else:
                me = self._live_staff_row(actor.subject, actor.session_version)
                if me is None:
                    raise IdentityError("IDN-009", "caller_gone")
                done = self._cas_staff_pair(me, me, cur, new)
            if done:
                return True
        raise IdentityError("IDN-071", "staff_row_busy")

    # -- customer rows (SEC-026, ADR-0047 N2): the same field-only compare-and-set ----
    @abstractmethod
    def _cas_membership(self, expected, new) -> bool:
        """Write `new` only if the stored membership still equals `expected`, in one
        atomic step (a conditional UPDATE). False otherwise."""
    @abstractmethod
    def _cas_membership_by(self, actor, expected, new, other_owners) -> bool:
        """`_cas_membership` for an act of `actor` on a member. In the same atomic step, with
        nothing written: IDN-082 unless `other_owners` is None or `has_active_member(tenant,
        other_owners)`, and IDN-009 unless `still_signed_in(actor, tenant)`."""
    @abstractmethod
    def _delete_membership(self, actor, expected, other_owners, at) -> bool:
        """Delete the membership only if it still equals `expected`, after the questions of `_cas_membership_by` (none if
        both are None). The same atomic step raises the session high-water mark to its version, keeps `at` as the time of
        leaving (neither ever goes down; a function is called inside the step, so an invite stored before is older) and
        tombstones every refresh family of this person here. False or a refusal: nothing at all is written, so nobody is
        half out."""
    @abstractmethod
    def _cas_person(self, expected, new) -> bool:
        """Write `new` only if the stored person still equals `expected` (None: no row yet), atomically."""
    @abstractmethod
    def mark_signed_out(self, person_id: str, at) -> bool:
        """Set only `signed_out_at` and `invites_ended_at` of this person, each to the later of what it is and `at`, in one
        atomic step; a function is called inside that step. False if there is no row. One row for all companies, so the
        invites of a stolen account end everywhere also where its sessions could not be ended."""
    @abstractmethod
    def end_invites(self, person_id: str, at) -> bool:
        """`mark_signed_out` for `invites_ended_at` only: the second factor has changed."""

    def has_active_member(self, tenant_id: str, owners) -> bool:
        """One of these owners can sign in here and stays one: active, with an active membership, a second
        factor, which an owner's sign-in needs (`policy.MFA_FUNCTIONS`), and an owner role that is not in
        `owner_roles_ending`. `owners`: person id -> the names of the roles that make them an owner."""
        for pid, names in owners.items():
            m, p = self.get_membership(pid, tenant_id), self.get_person(pid)
            if m is not None and m.status is MembershipStatus.ACTIVE and names - m.owner_roles_ending \
                    and p is not None and p.active and p.mfa_enrolled is True:
                return True
        return False

    def still_signed_in(self, actor, tenant_id: str) -> bool:
        """The rule of `IdentityService._live_member` for the store: the tenant is open, the account and the
        membership of `actor` (verified claims) are active and no session ended since."""
        if actor is None:
            return False
        t, p, m = (self.get_tenant(tenant_id), self.get_person(actor.subject),
                   self.get_membership(actor.subject, tenant_id))
        return (t is not None and t.status in OPEN_TENANT and p is not None and p.active
                and m is not None and m.status is MembershipStatus.ACTIVE
                and m.session_version == actor.session_version)

    def _refuse_if_gone(self, actor, tenant_id: str) -> None:
        if not self.still_signed_in(actor, tenant_id):
            raise IdentityError("IDN-009", "caller_gone")

    def _write_membership(self, cur, new, actor, other_owners, at=None) -> bool:
        """`new` None ends the membership at the time `at`. `actor`: the verified claims of somebody who acts on another
        member, leaves or changes a role; None for one's own sessions and for the service's own steps. `other_owners`: the owners who stay after this
        write, one of whom has to be able to sign in (`has_active_member`), or None if nobody has to."""
        if new is None:
            return self._delete_membership(actor, cur, other_owners, at)
        if actor is None and other_owners is None:
            return self._cas_membership(cur, new)
        return self._cas_membership_by(actor, cur, new, other_owners)

    def bump_membership_session(self, person_id: str, tenant_id: str, actor=None, other_owners=None,
                                *, end_invites: bool = False, **fields) -> bool:
        """End every session of this membership: raise its session version by one
        (and set `status`, `mfa_required` or `owner_roles_ending` when given) on the current row, changing
        nothing else, so a concurrent suspension or bump is never undone (N2). A function given for a field
        gets the value on the current row. False if there is no row."""
        if not set(fields) <= {"status", "mfa_required", "owner_roles_ending"}:
            raise IdentityError("IDN-051")  # a coding mistake, not a lost race
        for _ in range(self._CAS_TRIES):
            cur = self.get_membership(person_id, tenant_id)
            if cur is None:
                return False
            if end_invites:  # what was sent up to this write is of an earlier version (`put_invite` asks for it)
                fields["invites_from_session"] = cur.session_version + 1
            new = replace(cur, session_version=cur.session_version + 1,
                          **{k: v(getattr(cur, k)) if callable(v) else v for k, v in fields.items()})
            if self._write_membership(cur, new, actor, other_owners):
                return True
        raise IdentityError("IDN-075")

    def confirm_membership(self, person_id: str, tenant_id: str, actor) -> bool:
        """For an act on a member that changes nothing on their row: the row is written back as it is, in the
        step that asks whether `actor` is still signed in (IDN-009). False if there is no row."""
        for _ in range(self._CAS_TRIES):
            cur = self.get_membership(person_id, tenant_id)
            if cur is None:
                return False
            if self._cas_membership_by(actor, cur, cur, None):
                return True
        raise IdentityError("IDN-075")

    def set_person_mfa(self, person_id: str, derive) -> bool:
        """Set only `mfa_enrolled` on the current person row, from `derive()` (the
        active factors) on every try, so a concurrent deactivation is kept (N2).
        False if there is no row. A precomputed or non-bool value is refused."""
        if not callable(derive):
            raise IdentityError("IDN-051")
        for _ in range(self._CAS_TRIES):
            cur = self.get_person(person_id)
            if cur is None:
                return False
            enrolled = derive()
            if not isinstance(enrolled, bool):
                raise IdentityError("IDN-051")
            if cur.mfa_enrolled is enrolled or self._cas_person(cur, replace(cur, mfa_enrolled=enrolled)):
                return True
        raise IdentityError("IDN-075")

    # -- tenant rows and new memberships (SEC-026, #651 follow-up) -----------------
    @abstractmethod
    def _cas_tenant(self, expected, new, actor) -> bool:
        """Write `new` only if the stored tenant row still equals `expected`; IDN-009 in the same atomic
        step, with nothing written, unless `still_signed_in(actor, tenant)`."""
    @abstractmethod
    def insert_membership(self, membership, invited_at: Optional[int] = None) -> bool:
        """Insert only if no row exists for this person and tenant and its session
        version is an int above the session high-water mark. False otherwise;
        nothing is written. The no-row check, the mark check and the insert must be
        one atomic step: a real store either locks the mark row for the insert
        (SELECT ... FOR UPDATE, so a removal cannot raise the mark and delete the
        row in between) or does the mark check and the insert in one statement. An
        INSERT that fails on the key plus a plain read of the mark is not enough
        under the usual isolation level (#673 review F8). In the same step: False if the
        person left at `invited_at` or later, so an older invite is no way back. The row is stored with
        `invites_from_session` at its own version: what this person sent in an earlier membership stays ended."""

    def set_tenant_fields(self, tenant_id: str, actor, **fields) -> bool:
        """Set only `mfa_for_all` (a bool) on the current tenant row, so a concurrent
        suspension is never undone (N2); the status changes only through
        `apply_tenant_change`. False if there is no row. `actor`: the verified claims of the person who
        acts, asked for also when the value stays the same. IDN-075 after the bounded
        retries: nothing was written."""
        if set(fields) != {"mfa_for_all"} or type(fields["mfa_for_all"]) is not bool:
            raise IdentityError("IDN-051")  # a coding mistake, not a lost race
        for _ in range(self._CAS_TRIES):
            cur = self.get_tenant(tenant_id)
            if cur is None:
                return False
            if self._cas_tenant(cur, replace(cur, **fields), actor):
                return True
        raise IdentityError("IDN-075")

    @abstractmethod
    def put_tenant_change(self, change: TenantChange) -> None:
        """Create a new change row; an existing id is refused (IDN-085), never overwritten."""
    @abstractmethod
    def get_tenant_change(self, change_id: str) -> Optional[TenantChange]: ...
    @abstractmethod
    def _cas_tenant_change(self, asker, exp_tenant, new_tenant, exp_change, new_change) -> bool:
        """One transaction: both rows, each written only if it still equals its expected
        row and the asker's staff row still equals `asker`; False (nothing written) otherwise."""
    @abstractmethod
    def tenant_changes_waiting(self, now: int) -> tuple:
        """Oldest first: pending and not expired at `now`, or applied with a result record missing. The service
        leaves out what can no longer be approved."""
    @abstractmethod
    def note_tenant_change_logs(self, change: TenantChange, unlogged: tuple) -> bool:
        """Set only `unlogged`, if the stored row still equals `change`; False otherwise."""

    def apply_tenant_change(self, change: TenantChange, approver: str, authority) -> Optional[TenantChange]:
        """Suspend the tenant, or lift it to the status it had, and mark the change applied
        in ONE transaction, on the current tenant row (a concurrent MFA change is kept).
        None, with nothing written, if the change is no longer `change` or the tenant was
        suspended, lifted or closed since it was asked for; IDN-085 if the person who asked no
        longer counts. A write whose answer was lost is found again by its `apply_id`. Audited
        service methods only."""
        if authority is not AUDITED:
            raise IdentityError("IDN-071", "repository_restricted_field")
        done = replace(change, status=StaffChangeStatus.APPLIED, approved_by=approver,
                       apply_id=secrets.token_urlsafe(16), unlogged=TENANT_CHANGE_LOGS)
        for tries_left in range(self._CAS_TRIES, -1, -1):
            cur, stored = self.get_tenant(change.tenant_id), self.get_tenant_change(change.change_id)
            if stored is not None and stored.apply_id == done.apply_id:
                return stored  # written by this call; only the answer was lost
            if not tries_left:
                break
            if (cur is None or cur.suspension_seq != change.seq or stored != change
                    or change.status is not StaffChangeStatus.PENDING):
                return None
            asker = self.requester_row(change)
            if asker is None:
                raise IdentityError("IDN-085", "requester_no_longer_counts")
            if change.suspend and cur.status in OPEN_TENANT:
                to, was = TenantStatus.SUSPENDED, cur.status
            elif (not change.suspend and cur.status is TenantStatus.SUSPENDED
                  and cur.suspended_from in OPEN_TENANT):
                to, was = cur.suspended_from, None
            else:
                return None
            new = replace(cur, status=to, suspended_from=was, suspension_seq=cur.suspension_seq + 1)
            if self._cas_tenant_change(asker, cur, new, change, done):
                return done
        raise IdentityError("IDN-075")

    def remove_membership_recording_version(self, person_id: str, tenant_id: str, actor=None,
                                            other_owners=None, *, at) -> bool:
        """End the membership in one step (`_delete_membership`): the row goes only if it is unchanged, so a bump
        landing in between is never lost from the mark. False if there is no row. `at` is kept with the mark
        (`left_at`): invites from until then do not bring this person back."""
        for _ in range(self._CAS_TRIES):
            cur = self.get_membership(person_id, tenant_id)
            if cur is None:
                return False
            if self._write_membership(cur, None, actor, other_owners, at):
                return True
        raise IdentityError("IDN-075")

    def set_staff_mfa(self, staff_id: str, derive) -> bool:
        """The factor set changed: set only `mfa_enrolled` and end every session (one
        session-version step) on the current row. False if there is no row.
        `derive()` returns the flag from the active factors and is called on every
        write try (PLT-048). In this in-memory store the factor store and the staff row
        share no transaction: correctness rests on every factor change running its own
        derive-and-write afterwards (each one bumps the session version, so a racing
        write retries and derives again); if that follow-up write fails, the flag can
        stay stale until the next factor change. A real store must call it inside the
        same transaction as the write. A precomputed or non-bool value is refused."""
        if not callable(derive):
            raise IdentityError("IDN-071", "mfa_flag_not_derived")
        for _ in range(self._CAS_TRIES):
            cur = self.get_staff(staff_id)
            if cur is None:
                return False
            enrolled = derive()
            if not isinstance(enrolled, bool):
                raise IdentityError("IDN-071", "mfa_flag_not_derived")
            new = replace(cur, mfa_enrolled=enrolled, session_version=cur.session_version + 1)
            if self._cas_staff(cur, new):
                return True
        raise IdentityError("IDN-071", "staff_row_busy")

    def apply_staff_change(self, claimed: StaffChange, approver: str, authority) -> Optional[StaffChange]:
        """Apply an approved staff change and mark it applied in ONE transaction
        (PLT-048): only the changed field on the current staff rows (the founder flag,
        or both sides of a link), and the change row from `claimed` (applying, this
        claim) to applied. So a change is applied if and only if it is marked applied:
        a request still `applying` was never applied and may be re-applied after its
        lease, and an applied one is never applied twice. Re-applying the same field
        value is a no-op write (idempotent). The person who asked must still count
        (`requester_row`), and their row must not change in this transaction: otherwise
        IDN-073 and nothing is written. Returns the applied change, or None if the
        change row is no longer `claimed` (another approver reclaimed it, or it is
        already applied): nothing is written then. Audited service methods only."""
        if authority is not AUDITED:
            raise IdentityError("IDN-071", "repository_restricted_field")
        done = replace(claimed, status=StaffChangeStatus.APPLIED, approved_by=approver,
                       notice_pending=True)
        for _ in range(self._CAS_TRIES):
            if self.get_change(claimed.change_id) != claimed:
                return None
            asker = self.requester_row(claimed)
            if asker is None:
                raise IdentityError("IDN-073", "requester_no_longer_counts")
            if claimed.action == "founder":
                cur = self.get_staff(claimed.staff_a)
                if cur is None:
                    raise IdentityError("IDN-010")
                if claimed.flag and not cur.active and not cur.founder:
                    raise IdentityError("IDN-071", "inactive_founder")
                writes = ((cur, replace(cur, founder=claimed.flag)),)
            elif claimed.action in ("link", "unlink"):
                a, b = self.get_staff(claimed.staff_a), self.get_staff(claimed.staff_b)
                if a is None or b is None:
                    raise IdentityError("IDN-010")
                add = claimed.action == "link"
                op = (lambda ids, x: ids | {x}) if add else (lambda ids, x: ids - {x})
                na = replace(a, linked_staff_ids=op(a.linked_staff_ids, b.staff_id))
                nb = replace(b, linked_staff_ids=op(b.linked_staff_ids, a.staff_id))
                self._check_pair(a, na, b, nb)
                writes = ((a, na), (b, nb))
            else:
                raise IdentityError("IDN-071", "unknown_action")
            if self._cas_apply(((asker, asker), *writes), claimed, done):
                return done
        raise IdentityError("IDN-071", "staff_row_busy")

    def requester_row(self, change) -> Optional[StaffIdentity]:
        """The staff row of the person who asked for `change`, while they still count: a
        human, active, and no session ended since they asked. None otherwise. The role
        lives in another store: the service asks for it."""
        return self._live_staff_row(change.requested_by, change.requester_session)

    def _live_staff_row(self, staff_id, session_version) -> Optional[StaffIdentity]:
        """The staff row of an active human with no session ended since `session_version`, else None."""
        row = self.get_staff(staff_id)
        counts = (row is not None and row.active and row.kind is PrincipalKind.HUMAN
                  and row.session_version == session_version)
        return row if counts else None

    @abstractmethod
    def _cas_apply(self, writes: tuple, exp_change: StaffChange, new_change: StaffChange) -> bool:
        """One transaction: each (expected, new) staff row and the change row, each
        written only if it still equals its expected row; False (nothing written) otherwise.
        A pair of one row twice is only compared; a row may also appear in a later pair."""

    @abstractmethod
    def founder_ids(self) -> tuple:
        """Ids of active staff whose founder flag is set (for notices)."""
    @abstractmethod
    def any_founder_ever(self) -> bool:
        """True if any staff row, active or not, has the founder flag set. Bootstrap of
        the first founder is allowed only while this is False (ADR-0085)."""
    @abstractmethod
    def put_change(self, change: StaffChange) -> None:
        """Create a new change row; an existing id is refused (IDN-071), never overwritten."""
    @abstractmethod
    def get_change(self, change_id: str) -> Optional[StaffChange]: ...
    @abstractmethod
    def transition_change(self, change_id: str, from_status, changes: dict,
                          expect: Optional[dict] = None) -> Optional[StaffChange]:
        """Atomically apply `changes` (status, approved_by, claimed_by and claimed_at
        claim_id and notice_pending only; status required; `applied` is terminal and is
        reached only through `apply_staff_change`, never set here) if
        the current status equals `from_status` and every
        field in `expect` still has the given value (a claim: who and when); return
        the new row or None."""
    @abstractmethod
    def staff_linking_to(self, staff_id: str) -> tuple:
        """Ids of staff whose `linked_staff_ids` contain `staff_id` (the reverse of a
        link; indexed in a real store)."""
    @abstractmethod
    def staff_by_channel(self, channel) -> tuple:
        """Ids of staff whose verified channels include this channel. The repository
        normalises the channel itself (Q-444); callers need not."""
    @abstractmethod
    def get_tenant(self, tenant_id: str) -> Optional[TenantState]: ...
    @abstractmethod
    def put_tenant(self, tenant: TenantState) -> None: ...
    @abstractmethod
    def get_membership(self, person_id: str, tenant_id: str) -> Optional[Membership]: ...
    def put_membership(self, membership: Membership) -> None:
        """A new membership only, above every session version used before. An existing row changes or goes only
        through the writes above, which keep an owner, so no import can undo one (ADR-0118)."""
        if not self.insert_membership(membership):
            raise IdentityError("IDN-071", "membership_exists_or_old_version")
    @abstractmethod
    def memberships_for_tenant(self, tenant_id: str) -> tuple: ...
    @abstractmethod
    def memberships_for_person(self, person_id: str) -> tuple:
        """Every membership of the person, in any status (SEC-005 session revocation)."""
    @abstractmethod
    def put_invite(self, invite: Invite, actor) -> None:
        """Store it; IDN-009 in the same atomic step, with nothing stored, unless `still_signed_in(actor, tenant)`. That
        rule also makes `sender_session`, the version in the claims, the one of the sender's row at that moment. IDN-009
        too if `actor` signed in before their invites last ended (`Person.invites_ended_at`): a new sign-in can. The same
        step writes the tenant's `suspension_seq` into it, whatever `invite` says."""
    @abstractmethod
    def get_invite(self, invite_hash: str) -> Optional[Invite]: ...
    @abstractmethod
    def accept_invite(self, invite_hash: str, at: int, membership) -> Optional[str]:
        """Use the invite and store the membership it gives, in one atomic step. None if both are done. Else why not,
        with no membership: "unknown" (also for another tenant), what `invite_refused` says, "ended" (`expires_at`), what
        `joining_refused` says, all four with nothing written, or "not_inserted" (`insert_membership`, asked with the time the invite was made):
        then the invite is used up all the same (#673 review)."""
    @abstractmethod
    def withdraw_invite(self, invite_hash: str, tenant_id: str, at: int, actor) -> bool:
        """Set withdrawn_at on an invite of this tenant that is neither used nor withdrawn; else False. IDN-009 in the
        same atomic step, with nothing written, unless `still_signed_in(actor, tenant_id)`."""

    @abstractmethod
    def note_right_lost(self, invite_hash: str, at: int) -> bool:
        """Set `right_lost_at` on an invite that is not used: it ends for good, also if its sender may invite again
        later. False if there is none."""

    @staticmethod
    def signed_out_since(person, signed_in) -> bool:
        """Did they sign out everywhere at or after this sign-in? In the same second: yes, not known which came first."""
        return person.signed_out_at is not None and (type(signed_in) is not int or signed_in <= person.signed_out_at)

    @staticmethod
    def invites_ended_since(person, signed_in) -> bool:
        """The same question about the end of their invites (`invites_ended_at`)."""
        return person.invites_ended_at is not None and (type(signed_in) is not int or signed_in <= person.invites_ended_at)

    def joining_refused(self, invite: Invite, person_id: str) -> Optional[str]:
        """Why this person cannot use this invite, or None: an active account, the address it went to among their
        verified ones, and an open company."""
        p, t = self.get_person(person_id), self.get_tenant(invite.tenant_id)
        if p is None or p.active is not True:
            return "person_gone"
        if invite.channel not in p.verified_channels:
            return "channel_not_verified"
        return None if t is not None and t.status in OPEN_TENANT else "company_closed"

    def invite_refused(self, invite: Invite) -> Optional[str]:
        """Why this invite lets nobody in, or None. Its sender has to be in the company still, with an active account
        and membership, and the invite has to be from a session version between `invites_from_session` and the one of
        their row now, and from a sign-in after their invites last ended everywhere (`Person.invites_ended_at`). An invite
        that `put_invite` stored therefore counts until one of the two moves. Nor did a try find that its sender may not
        invite any more; whether they still may is for the role store, so `InviteService.accept` asks it. And the tenant was not suspended since: the
        write that suspends it raises its `suspension_seq`, so it ends every open invite, and a lift brings none back.
        That it has ended (`expires_at`) is asked by the reader and by `accept_invite`."""
        if invite.used_at is not None or invite.withdrawn_at is not None:
            return "used" if invite.used_at is not None else "withdrawn"
        if invite.right_lost_at is not None:
            return "sender_may_not_invite"
        t = self.get_tenant(invite.tenant_id)
        if t is None or type(invite.suspension_seq) is not int or invite.suspension_seq != t.suspension_seq:
            return "company_suspended_since"
        p, m = self.get_person(invite.created_by), self.get_membership(invite.created_by, invite.tenant_id)
        if p is None or p.active is not True or m is None or m.status is not MembershipStatus.ACTIVE:
            return "sender_gone"
        sent = invite.sender_session
        if type(sent) is not int or not max(1, m.invites_from_session) <= sent <= m.session_version:
            return "sender_signed_out"
        return "sender_invites_ended" if self.invites_ended_since(p, invite.sender_signed_in) else None

    @abstractmethod
    def put_refresh(self, record: RefreshRecord) -> bool:
        """Atomically store unless the record's family is revoked; False if revoked."""
    @abstractmethod
    def get_refresh(self, token_hash: str) -> Optional[RefreshRecord]: ...
    @abstractmethod
    def mark_refresh_used(self, token_hash: str) -> bool:
        """Atomically mark used; False if it was already used or unknown."""
    @abstractmethod
    def revoke_family(self, family_id: str) -> None:
        """Tombstone the family (permanent) and flag its existing records."""
    @abstractmethod
    def revoke_reused_family(self, family_id: str, person_id: str, at) -> None:
        """A refresh token was used twice: `revoke_family` and `end_invites` in one atomic step. If it fails, nothing is
        written, and the next second use asks for both again."""
    @abstractmethod
    def is_family_revoked(self, family_id: str) -> bool: ...
    @abstractmethod
    def families_for(self, person_id: str, tenant_id: str) -> frozenset: ...
    @abstractmethod
    def get_session_high_water(self, person_id: str, tenant_id: str) -> int:
        """Highest session version ever used for this person and tenant; 0 if none."""
    @abstractmethod
    def left_at(self, person_id: str, tenant_id: str) -> Optional[int]:
        """When this person last left or was removed from this tenant; None if never."""
    @abstractmethod
    def put_grant(self, grant: SupportGrant) -> None: ...
    @abstractmethod
    def get_grant(self, grant_id: str) -> Optional[SupportGrant]: ...
    @abstractmethod
    def transition_grant(self, grant_id: str, from_statuses: frozenset,
                         changes: dict, actor) -> Optional[SupportGrant]:
        """Atomically apply `changes` (which must include `status`) to the current
        row only if its status is in `from_statuses`; only status, approved_by,
        approved_at and expires_at may change, other fields keep their stored
        values. Return the new row, or None if unknown or already moved on. IDN-009 in the same
        atomic step, with nothing written, unless `still_signed_in(actor, the grant's tenant)`."""
    @abstractmethod
    def put_grant_if_under_cap(self, grant: SupportGrant, max_pending: int, now: int,
                               pending_ttl: int) -> bool:
        """Atomically insert `grant` only if fewer than `max_pending` PENDING grants
        with `requested_at + pending_ttl > now` and the `suspension_seq` of `grant` exist for its staff
        member and tenant; False if the cap is reached. One from before a suspension is over and does
        not count (ADR-0118)."""


_MUTABLE_GRANT_FIELDS = frozenset({"status", "approved_by", "approved_at", "expires_at"})
_MUTABLE_CHANGE_FIELDS = frozenset({"status", "approved_by", "claimed_by", "claimed_at",
                                    "claim_id", "notice_pending"})


class InMemoryRepository(Repository):
    """Tests only. Synthetic data only."""

    def __init__(self):
        self._persons, self._staff, self._tenants = {}, {}, {}
        self._members, self._invites, self._refresh, self._grants = {}, {}, {}, {}
        self._revoked_families, self._high_water, self._left_at = set(), {}, {}
        self._changes, self._tenant_changes = {}, {}
        self._staff_lock = threading.Lock()

    def get_person(self, person_id):
        return self._persons.get(person_id)

    def _store_person(self, person):
        """Tests only: an unchecked write, like `_store_staff`."""
        self._persons[person.person_id] = person

    def get_staff(self, staff_id):
        return self._staff.get(staff_id)

    def _store_staff(self, staff):
        """Tests only: an unchecked write, as a partial write in a real store could leave."""
        self._staff[staff.staff_id] = staff

    def _store_staff_pair(self, first, second):
        self._staff[first.staff_id] = first
        self._staff[second.staff_id] = second

    def _cas_staff(self, expected, new):
        with self._staff_lock:
            if self._staff.get(new.staff_id) != expected:
                return False
            self._store_staff(new)
            return True

    def _cas_staff_pair(self, exp_a, new_a, exp_b, new_b):
        with self._staff_lock:
            if self._staff.get(new_a.staff_id) != exp_a or self._staff.get(new_b.staff_id) != exp_b:
                return False
            self._store_staff_pair(new_a, new_b)
            return True

    def founder_ids(self):
        return tuple(sorted(s.staff_id for s in self._staff.values() if s.active and s.founder))

    def any_founder_ever(self):
        return any(s.founder for s in self._staff.values())

    def _cas_apply(self, writes, exp_change, new_change):
        with self._staff_lock:
            if (self._changes.get(exp_change.change_id) != exp_change
                    or any(self._staff.get(new.staff_id) != exp for exp, new in writes)):
                return False
            for _, new in writes:
                self._store_staff(new)
            self._changes[new_change.change_id] = new_change
            return True

    def put_change(self, change):
        with self._staff_lock:
            if change.change_id in self._changes:
                raise IdentityError("IDN-071", "change_exists")
            self._changes[change.change_id] = change

    def get_change(self, change_id):
        return self._changes.get(change_id)

    def transition_change(self, change_id, from_status, changes, expect=None):
        with self._staff_lock:
            cur = self._changes.get(change_id)
            if (cur is None or cur.status is not from_status or "status" not in changes
                    # `applied` only through `apply_staff_change` (one write with the change)
                    or (changes["status"] is StaffChangeStatus.APPLIED
                        and cur.status is not StaffChangeStatus.APPLIED)
                    or (cur.status is StaffChangeStatus.APPLIED  # terminal: only clear the notice
                        and (changes != {"status": StaffChangeStatus.APPLIED, "notice_pending": False}
                             or cur.notice_pending is not True))
                    or not set(changes) <= _MUTABLE_CHANGE_FIELDS
                    or not set(expect or {}) <= _MUTABLE_CHANGE_FIELDS
                    or any(getattr(cur, k) != v for k, v in (expect or {}).items())):
                return None
            new = replace(cur, **changes)
            self._changes[change_id] = new
            return new

    def staff_linking_to(self, staff_id):
        return tuple(sorted(s.staff_id for s in self._staff.values()
                            if staff_id in s.linked_staff_ids))

    def staff_by_channel(self, channel):
        channel = channel.normalised()
        return tuple(sorted(s.staff_id for s in self._staff.values()
                            if channel in {c.normalised() for c in s.verified_channels}))

    def get_tenant(self, tenant_id):
        return self._tenants.get(tenant_id)

    def put_tenant(self, tenant):
        self._tenants[tenant.tenant_id] = tenant

    def get_membership(self, person_id, tenant_id):
        return self._members.get((person_id, tenant_id))

    def _store_membership(self, membership):
        """Tests only: an unchecked write, like `_store_staff`."""
        self._members[(membership.person_id, membership.tenant_id)] = membership

    def _cas_membership(self, expected, new):
        with self._staff_lock:
            return self._swap_membership(expected, new)

    def _cas_membership_by(self, actor, expected, new, other_owners):
        with self._staff_lock:
            if other_owners is not None and not self.has_active_member(expected.tenant_id, other_owners):
                raise IdentityError("IDN-082")
            self._refuse_if_gone(actor, expected.tenant_id)
            return self._swap_membership(expected, new)

    def _swap_membership(self, expected, new):
        key = (expected.person_id, expected.tenant_id)
        if self._members.get(key) != expected:
            return False
        if new is None:
            del self._members[key]
        else:
            self._members[key] = new
        return True

    def _delete_membership(self, actor, expected, other_owners, at):
        person_id, tenant_id = expected.person_id, expected.tenant_id
        with self._staff_lock:
            if other_owners is not None and not self.has_active_member(tenant_id, other_owners):
                raise IdentityError("IDN-082")
            if actor is not None or other_owners is not None:
                self._refuse_if_gone(actor, tenant_id)
            when = at() if callable(at) else at
            if not self._swap_membership(expected, None):
                return False
            self.raise_session_high_water(person_id, tenant_id, expected.session_version, when)
            for family_id in self.families_for(person_id, tenant_id):
                self.revoke_family(family_id)
            return True

    def _cas_tenant(self, expected, new, actor):
        with self._staff_lock:
            self._refuse_if_gone(actor, new.tenant_id)
            if self._tenants.get(new.tenant_id) != expected:
                return False
            self._tenants[new.tenant_id] = new
            return True

    def put_tenant_change(self, change):
        with self._staff_lock:
            if change.change_id in self._tenant_changes:
                raise IdentityError("IDN-085", "change_exists")
            self._tenant_changes[change.change_id] = change

    def get_tenant_change(self, change_id):
        return self._tenant_changes.get(change_id)

    def tenant_changes_waiting(self, now):
        with self._staff_lock:
            rows = [c for c in self._tenant_changes.values() if c.unlogged
                    or (c.status is StaffChangeStatus.PENDING and c.expires_at > now)]
        return tuple(sorted(rows, key=lambda c: (c.requested_at, c.change_id)))

    def note_tenant_change_logs(self, change, unlogged):
        with self._staff_lock:
            if self._tenant_changes.get(change.change_id) != change:
                return False
            self._tenant_changes[change.change_id] = replace(change, unlogged=unlogged)
            return True

    def _cas_tenant_change(self, asker, exp_tenant, new_tenant, exp_change, new_change):
        with self._staff_lock:
            if (self._staff.get(asker.staff_id) != asker
                    or self._tenants.get(new_tenant.tenant_id) != exp_tenant
                    or self._tenant_changes.get(new_change.change_id) != exp_change):
                return False
            self._tenants[new_tenant.tenant_id] = new_tenant
            self._tenant_changes[new_change.change_id] = new_change
            return True

    def insert_membership(self, membership, invited_at=None):
        with self._staff_lock:
            return self._insert(membership, invited_at)

    def _insert(self, membership, invited_at):
        key, version = (membership.person_id, membership.tenant_id), membership.session_version
        if (key in self._members or type(version) is not int
                or version <= self._high_water.get(key, 0)
                or (invited_at is not None and invited_at <= self._left_at.get(key, invited_at - 1))):
            return False
        self._members[key] = replace(membership, invites_from_session=version)
        return True

    def _cas_person(self, expected, new):
        with self._staff_lock:
            if self._persons.get(new.person_id) != expected:
                return False
            self._persons[new.person_id] = new
            return True

    def mark_signed_out(self, person_id, at):
        with self._staff_lock:
            return self._mark(person_id, at, "signed_out_at", "invites_ended_at")

    def end_invites(self, person_id, at):
        with self._staff_lock:
            return self._mark(person_id, at, "invites_ended_at")

    def _mark(self, person_id, at, *fields):
        cur = self._persons.get(person_id)
        if cur is None:
            return False
        when = at() if callable(at) else at
        self._persons[person_id] = replace(cur, **{f: max(when, getattr(cur, f) or when) for f in fields})
        return True

    def _drop_membership(self, person_id, tenant_id):
        """Tests only: an unchecked delete."""
        self._members.pop((person_id, tenant_id), None)

    def memberships_for_tenant(self, tenant_id):
        return tuple(m for (_, t), m in self._members.items() if t == tenant_id)

    def memberships_for_person(self, person_id):
        return tuple(m for (p, _), m in self._members.items() if p == person_id)

    def put_invite(self, invite, actor):
        with self._staff_lock:
            self._refuse_if_gone(actor, invite.tenant_id)
            if self.invites_ended_since(self.get_person(actor.subject), actor.auth_time):
                raise IdentityError("IDN-009", "invites_ended_since")
            self._invites[invite.invite_hash] = replace(
                invite, suspension_seq=self.get_tenant(invite.tenant_id).suspension_seq)

    def get_invite(self, invite_hash):
        return self._invites.get(invite_hash)

    def accept_invite(self, invite_hash, at, membership):
        with self._staff_lock:
            inv = self._invites.get(invite_hash)
            if inv is None or inv.tenant_id != membership.tenant_id:
                return "unknown"
            refused = (self.invite_refused(inv) or ("ended" if inv.expires_at <= at else None)
                       or self.joining_refused(inv, membership.person_id))
            if refused:
                return refused
            self._invites[invite_hash] = replace(inv, used_at=at)
            return None if self._insert(membership, inv.created_at) else "not_inserted"

    def withdraw_invite(self, invite_hash, tenant_id, at, actor):
        with self._staff_lock:
            self._refuse_if_gone(actor, tenant_id)
            inv = self._invites.get(invite_hash)
            if inv is None or inv.tenant_id != tenant_id or inv.used_at is not None or inv.withdrawn_at is not None:
                return False
            self._invites[invite_hash] = replace(inv, withdrawn_at=at)
            return True

    def note_right_lost(self, invite_hash, at):
        with self._staff_lock:
            inv = self._invites.get(invite_hash)
            if inv is None or inv.used_at is not None:
                return False
            self._invites[invite_hash] = replace(inv, right_lost_at=at)
            return True

    def put_refresh(self, record):
        if record.family_id in self._revoked_families:
            return False
        self._refresh[record.token_hash] = record
        return True

    def get_refresh(self, token_hash):
        return self._refresh.get(token_hash)

    def mark_refresh_used(self, token_hash):
        rec = self._refresh.get(token_hash)
        if rec is None or rec.used:
            return False
        self._refresh[token_hash] = replace(rec, used=True)
        return True

    def revoke_family(self, family_id):
        self._revoked_families.add(family_id)
        for key, rec in list(self._refresh.items()):
            if rec.family_id == family_id:
                self._refresh[key] = replace(rec, revoked=True)

    def revoke_reused_family(self, family_id, person_id, at):
        with self._staff_lock:
            when = at() if callable(at) else at
            self.revoke_family(family_id)
            self._mark(person_id, when, "invites_ended_at")

    def is_family_revoked(self, family_id):
        return family_id in self._revoked_families

    def families_for(self, person_id, tenant_id):
        return frozenset(r.family_id for r in self._refresh.values()
                         if (r.person_id, r.tenant_id) == (person_id, tenant_id))

    def get_session_high_water(self, person_id, tenant_id):
        return self._high_water.get((person_id, tenant_id), 0)

    def raise_session_high_water(self, person_id, tenant_id, version, left_at=None):
        """Part of `_delete_membership` and set-up of tests; on its own it is no write of the port."""
        key = (person_id, tenant_id)
        self._high_water[key] = max(self._high_water.get(key, 0), version)
        if left_at is not None:
            self._left_at[key] = max(self._left_at.get(key, left_at), left_at)

    def left_at(self, person_id, tenant_id):
        return self._left_at.get((person_id, tenant_id))

    def put_grant(self, grant):
        self._grants[grant.grant_id] = grant

    def get_grant(self, grant_id):
        return self._grants.get(grant_id)

    def transition_grant(self, grant_id, from_statuses, changes, actor):
        with self._staff_lock:
            cur = self._grants.get(grant_id)
            if (cur is None or cur.status not in from_statuses or "status" not in changes
                    or not set(changes) <= _MUTABLE_GRANT_FIELDS):
                return None
            self._refuse_if_gone(actor, cur.tenant_id)
            new = replace(cur, **changes)
            self._grants[grant_id] = new
            return new

    def put_grant_if_under_cap(self, grant, max_pending, now, pending_ttl):
        live = sum(1 for g in self._grants.values()
                   if g.staff_id == grant.staff_id and g.tenant_id == grant.tenant_id
                   and g.suspension_seq == grant.suspension_seq
                   and g.status is GrantStatus.PENDING and g.requested_at + pending_ttl > now)
        if live >= max_pending or grant.grant_id in self._grants:
            return False
        self._grants[grant.grant_id] = grant
        return True
