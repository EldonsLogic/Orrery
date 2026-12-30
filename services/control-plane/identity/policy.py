"""Roles come from the tenant, never from a request or a token (ADR-0007 items
2 and 9). The caller injects a RoleResolver; any unexpected result denies.
MFA policy (ADR-0007 item 6, SEC-005)."""

from dataclasses import dataclass
from typing import Protocol

from .errors import IdentityError

# Functions whose holders must use MFA. "owner" and "support" are added from
# SEC-005 ("MFA for owners, staff and support access"); ADR-0007 item 6 names
# isAdmin and finance/accounting (see Q-147). Platform staff always need MFA
# (staff realm); "support" covers a tenant role that handles support work.
MFA_FUNCTIONS = frozenset({"finance", "accounting", "owner", "support"})
OWNER_FUNCTION = "owner"
INVITE_PERMISSION = "member.invite"
COMPANY_SCOPE = "company"


@dataclass(frozen=True)
class RoleInfo:
    name: str
    is_admin: bool = False
    functions: frozenset = frozenset()
    # What the role holds for: the `scope.type` of the role in the applied Blueprint ("company", "branch", ...). None
    # means the store did not say; that never counts as the whole company (ADR-0159 item 2).
    scope_type: str | None = None


class RoleResolver(Protocol):
    def roles_for(self, tenant_id: str, person_id: str):
        """Return the person's roles in that tenant from the tenant's assignment store, each with its `scope_type`."""

    def role_definitions(self, tenant_id: str):
        """Return every role the tenant defines, as `roles_for` would: what a role to be given is compared with."""

    def permissions_for(self, tenant_id: str, person_id: str):
        """Return the person's permissions in that tenant (a frozenset of str)."""


def well_formed(role) -> bool:
    """A `RoleInfo` whose fields have their types, so no rule about owners, admins or scopes reads it wrongly."""
    return (isinstance(role, RoleInfo) and isinstance(role.is_admin, bool) and isinstance(role.functions, frozenset)
            and (role.scope_type is None or isinstance(role.scope_type, str)))


def resolve_roles(resolver, tenant_id: str, person_id: str) -> tuple:
    """Fail closed: an exception, None, a non-sequence or any non-RoleInfo item
    is IDN-012. An empty tuple is a valid answer (member with no roles)."""
    return _read_roles(lambda: resolver.roles_for(tenant_id, person_id))


def defined_roles(resolver, tenant_id: str) -> tuple:
    """The tenant's own role definitions, read like `resolve_roles`; a store that cannot say them is IDN-012."""
    return _read_roles(lambda: resolver.role_definitions(tenant_id))


def _read_roles(ask) -> tuple:
    try:
        result = ask()
    except Exception:
        raise IdentityError("IDN-012") from None
    if not isinstance(result, (tuple, list)):
        raise IdentityError("IDN-012")
    roles = tuple(result)
    if not all(well_formed(role) for role in roles):
        raise IdentityError("IDN-012")
    return roles


def role_requires_mfa(role: RoleInfo) -> bool:
    return role.is_admin or bool(role.functions & MFA_FUNCTIONS)


def mfa_required(roles: tuple, *, tenant_mfa_for_all: bool, membership_flag: bool) -> bool:
    return tenant_mfa_for_all or membership_flag or any(role_requires_mfa(r) for r in roles)


def is_owner(roles: tuple) -> bool:
    return any(OWNER_FUNCTION in r.functions for r in roles)


def is_owner_or_admin(roles: tuple) -> bool:
    return any(r.is_admin or OWNER_FUNCTION in r.functions for r in roles)


def is_company_owner(roles: tuple) -> bool:
    """An owner through a role that holds for the whole company; the same rule as `is_company_owner_or_admin`."""
    return is_owner(tuple(r for r in roles if r.scope_type == COMPANY_SCOPE))


def is_company_owner_or_admin(roles: tuple) -> bool:
    """An owner or admin through a role that holds for the whole company. Fail closed: a narrower scope, or one the
    store did not state, does not count."""
    return is_owner_or_admin(tuple(r for r in roles if r.scope_type == COMPANY_SCOPE))


def resolve_permissions(resolver, tenant_id: str, person_id: str) -> frozenset:
    """Fail closed like resolve_roles: anything but a frozenset of non-empty str is IDN-012."""
    try:
        result = resolver.permissions_for(tenant_id, person_id)
    except Exception:
        raise IdentityError("IDN-012") from None
    if not isinstance(result, frozenset) or not all(isinstance(p, str) and p for p in result):
        raise IdentityError("IDN-012")
    return result


def has_invite_permission(permissions) -> bool:
    """`permissions` come from resolve_permissions for the caller, never request input."""
    return isinstance(permissions, frozenset) and INVITE_PERMISSION in permissions
