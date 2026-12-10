"""PLT-034 agent run tokens (ALP-001 to ALP-004, Q-150, Proposed ADR-0120).
Signed, tenant-bound, short-lived; carry agent, grant, version, run and
on-behalf-of; no roles. Every check fails closed."""

import base64
import json

import pytest

from conftest import T0
from identity import (IdentityError, InMemoryRepository, Membership, MembershipStatus,
                      Person, Realm, RealmConfig, TenantState, TenantStatus,
                      TestOnlyHmacSha256Signer)
from identity import tokens
from identity.agent_tokens import (AgentGrant, AgentRunConfig, InMemoryAgentGrants,
                                   issue_run_token, verify_run_token)

KEY = b"k" * 32
SIGNER = TestOnlyHmacSha256Signer(KEY, "kid-1")
CFG = AgentRunConfig(issuer="https://id.test", audience="https://agents.test", signer=SIGNER)
HUMAN_CFG = RealmConfig(Realm.CUSTOMER, "https://id.test", "https://app.test", SIGNER)


def _world():
    repo = InMemoryRepository()
    for t in ("t1", "t2"):
        repo.put_tenant(TenantState(t))
    repo.put_person(Person("p1", "Owner"))
    repo.put_membership(Membership("p1", "t1"))
    grants = InMemoryAgentGrants()
    grants.put(AgentGrant("t1", "agt_1", "gr_1", 3, True, "C2"))
    return repo, grants


def _mint(repo, grants, **over):
    args = dict(tenant="t1", agent_id="agt_1", grant_id="gr_1", grant_version=3,
                run_id="run_1", on_behalf_of="p1", thread_id="th_1", now=T0)
    args.update(over)
    return issue_run_token(CFG, grants, repo, **args)


def _code(fn):
    with pytest.raises(IdentityError) as e:
        fn()
    return e.value.code


def test_round_trip_carries_alp_002_claims_and_no_roles():
    repo, grants = _world()
    token, exp = _mint(repo, grants)
    c = verify_run_token(token, CFG, grants, repo, now=T0 + 10, tenant="t1")
    assert (c.tenant, c.agent_id, c.grant_id, c.grant_version, c.run_id,
            c.on_behalf_of, c.thread_id, c.max_data_class) == (
        "t1", "agt_1", "gr_1", 3, "run_1", "p1", "th_1", "C2")
    assert exp == T0 + CFG.ttl and c.expires_at == exp
    payload = json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))
    assert payload["kind"] == "agent" and not {"roles", "perms", "permissions"} & set(payload)


def test_thread_id_may_be_absent_for_scheduled_runs():
    repo, grants = _world()
    token, _ = _mint(repo, grants, thread_id=None)
    assert verify_run_token(token, CFG, grants, repo, now=T0, tenant="t1").thread_id is None


def test_human_and_agent_tokens_not_interchangeable_alp_004():
    repo, grants = _world()
    run, _ = _mint(repo, grants)
    assert _code(lambda: tokens.decode(run, HUMAN_CFG, now=T0, tenant="t1")) == "IDN-002"
    human, _ = tokens.encode(HUMAN_CFG, subject="p1", tenant="t1", session_version=1,
                             mfa_satisfied=False, auth_time=T0, now=T0,
                             kind=tokens.PrincipalKind.HUMAN, session_id="s1")
    assert _code(lambda: verify_run_token(human, CFG, grants, repo, now=T0,
                                          tenant="t1")) == "IDN-002"


def test_other_tenant_and_other_audience_refused_alp_003():
    repo, grants = _world()
    token, _ = _mint(repo, grants)
    assert _code(lambda: verify_run_token(token, CFG, grants, repo, now=T0,
                                          tenant="t2")) == "IDN-007"
    other = AgentRunConfig(issuer="https://id.test", audience="https://x.test", signer=SIGNER)
    assert _code(lambda: verify_run_token(token, other, grants, repo, now=T0,
                                          tenant="t1")) == "IDN-006"


def test_time_window_enforced():
    repo, grants = _world()
    token, exp = _mint(repo, grants)
    assert _code(lambda: verify_run_token(token, CFG, grants, repo, now=exp,
                                          tenant="t1")) == "IDN-004"
    assert _code(lambda: verify_run_token(token, CFG, grants, repo, now=T0 - 1,
                                          tenant="t1")) == "IDN-005"


@pytest.mark.parametrize("ttl", [0, 59, 301, True])
def test_ttl_bounds(ttl):
    assert _code(lambda: AgentRunConfig("https://id.test", "https://a.test", SIGNER,
                                        ttl=ttl)) == "IDN-051"


def _forge(token, mutate, header=None):
    h, p, _ = token.split(".")
    claims = json.loads(base64.urlsafe_b64decode(p + "=="))
    mutate(claims)
    hdr = header or json.loads(base64.urlsafe_b64decode(h + "=="))
    si = tokens._b64e(tokens._dump(hdr)) + "." + tokens._b64e(tokens._dump(claims))
    return si + "." + tokens._b64e(SIGNER.sign(si.encode("ascii")))


