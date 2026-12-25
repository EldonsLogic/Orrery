"""CMP-047: the registry's final answer for a forward request whose answer was lost, and the company's own event for
each pin change. Real scheduler and registry, fake stores. All data is fictional."""
import copy
import json
from pathlib import Path

import pytest

from packupgrade import approval_statement, session_ref
from packupgrade.approval import mover_id
from packupgrade.firstpins import FirstPins
from packupgrade.fakes import FakeRepoPacks
from pu_support import D2, D3, FDR, OTHER, T0, World, stamp
from test_pinregistry import ACC, BOUNDARY, FOUNDER, PID, SCHED, SVC, Reg, _wired, idx, refused

ENVELOPE = Path(__file__).resolve().parents[4] / "services" / "blueprint" / "events" / "schemas" / "envelope.schema.json"
UP = mover_id(SCHED, "t_co_c1", 1, "up")  # the scheduler's first forward request for this company


@pytest.fixture
def r():
    return Reg()


def cancel(r, rid=UP, actor=SVC, record=None, **change):
    """As the scheduler asks, with its move for t_co_c1 recorded; `record` edits the stored schedule."""
    s = r.approved("0.3.0", moves={"t_co_c1": {"status": "unknown", "attempt": 1, "fromVersion": "0.2.0"}})
    if record:
        record(s)
    call = {"tenant_id": "t_co_c1", "country": "SA", "target_version": "0.3.0", "content_digest": D3,
            "publish_id": PID["0.3.0"], "schedule_ref": SCHED, "approval": BOUNDARY, "expected_version": "0.2.0", **change}
    with r.stored(**s):
        return r.reg.cancel_upgrade(rid, actor=actor, **call)


def phases(r, action):
    return [e["phase"] for e in r.audit.entries.values() if e["action"] == action]


# --- the registry's answer -------------------------------------------------------------------------------------------

def test_a_cancelled_request_never_moves_a_pin_however_late_it_arrives(r):
    out = cancel(r)
    assert out["status"] == "cancelled" and phases(r, "country_pack.pin.cancel") == ["intent"]
    refused(r.up(UP), "request_cancelled", True)
    assert r.pin()["version"] == "0.2.0" and r.store.commits == 0
    assert cancel(r) == out and len(phases(r, "country_pack.pin.cancel")) == 1  # the same answer again, no new entry
    assert r.up("req:up-2")["status"] == "moved"  # a new request is not affected


def test_a_request_that_landed_is_reported_as_landed_and_stays(r):
    moved = r.up(UP)
    assert cancel(r) == {**moved, "status": "landed"}
    assert r.pin()["version"] == "0.3.0" and phases(r, "country_pack.pin.cancel") == []
    assert r.up(UP) == moved


def test_the_cancel_wins_the_race_after_the_last_check_of_the_forward_move(r):
    """The forward call has passed every check and stands just before its write."""
    r.store.on_commit = lambda: cancel(r)
    refused(r.up(UP), "request_cancelled", True)
    assert r.pin()["version"] == "0.2.0" and r.store.schedule_moves == {} and r.store.events == []
    assert phases(r, "country_pack.pin.upgrade") == ["intent", "aborted"]


def test_the_forward_move_wins_the_race_after_the_cancel_found_nothing(r):
    r.store.on_put_request = lambda: r.up(UP)
    assert (cancel(r)["status"], r.pin()["version"]) == ("landed", "0.3.0")
    assert phases(r, "country_pack.pin.cancel") == ["intent", "aborted"]


def test_a_cancel_whose_answer_was_lost_is_still_a_cancel(r):
    r.store.lose_request = True
    assert cancel(r)["status"] == "cancelled" and phases(r, "country_pack.pin.cancel") == ["intent"]


def test_a_cancel_that_could_not_be_stored_raises_and_settles_nothing(r):
    r.store.fail_request = True
    with pytest.raises(OSError):
        cancel(r)
    assert r.up(UP)["status"] == "moved"


@pytest.mark.parametrize("change", [{"tenant_id": "t_co_g1"}, {"target_version": "0.2.0"}, {"content_digest": D2},
                                    {"publish_id": PID["0.2.0"]}, {"expected_version": "0.1.0"},
                                    {"approval": {**BOUNDARY, "ref": "appr:other"}}])
@pytest.mark.parametrize("landed", [True, False])
def test_a_cancel_must_name_exactly_the_request(r, change, landed):
    r.up(UP) if landed else cancel(r)
    refused(cancel(r, **change), "request_reused", True)


