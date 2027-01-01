"""One fictional company in the real identity core; only the role store, the invite list and the plan are in-memory."""
from identity import (AuditLog, Channel, IdentityService, InMemoryRepository, InviteService, Membership,
                      Person, Realm, RealmConfig, RoleInfo, StaffIdentity, TenantState, TestOnlyHmacSha256Signer)
from members import MemberDirectory, MemberRoutes

T0 = 1_900_000_000
A, B = "t-a", "t-b"
OWNER = RoleInfo("owner", is_admin=True, functions=frozenset({"owner"}), scope_type="company")
ADMIN = RoleInfo("it_admin", is_admin=True, scope_type="company")
SALES = RoleInfo("sales_rep", functions=frozenset({"sales"}), scope_type="branch")
ACCOUNTANT = RoleInfo("accountant", functions=frozenset({"accounting"}), scope_type="company")
INVITE = frozenset({("member.invite", "company")})


def _role(rid, en, ar, function, scope, admin=False):
    return {"id": rid, "labels": {"en": en, "ar": ar}, "function": function, "scope": scope, "isAdmin": admin,
            "permissions": [{"entity": "customer", "actions": ["read"]}], "homeView": {"layout": "custom"}}


BLUEPRINT = {
    "locations": [{"id": "riyadh", "kind": "branch",
                   "labels": {"en": "Riyadh branch", "ar": "فرع الرياض"}}],
    "roles": [_role("owner", "Owner", "المالك", "owner", {"type": "company"}, True),
              _role("sales_rep", "Sales rep", "مندوب المبيعات", "sales", {"type": "branch", "values": ["riyadh"]}),
              _role("accountant", "Accountant", "المحاسب", "accounting", {"type": "company"})],
}


class World:
    def __init__(self):
        self.t = T0
        self.repo, self.audit, self.held, self.may = InMemoryRepository(), AuditLog(), {}, {}
        self.plans = {A: BLUEPRINT, B: BLUEPRINT}
        self.idn = IdentityService(
            repo=self.repo, roles=self, audit=self.audit, clock=lambda: self.t,
            customer=RealmConfig(Realm.CUSTOMER, "https://id.example.test", "app",
                                 TestOnlyHmacSha256Signer(b"c" * 32, "c1")),
            staff=RealmConfig(Realm.STAFF, "https://staff.example.test", "staff",
                              TestOnlyHmacSha256Signer(b"s" * 32, "s1")))
        self.invites = InviteService(self.idn)
        for t in (A, B):
            self.repo.put_tenant(TenantState(t))
        self.join("p-owner", "Huda Sample", OWNER)
        self.join("p-admin", "Adam Sample", ADMIN)
        self.join("p-sales", "سالم تجريبي", SALES)
        self.join("p-other", "Other Company Owner", OWNER, tenant=B)
        self.may[(A, "p-owner")] = INVITE
        self.repo.put_staff(StaffIdentity("s-1", "Support One", mfa_enrolled=True))
        self.directory = MemberDirectory(identity=self.idn, invites=self.invites_of, blueprint=lambda t: self.plans[t])
        self.routes = MemberRoutes(self.directory)

    # the tenant's role store
    def roles_for(self, tenant_id, person_id):
        held = self.held.get((tenant_id, person_id), ())
        if isinstance(held, Exception):
            raise held
        return held

    def permissions_for(self, tenant_id, person_id):
        return self.may.get((tenant_id, person_id), frozenset())

    def invites_of(self, tenant_id):
        """Every invite of that tenant, used and ended ones too: more than the port asks for, so the reader's own rule shows."""
        return tuple(i for i in self.repo._invites.values() if i.tenant_id == tenant_id)

    def join(self, pid, name, *roles, tenant=A):
        self.repo.put_person(Person(pid, name, frozenset({Channel("email", f"{pid}@example.test")}), mfa_enrolled=True))
        self.repo.put_membership(Membership(pid, tenant))
        self.held[(tenant, pid)] = roles

    def claims(self, pid, tenant=A, mfa=True):
        pair = self.idn.issue_customer_token(pid, tenant, mfa_satisfied=mfa, auth_time=self.t)
        return self.idn.verify_customer_token(pair.access_token, tenant)

    def invite(self, address="new@example.test", by="p-owner", kind="email", **k):
        return self.invites.create(self.claims(by), A, Channel(kind, address), **k)

    def read(self, pid="p-owner", tenant=A):
        return self.directory.read(self.claims(pid, tenant))

    def logged(self):
        return [(e.action, e.decision, e.code, e.subject, e.tenant) for e in self.audit.events()
                if e.action.startswith("member.")]
