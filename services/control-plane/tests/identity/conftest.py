import secrets
import sys
from dataclasses import replace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # services/control-plane

from identity import (AuditLog, Channel, IdentityService, InMemoryRepository,  # noqa: E402
                      InviteService, Membership, Person, Realm, RealmConfig, RoleInfo,
                      StaffIdentity, SupportGrantService, TenantState,
                      TenantStatus, TestOnlyHmacSha256Signer)
from identity.bindings import (MEMBER_REMOVE, MEMBER_SUSPEND, SESSION_REVOKE,  # noqa: E402
                               member_act_digest)
from identity.mfa.stepup import StepUpGrant, ticket_hash  # noqa: E402
from identity.service import (STAFF_APPROVE_ACTION, STAFF_REQUEST_ACTION,  # noqa: E402
                              staff_change_digest, staff_request_digest)

T0 = 1_900_000_000
OWNER = RoleInfo("owner", is_admin=True, functions=frozenset({"owner"}), scope_type="company")
SALES = RoleInfo("sales", functions=frozenset({"sales"}), scope_type="branch")
FINANCE = RoleInfo("finance", functions=frozenset({"finance"}), scope_type="company")
ADMIN = RoleInfo("it_admin", is_admin=True, scope_type="company")


class FakeClock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t

    def advance(self, seconds):
        self.t += seconds


class DictResolver:
    """Stands in for the tenant's assignment store."""

    def __init__(self):
        self.roles = {}
        self.permissions = {}
        self.defined = tuple(replace(role, scope_type=scope) for role in (OWNER, SALES, FINANCE, ADMIN) for scope in (
            "company", "branch", "warehouse", "own_records", "", None))

    def roles_for(self, tenant_id, person_id):
        value = self.roles.get((tenant_id, person_id), ())
        if isinstance(value, Exception):
            raise value
        return value

    def role_definitions(self, tenant_id):
        return self.defined

    def permissions_for(self, tenant_id, person_id):
        value = self.permissions.get((tenant_id, person_id), frozenset())
        if isinstance(value, Exception):
            raise value
        return value


def email(addr):
    return Channel("email", addr)


AUTO = object()


class Screen(IdentityService):
    """The real service behind a correct client: unless a test passes `step_up_ticket`, each step of a staff
    change carries a ticket for exactly what it sends (SEC-026). `World.put_ticket` writes it into the factor
    store, so these tests need no factor per account and the clock stands still; the tickets themselves are
    tested with real codes in `test_sec026_stepup_staff_change.py`."""
    world = None

    def _ticket_for(self, caller, make):
        try:
            return self.world.put_ticket(caller, *make())
        except Exception:
            return None  # a bad caller or input: the service must answer it itself

    def _request_change(self, caller, action, staff_a, staff_b, flag, ticket):
        if ticket is AUTO:
            ticket = self._ticket_for(caller, lambda: (STAFF_REQUEST_ACTION, staff_a,
                                                 staff_request_digest(action, staff_a, staff_b, flag)))
        return super()._request_change(caller, action, staff_a, staff_b, flag, ticket)

    def request_staff_link(self, caller, staff_a, staff_b, step_up_ticket=AUTO):
        return super().request_staff_link(caller, staff_a, staff_b, step_up_ticket)

    def request_staff_unlink(self, caller, staff_a, staff_b, step_up_ticket=AUTO):
        return super().request_staff_unlink(caller, staff_a, staff_b, step_up_ticket)

    def request_founder_change(self, caller, staff_id, founder, step_up_ticket=AUTO):
        return super().request_founder_change(caller, staff_id, founder, step_up_ticket)

    def approve_staff_change(self, caller, change_id, step_up_ticket=AUTO):
        if step_up_ticket is AUTO:
            step_up_ticket = self._ticket_for(caller, lambda: (
                STAFF_APPROVE_ACTION, change_id, staff_change_digest(self.world.repo._changes[change_id])))
        return super().approve_staff_change(caller, change_id, step_up_ticket)