OTHER_REQUEST = {
    "another company": {"tenant_id": "t_co_g1"}, "another version": {"target_version": "0.2.0"},
    "another content": {"content_digest": D2}, "another publication": {"publish_id": PID["0.2.0"]},
    "another earlier version": {"expected_version": "0.1.0"}, "another market": {"country": "AE"},
    "another approval": {"approval": {**BOUNDARY, "ref": "appr:other"}},
    "another attempt": {"rid": mover_id(SCHED, "t_co_c1", 2, "up")}, "any other id": {"rid": "req:up-9"},
    "a schedule that is not stored": {"schedule_ref": "upgrade:NONE",
                                      "approval": {**BOUNDARY, "scheduleRef": "upgrade:NONE"}},
    "a company without a recorded move": {"record": lambda s: s["moves"].clear()},
    "a stored move from another version": {"record": lambda s: s["moves"]["t_co_c1"].update(fromVersion="0.1.0")},
    "a stored schedule for another content": {"record": lambda s: s.update(contentDigest=D2)},
}


@pytest.mark.parametrize("name", OTHER_REQUEST)
def test_only_the_request_that_the_schedule_recorded_is_cancelled(r, name):
    """Anything else is refused before a word is stored, so the request itself still gets its own answer."""
    before = (copy.deepcopy(r.store.requests), copy.deepcopy(r.audit.entries))
    out = cancel(r, **OTHER_REQUEST[name])
    assert out["status"] == "refused" and out["code"] in ("move_not_recorded", "registry_unavailable")
    assert (r.store.requests, r.audit.entries) == before
    assert r.up(UP)["status"] == "moved" and cancel(r)["status"] == "landed"


@pytest.mark.parametrize("record", [
    lambda s: s.update(state="held"), lambda s: s.update(state="rolling_back"),
    lambda s: s["approval"].update(approvedBy=OTHER), lambda s: s["approval"].update(stepUpRef="stepup:gone"),
    lambda s: s.update(cohorts=[]), lambda s: s["moves"]["t_co_c1"].update(status="moving")])
def test_a_cancel_judges_neither_the_approval_nor_the_state_again(r, record):
    r.now = T0 + 90 * 86400  # long after both windows
    assert cancel(r, record=record)["status"] == "cancelled"


def test_a_roll_back_settles_a_lost_move_also_after_the_accountant_has_left():
    w, r, sid, _ = _forward_call_on_its_way()
    r.reg.trusted.accountants.pop(("SA", ACC))
    w.rollback(sid)
    s = w.advance(sid)["schedule"]
    assert (s["state"], s["moves"]["t_co_c1"]["status"]) == ("rolled_back", "cancelled")


def test_a_company_that_someone_else_put_on_the_target_holds_the_roll_back_at_every_release():
    """ADR-0093 section 6 names this case: the registry has no move of this schedule to take back."""
    w, r, sid, _ = _forward_call_on_its_way()
    r.store.seed_pin("t_co_c1", "SA", "sa", "0.3.0", D3, PID["0.3.0"])
    w.rollback(sid)
    for _ in range(2):
        s = w.advance(sid)["schedule"]
        m = s["moves"]["t_co_c1"]
        assert (s["state"], s["holdReason"], m["refusalCode"]) == ("held", "rollback_failed", "approval_not_bound")
        assert r.pin()["version"] == "0.3.0"
        w.release(sid)


def test_a_cancel_never_answers_for_another_kind_of_request(r):
    r.up(UP)
    r.back("req:back-1")
    refused(cancel(r, rid="req:back-1"), "request_reused", True)


@pytest.mark.parametrize("actor", [{**SVC, "subject": "svc:other"}, {**FOUNDER, "subject": OTHER},
                                   {**FOUNDER, "kind": "member"}])
def test_only_the_scheduler_service_or_a_founder_cancels(r, actor):
    refused(cancel(r, actor=actor), "actor_not_allowed", True)
    assert r.up(UP)["status"] == "moved" and cancel(r, actor=FOUNDER)["status"] == "landed"


def test_without_an_audit_entry_nothing_is_cancelled(r):
    r.audit.fail = True
    refused(cancel(r), "audit_failed", False)
    assert r.store.requests == {}


# --- the scheduler's roll-back ---------------------------------------------------------------------------------------

def _forward_call_on_its_way():
    """The scheduler's forward call for t_co_c1 has left, and no answer came. `late()` delivers it."""
    w, r = _wired()
    sid, real, sent = w.create()["schedule"]["id"], r.reg.check_upgrade, []

    def delayed(*a, **k):
        sent.append((a, k))
        raise TimeoutError("no answer")

    r.reg.check_upgrade = delayed
    w.at(1.5)
    assert w.advance(sid)["schedule"]["moves"]["t_co_c1"]["status"] == "unknown"
    r.reg.check_upgrade = real
    return w, r, sid, lambda: real(*sent[0][0], **sent[0][1])


