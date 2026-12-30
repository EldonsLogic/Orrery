import copy
import json
import sys
from pathlib import Path

import pytest

CP = Path(__file__).resolve().parents[2]  # services/control-plane
sys.path.insert(0, str(CP))
sys.path.insert(0, str(CP.parent / "blueprint"))
sys.path.insert(0, str(CP / "tests" / "identity"))  # mfa_helpers: the real MfaService with test fakes

from auditstore import FakeAuditStore  # noqa: E402
from blueprintmigration import (InMemoryDocumentStore, InMemoryGrantRecords, MigrationGrantService,  # noqa: E402
                                issue_binding)
from blueprintmigration.fakes import content_sha256  # noqa: E402
from identity import (AuditLog, IdentityService, InMemoryRepository, Membership, Person,  # noqa: E402
                      Realm, RealmConfig, RoleInfo, StaffIdentity, SupportGrantService, TenantState,
                      TestOnlyHmacSha256Signer, Channel)
from identity.support import support_grant_digest  # noqa: E402
from mfa_helpers import MfaWorld  # noqa: E402
from migrate import Registry  # noqa: E402

T0 = 1_900_000_000
TENANT = "t_acme"
OTHER = "t_other"
OWNER = RoleInfo("owner", is_admin=True, functions=frozenset({"owner"}), scope_type="company")
FIXTURE = CP.parent / "blueprint" / "fixtures" / "trading-distribution.blueprint.json"


class Clock:
    def __init__(self):
        self.t = T0

    def __call__(self):
        return self.t

    def advance(self, s):
        self.t += s


class Resolver:
    def roles_for(self, tenant_id, person_id):
        return (OWNER,) if person_id == "p-owner" else ()

    def permissions_for(self, tenant_id, person_id):
        return frozenset()


class StaffRoles:
    def __init__(self):
        self.roles = {"s-1": frozenset({"blueprint_migrator"}), "s-2": frozenset({"blueprint_migrator"})}

    def staff_roles_for(self, staff_id):
        value = self.roles.get(staff_id, frozenset())
        if isinstance(value, Exception):
            raise value
        return value


STEP = {"value": "a", "during": None}  # what the test step writes; `during` runs inside the step (a concurrent write)


def registry():
    reg = Registry(latest="0.1.0")

    @reg.register("0.1.0", "0.2.0")
    def step(d):
        d["x_marker"] = STEP["value"]
        if STEP["during"]:
            STEP["during"]()
        return d
    return reg


AUTO = object()


class Screen(MigrationGrantService):
    """The real service behind a correct client: unless a test passes `step_up_ticket`, `issue` carries a ticket for
    exactly the grant it asks for and the revision stored now (SEC-026)."""
    _world = None

    def issue(self, staff, support_grant_id, tenant_id, blueprint_id, revision, target_version, step_up_ticket=AUTO):
        if step_up_ticket is AUTO:
            try:
                step_up_ticket = self._world.ticket(staff, self._world.binding(
                    support_grant_id, tenant_id, blueprint_id, revision, target_version))
            except Exception:
                step_up_ticket = None  # a bad caller or input: the service must answer it itself
        return super().issue(staff, support_grant_id, tenant_id, blueprint_id, revision, target_version, step_up_ticket)


