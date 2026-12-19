import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # services/control-plane
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "identity"))  # mfa_helpers

from identity import (AuditLog, IdentityError, IdentityService, InMemoryRepository, Realm, RealmConfig,  # noqa: E402
                      StaffIdentity, TenantState, TestOnlyHmacSha256Signer)
from mfa_helpers import MfaWorld  # noqa: E402
from reviewqueue import ReviewError, ReviewQueue, checklist_ids, content_digest  # noqa: E402
from reviewqueue.queue import CLEAR_HOLD_ACTION, DECIDE_ACTION, clear_hold_digest, decision_digest  # noqa: E402

T0 = 1_900_000_000
KEY = b"k" * 32
BP = {"meta": {"buildState": "owner_approved"}, "entities": ["customer", "invoice"], "n": 3}


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


class Roles:
    def __init__(self):
        self.map = {}

    def roles_for(self, subject):
        v = self.map.get(subject, ())
        if isinstance(v, Exception):
            raise v
        return v


class CustomerRoles:
    def roles_for(self, tenant_id, person_id):
        return ()

    def permissions_for(self, tenant_id, person_id):
        return frozenset()


class World:
    def __init__(self, **kw):
        self.clock, self.repo, self.audit, self.roles = Clock(), InMemoryRepository(), AuditLog(), Roles()
        self.idn = IdentityService(repo=self.repo, customer=RealmConfig(Realm.CUSTOMER, "https://id.example.test", "app", TestOnlyHmacSha256Signer(b"c" * 32, "c1")),
                                   staff=RealmConfig(Realm.STAFF, "https://staff.example.test", "staff", TestOnlyHmacSha256Signer(b"s" * 32, "s1")),
                                   roles=CustomerRoles(), audit=self.audit, clock=self.clock)
        for t in ("t-a", "t-b"):
            self.repo.put_tenant(TenantState(t))
        for s in ("s-rev1", "s-rev2", "s-norole", "s-author", "s-hold", "s-svc"):
            self.repo.put_staff(StaffIdentity(s, s, mfa_enrolled=True))
        self.repo.put_staff(StaffIdentity("s-linked", "s-linked", mfa_enrolled=True, linked_person_ids=frozenset({"p-owner"})))
        for s in ("s-rev1", "s-rev2", "s-author", "s-linked"):
            self.roles.map[s] = ("team_reviewer",)
        self.roles.map["s-hold"] = ("hold_issuer",)      # a scanner service (proposed role)
        self.roles.map["s-svc"] = ("evidence_reader",)   # BPL-020 (proposed role)
        # SEC-026 F2: a real MfaService and a TOTP factor per reviewer; a decision spends a ticket
        self.mfa, self.factor = MfaWorld(self), {}
        for s in ("s-rev1", "s-rev2", "s-author", "s-linked"):
            start = self.mfa.svc.begin_staff_bootstrap(s, self.mfa.bootstrap.issue(s), source="gw-1")
            self.mfa.svc.confirm_totp_enrolment(Realm.STAFF, s, start.factor_id, self.mfa.code(start.factor_id))
            self.factor[s] = start.factor_id
        kw.setdefault("step_up", self.mfa.svc.redeem_step_up)
        self.q = ReviewQueue(self.idn, self.roles, integrity_key=KEY, **kw)

    def claims(self, sid, auth_age=0):
        self._n = (getattr(self, "_n", 0) + 1) % 100  # a distinct MFA event per call (a step-up is spent by a decision)
        tok = self.idn.issue_staff_token(sid, mfa_satisfied=True, auth_time=self.clock.t - auth_age - self._n)
        return self.idn.verify_staff_human_token(tok.access_token)

    def submit(self, kind="blueprint_draft", content=BP, tenant="t-a", ref="bp-1", author="agent-1", involved=None, linked_staff=(), **kw):
        if involved is None:
            involved = ('req-1',) if kind != 'blueprint_draft' else ()
        return self.q.submit(tenant_id=tenant, kind=kind, subject_ref=ref, content=content, author=author, involved=involved,
                             linked_staff=linked_staff, **kw)

    def hold(self, iid, reason="injection", sid="s-hold", tenant="t-a"):
        return self.q.hold_item(self.claims(sid), tenant_id=tenant, item_id=iid, reason=reason)

    def clear_hold(self, iid, sid="s-rev2", tenant="t-a"):
        c = self.claims(sid)
        try:  # SEC-026: a clear_hold spends a ticket bound to the item as shown
            self.clock.t += 30
            it = self.q._fold(iid, tenant)
            t = self.mfa.svc.step_up_for(c, self.mfa.code(self.factor[sid]), CLEAR_HOLD_ACTION, iid,
                                         clear_hold_digest(tenant, iid, it.revision, it.digest, it.head_seq))
        except (KeyError, ReviewError, IdentityError):
            t = None  # no factor (KeyError), unknown item (ReviewError) or a refused mint: the queue refuses it
        return self.q.clear_hold(c, tenant_id=tenant, item_id=iid, step_up_ticket=t)

    def claim(self, iid, sid="s-rev1", tenant="t-a"):
        return self.q.claim(self.claims(sid), tenant_id=tenant, item_id=iid)

    def ticket(self, claims, iid, decision, checklist, note, tenant="t-a", action=DECIDE_ACTION, content=BP):
        """Mint a decision ticket the way a client would: a fresh code, bound to the item as stored and what is decided."""
        self.clock.t += 30  # a new TOTP step, so each mint has an unused code
        it = self.q._fold(iid, tenant)
        dg = decision_digest(tenant, iid, it.revision, content_digest(content), decision, checklist, note.strip())
        return self.mfa.svc.step_up_for(claims, self.mfa.code(self.factor[claims.subject]), action, iid, dg)

    def decide(self, iid, sid="s-rev1", decision="approved", tenant="t-a", content=BP, kind="blueprint_draft", note="ok", checklist=None):
        cl = checklist if checklist is not None else {i: "pass" for i in checklist_ids(kind)}
        c = self.claims(sid)
        try:
            t = self.ticket(c, iid, decision, cl, note, tenant, content=content)
        except Exception:
            t = None  # malformed decision inputs (a bad note or checklist) must reach the queue, which codes them itself
        return self.q.decide(c, tenant_id=tenant, item_id=iid, decision=decision, checklist=cl, note=note,
                             current_content=content, step_up_ticket=t)


def code(fn):
    try:
        fn()
    except ReviewError as e:
        return e.code
    raise AssertionError("no error raised")
