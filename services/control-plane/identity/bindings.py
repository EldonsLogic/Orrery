"""What the step-up tickets of ADR-0118 are bound to (SEC-026, ADR-0047 F2).

The client passes action, target and digest to `MfaService.step_up_for(claims, code, action, target, digest)`; the
service computes them again from the call and its own rows. A digest is the lowercase hex SHA-256 over the UTF-8 bytes
of one compact JSON array (separators `,` and `:`, raw UTF-8; numbers are integers, `suspend` is true or false)."""
import hashlib
import json

SESSION_REVOKE = "session.revoke"  # target of these three: the person id
MEMBER_SUSPEND = "membership.suspend"
MEMBER_REMOVE = "membership.remove"
STAFF_SESSION_REVOKE = "staff.session.revoke"  # target: the staff id
ROLE_GRANT = "role.grant"  # target of these two: the person id
ROLE_REMOVE = "role.remove"
STAFF_ROLE_REMOVE = "staff.role.remove"  # target: the staff id
TENANT_REQUEST = "tenant.suspension.request"  # target: the tenant id
TENANT_APPROVE = "tenant.suspension.approve"  # target: the change id


def digest(*shown) -> str:
    raw = json.dumps(shown, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def member_act_digest(action, tenant_id, person_id, reason="") -> str:
    """`["member.act/v1", action, tenant_id, person_id, reason]`; `reason` is `""` for suspend and remove."""
    return digest("member.act/v1", action, tenant_id, person_id, reason)


def staff_session_digest(staff_id) -> str:
    """`["staff.session.revoke/v1", staff_id]`."""
    return digest("staff.session.revoke/v1", staff_id)


def role_change_digest(action, tenant_id, person_id, role) -> str:
    """`["member.role/v1", action, tenant_id, person_id, name, scope_type, is_admin, [functions...]]`, the functions
    sorted. The scope is part of it: the same name for a branch and for the whole company are two roles."""
    return digest("member.role/v1", action, tenant_id, person_id, role.name, role.scope_type, role.is_admin,
                  sorted(role.functions))


def staff_role_digest(staff_id, role) -> str:
    """`["staff.role.remove/v1", staff_id, role]`."""
    return digest("staff.role.remove/v1", staff_id, role)


def tenant_request_digest(tenant_id, suspend, reason="") -> str:
    """`["tenant.suspension.request/v2", tenant_id, suspend, reason]`; `suspend` false asks for the lift, with `""` as
    its reason. The reason has no space at either end."""
    return digest("tenant.suspension.request/v2", tenant_id, suspend, reason)


def tenant_change_digest(change) -> str:
    """`["tenant.suspension.approve/v2", change_id, tenant_id, suspend, seq, requested_by, requested_at,
    expires_at, requester_session, reason]`."""
    return digest("tenant.suspension.approve/v2", change.change_id, change.tenant_id, change.suspend, change.seq,
                  change.requested_by, change.requested_at, change.expires_at, change.requester_session,
                  change.reason)