@pytest.mark.parametrize("mutate,code", [
    (lambda c: c.update(roles=["owner"]), "IDN-008"),
    (lambda c: c.pop("obo"), "IDN-008"),
    (lambda c: c.update(gver=True), "IDN-008"),
    (lambda c: c.update(gver="3"), "IDN-008"),
    (lambda c: c.update(kind="human"), "IDN-070"),
    (lambda c: c.update(exp=c["iat"] + 301), "IDN-008"),
    (lambda c: c.update(dcl="C4"), "IDN-008"),
    (lambda c: c.update(rid=""), "IDN-008"),
])
def test_signed_but_wrong_claims_refused(mutate, code):
    repo, grants = _world()
    token, _ = _mint(repo, grants)
    assert _code(lambda: verify_run_token(_forge(token, mutate), CFG, grants, repo,
                                          now=T0, tenant="t1")) == code


def test_alg_none_and_bad_signature_refused():
    repo, grants = _world()
    token, _ = _mint(repo, grants)
    none = _forge(token, lambda c: None, {"alg": "none", "kid": "kid-1", "typ": "agent_run"})
    assert _code(lambda: verify_run_token(none, CFG, grants, repo, now=T0,
                                          tenant="t1")) == "IDN-002"
    h, p, s = token.split(".")
    flipped = h + "." + p + "." + ("A" if s[0] != "A" else "B") + s[1:]
    assert _code(lambda: verify_run_token(flipped, CFG, grants, repo, now=T0,
                                          tenant="t1")) == "IDN-003"


@pytest.mark.parametrize("field", ["tenant", "agent_id", "grant_id", "run_id", "on_behalf_of"])
def test_mint_refuses_empty_fields(field):
    repo, grants = _world()
    assert _code(lambda: _mint(repo, grants, **{field: ""})) == "IDN-051"


@pytest.mark.parametrize("over,code", [
    (dict(grant_id="gr_x"), "IDN-077"),          # unknown grant
    (dict(agent_id="agt_2"), "IDN-077"),         # grant belongs to another agent
    (dict(grant_version=2), "IDN-077"),          # stale version
    (dict(grant_version=True), "IDN-051"),
    (dict(tenant="t2"), "IDN-077"),              # grant not in this tenant
])
def test_mint_refuses_grant_mismatch(over, code):
    repo, grants = _world()
    assert _code(lambda: _mint(repo, grants, **over)) == code


def test_mint_refuses_inactive_grant_closed_tenant_and_non_member():
    repo, grants = _world()
    grants.put(AgentGrant("t1", "agt_1", "gr_1", 4, False, "C2"))
    assert _code(lambda: _mint(repo, grants, grant_version=4)) == "IDN-077"
    repo, grants = _world()
    repo.put_tenant(TenantState("t1", TenantStatus.SUSPENDED))
    assert _code(lambda: _mint(repo, grants)) == "IDN-011"
    repo, grants = _world()
    repo.put_membership(Membership("p1", "t1", MembershipStatus.SUSPENDED))
    assert _code(lambda: _mint(repo, grants)) == "IDN-009"
    repo, grants = _world()
    assert _code(lambda: _mint(repo, grants, on_behalf_of="p_none")) == "IDN-010"
    repo.put_person(Person("p2", "Not a member"))
    assert _code(lambda: _mint(repo, grants, on_behalf_of="p2")) == "IDN-009"
    repo, grants = _world()
    repo.put_person(Person("p1", "Owner", active=False))
    assert _code(lambda: _mint(repo, grants)) == "IDN-010"


def test_grant_change_after_mint_invalidates_token_at_once():
    repo, grants = _world()
    token, _ = _mint(repo, grants)
    grants.put(AgentGrant("t1", "agt_1", "gr_1", 4, True, "C2"))
    assert _code(lambda: verify_run_token(token, CFG, grants, repo, now=T0,
                                          tenant="t1")) == "IDN-077"


def test_other_issuer_refused():
    repo, grants = _world()
    token, _ = _mint(repo, grants)
    other = AgentRunConfig(issuer="https://other.test", audience="https://agents.test",
                           signer=SIGNER)
    assert _code(lambda: verify_run_token(token, other, grants, repo, now=T0,
                                          tenant="t1")) == "IDN-006"


@pytest.mark.parametrize("change,code", [
    (lambda r, g: g.put(AgentGrant("t1", "agt_1", "gr_1", 3, True, "C3")), "IDN-077"),
    (lambda r, g: g.put(AgentGrant("t1", "agt_1", "gr_1", 3, False, "C2")), "IDN-077"),
    (lambda r, g: r.put_tenant(TenantState("t1", TenantStatus.SUSPENDED)), "IDN-011"),
    (lambda r, g: r.put_person(Person("p1", "Owner", active=False)), "IDN-010"),
    (lambda r, g: r.put_membership(Membership("p1", "t1", MembershipStatus.SUSPENDED)),
     "IDN-009"),
])
def test_change_after_mint_refused_at_verify(change, code):
    repo, grants = _world()
    token, _ = _mint(repo, grants)
    change(repo, grants)
    assert _code(lambda: verify_run_token(token, CFG, grants, repo, now=T0,
                                          tenant="t1")) == code


