"""Registry pin writer (CMP-047): floor refusals, compare-and-set races, cohort rows. All data is fictional."""
import copy
import json
from contextlib import contextmanager
from pathlib import Path

import pytest

from packpublish.canon import canonical, digest
from packpublish.fakes import FakeAuditStore, FakeTrustedSigners
from packupgrade import action_statement, approval_statement, schedule_id
from packupgrade.fakes import (FakeCompanySettings, FakeIndexHistory, FakePackFiles, FakePinStore, FakeStepUps,
                               FakeUpgradeStore)
from packupgrade.pinregistry import PinRegistry, schedule_move_key
from pu_support import ACC, D1, D2, D3, FDR, OTHER, PACKS, T0, HOUR, index, pack, stamp

SVC = {"kind": "service", "subject": "svc:pack-scheduler", "tokenId": "tok:svc-01"}
FOUNDER = {"kind": "staff", "subject": FDR, "tokenId": "tok:founder-a"}
SCHED = schedule_id("req:create-given")
PID = {"0.1.0": "01JD000000000000000000000A", "0.2.0": "01JD000000000000000000000B", "0.3.0": "01JD000000000000000000000C"}
CD = {"0.1.0": D1, "0.2.0": D2, "0.3.0": D3}
BOUNDARY = {"kind": "accountant_boundary", "ref": "appr:acct-01", "scheduleRef": SCHED}
WINDOWS = [{"cohort": "canary", "start": stamp(T0 - HOUR), "end": stamp(T0 + 24 * HOUR)},
           {"cohort": "general", "start": stamp(T0 + 96 * HOUR), "end": stamp(T0 + 120 * HOUR)}]
ROLLBACK = {"kind": "founder_rollback", "ref": "appr:rb-01", "approvedBy": FDR, "stepUpRef": "stepup:rb-01",
            "reasonRef": "reason:rb-01"}


def idx(seq=3, **kw):
    return {**index(seq=seq, **kw), "kid": "kid-sa-1", "keyEnv": "production", "predecessorDigest": None,
            "issuedAt": "2030-03-01T00:00:00Z"}


