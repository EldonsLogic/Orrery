"""PLT-034 mint caller check (Q-853, Proposed ADR-0120 item 6): only the agent
runtime's verified service workload may ask for a run token. The caller is proven
by its raw staff service token, verified on every mint; a human, another service,
a forged or stale token, or no configured runtime account all refuse (fail closed).
Every mint decision is audited."""

import dataclasses
import re
from pathlib import Path

import pytest

from conftest import World
from identity import (IdentityError, PrincipalKind, StaffIdentity,
                      TestOnlyHmacSha256Signer, VerifiedWorkload)
from identity.repository import AUDITED
from identity.agent_tokens import (AgentGrant, AgentRunConfig, InMemoryAgentGrants,
                                   issue_run_token, verify_run_token)
from identity.run_registry import AgentRun, InMemoryAgentRuns, RunStatus

ISSUER = "https://workload.example.test"
SIGNER = TestOnlyHmacSha256Signer(b"r" * 32, "run-1")


def _cfg(runtime="svc-runtime"):
    return AgentRunConfig(issuer="https://id.test", audience="https://agents.test",
                          signer=SIGNER, runtime_staff_id=runtime)


def _run(w, **over):
    """The run row the runtime's start would have written for `_mint`'s defaults."""
    row = dict(tenant_id="t-a", run_id="run_1", runtime_id="svc-runtime", agent_id="agt_1",
               grant_id="gr_1", grant_version=1, on_behalf_of="p-owner",
               obo_session_version=w.repo.get_membership("p-owner", "t-a").session_version,
               thread_id=None, started_at=w.clock(), session_id="sid-1")
    return AgentRun(**{**row, **over})


def _world():
    w = World()
    w.runs = InMemoryAgentRuns()
    w.runs.start(_run(w))
    w.idn.workload_issuers = frozenset({ISSUER})
    for sid, wid in (("svc-runtime", "wl-runtime"), ("svc-other", "wl-other")):
        w.repo.put_staff(StaffIdentity(sid, sid, kind=PrincipalKind.SERVICE, workload_id=wid))
    w.repo.put_staff(StaffIdentity("s-human", "Human", mfa_enrolled=True))
    grants = InMemoryAgentGrants()
    grants.put(AgentGrant("t-a", "agt_1", "gr_1", 1, True, "C1", "p-owner", 4_102_444_800))
    return w, grants


def _service_token(w, sid="svc-runtime", wid="wl-runtime"):
    wl = VerifiedWorkload(wid, ISSUER, w.clock() + 300)
    return w.idn.issue_service_token(sid, workload=wl, auth_time=w.clock()).access_token


def _mint(w, grants, caller, cfg=None, runs=None, **over):
    args = dict(tenant="t-a", agent_id="agt_1", grant_id="gr_1", grant_version=1,
                run_id="run_1", on_behalf_of="p-owner",
                obo_session_version=w.repo.get_membership("p-owner", "t-a").session_version,
                thread_id=None)
    args.update(over)
    return issue_run_token(w.idn, cfg or _cfg(), grants, runs or w.runs, caller_token=caller,
                           **args)


def _code(fn):
    with pytest.raises(IdentityError) as e:
        fn()
    return e.value.code


def _last_mint_event(w):
    return [e for e in w.audit.events() if e.action == "agent_run.issue"][-1]


def test_runtime_service_token_mints_and_is_audited():
    w, grants = _world()
    token, exp = _mint(w, grants, _service_token(w))
    c = verify_run_token(token, _cfg(), grants, w.runs, w.repo, now=w.clock(), tenant="t-a")
    assert (c.agent_id, c.on_behalf_of, c.issued_at) == ("agt_1", "p-owner", w.clock())
    assert exp == w.clock() + _cfg().ttl
    ev = _last_mint_event(w)
    assert (ev.decision, ev.subject, ev.tenant) == ("allow", "svc-runtime", "t-a")
    assert "agent=agt_1" in ev.detail and "run=run_1" in ev.detail


def test_no_runtime_account_configured_means_no_one_mints():
    w, grants = _world()
    assert _code(lambda: _mint(w, grants, _service_token(w), cfg=_cfg(""))) == "IDN-070"
    assert _last_mint_event(w).decision == "deny"


def test_no_one_mints_by_default():
    assert AgentRunConfig(issuer="https://id.test", audience="https://agents.test", signer=SIGNER).runtime_staff_id == ""


def test_other_service_account_refused():
    w, grants = _world()
    tok = _service_token(w, "svc-other", "wl-other")
    assert _code(lambda: _mint(w, grants, tok)) == "IDN-070"
    ev = _last_mint_event(w)
    assert (ev.decision, ev.subject) == ("deny", "svc-other")


def test_human_staff_token_refused():
    w, grants = _world()
    human = w.idn.issue_staff_token("s-human", mfa_satisfied=True,
                                    auth_time=w.clock()).access_token
    assert _code(lambda: _mint(w, grants, human)) == "IDN-070"


def test_customer_token_refused():
    w, grants = _world()
    cust = w.idn.issue_customer_token("p-owner", "t-a", mfa_satisfied=True,
                              auth_time=w.clock()).access_token
    assert _code(lambda: _mint(w, grants, cust)) in {"IDN-002", "IDN-003", "IDN-006"}


def test_human_token_even_if_runtime_id_names_a_human_is_refused():
    w, grants = _world()
    human = w.idn.issue_staff_token("s-human", mfa_satisfied=True,
                                    auth_time=w.clock()).access_token
    assert _code(lambda: _mint(w, grants, human, cfg=_cfg("s-human"))) == "IDN-070"


