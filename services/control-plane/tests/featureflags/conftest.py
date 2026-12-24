import signal
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # services/control-plane
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "identity"))  # mfa_helpers

from featureflags import (AuditSealer, EvalContext, FlagAdmin, FlagDef,  # noqa: E402
                          FlagEvaluator, InMemoryAnchor, InMemoryFlagStore, Registry,
                          approve_binding, propose_binding, release_binding)
from identity import (AuditLog, Channel, IdentityService, InMemoryRepository,  # noqa: E402
                      Membership, Person, Realm, RealmConfig, StaffIdentity, TenantState,
                      TestOnlyHmacSha256Signer)
from mfa_helpers import MfaWorld  # noqa: E402

T0 = 1_900_000_000
DEFS = [
    FlagDef("ui.new_viewer", "rollout"),
    FlagDef("ui.dark_default", "rollout", default=True),
    FlagDef("ui.user_beta", "rollout", percent_by="user"),
    FlagDef("agents.draft_inbox", "agent_authority"),
    FlagDef("pay.run_batching", "money"),
    FlagDef("tax.new_pack_path", "compliance"),
]


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t

    def advance(self, s):
        self.t += s


class Resolver:
    def roles_for(self, tenant_id, person_id):
        return ()

    def permissions_for(self, tenant_id, person_id):
        return frozenset()


class Roles:
    def __init__(self):
        self.held = {("s-1", "platform_admin"), ("s-2", "platform_admin")}

    def has_role(self, staff_id, role):
        return (staff_id, role) in self.held


AUTO = object()


class Screen(FlagAdmin):
    """The real FlagAdmin behind a correct client: unless a test passes `step_up_ticket`,
    each act that needs one carries a ticket minted for exactly what it sends (SEC-026)."""
    world = None

    def _mint(self, claims, make):
        try:
            return self.world.ticket(claims, make())
        except Exception:
            return None  # a bad caller or input: FlagAdmin must code it itself

    def propose(self, claims, kind, reason, *, step_up_ticket=AUTO, **kw):
        if step_up_ticket is AUTO:
            step_up_ticket = self._mint(claims, lambda: propose_binding(
                kind, reason, self.store.kill_state().epoch, **kw))
        return super().propose(claims, kind, reason, step_up_ticket=step_up_ticket, **kw)

    def approve(self, claims, proposal_id, step_up_ticket=AUTO):
        if step_up_ticket is AUTO:
            step_up_ticket = self._mint(claims, lambda: approve_binding(self.store._proposals[proposal_id]))
        return super().approve(claims, proposal_id, step_up_ticket)

    def release_kill(self, claims, level, reason, *, step_up_ticket=AUTO, **kw):
        if step_up_ticket is AUTO:
            step_up_ticket = self._mint(claims, lambda: release_binding(
                kw["key"], reason, self.store.kill_state().epoch))
        return super().release_kill(claims, level, reason, step_up_ticket=step_up_ticket, **kw)


class World:
    def __init__(self):
        self.clock = Clock()
        self.repo = InMemoryRepository()
        self.idn = IdentityService(
            repo=self.repo, roles=Resolver(), audit=AuditLog(), clock=self.clock,
            customer=RealmConfig(Realm.CUSTOMER, "https://id.example.test", "platform-app",
                                 TestOnlyHmacSha256Signer(b"c" * 32, "c1")),
            staff=RealmConfig(Realm.STAFF, "https://staff-id.example.test", "platform-staff",
                              TestOnlyHmacSha256Signer(b"s" * 32, "s1")))
        for t in ("t-a", "t-b"):
            self.repo.put_tenant(TenantState(t))
        for p in ("u-1", "u-2"):
            self.repo.put_person(Person(p, p, frozenset({Channel("email", f"{p}@example.test")})))
            self.repo.put_membership(Membership(p, "t-a"))
        self.repo.put_person(Person("u-b", "u-b", frozenset({Channel("email", "b@example.test")})))
        self.repo.put_membership(Membership("u-b", "t-b"))
        for s in ("s-1", "s-2", "s-3"):
            self.repo.put_staff(StaffIdentity(s, s, mfa_enrolled=True))
        self.registry = Registry(DEFS)
        self.roles = Roles()
        self.anchor = InMemoryAnchor()
        self.store = InMemoryFlagStore(AuditSealer({"k1": b"k" * 32}, "k1"), self.anchor)
        self.mfa, self.factor, self._code_step = MfaWorld(self), {}, {}
        for s in ("s-1", "s-2", "s-3"):
            self.enrol(s)
        self.admin = Screen(self.idn, self.registry, self.store, restricted_role="platform_admin",
                            staff_roles=self.roles, step_up=self.mfa.svc.redeem_step_up)
        self.admin.world = self
        self.ev = FlagEvaluator(self.registry, self.store, self.clock)

    def enrol(self, sid):
        """A TOTP factor for a staff account (a real MfaService, SEC-005)."""
        start = self.mfa.svc.begin_staff_bootstrap(sid, self.mfa.bootstrap.issue(sid), source="gw-1")
        self.mfa.svc.confirm_totp_enrolment(Realm.STAFF, sid, start.factor_id, self.mfa.code(start.factor_id))
        self.factor[sid], self._code_step[sid] = start.factor_id, self.clock() // 30

    def ticket(self, claims, binding):
        """A single-use step-up ticket for `binding`, minted with a new code (a code works once)."""
        sid = claims.subject
        if self._code_step[sid] >= self.clock() // 30:
            self.clock.advance(30 - self.clock() % 30)
        self._code_step[sid] = self.clock() // 30
        return self.mfa.svc.step_up_for(claims, self.mfa.code(self.factor[sid]), *binding)

    def staff(self, sid="s-1", mfa=True, auth_time=None):
        tok = self.idn.issue_staff_token(sid, mfa_satisfied=mfa,
                                         auth_time=self.clock() if auth_time is None else auth_time)
        return self.idn.verify_staff_human_token(tok.access_token) if mfa else tok

    def fresh(self, sid="s-1"):
        """A new sign-in (new step-up): the clock moves one second."""
        self.clock.advance(1)
        return self.staff(sid)

    def enable(self, key, **scope):
        """Two-person enable of a restricted flag (kind from the scope given)."""
        kind = "tenant" if "tenant_id" in scope and "user_id" not in scope else (
            "user" if "user_id" in scope else "global")
        p = self.admin.propose(self.fresh("s-1"), kind, "approved rollout", key=key, **scope)
        return self.admin.approve(self.fresh("s-2"), p.proposal_id)

    def customer(self, pid="u-1", tenant="t-a"):
        tok = self.idn.issue_customer_token(pid, tenant, mfa_satisfied=True, auth_time=self.clock())
        return self.idn.verify_customer_token(tok.access_token, tenant)

    def ctx(self, pid="u-1", tenant="t-a"):
        return EvalContext.from_claims(self.customer(pid, tenant), self.clock())


LIMIT = 20  # seconds for one test; a healthy one takes well under one


@pytest.fixture(autouse=True)
def _no_hang(request):
    """A lock that is never given back fails its test by name, with the line it waits at, and ends the run there
    instead of holding it until the job limit. `pytest.fail` is no `Exception`: the module cannot catch it."""
    def stop(*_):
        request.session.shouldfail = "stopped: a test hung"
        pytest.fail(f"still waiting after {LIMIT} s")
    before = signal.signal(signal.SIGALRM, stop)
    signal.alarm(LIMIT)
    yield
    signal.alarm(0)
    signal.signal(signal.SIGALRM, before)


@pytest.fixture
def w():
    return World()