class Reg:
    def __init__(self):
        self.now = T0
        self.audit = FakeAuditStore()
        self.index = FakeIndexHistory({("SA", 3): idx(3)})
        self.store = FakePinStore()
        self.packs, self.settings = FakePackFiles(PACKS, self.index), FakeCompanySettings()
        self.reg = PinRegistry(store=self.store, index=self.index, audit=self.audit,
                               trusted=FakeTrustedSigners({("SA", ACC): "Fictional Accountant"}, {FDR: "EldonsLogic"}),
                               key_env="production", scheduler_subjects={"svc:pack-scheduler"},
                               clock=lambda: self.now, schedules=FakeUpgradeStore(), stepups=FakeStepUps(),
                               packs=self.packs, settings=self.settings)
        self.store.schedules = self.reg.schedules
        assert self.reg.raise_floor("req:floor-1", country="SA", min_index_seq=3, actor=FOUNDER)["status"] == "written"
        for t, cohort in (("t_co_c1", "canary"), ("t_co_g1", "general")):
            sched = SCHED if cohort == "canary" else None
            assert self.reg.set_row("req:row-" + t, tenant_id=t, country="SA", site_class="production",
                                    cohort=cohort, schedule_ref=sched, actor=FOUNDER)["status"] == "written"
            self.store.seed_pin(t, "SA", "sa", "0.2.0", D2, PID["0.2.0"])

    @contextmanager
    def stored(self, **record):
        """SCHED is in the schedule store during the call only, so it is never a second open schedule in a shared one."""
        held = self.reg.schedules.schedules
        before = held.get(SCHED)
        held[SCHED] = record
        try:
            yield record
        finally:
            held.pop(SCHED, None)
            if before is not None:
                held[SCHED] = before

    def approved(self, version, content=None, publish=None, ref="appr:acct-01", request="req:create-given", **record):
        """A schedule record whose market accountant's step-up was spent on exactly this version and these windows."""
        content, publish = content or CD[version], publish or PID[version]
        step_up = "stepup:" + digest(canonical([version, content, publish, ref, request]))[7:23]
        self.reg.stepups.add(step_up, ACC, stamp(T0))
        assert self.reg.stepups.consume(step_up, ACC, approval_statement(
            "SA", version, content, publish, WINDOWS, ref, request))
        return {"id": schedule_id(request), "countryCode": "SA", "targetVersion": version, "contentDigest": content,
                "publishId": publish, "cohorts": WINDOWS, "state": "scheduled", "moves": {}, "rosters": {},
                "approval": {"kind": "accountant_boundary", "ref": ref, "approvedBy": ACC, "stepUpRef": step_up,
                             "requestId": request}, "createdAt": stamp(T0), **record}

    def up(self, rid, tenant="t_co_c1", to="0.3.0", expected="0.2.0", actor=SVC, approval=BOUNDARY, content=None,
           publish=None, change=None):
        """A forward move the accountant approved, as the scheduler asks for it; `change` edits the stored schedule."""
        s = self.approved(to, content, publish, moves={tenant: {"status": "moving", "fromVersion": expected}})
        with self.stored(**s) as s:
            if change:
                change(s)
            return self.reg.check_upgrade(rid, tenant_id=tenant, country="SA", target_version=to,
                                          content_digest=content or CD[to], publish_id=publish or PID[to],
                                          schedule_ref=SCHED, actor=actor, approval=approval,
                                          expected_version=expected)

    def back(self, rid, tenant="t_co_c1", to="0.2.0", expected="0.3.0", approval=ROLLBACK, content=None):
        """With the approval stored for SCHED and the registry's own record, as if that schedule had moved the tenant
        from `to` to `expected`."""
        pin = self.store.pins[(tenant, "SA")]
        self.store.schedule_moves[schedule_move_key(SCHED, tenant, "SA")] = {
            "fromVersion": to, "toVersion": expected, "contentDigest": pin["contentDigest"], "pinSeq": pin["pinSeq"],
            "fromSeq": 1}
        statement = action_statement("rollback", SCHED, "req:rb-given", reasonRef="reason:rb-01", approvalRef="appr:rb-01")
        self.reg.stepups.add("stepup:rb-01", FDR, "2030-03-17T17:46:40Z")
        assert self.reg.stepups.consume("stepup:rb-01", FDR, statement)
        with self.stored(id=SCHED, countryCode="SA", targetVersion=expected,
                         contentDigest=content or CD.get(expected), state="rolling_back",
                         moves={tenant: {"status": "moved", "fromVersion": to}},
                         rollback={**ROLLBACK, "requestId": "req:rb-given"}):
            return self.reg.rollback(rid, tenant_id=tenant, country="SA", to_version=to, expected_version=expected,
                                     schedule_ref=SCHED, approval=approval, actor=FOUNDER)

    def pin(self, tenant="t_co_c1"):
        return self.store.get_pin(tenant, "SA")


@pytest.fixture
def r():
    return Reg()


def refused(out, code, permanent):
    assert out == {"status": "refused", "code": code, "permanent": permanent}


# --- forward moves ---------------------------------------------------------------------------------------------

def test_upgrade_moves_pin_after_audit_and_replays(r):
    out = r.up("req:up-1")
    assert out["status"] == "moved" and out["fromVersion"] == "0.2.0" and out["pinSeq"] == 2
    pin, row = r.store.get_pin("t_co_c1", "SA"), r.store.get_row("t_co_c1", "SA")
    assert pin["version"] == "0.3.0" and pin["changeKind"] == "upgrade" and pin["approval"] == BOUNDARY
    assert pin["auditId"] == out["auditId"] and out["auditId"] in r.audit.entries
    assert row["pinSeq"] == 2 and row["auditId"] == out["auditId"] and "scheduleRef" not in row
    assert r.up("req:up-1") == out  # a retry replays, nothing moves twice
    assert r.store.commits == 1


def test_upgrade_refuses_target_below_current_pin(r):
    refused(r.up("req:up-1", to="0.1.0", expected="0.2.0"), "target_below_pin", True)
    assert r.store.get_pin("t_co_c1", "SA")["version"] == "0.2.0" and r.store.commits == 0


