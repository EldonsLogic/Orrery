"""Shared world for the tenant upgrade scheduling tests (CMP-053). All data is fictional."""
from datetime import datetime, timezone

import pytest

from packpublish.canon import canonical, content_digest
from packpublish.fakes import FakeAuditStore
from packupgrade import Actor, UpgradeError, UpgradeScheduler
from packupgrade.fakes import (FakeIndexSource, FakePinMover, FakeRegistry, FakeStepUps, FakeUpgradeSigners,
                               FakeUpgradeStore)

T0 = 1_900_000_000  # 2030-03-17T17:46:40Z
HOUR = 3600
ACC, FDR, FDR2, OTHER = "staff:acct-sa-01", "staff:founder-a", "staff:founder-b", "staff:someone"
SVC = Actor("svc:pack-scheduler", "tok:svc-01", "service")
PACKS = {}  # content digest -> the stored files of every pack version the tests know


def pack(version, low="0.1.0", high=None, migration=False, note="", **fields):
    """The content digest of a fictional signed pack. It may be upgraded from versions `low` up to, not including,
    `high` (its own version unless given)."""
    body = {"packId": "sa", "countryCode": "SA", "version": version, "notes": note,
            "upgradePolicy": {"compatibilityRange": f">={low} <{high or version}", "migrationRequired": migration},
            **fields}
    files = {"pack.json": canonical(body), "manifest.json": b"{}", "evidence.json": b"{}"}
    cd = content_digest(body["countryCode"], body["packId"], version, files)
    PACKS[cd] = files
    return cd


D1, D2, D3 = pack("0.1.0", high="0.2.0"), pack("0.2.0"), pack("0.3.0")


def stamp(t: int) -> str:
    return datetime.fromtimestamp(t, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def staff(subject):
    return Actor(subject, "tok:" + subject.split(":")[1], "staff")


def index(seq=3, withdrawn=(), floor="0.1.0"):
    pub = [{"version": "0.1.0", "contentDigest": D1, "publishId": "01JD000000000000000000000A"},
           {"version": "0.2.0", "contentDigest": D2, "publishId": "01JD000000000000000000000B"},
           {"version": "0.3.0", "contentDigest": D3, "publishId": "01JD000000000000000000000C"}]
    wd = [{"version": e["version"], "contentDigest": e["contentDigest"], "reasonRef": "reason:law-01"}
          for e in pub if e["version"] in withdrawn]
    pub = [e for e in pub if e["version"] not in withdrawn]
    return {"v": 1, "typ": "country_pack_index", "countryCode": "SA", "indexSeq": seq, "published": pub,
            "withdrawn": wd, "floor": floor, "followUpOpen": [], "changeRecords": []}


class World:
    def __init__(self):
        self.now = T0
        self.audit = FakeAuditStore()
        self.store = FakeUpgradeStore()
        self.index = FakeIndexSource({"SA": index()})
        self.registry = FakeRegistry([
            {"tenantId": "tenant-c1", "countryCode": "SA", "cohort": "canary", "siteClass": "production"},
            {"tenantId": "tenant-c2", "countryCode": "SA", "cohort": "canary", "siteClass": "production"},
            {"tenantId": "tenant-g1", "countryCode": "SA", "cohort": "general", "siteClass": "production"},
            {"tenantId": "tenant-g2", "countryCode": "SA", "cohort": "general", "siteClass": "production"},
            {"tenantId": "tenant-ae", "countryCode": "AE", "cohort": "canary", "siteClass": "production"},
        ])
        self.mover = FakePinMover({t: "0.2.0" for t in ("tenant-c1", "tenant-c2", "tenant-g1", "tenant-g2")})
        self.registry.mover = self.mover
        self.trusted = FakeUpgradeSigners({("SA", ACC): "Fictional Accountant"}, {FDR: "EldonsLogic", FDR2: "sayegh9"})
        self.stepups = FakeStepUps()
        self.sched = UpgradeScheduler(trusted=self.trusted, audit=self.audit, store=self.store, index=self.index,
                                      registry=self.registry, mover=self.mover, stepups=self.stepups,
                                      clock=lambda: self.now)
        self.n = 0
        self.unbound = {}  # step-ups made by step_up() without a subject: bound to whoever first presents them

    def rid(self, tag="r"):
        self.n += 1
        return f"req:{tag}-{self.n:04d}"

    def step_up(self, ref=None, age=10, subject=None):
        """A step-up the identity service verified. With `subject` it belongs to that person; without, it is bound
        to the actor (or the approval's signer) the helpers below present it for. Refs not made here are unknown."""
        self.n += 1
        su = {"ref": ref or f"stepup:{self.n:04d}", "authTime": stamp(self.now - age)}
        if subject is None:
            self.unbound[su["ref"]] = su["authTime"]
        else:
            self.stepups.add(su["ref"], subject, su["authTime"])
        return su

    def bind(self, su, subject):
        if isinstance(su, dict) and su.get("ref") in self.unbound:
            self.stepups.add(su["ref"], subject, self.unbound.pop(su["ref"]))
        return su

    def cohorts(self, canary=(1, 3), general=(4, 8)):
        return [{"cohort": "canary", "start": stamp(T0 + canary[0] * HOUR), "end": stamp(T0 + canary[1] * HOUR)},
                {"cohort": "general", "start": stamp(T0 + general[0] * HOUR), "end": stamp(T0 + general[1] * HOUR)}]

    def create(self, version="0.3.0", cohorts=None, actor=None, approver=ACC, rid=None, step_up=None):
        return self.sched.create(rid or self.rid("create"), country="SA", target_version=version,
                                 cohorts=cohorts if cohorts is not None else self.cohorts(),
                                 actor=actor or staff(FDR),
                                 approval={"signerId": approver, "ref": "approval:boundary-01",
                                           "stepUp": self.bind(step_up or self.step_up(), approver)})

    def hold(self, sid, actor=None, reason="reason:incident-01", rid=None, step_up=None):
        actor = actor or staff(ACC)
        return self.sched.hold(rid or self.rid("hold"), sid, actor=actor,
                               step_up=self.bind(step_up or self.step_up(), actor.subject), reason_ref=reason)

    def release(self, sid, actor=None, rid=None, step_up=None):
        actor = actor or staff(FDR)
        return self.sched.release(rid or self.rid("release"), sid, actor=actor,
                                  step_up=self.bind(step_up or self.step_up(), actor.subject),
                                  reason_ref="reason:fixed-01")

    def rollback(self, sid, actor=None, rid=None, step_up=None, reason="reason:bad-pack-01",
                 approval="approval:rollback-01"):
        actor = actor or staff(FDR)
        return self.sched.rollback(rid or self.rid("rollback"), sid, actor=actor,
                                   step_up=self.bind(step_up or self.step_up(), actor.subject), reason_ref=reason,
                                   approval_ref=approval)

    def advance(self, sid, rid=None, actor=SVC):
        return self.sched.advance(rid or self.rid("adv"), sid, actor=actor)

    def at(self, hours):
        self.now = T0 + int(hours * HOUR)

    def actions(self):
        return [e["action"] for e in self.audit.entries.values()]


def code(exc_info) -> str:
    return exc_info.value.code


def refused(fn, *a, **k) -> str:
    with pytest.raises(UpgradeError) as e:
        fn(*a, **k)
    return e.value.code
