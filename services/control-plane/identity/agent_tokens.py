"""Agent run tokens (PLT-034, Q-150, ALP-001 to ALP-004; Proposed ADR-0120).

A signed, short-lived token for one agent run in one tenant: agent id, grant id
and version, run id, on-behalf-of person, optional thread and the grant's
data-class ceiling. No roles or permissions (the gateway resolves them on every
call). Its header `typ` and claim set differ from access tokens, so an access
token is never accepted here and a run token never passes `tokens.decode`.

Verify takes the raw token string and re-reads the grant, the tenant and the
on-behalf-of membership every time; any lookup error refuses (fail closed).
`issue_run_token` mints only for the agent runtime's verified service workload
(Q-853): the caller's raw staff service token is verified on every mint and its
account must be the configured runtime account (none configured: no one mints). It
mints only for a run that account started and that is still running (`run_registry`).
Nothing routes to it yet: the durable store is in `agent_store.py` and `agent_pg.py`, the gateway
consumer is later work (ADR-0120), so no agent write tool is unblocked by this module."""

import secrets
from dataclasses import dataclass
from typing import Optional, Protocol

from .errors import IdentityError
from .models import (OPEN_TENANT, Membership, MembershipStatus, Person, PrincipalKind,
                     Realm, TenantState, TenantStatus)
from .run_registry import check_open, claim, read_running
from .service import IdentityService
from .signing import FORBIDDEN_ALGS, Signer, check_signer
from .tokens import MAX_TOKEN_LEN, _b64d, _b64e, _dump, _is_int, _is_str, _json

RUN_TOKEN_TYPE = "agent_run"
RUN_MIN_TTL, RUN_MAX_TTL = 60, 300  # fail-closed default; founder question Q-852
DATA_CLASSES = ("C0", "C1", "C2", "C3")  # C4 is never readable by an agent (ALP-016)
RUN_CLAIM_KEYS = frozenset({"iss", "aud", "tid", "kind", "agt", "gid", "gver", "rid",
                            "obo", "osv", "thid", "dcl", "iat", "nbf", "exp", "jti"})


@dataclass(frozen=True)
class AgentRunConfig:
    issuer: str
    audience: str  # run tokens use "<audience>/tenant/<tenant_id>"
    signer: Signer
    ttl: int = RUN_MAX_TTL
    # the agent runtime's service account, set by deployment config only; "" means
    # no account may mint (Q-853, fail closed)
    runtime_staff_id: str = ""

    def __post_init__(self):
        check_signer(self.signer)
        if (not _is_str(self.issuer) or not _is_str(self.audience) or not _is_int(self.ttl)
                or not RUN_MIN_TTL <= self.ttl <= RUN_MAX_TTL
                or not isinstance(self.runtime_staff_id, str)):
            raise IdentityError("IDN-051")

    def audience_for(self, tenant_id: str) -> str:
        return f"{self.audience}/tenant/{tenant_id}"


@dataclass(frozen=True)
class AgentGrant:
    """The grant record as the grant store holds it (agent-least-privilege 2.2)."""
    tenant_id: str
    agent_id: str
    grant_id: str
    version: int
    active: bool
    max_data_class: str
    owner_id: str
    expires_at: int  # Unix seconds; every grant has one (agent-least-privilege section 7)
    # role, tools, scope, caps and the other fields of section 4.2, as canonical JSON. Identity keeps it with the version and
    # does not read it: OPR-007 fills it, OPR-004 enforces it
    terms: str = "{}"

    def __post_init__(self):
        if (not all(_is_str(v) for v in (self.tenant_id, self.agent_id, self.grant_id, self.owner_id))
                or not _is_int(self.expires_at) or not _is_str(self.terms)
                or not _is_int(self.version) or self.version < 1
                or not isinstance(self.active, bool)
                or self.max_data_class not in DATA_CLASSES):
            raise IdentityError("IDN-051")


class AgentGrantPort(Protocol):
    """Store duty (ALP-022): every state change of a grant raises its version (a
    version is never reused, including after off then on), and `active` is False
    for a paused, suspended, expired (trusted clock), revoked or killed grant."""

    def get_grant(self, tenant_id: str, grant_id: str) -> Optional[AgentGrant]: ...


class InMemoryAgentGrants:
    """Reference port for tests. Not durable: no route may use it (Q-151)."""

    def __init__(self):
        self._grants = {}

    def put(self, grant: AgentGrant) -> None:
        self._grants[(grant.tenant_id, grant.grant_id)] = grant

    def get_grant(self, tenant_id, grant_id):
        return self._grants.get((tenant_id, grant_id))


@dataclass(frozen=True)
class AgentRunClaims:
    """Result of `verify_run_token`: identity only. It grants nothing: the gateway
    still intersects the grant with the on-behalf-of person's current permissions
    and scope on every call (ALP-006). Holding one proves nothing later; no
    consumer API takes this object, only the raw token, verified on every use."""
    tenant: str
    agent_id: str
    grant_id: str
    grant_version: int
    run_id: str
    on_behalf_of: str
    on_behalf_of_session_version: int
    thread_id: Optional[str]
    max_data_class: str
    issued_at: int
    expires_at: int
    token_id: str