def test_upgrade_refuses_target_below_index_floor_or_withdrawn(r):
    audits = len(r.audit.entries)
    r.index.put(idx(4, floor="0.3.0"))
    r.store.seed_pin("t_co_c1", "SA", "sa", "0.1.0", D1, PID["0.1.0"])
    refused(r.up("req:up-1", to="0.2.0", expected="0.1.0"), "target_not_allowed", True)
    r.index.put(idx(5, withdrawn=("0.3.0",)))
    refused(r.up("req:up-2", expected="0.1.0"), "target_not_allowed", True)
    assert r.store.commits == 0 and len(r.audit.entries) == audits


def test_upgrade_refuses_wrong_digest_or_publish_id(r):
    refused(r.up("req:up-1", content=D2), "target_not_allowed", True)
    refused(r.up("req:up-2", publish=PID["0.2.0"]), "target_not_allowed", True)


def test_missing_floor_fails_closed(r):
    r.store.floors.clear()
    refused(r.up("req:up-1"), "registry_unavailable", False)
    assert r.store.commits == 0


def test_latest_index_below_floor_fails_closed(r):
    r.index.indexes[("SA", 4)] = idx(4)
    assert r.reg.raise_floor("req:floor-2", country="SA", min_index_seq=4, actor=FOUNDER)["status"] == "written"
    del r.index.indexes[("SA", 4)]  # the store now serves an index older than the floor
    refused(r.up("req:up-1"), "registry_unavailable", False)


def test_upgrade_needs_boundary_bound_to_the_schedule(r):
    refused(r.up("req:up-1", approval={**BOUNDARY, "scheduleRef": "01JD00000000000000000000S2"}), "approval_invalid", True)
    refused(r.up("req:up-2", approval={**BOUNDARY, "extra": "x"}), "approval_invalid", True)
    refused(r.up("req:up-3", approval=ROLLBACK), "approval_invalid", True)


def test_only_scheduler_service_or_founder_may_move(r):
    for who in ({**SVC, "subject": "svc:other"}, {**FOUNDER, "subject": OTHER}, {**SVC, "kind": "member"}, None):
        refused(r.up("req:up-x", actor=who), "actor_not_allowed", True)
    assert r.up("req:up-f", actor=FOUNDER)["status"] == "moved"


def test_follow_up_open_stops_general_cohort_from_the_registry_row(r):
    r.index.put({**idx(4), "followUpOpen": [PID["0.3.0"]]})
    r.now = T0 + 4 * 24 * HOUR  # the general window
    refused(r.up("req:up-g", tenant="t_co_g1"), "follow_up_open", False)
    r.now = T0
    assert r.up("req:up-c")["status"] == "moved"  # canary may take it


def test_audit_failure_refuses_and_writes_nothing(r):
    r.audit.fail = True
    refused(r.up("req:up-1"), "audit_failed", False)
    assert r.store.commits == 0 and r.store.get_request("req:up-1") is None


def test_request_id_reused_for_another_move_is_refused(r):
    r.up("req:up-1")
    refused(r.up("req:up-1", tenant="t_co_g1"), "request_reused", True)


def test_already_on_target_answers_current(r):
    r.up("req:up-1")
    out = r.up("req:up-2", expected="0.3.0")
    assert out["status"] == "current" and r.store.commits == 1


# --- compare-and-set and races ---------------------------------------------------------------------------------

def test_upgrade_refuses_when_pin_is_not_the_expected_version(r):
    r.store.seed_pin("t_co_c1", "SA", "sa", "0.1.0", D1, PID["0.1.0"])
    refused(r.up("req:up-1", expected="0.2.0"), "pin_changed", False)
    assert r.store.get_pin("t_co_c1", "SA")["version"] == "0.1.0"


def test_lost_update_race_refused_by_compare_and_set(r):
    """A forward move commits between the roll-back's reads and its write: the roll-back must not land."""
    r.store.on_commit = lambda: r.up("req:up-other", actor=FOUNDER)
    seq_before = r.store.get_row("t_co_c1", "SA")["rowSeq"]
    out = r.back("req:back-2", to="0.1.0", expected="0.2.0")  # read 0.2.0, then the other move lands first
    refused(out, "pin_changed", False)
    pin = r.store.get_pin("t_co_c1", "SA")
    assert pin["version"] == "0.3.0" and r.store.get_row("t_co_c1", "SA")["rowSeq"] == seq_before + 1
    assert r.store.get_request("req:back-2") is None