def test_on_behalf_of_removed_mid_run_refused_at_verify():
    repo, grants = _world()
    token, _ = _mint(repo, grants)
    repo.delete_membership("p1", "t1")
    assert _code(lambda: verify_run_token(token, CFG, grants, repo, now=T0,
                                          tenant="t1")) == "IDN-009"


class _Broken:
    def get_grant(self, tenant_id, grant_id):
        raise RuntimeError("store down")


class _WrongType:
    def get_grant(self, tenant_id, grant_id):
        return {"tenant_id": tenant_id, "grant_id": grant_id, "version": 3}


@pytest.mark.parametrize("port,code", [(_Broken(), "IDN-078"), (_WrongType(), "IDN-077")])
def test_grant_store_failure_fails_closed(port, code):
    repo, grants = _world()
    assert _code(lambda: _mint(repo, port)) == code
    token, _ = _mint(repo, grants)
    assert _code(lambda: verify_run_token(token, CFG, port, repo, now=T0,
                                          tenant="t1")) == code


def test_repository_failure_fails_closed():
    repo, grants = _world()
    token, _ = _mint(repo, grants)

    def boom(*_):
        raise RuntimeError("db down")

    repo.get_membership = boom
    assert _code(lambda: verify_run_token(token, CFG, grants, repo, now=T0,
                                          tenant="t1")) == "IDN-078"


def test_human_access_tokens_still_refuse_agent_kind():
    """The access-token path is unchanged: kind=agent stays refused there (Q-150)."""
    assert _code(lambda: tokens.encode(HUMAN_CFG, subject="p1", tenant="t1",
                                       session_version=1, mfa_satisfied=False,
                                       auth_time=T0, now=T0,
                                       kind=tokens.PrincipalKind.AGENT,
                                       session_id="s1")) == "IDN-070"


def test_grant_record_validates_itself():
    for bad in [("", "a", "g", 1, True, "C0"), ("t", "a", "g", 0, True, "C0"),
                ("t", "a", "g", 1, True, "C4"), ("t", "a", "g", 1, "yes", "C0")]:
        assert _code(lambda: AgentGrant(*bad)) == "IDN-051"


class _Odd:
    """Wraps a repository and replaces one read with an odd answer."""

    def __init__(self, repo, name, answer):
        self._repo, self._name, self._answer = repo, name, answer

    def __getattr__(self, attr):
        if attr == self._name:
            return lambda *args: self._answer(*args)
        return getattr(self._repo, attr)


def _boom(*_):
    raise RuntimeError("db down")


@pytest.mark.parametrize("name,answer", [
    ("get_tenant", _boom),
    ("get_person", _boom),
    ("get_membership", _boom),
    ("get_person", lambda pid: Person(pid, "Owner", active="yes")),
    ("get_person", lambda pid: Person(pid, "Owner", active=1)),
    ("get_person", lambda pid: Person("p_other", "Other")),
    ("get_person", lambda pid: {"person_id": pid, "active": True}),
    ("get_tenant", lambda tid: TenantState("t2")),
    ("get_tenant", lambda tid: TenantState(tid, "active")),
    ("get_tenant", lambda tid: {"tenant_id": tid, "status": "active"}),
    ("get_membership", lambda pid, tid: Membership("p_other", tid)),
    ("get_membership", lambda pid, tid: Membership(pid, "t2")),
    ("get_membership", lambda pid, tid: Membership(pid, tid, "active")),
    ("get_membership", lambda pid, tid: object()),
])
def test_on_behalf_of_read_strict_and_typed(name, answer):
    """Finding 1 (#664 review): odd rows refuse with the typed IDN-078."""
    repo, grants = _world()
    token, _ = _mint(repo, grants)
    odd = _Odd(repo, name, answer)
    assert _code(lambda: _mint(odd, grants)) == "IDN-078"
    assert _code(lambda: verify_run_token(token, CFG, grants, odd, now=T0,
                                          tenant="t1")) == "IDN-078"


def test_grant_read_needs_exact_active_and_version():
    """Review note 14: fields set around the grant's own constructor are refused."""
    repo, grants = _world()
    token, _ = _mint(repo, grants)
    for field, value in (("active", 1), ("version", 3.0)):
        bad = AgentGrant("t1", "agt_1", "gr_1", 3, True, "C2")
        object.__setattr__(bad, field, value)
        grants.put(bad)
        assert _code(lambda: verify_run_token(token, CFG, grants, repo, now=T0,
                                              tenant="t1")) == "IDN-077"