def _current_grant(grants, tenant, agent_id, grant_id, version, now: int) -> AgentGrant:
    """Read now, never kept (Q-854). Refused from the second it expires."""
    try:
        grant = grants.get_grant(tenant, grant_id)
    except Exception:
        raise IdentityError("IDN-078", "grant_lookup") from None
    if (type(grant) is not AgentGrant or grant.active is not True
            or grant.tenant_id != tenant or grant.grant_id != grant_id
            or grant.agent_id != agent_id or not _is_int(grant.version)
            or grant.version != version or not _is_int(grant.expires_at)):
        raise IdentityError("IDN-077")
    if now >= grant.expires_at:
        raise IdentityError("IDN-077", "grant_expired")
    return grant


def _check_principal(repo, tenant, person_id, session_version) -> None:
    """The on-behalf-of person must be an active member of an open tenant, read now.
    Rows are checked as strictly as the grant: exact record types, the ids asked
    for, enum members by identity and `active is True`; any other shape is IDN-078."""
    try:
        state = repo.get_tenant(tenant)
        person = repo.get_person(person_id)
        member = repo.get_membership(person_id, tenant)
    except Exception:
        raise IdentityError("IDN-078", "principal_lookup") from None
    if state is None:
        raise IdentityError("IDN-011")
    if (type(state) is not TenantState or state.tenant_id != tenant
            or type(state.status) is not TenantStatus):
        raise IdentityError("IDN-078", "tenant_row")
    if state.status not in OPEN_TENANT:
        raise IdentityError("IDN-011")
    if person is None:
        raise IdentityError("IDN-010")
    if (type(person) is not Person or person.person_id != person_id
            or type(person.active) is not bool):
        raise IdentityError("IDN-078", "person_row")
    if person.active is not True:
        raise IdentityError("IDN-010")
    if member is None:
        raise IdentityError("IDN-009")
    if (type(member) is not Membership or member.person_id != person_id
            or member.tenant_id != tenant or type(member.status) is not MembershipStatus):
        raise IdentityError("IDN-078", "membership_row")
    if member.status is not MembershipStatus.ACTIVE:
        raise IdentityError("IDN-009")
    if not _is_int(member.session_version):
        raise IdentityError("IDN-078", "membership_row")
    if member.session_version != session_version:  # sessions revoked since the token
        raise IdentityError("IDN-009")


def _header(cfg: AgentRunConfig) -> dict:
    return {"alg": cfg.signer.alg, "kid": cfg.signer.key_id, "typ": RUN_TOKEN_TYPE}


def issue_run_token(identity, cfg: AgentRunConfig, grants, runs, *, caller_token,
                    tenant: str, agent_id: str, grant_id: str, grant_version: int,
                    run_id: str, on_behalf_of: str, obo_session_version: int,
                    thread_id: Optional[str]) -> tuple:
    """The only mint entry point (Q-853). `caller_token` is the raw staff service
    token of the caller, verified now: it must be a live `service` token whose
    account is `cfg.runtime_staff_id`. A human, another service or no configured
    runtime account is IDN-070. The caller is checked before any run, grant or person
    is read, and the clock is the identity service's. Every decision is audited.
    `runs` is the run registry port: the run is read before anything else about it and
    claimed as the last step, so a run that ended meanwhile gets no token (IDN-079).
    `identity` is the IdentityService; its repository is the one checked."""
    if not isinstance(identity, IdentityService) or not isinstance(cfg, AgentRunConfig):
        raise IdentityError("IDN-051")
    def _d(v):  # audit detail shows only ids, never a token; a bad type shows as "-"
        return v if _is_str(v) and v else "-"
    now = identity.now()
    exp = now + cfg.ttl
    detail = (f"agent={_d(agent_id)} run={_d(run_id)} grant={_d(grant_id)} "
              f"gver={grant_version if _is_int(grant_version) else '-'} "
              f"obo={_d(on_behalf_of)} thread={_d(thread_id)} exp={exp}")
    with identity.decision("agent_run.issue", Realm.STAFF, None, None, detail) as ctx:
        caller = identity.verify_service_token(caller_token)
        ctx["subject"] = caller.subject
        if (caller.kind is not PrincipalKind.SERVICE or not cfg.runtime_staff_id
                or caller.subject != cfg.runtime_staff_id):
            raise IdentityError("IDN-070", "not_agent_runtime")
        if _is_str(tenant):
            ctx["tenant"] = tenant  # only the runtime's ids go into a company's log
        version = read_running(runs, identity.now, now, tenant, run_id,
                               runtime_id=caller.subject, agent_id=agent_id, grant_id=grant_id,
                               grant_version=grant_version, on_behalf_of=on_behalf_of,
                               thread_id=thread_id, obo_session_version=obo_session_version)
        minted = _sign_run_token(cfg, grants, identity.repo, tenant=tenant, agent_id=agent_id,
                                 grant_id=grant_id, grant_version=grant_version, run_id=run_id,
                                 on_behalf_of=on_behalf_of,
                                 obo_session_version=obo_session_version,
                                 thread_id=thread_id, now=now)
        claim(runs, identity.now, now, tenant, run_id, version)
        return minted