def test_two_racing_moves_with_one_expected_version_land_once(r):
    r.store.on_commit = lambda: r.up("req:up-a")
    refused(r.up("req:up-b"), "pin_changed", False)
    assert r.store.get_pin("t_co_c1", "SA")["pinSeq"] == 2 and r.store.commits == 1


def test_lost_store_answer_after_commit_replays_not_refuses(r):
    r.store.lose_answer = True
    out = r.up("req:up-1")
    assert out["status"] == "moved" and r.store.get_pin("t_co_c1", "SA")["version"] == "0.3.0"


def test_store_error_with_unknown_outcome_raises(r):
    r.store.fail_commit, r.store.fail_reads_after_commit = True, True
    with pytest.raises(Exception):
        r.up("req:up-1")  # neither moved nor refused: the scheduler records the outcome as unknown


# --- roll-back -------------------------------------------------------------------------------------------------

def test_rollback_moves_back_with_founder_approval(r):
    r.up("req:up-1")
    out = r.back("req:back-1")
    pin = r.store.get_pin("t_co_c1", "SA")
    assert out["status"] == "moved" and pin["version"] == "0.2.0" and pin["changeKind"] == "rollback"
    assert pin["approval"] == ROLLBACK and pin["pinSeq"] == 3 and pin["contentDigest"] == D2


def test_rollback_refuses_withdrawn_or_below_floor_as_permanent(r):
    r.up("req:up-1")
    r.index.put(idx(4, withdrawn=("0.2.0",)))
    refused(r.back("req:back-1"), "target_not_allowed", True)
    r.index.put(idx(5, floor="0.3.0"))
    refused(r.back("req:back-2"), "target_not_allowed", True)
    assert r.store.get_pin("t_co_c1", "SA")["version"] == "0.3.0"


def test_rollback_needs_exact_founder_approval(r):
    r.up("req:up-1")
    refused(r.back("req:back-1", approval={**ROLLBACK, "approvedBy": OTHER}), "approval_invalid", True)
    refused(r.back("req:back-2", approval={**ROLLBACK, "scheduleRef": SCHED}), "approval_invalid", True)
    refused(r.back("req:back-3", to="0.3.0", expected="0.2.0"), "input_invalid", True)  # not a roll-back


def test_rollback_never_undoes_a_newer_move(r):
    refused(r.back("req:back-1", to="0.1.0", expected="0.3.0"), "pin_changed", False)  # pin is on 0.2.0
    assert r.store.get_pin("t_co_c1", "SA")["version"] == "0.2.0" and r.store.commits == 0


# --- registry rows (cohort) and floor --------------------------------------------------------------------------

def test_cohort_change_needs_a_schedule_ref(r):
    out = r.reg.set_row("req:row-x", tenant_id="t_co_g1", country="SA", site_class="production",
                        cohort="canary", actor=SVC)
    refused(out, "cohort_change_needs_schedule", True)
    out = r.reg.set_row("req:row-y", tenant_id="t_co_g1", country="SA", site_class="production",
                        cohort="canary", schedule_ref=SCHED, actor=FOUNDER)
    row = r.store.get_row("t_co_g1", "SA")
    assert out["status"] == "written" and row["cohort"] == "canary" and row["scheduleRef"] == SCHED
    assert row["pinSeq"] == 1 and row["rowSeq"] == 2


def test_first_canary_row_needs_a_schedule_ref(r):
    refused(r.reg.set_row("req:row-n", tenant_id="t_co_new", country="SA", site_class="test", cohort="canary",
                          actor=SVC), "cohort_change_needs_schedule", True)
    assert r.reg.set_row("req:row-m", tenant_id="t_co_new", country="SA", site_class="test", cohort="general",
                         actor=SVC)["status"] == "written"


def test_production_row_never_leaves_production(r):
    refused(r.reg.set_row("req:row-p", tenant_id="t_co_g1", country="SA", site_class="sandbox", cohort="general",
                          actor=FOUNDER), "production_site_class_locked", True)


