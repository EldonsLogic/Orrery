"""The staff desk over the real parts: `PackPublisher` (CMP-038), `IdentityService` and `MfaService` (TOTP, tickets).
Only the stores, the roster and the signature check are in-memory."""
import dataclasses
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "identity"))  # mfa_helpers

from identity import (AuditLog, Channel, IdentityService, InMemoryRepository, Realm, RealmConfig,
                      StaffIdentity, TestOnlyHmacSha256Signer)
from mfa_helpers import MfaWorld
from pp_support import ACC, EDITS, EVIDENCE, FDR, FDR2, World, bundle

from packpublish.desk import PackDesk
from packpublish.fakes import FakeDraftStore
from packpublish.ports import DraftRow
from packpublish.routes import PackRoutes
from packpublish.stepup import IdentityStepUp, publish_binding, sign_off_binding

ACC2, OTHER = "staff:acct-sa-02", "staff:support-01"
NOTES = {EVIDENCE[0]["id"]: "Fictional notice A"}
D = "sa-020"


class NoRoles:
    def roles_for(self, *_):
        return ()

    def permissions_for(self, *_):
        return frozenset()


class StaffRoles:
    def __init__(self):
        self.held = {}

    def staff_roles_for(self, staff_id):
        return frozenset(self.held.get(staff_id, ()))


class DeskWorld(World):
    def __init__(self, key_env="dev", viewer_role=None):
        super().__init__(key_env)
        self.clock = lambda: self.now
        self.clock.advance = self.advance  # what mfa_helpers expects of a clock
        self.repo, self.staff_roles = InMemoryRepository(), StaffRoles()
        self.idn = IdentityService(
            repo=self.repo, roles=NoRoles(), audit=AuditLog(), clock=self.clock, staff_roles=self.staff_roles,
            customer=RealmConfig(Realm.CUSTOMER, "https://id.example.test", "app", TestOnlyHmacSha256Signer(b"c" * 32, "c1")),
            staff=RealmConfig(Realm.STAFF, "https://staff.example.test", "staff", TestOnlyHmacSha256Signer(b"s" * 32, "s1")))
        self.trusted.accountants[("SA", ACC2)] = "Second Accountant"
        self.mfa, self.factor, self._step = MfaWorld(self), {}, {}
        for sid in (ACC, ACC2, FDR, FDR2, OTHER):
            self.repo.put_staff(StaffIdentity(sid, sid, mfa_enrolled=True))
            self.enrol(sid)
        for sid in (FDR, FDR2):
            self.set_staff(sid, founder=True)
        self.drafts, self.refused = FakeDraftStore(), []
        self.desk = PackDesk(publisher=self.pub, drafts=self.drafts, identity=self.idn,
                             step_up=IdentityStepUp(self.mfa.svc), refusals=self.refused.append, viewer_role=viewer_role)
        self.routes = PackRoutes(self.desk)

    # --- people ---------------------------------------------------------------------------------------------
    def advance(self, s):
        self.now += s

    def set_staff(self, sid, **kw):
        """A change of the staff row by the identity service (the fake repository's own write)."""
        self.repo._store_staff(dataclasses.replace(self.repo.get_staff(sid), **kw))

    def link(self, a, b):
        self.set_staff(a, linked_staff_ids=frozenset({b}))

    def share_channel(self, a, b):
        for s in (a, b):
            self.set_staff(s, verified_channels=frozenset({Channel("email", "same@example.test")}))

    def enrol(self, sid):
        start = self.mfa.svc.begin_staff_bootstrap(sid, self.mfa.bootstrap.issue(sid), source="gw-1")
        self.mfa.svc.confirm_totp_enrolment(Realm.STAFF, sid, start.factor_id, self.mfa.code(start.factor_id))
        self.factor[sid], self._step[sid] = start.factor_id, self.now // 30

    def claims(self, sid):
        t = self.idn.issue_staff_token(sid, mfa_satisfied=True, auth_time=self.now)
        return self.idn.verify_staff_human_token(t.access_token)

    def ticket(self, claims, binding):
        """What the browser does: a new authenticator code pays for a ticket bound to `binding`."""
        sid = claims.subject
        if self._step[sid] >= self.now // 30:
            self.advance(30 - self.now % 30)
        self._step[sid] = self.now // 30
        return self.mfa.svc.step_up_for(claims, self.mfa.code(self.factor[sid]), *binding)

    # --- drafts ---------------------------------------------------------------------------------------------
    def proposal(self, **kw):
        return {"base_files": bundle(), "edits": EDITS, "evidence_refs": EVIDENCE, "new_version": "0.2.0", **kw}

    def save(self, sid=FDR, draft_id=D, seq=0, notes=None, **kw):
        return self.desk.save_draft(self.claims(sid), draft_id, expected_seq=seq, notes=notes or NOTES, **self.proposal(**kw))

    def second_row(self, draft_id="sa-020b", notes=None, **kw):
        """A second row with the version and content of the first, as two saves at the same moment could leave it:
        `save_draft` itself refuses it."""
        self.drafts.put(0, DraftRow(draft_id, 1, self.pub.draft(**self.proposal(**kw)), tuple(sorted((notes or NOTES).items())), ()))
        return draft_id

    def row(self, draft_id=D):
        return self.drafts.get(draft_id)

    def sign_as(self, sid, role, draft_id=D, claims=None, **kw):
        """Signs as a correct client does. `role` is only what the client thinks it signs as."""
        c = claims or self.claims(sid)
        b = sign_off_binding(self.row(draft_id), role)
        return self.desk.sign_off(c, draft_id, b[2], self.ticket(c, b), **kw)

    def both_sign(self, draft_id=D):
        self.sign_as(ACC, "market_accountant", draft_id)
        self.sign_as(FDR, "founder", draft_id)

    def publish_as(self, sid=FDR, draft_id=D, claims=None):
        c = claims or self.claims(sid)
        b = publish_binding(self.row(draft_id), self.row(draft_id).sign_offs)
        return self.desk.publish(c, draft_id, b[2], self.ticket(c, b))

    # --- what is stored -------------------------------------------------------------------------------------
    def index(self):
        raw = self.store.indexes.get("SA")
        return json.loads(raw) if raw else None

    def signed_by(self, draft_id=D):
        return sorted((s.record["role"], s.record["signerId"]) for s in self.row(draft_id).sign_offs)

    def actions(self):
        return [e["action"] for e in self.audit.entries.values()]

    def view(self, sid, draft_id=D):
        return next(d for d in self.desk.list_drafts(self.claims(sid))["drafts"] if d["id"] == draft_id)
