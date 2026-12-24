"""The `People` port on the platform's identity service (OPR-015, design section 5). Nothing here takes a tenant, a user
or a role from a request: a session is the identity service's own verified claims object, checked again on every use."""
from __future__ import annotations

from .errors import PersonRefused
from .models import Person

_NOT_A_MEMBER = frozenset({"IDN-009", "IDN-010", "IDN-011"})  # no active membership, person disabled, company closed


def _names(roles) -> frozenset[str]:
    names = frozenset(r.name for r in roles)
    if not all(type(name) is str and name for name in names):
        raise ValueError("roles")
    return names


class IdentityPeople:
    def __init__(self, identity) -> None:  # control-plane `identity.IdentityService`
        self._identity = identity

    def member(self, tenant_id, user_id):
        try:
            version = self._identity.active_membership(user_id, tenant_id).session_version
        except Exception as e:
            if getattr(e, "code", None) in _NOT_A_MEMBER:
                return None
            raise  # the answer is not known: the caller refuses
        return Person(tenant_id, user_id, version, _names(self._identity.roles.roles_for(tenant_id, user_id)))

    def has_left(self, tenant_id, user_id):
        return self._identity.repo.get_membership(user_id, tenant_id) is None  # a paused membership keeps its row

    def signed_in(self, claims, *, fresh=False):
        try:
            roles = self._identity.caller_roles(claims, claims.tenant)  # live, an active member, the same version
            person = Person(claims.tenant, claims.subject, claims.session_version, _names(roles))
        except Exception:
            raise PersonRefused("signed_out") from None
        if fresh:
            try:
                self._identity.require_step_up(claims)
            except Exception:
                raise PersonRefused("confirm_identity") from None
        return person
