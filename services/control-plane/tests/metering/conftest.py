import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # services/control-plane

from identity import (AuditLog, Channel, IdentityService, InMemoryRepository,  # noqa: E402
                      Membership, Person, Realm, RealmConfig, TenantState,
                      TestOnlyHmacSha256Signer)
from metering import (Allowance, InMemoryMeterAudit, InMemoryMeterStore,  # noqa: E402
                      MeteringService, Plan, StaticPlanDirectory)

T0 = 1_900_000_000  # inside one UTC month


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


class Resolver:
    def roles_for(self, tenant_id, person_id):
        return ()

    def permissions_for(self, tenant_id, person_id):
        return frozenset()


# Fixture plans only. Real plans and prices are PLT-006 and GTM-008.
STARTER = Plan("starter", {
    ("storefront", "orders", "EG", None): Allowance(free=100, mode="hard", warn_bp=8000),
    ("inbox", "whatsapp.service", "EG", "num-1"): Allowance(free=1000, mode="soft", warn_bp=9000),
    ("inbox", "whatsapp.service", "QA", "num-1"): Allowance(free=10, mode="soft", warn_bp=5000),
})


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
        for t in ("t-a", "t-b", "t-x"):
            self.repo.put_tenant(TenantState(t))
        for p, t in (("u-a", "t-a"), ("u-b", "t-b"), ("u-x", "t-x")):
            self.repo.put_person(Person(p, p, frozenset({Channel("email", f"{p}@example.test")})))
            self.repo.put_membership(Membership(p, t))
        self.plans = StaticPlanDirectory({"t-a": STARTER, "t-b": STARTER})  # t-x: no plan
        self.store = InMemoryMeterStore()
        self.audit = InMemoryMeterAudit()
        self.svc = MeteringService(self.plans, self.store, self.clock, self.audit)

    def claims(self, pid="u-a", tenant="t-a"):
        tok = self.idn.issue_customer_token(pid, tenant, mfa_satisfied=True, auth_time=self.clock())
        return self.idn.verify_customer_token(tok.access_token, tenant)

    def staff_claims(self):
        from identity import StaffIdentity
        self.repo.put_staff(StaffIdentity("s-1", "s-1", mfa_enrolled=True))
        tok = self.idn.issue_staff_token("s-1", mfa_satisfied=True, auth_time=self.clock())
        return self.idn.verify_staff_human_token(tok.access_token)


@pytest.fixture
def w():
    return World()
