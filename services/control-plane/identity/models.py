"""Identity records (ADR-0007). The identity store holds people, memberships and
staff only: no tenant business data, no roles (roles live in the tenant)."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Optional

Clock = Callable[[], int]  # injected; returns Unix seconds


class Realm(str, Enum):
    CUSTOMER = "customer"
    STAFF = "staff"


class PrincipalKind(str, Enum):
    """Who is acting, verified by identity (Q-431). Access tokens never carry AGENT;
    agent runs use the separate run token in `agent_tokens.py` (Q-150, ADR-0120)."""
    HUMAN = "human"
    SERVICE = "service"
    AGENT = "agent"


class TenantStatus(str, Enum):
    TRIAL = "trial"
    ACTIVE = "active"
    SUSPENDED = "suspended"
    EXPORTED = "exported"
    DELETED = "deleted"


OPEN_TENANT = frozenset({TenantStatus.TRIAL, TenantStatus.ACTIVE})


class MembershipStatus(str, Enum):
    ACTIVE = "active"
    SUSPENDED = "suspended"


class GrantStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REVOKED = "revoked"


@dataclass(frozen=True)
class Channel:
    """A verified contact route an invite is bound to."""
    kind: str  # "email" or "phone"
    address: str

    def normalised(self) -> "Channel":
        addr = self.address.strip()
        return Channel(self.kind, addr.lower() if self.kind == "email" else addr)


@dataclass(frozen=True)
class Person:
    person_id: str
    display_name: str
    verified_channels: frozenset = frozenset()  # of Channel, already normalised
    mfa_enrolled: bool = False
    active: bool = True
    signed_out_at: Optional[int] = None  # the last sign-out everywhere
    invites_ended_at: Optional[int] = None  # no invite sent in a sign-in from until then counts, in any company


@dataclass(frozen=True)
class Membership:
    person_id: str
    tenant_id: str
    status: MembershipStatus = MembershipStatus.ACTIVE
    session_version: int = 1
    mfa_required: bool = False
    invited_by: Optional[str] = None
    created_at: int = 0
    owner_roles_ending: frozenset = frozenset()  # names of owner roles being taken away: none makes an owner who stays
    invites_from_session: int = 0  # invites this person sent in an earlier session version, or membership, let nobody in


@dataclass(frozen=True)
class StaffIdentity:
    """Staff realm: separate issuer and audience; MFA always mandatory."""
    staff_id: str
    display_name: str
    mfa_enrolled: bool = False
    active: bool = True
    session_version: int = 1
    verified_channels: frozenset = frozenset()
    linked_person_ids: frozenset = frozenset()  # customer persons of the same human
    kind: PrincipalKind = PrincipalKind.HUMAN  # SERVICE = workload, no MFA (Q-490)
    linked_staff_ids: frozenset = frozenset()  # other staff accounts of the same human (Q-480)
    founder: bool = False  # set only by an audited staff-admin action (Q-451)
    workload_id: str = ""  # SERVICE accounts: the one workload allowed to act as it (Q-490)


@dataclass(frozen=True)
class VerifiedWorkload:
    """Outcome of the authenticator's workload-credential check (Q-490): which
    workload, who vouched for it and until when. Built by the authenticator, never
    from request input; the service checks it against the account."""
    workload_id: str
    issuer: str
    expires_at: int


class StaffChangeStatus(str, Enum):
    PENDING = "pending"
    APPLYING = "applying"  # claimed by one approver while the change is written
    APPLIED = "applied"


@dataclass(frozen=True)
class StaffChange:
    """A restricted staff change waiting for a second approver (dual control).
    action is link, unlink or founder; `flag` is the founder value."""
    change_id: str
    action: str
    staff_a: str
    staff_b: str
    flag: bool
    requested_by: str
    requested_at: int
    expires_at: int
    status: StaffChangeStatus = StaffChangeStatus.PENDING
    approved_by: Optional[str] = None
    # who claimed it (pending -> applying) and when; the lease runs from claimed_at (PLT-048)
    claimed_by: Optional[str] = None
    claimed_at: Optional[int] = None
    claim_id: Optional[str] = None  # random per claim: two claims in one second still differ
    notice_pending: bool = False  # applied, applied record and founder notice not yet out
    requester_session: Optional[int] = None  # the asker's session version; None never applies


@dataclass(frozen=True)
class TenantState:
    tenant_id: str
    status: TenantStatus = TenantStatus.ACTIVE
    mfa_for_all: bool = False
    suspended_from: Optional[TenantStatus] = None  # the status a lift goes back to
    suspension_seq: int = 0  # one up per suspension and per lift, so an older request cannot apply


TENANT_CHANGE_LOGS = ("platform", "tenant")


@dataclass(frozen=True)
class TenantChange:
    """A suspension (`suspend`) or the lift of one, waiting for a second staff admin (ADR-0118)."""
    change_id: str
    tenant_id: str
    suspend: bool
    seq: int  # the tenant's `suspension_seq` when it was asked for
    requested_by: str
    requested_at: int
    expires_at: int
    requester_session: int  # the asker's session version when they asked
    status: StaffChangeStatus = StaffChangeStatus.PENDING  # then APPLIED; never APPLYING
    approved_by: Optional[str] = None
    apply_id: Optional[str] = None  # random per try, so a store call knows its own write again
    unlogged: tuple = ()  # result records not known to be written: of `TENANT_CHANGE_LOGS`
    reason: str = ""  # why, for a suspension: for the approver and the platform log, never for the tenant


@dataclass(frozen=True)
class Invite:
    invite_hash: str  # sha256 of the secret; the secret itself is never stored
    tenant_id: str
    channel: Channel
    created_by: str
    created_at: int
    expires_at: int
    used_at: Optional[int] = None
    withdrawn_at: Optional[int] = None
    sender_session: int = 0  # the session version of `created_by` when it was stored; 0 lets nobody in
    sender_signed_in: int = 0  # when `created_by` had signed in (`auth_time`)
    suspension_seq: Optional[int] = None  # the tenant's when it was stored: any suspension since ends it for good
    right_lost_at: Optional[int] = None  # when a try found that `created_by` may not invite any more: ended for good


@dataclass(frozen=True)
class RefreshRecord:
    token_hash: str
    family_id: str
    person_id: str
    tenant_id: str
    session_version: int
    mfa_satisfied: bool
    auth_time: int
    expires_at: int
    used: bool = False
    revoked: bool = False
    session_id: str = ""  # stable across rotation (Q-609)


@dataclass(frozen=True)
class SupportGrant:
    grant_id: str
    staff_id: str
    tenant_id: str
    reason: str
    scope: frozenset
    requested_at: int
    duration: int
    status: GrantStatus = GrantStatus.PENDING
    approved_by: Optional[str] = None
    approved_at: Optional[int] = None
    expires_at: Optional[int] = None
    suspension_seq: int = 0  # the tenant's when it was asked for: any suspension since ends it for good


@dataclass(frozen=True)
class TokenPair:
    access_token: str
    refresh_token: Optional[str] = field(default=None, repr=False)
    expires_at: int = 0
