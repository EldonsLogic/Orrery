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
    """How identity reads the tenant's role store. Whoever builds the part that WRITES roles (SEC-024) calls
    `check_role_change_people` inside that write, on the roles read there: identity's `check_role_grant` and
    `check_role_removal` see only the person who starts (ADR-0194 point 9)."""

    def roles_for(self, tenant_id: str, person_id: str):
        """Return the person's roles in that tenant from the tenant's assignment store, each with its `scope_type`. For
        somebody who is no member any more: every role that is still stored for them, also one that is held back or waits
        to be taken away, because a new invite waits for that (IDN-093)."""

    def role_definitions(self, tenant_id: str):
        """Return every role the tenant defines, as `roles_for` would: what a role to be given is compared with."""

    def permissions_for(self, tenant_id: str, person_id: str):
        """Return what the person may do in that tenant: a frozenset of (permission, `scope_type` of the role that gives
        it), so that a permission from a role for one branch is not read as one for the whole company."""


def well_formed(role) -> bool:
    """A `RoleInfo` whose fields have their types, so no rule about owners, admins or scopes reads it wrongly."""
    return (isinstance(role, RoleInfo) and isinstance(role.is_admin, bool) and isinstance(role.functions, frozenset)
            and (role.scope_type is None or isinstance(role.scope_type, str)))


def fit_to_change(role) -> bool:
    """`well_formed`, with a name and with functions that are all text: asked of the roles that a change of a role is
    about. Ending sessions, a suspension and a removal do not ask it, so a badly stored role keeps nobody in."""
    return (well_formed(role) and isinstance(role.name, str) and role.name != ""
            and all(isinstance(f, str) for f in role.functions))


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


def has_admin_rights(role: RoleInfo) -> bool:
    """`is_admin` or an owner role, of any scope, also in a role that the company made itself. It is given or taken only
    with an owner of the whole company as one of the two people (ADR-0194 point 9)."""
    return is_owner_or_admin((role,))


def forms_of(resolver, tenant_id: str, role: RoleInfo, target: tuple) -> tuple:
    """This role as the company defines it now and as `target`, the roles of the member, still has it. The two differ once
    a new version of the Blueprint changed it; what one of them says about admin rights or an owner counts. IDN-012 if a
    role in either list is not `fit_to_change`: it could be this one; and if one of the forms states no scope."""
    stored = (*defined_roles(resolver, tenant_id), *target)
    if not all(map(fit_to_change, stored)):
        raise IdentityError("IDN-012")
    forms = tuple(r for r in stored if r.name == role.name)
    if not all(r.scope_type for r in forms):
        raise IdentityError("IDN-012", "role_scope_missing")
    return forms


def check_role_change_people(resolver, tenant_id, starter_id, approver_id, person_id, role, can_sign_in) -> None:
    """The two people of a role change, for the role store: asked in its write, for giving and for taking (ADR-0194
    points 1, 2, 8 and 9; ADR-0087 section 3 steps 1 and 2). `resolver` reads that same transaction, `role` is the
    definition found there, not the one that was approved, and `can_sign_in(person_id)` says whether that account and
    membership are active now. Raises unless both are owners or admins of the whole company, two people, neither of them
    the one whose role it is, an owner started what is about an owner, and one of them is an owner if the role has admin
    rights. Anything that cannot be read is IDN-012. One call for each role of a request. `roles_for` gives for the
    member whose role it is what is stored, also while it is held back: the effective set (step 2) would hide that they
    are an owner. Not asked here: that both are people and not agents, their fresh
    codes over this payload, which also show the second factor, and the hour it is valid (step 1). The store takes the
    lock of step 0 first; `can_sign_in` asks another database, so a pause after its answer does not stop the write."""
    people = (starter_id, approver_id)
    if not all(isinstance(p, str) and p for p in (*people, person_id)) or not well_formed(role):
        raise IdentityError("IDN-012")
    if person_id in people:
        raise IdentityError("IDN-090")
    if starter_id == approver_id:
        raise IdentityError("IDN-092")
    starter, approver, target = (resolve_roles(resolver, tenant_id, p) for p in (*people, person_id))
    same_name = forms_of(resolver, tenant_id, role, target)
    if role not in same_name or not all(r.scope_type for r in (role, *target)):
        raise IdentityError("IDN-012")
    if not (is_company_owner_or_admin(starter) and is_company_owner_or_admin(approver)):
        raise IdentityError("IDN-080")
    if is_owner((*target, *same_name)) and not is_company_owner(starter):
        raise IdentityError("IDN-081")
    if any(map(has_admin_rights, same_name)) and not (is_company_owner(starter) or is_company_owner(approver)):
        raise IdentityError("IDN-091")
    try:
        active = all(can_sign_in(p) is True for p in people)
    except Exception:
        raise IdentityError("IDN-012") from None
    if not active:
        raise IdentityError("IDN-009")


def resolve_permissions(resolver, tenant_id: str, person_id: str) -> frozenset:
    """Fail closed like resolve_roles: anything but a frozenset of (non-empty str, str or None) is IDN-012."""
    try:
        result = resolver.permissions_for(tenant_id, person_id)
    except Exception:
        raise IdentityError("IDN-012") from None
    if not isinstance(result, frozenset) or not all(
            isinstance(p, tuple) and len(p) == 2 and isinstance(p[0], str) and p[0]
            and (p[1] is None or isinstance(p[1], str)) for p in result):
        raise IdentityError("IDN-012")
    return result


def has_invite_permission(permissions) -> bool:
    """Through a role for the whole company (Eldon, 2026-12-29, ADR-0118). `permissions` come from resolve_permissions
    for the caller, never request input."""
    return isinstance(permissions, frozenset) and (INVITE_PERMISSION, COMPANY_SCOPE) in permissions
