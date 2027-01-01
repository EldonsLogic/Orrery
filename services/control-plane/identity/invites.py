"""Invites (ADR-0007 item 12): single-use, expiring, bound to an email or phone
that the accepting person has verified, creatable only by a caller holding the
invite permission. The permission is resolved here for the verified caller from
the injected RoleResolver (the tenant's assignment store), never taken as input, and counts only through a role for
the whole company. An open invite can be withdrawn. It lets nobody in either once its sender has left, was removed or
paused, has no account or no right to invite any more, has a new second factor or was signed out as stolen, or once the
company was suspended, also after the lift (`Repository.invite_refused`), and it never brings back somebody who left after it was sent. Somebody who was in the company before waits until their old roles are gone (IDN-093). Only the secret's hash is stored, and audit records the channel kind, never the address."""

import secrets

from .errors import IdentityError
from .models import OPEN_TENANT, Channel, Invite, Membership, Realm
from .policy import has_invite_permission, is_company_owner_or_admin, resolve_permissions, resolve_roles
from .service import IdentityService, secret_hash
from .tokens import AccessClaims, own_tenant

DEFAULT_INVITE_TTL = 72 * 3600
MAX_INVITE_TTL = 7 * 24 * 3600
CHANNEL_KINDS = frozenset({"email", "phone"})
REFUSED = {"ended": "IDN-032", "person_gone": "IDN-010", "channel_not_verified": "IDN-033", "company_closed": "IDN-011",
           "not_inserted": "IDN-034"}  # what the store answers; everything else is IDN-031


class InviteService:
    def __init__(self, identity: IdentityService):
        self.idn = identity

    def create(self, caller: AccessClaims, tenant_id: str, channel: Channel, ttl: int = DEFAULT_INVITE_TTL) -> str:
        """Return the invite secret (send it over `channel`; never log it)."""
        subject = getattr(caller, "subject", None)
        kind = getattr(channel, "kind", "")
        with self.idn.decision("invite.create", Realm.CUSTOMER, subject, own_tenant(caller),
                               kind if kind in CHANNEL_KINDS else ""):
            self.idn.caller_roles(caller, tenant_id)  # verified, active, current session
            perms = resolve_permissions(self.idn.roles, tenant_id, caller.subject)
            if not has_invite_permission(perms):
                raise IdentityError("IDN-030")
            if (not isinstance(channel, Channel) or channel.kind not in CHANNEL_KINDS
                    or not isinstance(channel.address, str) or not channel.address.strip()
                    or isinstance(ttl, bool) or not isinstance(ttl, int)
                    or not 0 < ttl <= MAX_INVITE_TTL):
                raise IdentityError("IDN-034")
            now = self.idn.now()
            secret = secrets.token_urlsafe(32)
            self.idn.repo.put_invite(Invite(secret_hash(secret), tenant_id, channel.normalised(),
                                            caller.subject, now, now + ttl, sender_session=caller.session_version,
                                            sender_signed_in=caller.auth_time), caller)
            return secret

    def withdraw(self, caller: AccessClaims, tenant_id: str, invite_hash: str) -> None:
        """Whoever may invite, and every owner or admin of the whole company, who are the ones who see the open invites
        (ADR-0159). It only takes away, so it costs no ticket. One that is used, withdrawn, unknown or of another
        company is IDN-031, all the same."""
        with self.idn.decision("invite.withdraw", Realm.CUSTOMER, getattr(caller, "subject", None),
                               own_tenant(caller)) as ctx:
            roles = self.idn.caller_roles(caller, tenant_id)
            if not (has_invite_permission(resolve_permissions(self.idn.roles, tenant_id, caller.subject))
                    or is_company_owner_or_admin(roles)):
                raise IdentityError("IDN-030")
            invite = self.idn.repo.get_invite(invite_hash) if isinstance(invite_hash, str) else None
            if invite is None or invite.tenant_id != tenant_id:
                raise IdentityError("IDN-031")
            ctx["detail"] = f"from={invite.created_by} invite={invite_hash[:12]}"
            if not self.idn.repo.withdraw_invite(invite_hash, tenant_id, self.idn.now(), caller):
                raise IdentityError("IDN-031")

    def accept(self, secret, person_id: str) -> Membership:
        """`person_id` is the signed-in person accepting; their verified channels
        must include the channel the invite is bound to."""
        with self.idn.decision("invite.accept", Realm.CUSTOMER, person_id, None) as ctx:
            if not isinstance(secret, str) or not 0 < len(secret) <= 256:
                raise IdentityError("IDN-031")
            h, repo = secret_hash(secret), self.idn.repo
            invite = repo.get_invite(h)
            refused = "unknown" if invite is None else (
                repo.invite_refused(invite) or ("ended" if invite.expires_at <= self.idn.now() else None)
                or repo.joining_refused(invite, person_id))
            if refused:
                raise IdentityError(REFUSED.get(refused, "IDN-031"), refused)
            if self.idn.repo.get_membership(person_id, invite.tenant_id) is not None:
                raise IdentityError("IDN-034")
            left = self.idn.repo.left_at(person_id, invite.tenant_id)
            if left is not None and left >= invite.created_at:
                raise IdentityError("IDN-031", "person_left_since")
            # Both founders: a new invite waits until the old roles are really gone. The invite is not used up by waiting.
            # The company's log says who waits, so that somebody can help: address and secret have matched by now.
            if self.idn.repo.get_session_high_water(person_id, invite.tenant_id):
                ctx.update(tenant=invite.tenant_id, detail=f"invite={h[:12]}")
                if resolve_roles(self.idn.roles, invite.tenant_id, person_id):
                    raise IdentityError("IDN-093")
                ctx.clear()
            # Nobody tells identity when a right is lost in the role store, so it is asked here. A no ends the invite for
            # good. If that cannot be read it is IDN-012, and the invite stays as it is.
            if not has_invite_permission(resolve_permissions(self.idn.roles, invite.tenant_id, invite.created_by)):
                repo.note_right_lost(h, self.idn.now())
                raise IdentityError("IDN-031", "sender_may_not_invite")
            version = self.idn.next_session_version(person_id, invite.tenant_id)
            now = self.idn.now()
            membership = Membership(person_id, invite.tenant_id, invited_by=invite.created_by,
                                    created_at=now, session_version=version, invites_from_session=version)
            # one write (SEC-026): the invite, the person and the company are asked again, the invite is used, and the
            # membership stored only if there is none, its version is above the high-water mark, and the person has not
            # left since the invite. The two questions to the role store are asked right before it, not in it.
            refused = self.idn.repo.accept_invite(h, now, membership)
            if refused:
                raise IdentityError(REFUSED.get(refused, "IDN-031"), refused)
            self.idn.audit.record(at=now, action="membership.create", decision="allow",
                                  code="OK", realm=Realm.CUSTOMER.value, subject=person_id,
                                  tenant=invite.tenant_id)
            return membership
