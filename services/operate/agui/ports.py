"""Interfaces the endpoint depends on. Real implementations are the identity service, the Tool API gateway
and the agent runtime; tests inject fakes. Nothing here can approve anything (ADR-0044 item 2)."""
from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field
from typing import Iterable, Optional, Protocol


def new_audit_id() -> str:
    """The audit id of one run (contracts/model-call.md section 1 rule 2): made here, never taken from a client. It has
    the shape of the platform's other audit ids."""
    return "aud_" + uuid.uuid4().hex


def client_ref(value: str) -> str:
    """The name that audit events use for an id a client chose. Its form is ours (a fixed prefix, a colon and 48 hex
    characters, 55 in all), so nothing a client chooses decides whether an event can be stored, and no text of a client
    stands in a log that is never rewritten. The same id always gives the same name, so a known id finds its lines."""
    return "client:" + hashlib.sha256(value.encode("utf-8")).hexdigest()[:48]


@dataclass(frozen=True)
class Principal:
    """The verified caller. Tenant and roles come from the identity service, never from the request."""
    tenant_id: str
    subject: str
    role_ids: tuple = ()
    session_id: str = ""
    token_id: str = ""  # the verified token's id; a model call for a user is refused without it (Q-905)
    kind: str = ""  # who acts, from the verified claims (identity `PrincipalKind`): only `human` is a user (Q-672(a))


@dataclass(frozen=True)
class Approval:
    """A pending approval that the Tool API already created (display only)."""
    id: str
    summary: str = ""
    status: str = "pending"


@dataclass(frozen=True)
class RuntimeUsage:
    """Yielded by the runtime; becomes a `meter.ai_usage` event, never a wire event."""
    model_id: str
    tier: str
    input_tokens: int
    output_tokens: int
    cached_tokens: int = 0
    cost_micro_usd: int = 0


@dataclass(frozen=True)
class RuntimeContext:
    """All the runtime gets. There is no client state, no client tools and no client roles in here. `run_id` is the
    stream's name for the run and an AG-UI client chooses it; `correlation_id` is the server's audit id of the run.
    `audit_run_id` is the run's name in audit events: `client_ref` of a client's id, or empty when the server made it."""
    principal: Principal
    thread_id: str
    run_id: str
    user_text: str
    server_state: dict = field(default_factory=dict)
    locale: str = "en"
    run_approvals: list = field(default_factory=list)  # approval ids this run created (runtime appends; M7)
    correlation_id: str = field(default_factory=new_audit_id)
    audit_run_id: str = ""


class TokenVerifier(Protocol):
    def verify(self, token: str, tenant_id: str) -> Principal:
        """Raise on any failure. Wraps IdentityService.verify_customer_token and caller_roles."""


class AgentRuntime(Protocol):
    model_id: str
    prompt_version: str

    def run(self, ctx: RuntimeContext) -> Iterable:
        """Yield AG-UI event dicts and RuntimeUsage items. Real model calls live behind this (OPR-001)."""


class ApprovalReader(Protocol):
    """Read-only view of Tool API approvals (`approval.list_mine`). Deciding is the approval endpoint's job."""

    def pending(self, principal: Principal) -> Iterable[Approval]: ...

    def get(self, principal: Principal, approval_id: str) -> Optional[Approval]: ...


class RolesUnread(Exception):
    """The identity service said yes to a repeated check, and then the roles could not be read. Nobody gets in on it;
    the yes still belongs into the number, since the identity service records nothing for it by itself."""


class IdentityAdapter:
    """TokenVerifier over `IdentityService` (services/control-plane/identity)."""

    def __init__(self, identity):
        self._identity = identity

    def verify(self, token: str, tenant_id: str) -> Principal:
        return self._principal(self._identity.verify_customer_token(token, tenant_id), tenant_id)

    def verify_again(self, token: str, tenant_id: str) -> Principal:
        """The same check for an open stream. A yes is not recorded one by one: it goes into `record_count`."""
        claims = self._identity.verify_customer_token(token, tenant_id, repeated=True)
        try:
            return self._principal(claims, tenant_id)
        except Exception as exc:
            raise RolesUnread from exc

    def record_count(self, principal: Principal, screens: Iterable[str], minute: int, count: int) -> None:
        """Each check covers every screen of the stream, so the whole number stands under each of them."""
        for screen in screens:
            self._identity.record_repeated(principal.tenant_id, principal.subject, screen=screen, minute=minute,
                                           count=count)

    def _principal(self, claims, tenant_id: str) -> Principal:
        if claims.tenant != tenant_id:
            raise PermissionError("tenant mismatch")
        # a role's `name` is the Blueprint role id. The role store of ADR-0087 (SEC-024, not built yet) will check it
        # against the applied revision; until then an unknown name matches no role and opens nothing
        roles = tuple(getattr(r, "name", None) for r in self._identity.caller_roles(claims, tenant_id))
        if not all(isinstance(r, str) and r for r in roles):
            raise PermissionError("role without a name")
        return Principal(tenant_id=claims.tenant, subject=claims.subject, role_ids=roles,
                         session_id=claims.session_id, token_id=claims.token_id, kind=claims.kind.value)