@pytest.mark.parametrize("bad", [None, "", "x.y.z", 7])
def test_missing_or_garbage_caller_refused(bad):
    w, grants = _world()
    assert _code(lambda: _mint(w, grants, bad)) in {"IDN-001", "IDN-002"}
    assert _last_mint_event(w).decision == "deny"


def test_revoked_or_deactivated_runtime_refused():
    w, grants = _world()
    tok = _service_token(w)
    w.repo.bump_staff_session("svc-runtime", None)
    assert _code(lambda: _mint(w, grants, tok)) == "IDN-009"
    tok = _service_token(w)
    row = w.repo.get_staff("svc-runtime")
    w.repo.put_staff_audited(dataclasses.replace(row, active=False), AUDITED, expected=row)
    assert _code(lambda: _mint(w, grants, tok)) == "IDN-010"


def test_expired_caller_token_refused():
    w, grants = _world()
    tok = _service_token(w)
    w.clock.advance(3600)
    assert _code(lambda: _mint(w, grants, tok)) == "IDN-004"


def test_caller_check_runs_before_grant_and_principal_checks():
    """A caller that is not the runtime learns nothing about grants or people."""
    w, grants = _world()
    tok = _service_token(w, "svc-other", "wl-other")
    assert _code(lambda: _mint(w, grants, tok, grant_id="gr_none")) == "IDN-070"
    assert _code(lambda: _mint(w, grants, tok, on_behalf_of="p-none")) == "IDN-070"


def test_runtime_still_bound_by_grant_and_session_version():
    w, grants = _world()
    tok = _service_token(w)
    w.runs.start(_run(w, run_id="run_2", grant_version=2))
    assert _code(lambda: _mint(w, grants, tok, run_id="run_2", grant_version=2)) == "IDN-077"
    sv = w.repo.get_membership("p-owner", "t-a").session_version
    w.idn.revoke_sessions(w.claims("p-owner"), "p-owner", "t-a", "logout")
    assert _code(lambda: _mint(w, grants, tok, obo_session_version=sv)) == "IDN-009"
    assert _last_mint_event(w).decision == "deny"


def test_bad_identity_or_config_refused():
    w, grants = _world()
    tok = _service_token(w)
    assert _code(lambda: issue_run_token(object(), _cfg(), grants, w.runs,
                                         caller_token=tok,
                                         tenant="t-a", agent_id="agt_1", grant_id="gr_1",
                                         grant_version=1, run_id="r", on_behalf_of="p-owner",
                                         obo_session_version=1, thread_id=None)) == "IDN-051"
    with pytest.raises(IdentityError):
        AgentRunConfig(issuer="https://id.test", audience="https://agents.test",
                       signer=SIGNER, runtime_staff_id=None)


def test_mint_audit_detail_names_grant_person_thread_and_expiry():
    w, grants = _world()
    caller = _service_token(w)
    w.runs.start(_run(w, run_id="run_9", thread_id="th_9"))
    token, exp = _mint(w, grants, caller, run_id="run_9", thread_id="th_9")
    detail = _last_mint_event(w).detail
    for part in ("agent=agt_1", "run=run_9", "grant=gr_1", "gver=1", "obo=p-owner",
                 "thread=th_9", f"exp={exp}"):
        assert part in detail.split(), part
    assert token not in detail and caller not in detail


def test_mint_audit_detail_marks_missing_thread():
    w, grants = _world()
    _mint(w, grants, _service_token(w), thread_id=None)
    assert "thread=-" in _last_mint_event(w).detail.split()


def test_run_token_as_caller_token_is_refused():
    w, grants = _world()
    run_token, _ = _mint(w, grants, _service_token(w))
    assert _code(lambda: _mint(w, grants, run_token)) in {"IDN-001", "IDN-002", "IDN-003",
                                                           "IDN-006", "IDN-070"}
    assert _last_mint_event(w).decision == "deny"


@pytest.mark.parametrize("how", ["ended", "unknown", "other", "down"])
def test_the_token_of_a_run_that_ended_is_refused_at_once(how):
    w, grants = _world()
    token, _ = _mint(w, grants, _service_token(w))
    if how == "ended":
        w.runs.end("t-a", "run_1", RunStatus.FINISHED)
    runs = {"ended": w.runs, "unknown": InMemoryAgentRuns(), "other": InMemoryAgentRuns(), "down": None}[how]
    if how == "other":
        runs.start(_run(w, agent_id="agt_2"))
    want = "IDN-078" if how == "down" else "IDN-079"
    assert _code(lambda: verify_run_token(token, _cfg(), grants, runs, w.repo, now=w.clock(), tenant="t-a")) == want


def test_a_failing_audit_means_no_token():
    w, grants = _world()
    caller = _service_token(w)
    real = w.audit.record

    def record(**fields):
        if fields["action"] == "agent_run.issue":
            raise OSError("audit down")
        return real(**fields)
    w.audit.record = record
    with pytest.raises(OSError):
        _mint(w, grants, caller)


def test_no_route_makes_or_accepts_a_run_token():
    """Only identity itself may name these. Whoever wants to changes this list, in a reviewed PR."""
    root = Path(__file__).resolve().parents[4]
    names = re.compile(r"\b(verify_run_token|issue_run_token|AgentRunClaims|AgentRunConfig|PostgresAgentStore)\b")
    own = {root / "services/control-plane/identity" / n for n in ("agent_tokens.py", "agent_pg.py", "run_registry.py")}
    files = [p for top in ("services", "apps", "connectors", "infra", "web") for p in (root / top).rglob("*.py")
             if not {"tests", "node_modules"} & set(p.parts)]
    assert own <= set(files)
    assert [p for p in files if p not in own and names.search(p.read_text(encoding="utf-8"))] == []