def test_a_roll_back_ends_an_undelivered_move_and_the_market_is_free():
    w, r, sid, late = _forward_call_on_its_way()
    w.rollback(sid)
    s = w.advance(sid)["schedule"]
    m = s["moves"]["t_co_c1"]
    assert (s["state"], m["status"], r.pin()["version"]) == ("rolled_back", "cancelled", "0.2.0")
    entry = w.audit.entries[m["rollbackAuditId"]]
    assert entry["action"].endswith("tenant_move_cancelled") and w.store.open_schedule("SA") is None
    refused(late(), "request_cancelled", True)  # the delayed call arrives after all
    assert r.pin()["version"] == "0.2.0" and w.create(cohorts=w.cohorts(canary=(100, 130), general=(202, 226)))


def test_a_roll_back_takes_back_a_move_that_landed_without_an_answer():
    w, r, sid, late = _forward_call_on_its_way()
    w.store.schedules[sid].update(state="scheduled", holdReason=None, heldFrom=None)
    w.store.schedules[sid]["moves"]["t_co_c1"]["status"] = "moving"
    assert late()["status"] == "moved" and r.pin()["version"] == "0.3.0"
    w.rollback(sid)
    s = w.advance(sid)["schedule"]
    assert (s["state"], s["moves"]["t_co_c1"]["status"], r.pin()["version"]) == ("rolled_back", "rolled_back", "0.2.0")


@pytest.mark.parametrize("withdrawn", [(), ("0.2.0",)])
def test_a_cancelled_move_of_a_company_that_is_elsewhere_ends_superseded(withdrawn):
    """Also when its earlier version is withdrawn: `rollback_blocked` says that a company stayed on the target."""
    w, r, sid, _ = _forward_call_on_its_way()
    r.index.put(idx(4, withdrawn=withdrawn))
    r.store.seed_pin("t_co_c1", "SA", "sa", "0.1.0", idx()["published"][0]["contentDigest"], PID["0.1.0"])
    w.rollback(sid)
    s = w.advance(sid)["schedule"]
    assert (s["state"], s["moves"]["t_co_c1"]["status"]) == ("rolled_back", "rollback_superseded")
    assert r.pin()["version"] == "0.1.0"


@pytest.mark.parametrize("answer", [None, {}, {"status": "refused", "code": "audit_failed", "permanent": False},
                                    {"status": "moved"}, "cancelled"])
def test_any_other_answer_of_the_registry_settles_nothing(answer):
    w, r, sid, late = _forward_call_on_its_way()
    real, r.reg.cancel_upgrade = r.reg.cancel_upgrade, lambda *a, **k: answer
    w.rollback(sid)
    s = w.advance(sid)["schedule"]
    assert (s["state"], s["holdReason"], s["moves"]["t_co_c1"]["status"]) == (
        "held", "rollback_outcome_unknown", "unknown")
    r.reg.cancel_upgrade = real
    w.release(sid)
    assert w.advance(sid)["schedule"]["moves"]["t_co_c1"]["status"] == "cancelled"


def test_an_undelivered_move_ends_cancelled_also_when_the_earlier_version_is_withdrawn():
    w, r, sid, _ = _forward_call_on_its_way()
    r.index.put(idx(4, withdrawn=("0.2.0",)))
    w.rollback(sid)
    s = w.advance(sid)["schedule"]
    assert (s["state"], s["moves"]["t_co_c1"]["status"]) == ("rolled_back", "cancelled")


@pytest.mark.parametrize("answer, code", [
    ({"status": "refused", "code": "audit_failed", "permanent": False}, "audit_failed"),
    ({"status": "refused", "code": "actor_not_allowed", "permanent": True}, "actor_not_allowed"),
    ({"status": "refused", "code": "no plain code!", "permanent": False}, None), (None, None)])
def test_a_hold_without_an_answer_says_why_the_registry_gave_none(answer, code):
    """A wrong service name and a store outage need different people (review of #1021, L2)."""
    w = World()
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    w.mover.boom = True
    w.advance(sid)
    w.mover.boom = False
    w.rollback(sid)
    w.mover.cancel_upgrade = lambda *a, **k: answer
    assert w.advance(sid)["schedule"]["holdReason"] == "rollback_outcome_unknown"
    hold = [e for e in w.audit.entries.values() if e.get("reasonCode") == "rollback_outcome_unknown"][-1]
    assert (hold["tenants"], hold["refusalCodes"]) == (["t_co_c1"], {"t_co_c1": code})


def test_a_hold_keeps_the_codes_of_the_companies_that_were_refused_in_the_same_step():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    w.mover.boom_after.add("t_co_c2")  # c1 moved; the answer for c2 is lost
    w.advance(sid)
    w.rollback(sid)
    w.mover.cancel_upgrade = lambda *a, **k: {"status": "refused", "code": "registry_unavailable", "permanent": False}
    w.mover.rollback = lambda *a, **k: {"status": "refused", "code": "approval_invalid", "permanent": True}
    assert w.advance(sid)["schedule"]["holdReason"] == "rollback_outcome_unknown"
    hold = [e for e in w.audit.entries.values() if e.get("reasonCode") == "rollback_outcome_unknown"][-1]
    assert hold["refusalCodes"] == {"t_co_c1": "approval_invalid", "t_co_c2": "registry_unavailable"}