def _sign_run_token(cfg: AgentRunConfig, grants, repo, *, tenant: str, agent_id: str,
                    grant_id: str, grant_version: int, run_id: str, on_behalf_of: str,
                    obo_session_version: int, thread_id: Optional[str], now: int) -> tuple:
    """Internal: no caller or run check. Only `issue_run_token` may call it. Return
    (token, expires_at). The grant version and the on-behalf-of
    membership's session version must both be the current ones; for a chat run the
    caller passes the session version of the human session that started the run,
    so a run whose starter's sessions were revoked cannot re-mint (Q-853)."""
    if (not isinstance(cfg, AgentRunConfig) or not _is_int(now) or not _is_int(grant_version)
            or not _is_int(obo_session_version) or obo_session_version < 1):
        raise IdentityError("IDN-051")
    if (not all(_is_str(v) for v in (tenant, agent_id, grant_id, run_id, on_behalf_of))
            or not (thread_id is None or _is_str(thread_id))):
        raise IdentityError("IDN-051")
    grant = _current_grant(grants, tenant, agent_id, grant_id, grant_version, now)
    _check_principal(repo, tenant, on_behalf_of, obo_session_version)
    exp = now + cfg.ttl
    claims = {"iss": cfg.issuer, "aud": cfg.audience_for(tenant), "tid": tenant,
              "kind": PrincipalKind.AGENT.value, "agt": agent_id, "gid": grant_id,
              "gver": grant_version, "rid": run_id, "obo": on_behalf_of,
              "osv": obo_session_version, "thid": thread_id,
              "dcl": grant.max_data_class, "iat": now, "nbf": now, "exp": exp,
              "jti": secrets.token_urlsafe(16)}
    signing_input = _b64e(_dump(_header(cfg))) + "." + _b64e(_dump(claims))
    sig = cfg.signer.sign(signing_input.encode("ascii"))
    return signing_input + "." + _b64e(sig), exp


def verify_run_token(token, cfg: AgentRunConfig, grants, runs, repo, *, now: int,
                     tenant: str) -> AgentRunClaims:
    """Header match, then signature, then claims, tenant, time, then the live grant,
    on-behalf-of and run checks: the token of a run that has ended is refused at
    once. Nothing in the payload is read before the signature."""
    if not isinstance(cfg, AgentRunConfig) or not _is_int(now) or not _is_str(tenant):
        raise IdentityError("IDN-051")
    if not isinstance(token, str) or not 0 < len(token) <= MAX_TOKEN_LEN:
        raise IdentityError("IDN-001")
    parts = token.split(".")
    if len(parts) != 3:
        raise IdentityError("IDN-001")
    header = _json(_b64d(parts[0]))
    alg = header.get("alg")
    if not isinstance(alg, str) or alg in FORBIDDEN_ALGS or header != _header(cfg):
        raise IdentityError("IDN-002")
    sig = _b64d(parts[2])
    try:
        good = bool(sig) and cfg.signer.verify((parts[0] + "." + parts[1]).encode("ascii"), sig)
    except Exception:
        good = False
    if good is not True:
        raise IdentityError("IDN-003")
    c = _json(_b64d(parts[1]))
    if set(c) != RUN_CLAIM_KEYS:
        raise IdentityError("IDN-008")
    if not (all(_is_str(c[k]) for k in ("iss", "aud", "tid", "kind", "agt", "gid", "rid",
                                         "obo", "jti"))
            and all(_is_int(c[k]) for k in ("gver", "osv", "iat", "nbf", "exp"))
            and (c["thid"] is None or _is_str(c["thid"])) and c["dcl"] in DATA_CLASSES):
        raise IdentityError("IDN-008")
    if c["kind"] != PrincipalKind.AGENT.value:
        raise IdentityError("IDN-070")
    if c["iss"] != cfg.issuer:
        raise IdentityError("IDN-006")
    if c["tid"] != tenant:
        raise IdentityError("IDN-007")
    if c["aud"] != cfg.audience_for(tenant):
        raise IdentityError("IDN-006")
    if c["nbf"] > now or c["iat"] > now:
        raise IdentityError("IDN-005")
    if c["exp"] <= now:
        raise IdentityError("IDN-004")
    if c["exp"] - c["iat"] > RUN_MAX_TTL:
        raise IdentityError("IDN-008")
    grant = _current_grant(grants, tenant, c["agt"], c["gid"], c["gver"], now)
    if grant.max_data_class != c["dcl"]:
        raise IdentityError("IDN-077")
    _check_principal(repo, tenant, c["obo"], c["osv"])
    check_open(runs, tenant, c["rid"], agent_id=c["agt"], grant_id=c["gid"], grant_version=c["gver"],
               on_behalf_of=c["obo"], thread_id=c["thid"], obo_session_version=c["osv"])
    return AgentRunClaims(c["tid"], c["agt"], c["gid"], c["gver"], c["rid"], c["obo"],
                          c["osv"], c["thid"], c["dcl"], c["iat"], c["exp"], c["jti"])