class World:
    def __init__(self):
        self.clock = Clock()
        self.repo = InMemoryRepository()
        self.staff_roles = StaffRoles()
        self.idn = IdentityService(
            repo=self.repo, roles=Resolver(), audit=AuditLog(), clock=self.clock, staff_roles=self.staff_roles,
            customer=RealmConfig(Realm.CUSTOMER, "https://id.example.test", "platform-app",
                                 TestOnlyHmacSha256Signer(b"c" * 32, "cust-1")),
            staff=RealmConfig(Realm.STAFF, "https://staff-id.example.test", "platform-staff",
                              TestOnlyHmacSha256Signer(b"s" * 32, "staff-1")))
        for t in (TENANT, OTHER):
            self.repo.put_tenant(TenantState(t))
            self.repo.put_membership(Membership("p-owner", t))
        self.repo.put_person(Person("p-owner", "p-owner", frozenset({Channel("email", "owner@example.test")}),
                                    mfa_enrolled=True))
        for sid in ("s-1", "s-2"):
            self.repo.put_staff(StaffIdentity(sid, sid, mfa_enrolled=True,
                                              verified_channels=frozenset({Channel("email", f"{sid}@example.test")})))
        # SEC-026 F2: the owner approves support grants with a step-up ticket; tickets are
        # minted with recovery codes so these tests never move the clock
        self.mfa = MfaWorld(self)
        claims = self.owner()
        start = self.mfa.svc.begin_totp_enrolment(claims)
        self.recovery = list(self.mfa.svc.confirm_totp_enrolment(
            Realm.CUSTOMER, "p-owner", start.factor_id, self.mfa.code(start.factor_id), claims=claims))
        self.staff_codes = {}
        for sid in ("s-1", "s-2"):
            start = self.mfa.svc.begin_staff_bootstrap(sid, self.mfa.bootstrap.issue(sid), source="gw-1")
            self.staff_codes[sid] = list(self.mfa.svc.confirm_totp_enrolment(
                Realm.STAFF, sid, start.factor_id, self.mfa.code(start.factor_id)))
        self.support = SupportGrantService(self.idn, step_up=self.mfa.svc.redeem_step_up)
        self.audit = FakeAuditStore()
        self.records = InMemoryGrantRecords()
        self.documents = InMemoryDocumentStore()
        STEP.update(value="a", during=None)
        self.svc = Screen(identity=self.idn, support=self.support, audit=self.audit, records=self.records,
                          documents=self.documents, step_up=self.mfa.svc.redeem_step_up, registry=registry(),
                          validate_result=False)
        self.svc._world = self
        self.bp_id = json.loads(FIXTURE.read_text(encoding="utf-8"))["meta"]["id"]
        self.store()

    def staff(self, sid="s-1", mfa=True):
        token = self.idn.issue_staff_token(sid, mfa_satisfied=mfa, auth_time=self.clock())
        return self.idn.verify_staff_human_token(token.access_token)

    def binding(self, gid, tenant=TENANT, bp_id=None, revision=1, target="0.2.0"):
        """What the operator's screen shows and signs, read from the revision stored now."""
        bp_id = bp_id or self.bp_id
        doc = self.documents._docs[(tenant, bp_id, revision)]
        return issue_binding(tenant, gid, bp_id, revision, doc["meta"]["schemaVersion"], target,
                             doc["meta"]["buildState"], content_sha256(doc))

    def ticket(self, claims, binding):
        """A single-use step-up ticket for `binding`, minted with a recovery code (the clock stands still)."""
        return self.mfa.svc.step_up_for(claims, self.staff_codes[claims.subject].pop(), *binding)

    def owner(self, tenant=TENANT):
        token = self.idn.issue_customer_token("p-owner", tenant, mfa_satisfied=True, auth_time=self.clock())
        return self.idn.verify_customer_token(token.access_token, tenant)

    def store(self, state="owner_approved", tenant=TENANT, **meta):
        doc = self.frozen(state)
        doc["meta"].update(meta)
        self.documents.save(tenant, self.bp_id, 1, doc)
        return doc

    def stored(self, tenant=TENANT):
        return self.documents.get(tenant, self.bp_id, 1)

    def support_grant(self, staff, tenant=TENANT, scope=frozenset({"blueprint.migrate"}), duration=3600):
        gid = self.support.request(staff, tenant, "schema migration", scope, duration)
        owner = self.owner(tenant)
        assert self.recovery, "out of recovery codes: mint fewer support grants per test"
        ticket = self.mfa.svc.step_up_for(owner, self.recovery.pop(), "support.approve", gid,
                                          support_grant_digest(self.repo.get_grant(gid)))
        self.support.approve(owner, gid, ticket)
        return gid

    def revoke_grant(self, gid, tenant=TENANT):
        """The owner revokes with a step-up ticket bound to `support.revoke` (SEC-026 F2)."""
        owner = self.owner(tenant)
        assert self.recovery, "out of recovery codes: mint fewer support grants per test"
        ticket = self.mfa.svc.step_up_for(owner, self.recovery.pop(), "support.revoke", gid,
                                          support_grant_digest(self.repo.get_grant(gid)))
        self.support.revoke(owner, gid, ticket)

    def frozen(self, state="owner_approved"):
        d = json.loads(FIXTURE.read_text(encoding="utf-8"))
        d["meta"]["buildState"] = state
        return copy.deepcopy(d)


@pytest.fixture
def w():
    return World()