@pytest.mark.parametrize("first", ["-", "_"])
def test_a_founder_whose_session_id_begins_with_a_dash_or_an_underscore_can_cancel(r, first):
    raw = first + "kX3vT9qLr0aBcDeFgHiJw"
    refused(cancel(r, actor={**FOUNDER, "tokenId": raw}), "actor_not_allowed", True)
    assert cancel(r, actor={**FOUNDER, "tokenId": session_ref(raw)})["status"] == "cancelled"
    entry = next(e for e in r.audit.entries.values() if e["action"] == "country_pack.pin.cancel")
    assert "jti:" + raw in json.dumps(entry)
    refused(r.up(UP), "request_cancelled", True)


# --- the company's own event -----------------------------------------------------------------------------------------

def test_each_pin_change_writes_one_event_for_the_company_without_a_staff_id(r):
    up = r.up(UP, actor=FOUNDER)
    r.back("req:back-1")
    first, second = r.store.events
    assert (first["type"], first["tenant_id"], first["occurred_at"]) == ("country_pack.pin_changed", "t_co_c1", stamp(T0))
    assert first["trace"] == {"audit_id": up["auditId"]} and up["auditId"] in r.audit.entries
    assert first["data"] == {
        "country": "SA", "pack_id": "sa", "from_version": "0.2.0", "to_version": "0.3.0", "source": "store",
        "change_kind": "upgrade", "pin_seq": 2, "site_class": "production", "content_digest": D3,
        "publish_id": PID["0.3.0"], "index_seq": 3, "follow_up_open": False}
    assert (second["data"]["change_kind"], second["data"]["approval_ref"]) == ("rollback", "appr:rb-01")
    assert second["event_id"] != first["event_id"]
    text = json.dumps(r.store.events)
    for private in (FDR, FOUNDER["tokenId"], "stepup:", "reason:", "staff:"):
        assert private not in text


def test_the_event_says_when_a_follow_up_is_still_open(r):
    r.index.put({**idx(4), "followUpOpen": [PID["0.3.0"]]})
    r.up(UP)
    assert (r.store.events[0]["data"]["follow_up_open"], r.store.events[0]["data"]["index_seq"]) == (True, 4)


def test_a_draft_pin_has_an_event_without_signed_fields(r):
    r.reg.set_row("req:row-s", tenant_id="t_co_s", country="SA", site_class="sandbox", cohort="general", actor=SVC)
    first = FirstPins(r.reg, repo_packs=FakeRepoPacks({"packId": "sa", "countryCode": "SA", "version": "0.1.0"}))
    assert first.repo_pin("req:repo-1", tenant_id="t_co_s", country="SA", version="0.1.0", actor=FOUNDER,
                          approval={"kind": "repo_draft", "ref": "review:pr-0001"})["status"] == "moved"
    assert r.store.events[0]["data"] == {
        "country": "SA", "pack_id": "sa", "from_version": None, "to_version": "0.1.0", "source": "repo",
        "change_kind": "initial", "pin_seq": 1, "site_class": "sandbox"}


def test_a_write_that_did_not_land_leaves_no_event_and_a_retry_leaves_no_second_one(r):
    r.store.fail_commit = True
    with pytest.raises(OSError):
        r.up(UP)
    assert r.store.events == []
    r.store.fail_commit, r.store.lose_answer = False, True
    assert r.up(UP)["status"] == r.up(UP)["status"] == "moved" and len(r.store.events) == 1


def test_the_event_fits_the_envelope_of_the_event_contract(r):
    """Its type is not registered in contracts/events.md yet (README); the envelope is checked here."""
    jsonschema = pytest.importorskip("jsonschema")
    r.up(UP)
    event = {**copy.deepcopy(r.store.events[0]), "sequence": 1}  # the store gives the sequence
    schema = json.loads(ENVELOPE.read_text(encoding="utf-8"))
    assert [e.message for e in jsonschema.Draft202012Validator(schema).iter_errors(event)] == []


def test_the_statement_the_accountant_signs_is_unchanged():
    """The digest a stored step-up was spent on must never change by accident: every stored approval would fail."""
    assert approval_statement("SA", "0.3.0", "sha256:" + "33" * 32, PID["0.3.0"], [], "appr:acct-01",
                              "req:create-given") == (
        "sha256:1b7f0addc478743ea73698157d67175ab6ac5d8c6face321d394bdc2bfe55000")