class World:
    def __init__(self):
        self.clock = FakeClock()
        self.repo = InMemoryRepository()
        self.audit = AuditLog()
        self.resolver = DictResolver()
        self.customer_cfg = RealmConfig(Realm.CUSTOMER, "https://id.example.test",
                                        "platform-app",
                                        TestOnlyHmacSha256Signer(b"c" * 32, "cust-1"))
        self.staff_cfg = RealmConfig(Realm.STAFF, "https://staff-id.example.test",
                                     "platform-staff",
                                     TestOnlyHmacSha256Signer(b"s" * 32, "staff-1"))
        self.idn = Screen(repo=self.repo, customer=self.customer_cfg,
                          staff=self.staff_cfg, roles=self.resolver,
                          audit=self.audit, clock=self.clock)
        self.idn.world, self.mfa = self, None
        self.invites = InviteService(self.idn)
        self.support = SupportGrantService(self.idn)
        for t in ("t-a", "t-b"):
            self.repo.put_tenant(TenantState(t))
        self.add_person("p-owner", "owner@example.test", mfa=True)
        self.add_person("p-clerk", "clerk@example.test", mfa=False)
        self.add_person("p-acct", "acct@example.test", mfa=True)
        self.add_person("p-new", "new@example.test", mfa=False, member_of=())
        self.resolver.roles[("t-a", "p-owner")] = (OWNER,)
        self.resolver.permissions[("t-a", "p-owner")] = frozenset({("member.invite", "company")})
        self.resolver.roles[("t-a", "p-clerk")] = (SALES,)
        self.resolver.roles[("t-a", "p-acct")] = (FINANCE,)
        self.resolver.roles[("t-b", "p-acct")] = (FINANCE,)
        self.repo.put_staff(StaffIdentity("s-1", "Support One", mfa_enrolled=True,
                                          verified_channels=frozenset({email("s1@example.test")})))

    def add_person(self, pid, addr, mfa, member_of=("t-a",)):
        self.repo.put_person(Person(pid, pid, frozenset({email(addr)}), mfa_enrolled=mfa))
        for t in member_of:
            self.repo.put_membership(Membership(pid, t))
        if pid == "p-acct":
            self.repo.put_membership(Membership(pid, "t-b"))

    def login(self, pid, tenant="t-a", mfa=True):
        return self.idn.issue_customer_token(pid, tenant, mfa_satisfied=mfa,
                                             auth_time=self.clock())

    def claims(self, pid, tenant="t-a", mfa=True):
        return self.idn.verify_customer_token(self.login(pid, tenant, mfa).access_token, tenant)

    def enable_step_up(self, pids=("p-owner", "p-acct")):
        """SEC-026 F2: a real MfaService with a TOTP factor for each of `pids`, wired
        into `self.support` and `self.idn`. Enrolment ends earlier sessions: take claims after this."""
        from mfa_helpers import MfaWorld
        self.mfa = MfaWorld(self)
        self.factor = {}
        for pid in pids:
            claims = self.claims(pid)
            start = self.mfa.svc.begin_totp_enrolment(claims)
            self.mfa.svc.confirm_totp_enrolment(Realm.CUSTOMER, pid, start.factor_id,
                                                self.mfa.code(start.factor_id), claims=claims)
            self.factor[pid] = start.factor_id
        self.support = SupportGrantService(self.idn, step_up=self.mfa.svc.redeem_step_up)
        self.idn.step_up_redeemer = self.mfa.svc.redeem_step_up

    def put_ticket(self, claims, action, target, digest):
        """A ticket as `step_up_for` would have stored it, without a code (see `Screen`)."""
        if self.mfa is None:
            from mfa_helpers import MfaWorld
            self.mfa = MfaWorld(self)
            self.idn.step_up_redeemer = self.mfa.svc.redeem_step_up
        ticket = secrets.token_hex(32)
        self.mfa.factors.put_step_up(ticket_hash(ticket), StepUpGrant(
            claims.realm.value, claims.subject, claims.tenant, claims.session_id, action, target, digest,
            self.clock() + self.mfa.svc.cfg.step_up_grant_ttl))
        return ticket

    def ticket(self, claims, grant_id, action="support.approve", digest=None, repo=None):
        """Mint a ticket for `claims` the way a client would: a fresh code, bound
        to the action, the grant and the digest of the grant as stored."""
        from identity.support import support_grant_digest
        self.clock.advance(30)  # a new TOTP step, so each mint has an unused code
        if digest is None:
            digest = support_grant_digest((repo or self.repo).get_grant(grant_id))
        return self.mfa.svc.step_up_for(claims, self.mfa.code(self.factor[claims.subject]),
                                        action, grant_id, digest)

    def suspend_tenant(self, tenant_id="t-a"):
        """Set-up only: the state an approved suspension leaves (the flow: `test_sec026_tenant_suspension.py`)."""
        self.repo.put_tenant(replace(self.repo.get_tenant(tenant_id), status=TenantStatus.SUSPENDED))
        for m in self.repo.memberships_for_tenant(tenant_id):
            self.repo.bump_membership_session(m.person_id, tenant_id)

    def as_owner(self, act, person_id, tenant_id="t-a", reason=""):
        """One of `revoke_sessions`, `suspend_membership`, `remove_membership` by the owner, with a ticket."""
        action = {"revoke_sessions": SESSION_REVOKE, "suspend_membership": MEMBER_SUSPEND,
                  "remove_membership": MEMBER_REMOVE}[act]
        c = self.claims("p-owner", tenant_id)
        t = self.put_ticket(c, action, person_id, member_act_digest(action, tenant_id, person_id, reason))
        getattr(self.idn, act)(c, person_id, tenant_id, *((reason,) if reason else ()), t)

    def staff_claims(self, sid="s-1"):
        token = self.idn.issue_staff_token(sid, mfa_satisfied=True, auth_time=self.clock())
        return self.idn.verify_staff_human_token(token.access_token)


@pytest.fixture
def w():
    return World()