def test_row_write_by_tenant_or_unknown_actor_refused(r):
    refused(r.reg.set_row("req:row-t", tenant_id="t_co_g1", country="SA", site_class="production",
                          cohort="general", actor={"kind": "member", "subject": "m1", "tokenId": "t"}),
            "actor_not_allowed", True)


def test_row_race_refused_by_compare_and_set(r):
    r.store.on_put_row = lambda: r.reg.set_row("req:row-a", tenant_id="t_co_g1", country="SA",
                                               site_class="production", cohort="canary", schedule_ref=SCHED, actor=FOUNDER)
    refused(r.reg.set_row("req:row-b", tenant_id="t_co_g1", country="SA", site_class="production",
                          cohort="general", actor=SVC), "row_changed", False)
    assert r.store.get_row("t_co_g1", "SA")["cohort"] == "canary"


def test_cohort_rows_come_from_the_registry(r):
    assert [x["tenantId"] for x in r.reg.cohort_rows("SA", "canary")] == ["t_co_c1"]
    assert [x["tenantId"] for x in r.reg.cohort_rows("SA", "general")] == ["t_co_g1"]
    assert r.reg.current_version("t_co_g1", "SA") == "0.2.0" and r.reg.current_version("nobody", "SA") is None


def test_floor_never_lowers_and_digest_is_the_index_payload(r):
    floor = r.store.get_floor("SA", "production")
    assert floor["indexDigest"] == digest(canonical(idx(3))) and floor["floorSeq"] == 1
    r.index.put(idx(4))
    assert r.reg.raise_floor("req:floor-2", country="SA", min_index_seq=4, actor=FOUNDER)["status"] == "written"
    refused(r.reg.raise_floor("req:floor-3", country="SA", min_index_seq=3, actor=FOUNDER), "floor_lowered", True)
    assert r.reg.raise_floor("req:floor-4", country="SA", min_index_seq=4, actor=FOUNDER)["status"] == "current"
    refused(r.reg.raise_floor("req:floor-5", country="SA", min_index_seq=9, actor=FOUNDER), "index_missing", False)
    assert r.store.get_floor("SA", "production")["floorSeq"] == 2


def test_floor_raise_is_founder_only(r):
    r.index.put(idx(4))
    before = dict(r.audit.entries)
    refused(r.reg.raise_floor("req:floor-s", country="SA", min_index_seq=4, actor=SVC), "actor_not_allowed", True)
    assert r.store.get_floor("SA", "production")["minIndexSeq"] == 3 and r.audit.entries == before
    assert r.reg.raise_floor("req:floor-f", country="SA", min_index_seq=4, actor=FOUNDER)["status"] == "written"


def test_repo_pin_is_never_moved_by_upgrade_or_rollback(r):
    r.store.pins[("t_co_c1", "SA")]["source"] = "repo"
    refused(r.up("req:up-repo"), "pin_not_store", True)
    refused(r.back("req:rb-repo", to="0.1.0", expected="0.2.0"), "pin_not_store", True)
    assert r.store.get_pin("t_co_c1", "SA")["source"] == "repo" and r.store.commits == 0


def test_floor_refuses_index_of_another_key_env(r):
    r.index.indexes[("SA", 4)] = {**idx(4), "keyEnv": "staging"}
    refused(r.reg.raise_floor("req:floor-2", country="SA", min_index_seq=4, actor=FOUNDER), "index_missing", False)


def test_written_records_match_the_contract_schemas(r):
    jsonschema = pytest.importorskip("jsonschema")
    referencing = pytest.importorskip("referencing")
    contracts = Path(__file__).resolve().parents[4] / "contracts"
    reg = referencing.Registry()
    for f in contracts.glob("country-pack-*.schema.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        reg = reg.with_resource(d["$id"], referencing.Resource.from_contents(d))

    def ok(name, doc):
        schema = json.loads((contracts / f"country-pack-{name}.schema.json").read_text(encoding="utf-8"))
        assert [e.message for e in jsonschema.Draft202012Validator(schema, registry=reg).iter_errors(doc)] == []

    r.up("req:up-1")
    ok("pin", r.store.get_pin("t_co_c1", "SA"))
    r.back("req:back-1")
    ok("pin", r.store.get_pin("t_co_c1", "SA"))
    ok("registry-row", r.store.get_row("t_co_c1", "SA"))
    ok("floor", r.store.get_floor("SA", "production"))


# --- the scheduler (CMP-053) driving the real registry --------------------------------------------------------

def _wired():
    """The real scheduler and the real registry, both on the scheduler's schedule store, step-ups and signers."""
    from packupgrade import UpgradeScheduler
    from pu_support import World
    w, r = World(), Reg()
    r.reg.clock = lambda: w.now
    r.reg.schedules, r.reg.stepups, r.reg.trusted = w.store, w.stepups, w.trusted
    r.store.schedules = w.store
    w.sched = UpgradeScheduler(trusted=w.trusted, audit=w.audit, store=w.store, index=r.index, registry=r.reg,
                               mover=r.reg, stepups=w.stepups, clock=lambda: w.now)
    return w, r


def test_scheduler_moves_canary_through_the_registry():
    w, r = _wired()
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    w.advance(sid)
    pin = r.store.get_pin("t_co_c1", "SA")
    assert pin["version"] == "0.3.0" and pin["approval"]["scheduleRef"] == sid
    assert r.store.get_pin("t_co_g1", "SA")["version"] == "0.2.0"  # general waits for its window
    assert w.store.get_schedule(sid)["moves"]["t_co_c1"]["status"] == "moved"


def test_scheduler_move_loses_race_and_pin_stays():
    """A founder roll-back lands between the scheduler's pin read and its move: the move is refused, the schedule
    holds, and the founder's pin stays."""
    w, r = _wired()
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    r.store.on_commit = lambda: r.back("req:back-race", to="0.1.0", expected="0.2.0")
    w.advance(sid)
    assert r.store.get_pin("t_co_c1", "SA")["version"] == "0.1.0"
    s = w.store.get_schedule(sid)
    assert s["state"] == "held" and s["moves"]["t_co_c1"]["status"] == "failed"


# --- security review (Sonnet) fixes ---------------------------------------------------------------------------

def test_audit_ids_differ_across_tenants_for_one_request_id(r):
    a = r.reg.set_row("req:same", tenant_id="t_co_x", country="SA", site_class="test", cohort="general", actor=SVC)
    b = r.reg.set_row("req:same", tenant_id="t_co_y", country="SA", site_class="test", cohort="general", actor=SVC)
    assert a["auditId"] != b["auditId"] and r.audit.entries[a["auditId"]]["tenantId"] == "t_co_x"


def test_refused_move_records_an_abort_after_its_intent(r):
    r.store.on_commit = lambda: r.up("req:up-a")
    refused(r.up("req:up-b"), "pin_changed", False)
    phases = sorted(e.get("phase") for e in r.audit.entries.values() if e.get("requestId") == "req:up-b")
    assert phases == ["aborted", "intent"]


def test_lost_answer_on_row_and_floor_writes_is_not_a_refusal(r):
    r.store.lose_put = True
    out = r.reg.set_row("req:row-l", tenant_id="t_co_g1", country="SA", site_class="production",
                        cohort="canary", schedule_ref=SCHED, actor=FOUNDER)
    assert out["status"] == "written" and r.store.get_row("t_co_g1", "SA")["rowSeq"] == 2
    r.index.put(idx(4))
    r.store.lose_put = True
    assert r.reg.raise_floor("req:floor-l", country="SA", min_index_seq=4, actor=FOUNDER)["status"] == "written"


def test_unknown_row_write_outcome_raises(r):
    r.store.fail_put, r.store.fail_reads_after_put = True, True
    with pytest.raises(Exception):
        r.reg.set_row("req:row-u", tenant_id="t_co_g1", country="SA", site_class="production", cohort="general",
                      actor=SVC)


def test_pre_release_versions_are_refused_not_crashed(r):
    refused(r.back("req:back-rc", to="0.1.0-rc1", expected="0.3.0"), "input_invalid", True)
    out = r.reg.check_upgrade("req:up-rc", tenant_id="t_co_c1", country="SA", target_version="0.3.0-rc1",
                              content_digest=D3, publish_id=PID["0.3.0"], schedule_ref=SCHED, actor=SVC,
                              approval=BOUNDARY, expected_version="0.2.0")
    refused(out, "input_invalid", True)


def test_malformed_store_records_refuse_registry_unavailable(r):
    r.store.pins[("t_co_c1", "SA")]["packId"] = None
    refused(r.up("req:up-m"), "registry_unavailable", False)
    r.store.rows[("t_co_g1", "SA")]["rowSeq"] = "2"
    refused(r.reg.set_row("req:row-m", tenant_id="t_co_g1", country="SA", site_class="production",
                          cohort="general", actor=SVC), "registry_unavailable", False)
    r.store.floors[("SA", "production")]["floorSeq"] = None
    r.index.put(idx(4))
    refused(r.reg.raise_floor("req:floor-m", country="SA", min_index_seq=4, actor=FOUNDER), "registry_unavailable", False)


def test_unpinned_row_cannot_move_into_production(r):
    assert r.reg.set_row("req:row-t1", tenant_id="t_co_t", country="SA", site_class="test", cohort="general",
                         actor=SVC)["status"] == "written"
    assert r.reg.set_row("req:row-t2", tenant_id="t_co_t", country="SA", site_class="production", cohort="general",
                         actor=FOUNDER) == {"status": "refused", "code": "unsigned_repo_pack", "permanent": False,
                                            "countryCodes": ["SA"], "ways": ["first_pin"]}


# --- one version has one spelling ------------------------------------------------------------------------------------

@pytest.mark.parametrize("digit", ["\u0660", "\uff10"])
def test_a_version_in_other_digits_is_refused_wherever_it_is_read(r, digit):
    """0.10.0 with another zero is the same number and another text: it would count as a second version."""
    other = f"0.1{digit}.0"
    cd = pack(other, high="0.11.0")
    refused(r.up("req:up-other", to=other, content=cd, publish=PID["0.3.0"]), "input_invalid", True)
    refused(r.up("req:up-from", expected=other), "input_invalid", True)
    open_range = pack("0.3.0", high=other)
    i = idx(4)
    i["published"][2]["contentDigest"] = open_range
    r.index.put(i)
    refused(r.up("req:up-range", content=open_range), "outside_compatibility_range", True)
    for seq, change in enumerate(({"published": i["published"] + [{"version": other, "contentDigest": cd,
                                                                   "publishId": "01JD000000000000000000000D"}]},
                                  {"withdrawn": [{"version": other}]}, {"floor": f"0.0.1{digit}"}), 5):
        r.index.put({**idx(seq), **change})
        refused(r.up(f"req:up-{seq}"), "registry_unavailable", False)
    assert r.pin()["version"] == "0.2.0"


def test_no_schedule_for_a_version_in_other_digits():
    from pu_support import World, refused as pu
    w = World()
    w.index.indexes["SA"]["published"].append({"version": "0.1\u0660.0", "contentDigest": D3,
                                               "publishId": "01JD000000000000000000000D"})
    assert pu(w.create, "0.1\u0660.0") == "PU-001"


# --- company ids (ADR-0099 section 1.1) ------------------------------------------------------------------------------

@pytest.mark.parametrize("bad", ["tenant-c1", "acme", "t_ab", "t_Acme", "t_acme_", "t__acme", "t_ac-me", "t_acme\n",
                                 "t_" + "a" * 62, "platform", "", None])
def test_a_company_id_has_the_one_form_of_every_other_service(r, bad):
    from packupgrade import scheduler
    from packupgrade.approval import TENANT_RE
    assert scheduler.TENANT_RE is TENANT_RE and not (isinstance(bad, str) and TENANT_RE.fullmatch(bad))
    rows = copy.deepcopy(r.store.rows)
    refused(r.reg.set_row("req:row-9", tenant_id=bad, country="SA", site_class="production", cohort="general",
                          actor=SVC), "input_invalid", True)
    assert r.store.rows == rows


def test_the_longest_and_the_shortest_company_id(r):
    for i, good in enumerate(("t_abc", "t_" + "a" * 61, "t_a__b")):
        assert r.reg.set_row(f"req:row-{i}", tenant_id=good, country="SA", site_class="production", cohort="general",
                             actor=SVC)["status"] == "written"
