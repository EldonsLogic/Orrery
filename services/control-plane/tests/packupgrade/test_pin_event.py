"""CMP-047, ADR-0166: the company's own event `country_pack.pin_changed`. Every change of a pin writes one that the event
library accepts, with the mark `urgent` of a version that was published as urgent. All data is fictional."""
import json
import sys
from pathlib import Path

import pytest

from packupgrade.emergency import EmergencyRollback
from pu_support import D3, FDR, pack, stamp
from test_first_pins import New
from test_live_checks import nothing_written, publish, world
from test_pinregistry import CD, FOUNDER, PID, SCHED, SVC, idx, refused

pytest.importorskip("jsonschema")
sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "services" / "blueprint" / "events"))
from evstream import validate_event  # noqa: E402

COMPANY = "t_acme"  # as identity names a company (ADR-0099 1.1)


class Events(New):
    """COMPANY is in production on 0.2.0; t_sandbox may try drafts and has no pin yet."""

    def __init__(self):
        super().__init__()
        for t, site in ((COMPANY, "production"), ("t_sandbox", "sandbox"), ("t_new", "production")):
            assert self.reg.set_row("req:row-" + t, tenant_id=t, country="SA", site_class=site, cohort="canary",
                                    schedule_ref=SCHED, actor=FOUNDER)["status"] == "written"
        self.store.seed_pin(COMPANY, "SA", "sa", "0.2.0", CD["0.2.0"], PID["0.2.0"])

    def emergency(self, rid="req:em-1", ref="stepup:em-1"):
        self.reg.stepups.add(ref, FDR, stamp(self.now - 10))
        return EmergencyRollback(self.reg).roll_back(
            rid, tenant_id=COMPANY, country="SA", to_version="0.2.0", expected_version="0.3.0", step_up_ref=ref,
            reason_ref="reason:em-01", approval_ref="appr:em-01", actor=FOUNDER)

    def urgent(self, version="0.3.0", **change):
        """The stored publish record of `version` says that it was an urgent change."""
        self.packs.records[PID[version]] = {**self.packs.get_record(PID[version]), "changeKind": "urgent", **change}

    def last(self):
        return self.store.events[-1]


@pytest.fixture
def r():
    return Events()


def upgraded(r):
    return r.up("req:up-1", tenant=COMPANY, actor=FOUNDER)


def republished(r):
    r.store.seed_pin(COMPANY, "SA", "sa", "0.3.0", CD["0.2.0"], PID["0.2.0"])
    publish(r, "0.3.0", pack("0.3.0", low="0.1.0", high="0.4.0", note="signed again"))
    entry = next(e for e in r.index.indexes[("SA", 4)]["published"] if e["version"] == "0.3.0")
    return r.up("req:up-1", tenant=COMPANY, expected="0.3.0", content=entry["contentDigest"])


def rolled_back(r):
    upgraded(r)
    return r.back("req:back-1", tenant=COMPANY)


def back_at_once(r):
    upgraded(r)
    return r.emergency()


def first(r):
    r.schedule("0.3.0")
    return r.pin_first(tenant="t_new")


def draft(r):
    return r.pin_repo(tenant="t_sandbox")


def next_draft(r):
    draft(r)
    return r.pin_repo(rid="req:repo-2", tenant="t_sandbox", version="0.2.0")


def first_after_a_draft(r):
    draft(r)
    r.schedule("0.3.0")
    return r.pin_first(tenant="t_sandbox")


def removed(r):
    draft(r)
    return r.first.remove_draft("req:off-1", tenant_id="t_sandbox", country="SA", version="0.1.0",
                                reason_ref="reason:goes-live", actor=FOUNDER)


CHANGES = {upgraded: "upgrade", republished: "republish", rolled_back: "rollback", back_at_once: "rollback",
           first: "initial", draft: "initial", next_draft: "upgrade", first_after_a_draft: "initial", removed: "removed"}


@pytest.mark.parametrize("change", CHANGES, ids=lambda f: f.__name__)
def test_the_event_library_accepts_the_event_of_every_change(r, change):
    """An unknown type is stored and skipped, so `ok` alone says nothing about the data."""
    out = change(r)
    assert out["status"] in ("moved", "removed") and r.last()["data"]["change_kind"] == CHANGES[change]
    checked = validate_event({**r.last(), "sequence": 1})
    assert (checked.as_dict()["errors"], checked.as_dict()["warnings"], checked.unknown_type) == ([], [], False)
    assert r.last()["trace"] == {"audit_id": out["auditId"]} and out["auditId"] in r.audit.entries
    text = json.dumps(r.store.events)
    for private in (FDR, FOUNDER["tokenId"], SVC["subject"], "stepup:", "reason:", "staff:"):
        assert private not in text


# --- the urgent mark (ADR-0071 section 4) ----------------------------------------------------------------------------

def test_the_event_says_that_the_version_was_published_as_urgent(r):
    r.urgent()
    upgraded(r)
    assert (r.last()["data"]["urgent"], r.last()["data"]["follow_up_open"]) == (True, False)  # also after the review
    r.back("req:back-1", tenant=COMPANY)
    assert r.last()["data"]["urgent"] is False  # the version the company is on now, not the one it left


@pytest.mark.parametrize("change, version", [(upgraded, "0.3.0"), (rolled_back, "0.2.0"), (back_at_once, "0.2.0"),
                                             (first, "0.3.0")], ids=lambda x: getattr(x, "__name__", x))
def test_every_way_to_a_signed_version_reads_the_mark(r, change, version):
    r.urgent(version)
    change(r)
    assert (r.last()["data"]["to_version"], r.last()["data"]["urgent"]) == (version, True)


def test_the_event_names_the_key_that_signed_the_version(r):
    """ADR-0071 section 5. It is the key of the record, not of today's index: a key can change in between."""
    r.packs.records[PID["0.3.0"]] = {**r.packs.get_record(PID["0.3.0"]), "kid": "kid-sa-0"}
    upgraded(r)
    assert r.last()["data"]["kid"] == "kid-sa-0"
    r.back("req:back-1", tenant=COMPANY)
    assert r.last()["data"]["kid"] == "kid-sa-1"
    draft(r)
    assert "kid" not in r.last()["data"]


WRONG = [("missing", None), ("another publish", {"publishId": PID["0.2.0"]}), ("another market", {"countryCode": "AE"}),
         ("another pack", {"packId": "sa_other"}), ("another version", {"version": "0.2.0"}),
         ("another content", {"contentDigest": CD["0.2.0"]}), ("no kind", {"changeKind": None}),
         ("an unknown kind", {"changeKind": "Urgent"}), ("no record", ["changeKind", "urgent"]),
         ("no key", {"kid": None}), ("a key that is no key id", {"kid": "a b"})]


@pytest.mark.parametrize("wrong", [w for _, w in WRONG], ids=[n for n, _ in WRONG])
def test_without_the_record_of_exactly_this_version_nothing_moves(r, wrong):
    """Nobody guesses whether a version was urgent. A first pin also writes the refusal down (ADR-0152 point 7)."""
    record = r.packs.get_record(PID["0.3.0"])
    r.packs.records[PID["0.3.0"]] = {**record, **wrong} if isinstance(wrong, dict) else wrong
    before = world(r)
    refused(upgraded(r), "pack_content_mismatch", False)
    nothing_written(r, before)
    refused(first(r), "pack_content_mismatch", False)
    assert [r.store.pins, r.store.rows, r.store.requests] == before[:3] and r.store.events == []
    new = [e for k, e in r.audit.entries.items() if k not in before[3]]
    assert [(e["action"], e["code"]) for e in new] == [("country_pack.pin.refused", "pack_content_mismatch")]


def test_a_roll_back_needs_the_record_of_the_older_version_too(r):
    upgraded(r)
    r.packs.records[PID["0.2.0"]] = None
    for back in (lambda: r.back("req:back-1", tenant=COMPANY), r.emergency):
        before = world(r)
        refused(back(), "pack_content_mismatch", False)
        nothing_written(r, before)
    assert "stepup:em-1" not in r.reg.stepups.used


def test_an_unreadable_record_costs_no_sign_in(r):
    """Every read of the way back without a schedule comes before the founder's sign-in is spent."""
    upgraded(r)
    r.packs.get_record = lambda publish_id: 1 / 0
    before = world(r)
    refused(r.emergency(), "registry_unavailable", False)
    nothing_written(r, before)
    assert "stepup:em-1" not in r.reg.stepups.used


def follow_up(r, version):
    """The newest index says that a follow-up review of `version` is open; its record says that it was not urgent."""
    r.packs.records.setdefault(PID[version], r.packs.get_record(PID[version]))
    r.index.put({**idx(4), "followUpOpen": [PID[version]]})


def test_an_open_follow_up_of_a_version_that_was_not_urgent_is_a_contradiction(r):
    """Only an urgent version has a follow-up review (ADR-0071 1.6). It costs no sign-in."""
    upgraded(r)
    follow_up(r, "0.2.0")
    before = world(r)
    refused(r.emergency(), "pack_content_mismatch", False)
    nothing_written(r, before)
    assert "stepup:em-1" not in r.reg.stepups.used


def test_the_same_contradiction_in_the_index_just_before_the_write(r):
    write = r.audit.write

    def and_the_index_moves(*entry):
        write(*entry)
        follow_up(r, "0.3.0")

    r.audit.write = and_the_index_moves
    refused(upgraded(r), "pack_content_mismatch", False)
    assert r.pin(COMPANY)["version"] == "0.2.0" and r.store.events == []
    assert [e["phase"] for e in r.audit.entries.values() if e["action"] == "country_pack.pin.upgrade"] == [
        "intent", "aborted"]


# --- back without a schedule (Q-948) -----------------------------------------------------------------------------------

def test_the_event_tells_a_scheduled_roll_back_from_one_without_a_schedule(r):
    rolled_back(r)
    assert r.last()["data"]["emergency"] is False
    r.store.seed_pin(COMPANY, "SA", "sa", "0.3.0", D3, PID["0.3.0"])
    r.emergency()
    assert r.last()["data"]["emergency"] is True
    assert ["emergency" in e["data"] for e in r.store.events] == [False, True, True]


# --- one change, one event ---------------------------------------------------------------------------------------------

def test_the_same_request_twice_at_once_gives_one_pin_and_one_event(r):
    """The second try commits while the first stands just before its write."""
    r.store.on_commit = lambda: upgraded(r)
    out = upgraded(r)
    assert out == upgraded(r) and (r.store.commits, len(r.store.events)) == (1, 1)
    assert r.last()["trace"] == {"audit_id": out["auditId"]} == {"audit_id": r.pin(COMPANY)["auditId"]}


def test_two_founders_at_the_same_moment_leave_one_event(r):
    upgraded(r)
    r.store.on_commit = lambda: r.emergency("req:em-2", "stepup:em-2")
    refused(r.emergency(), "pin_changed", False)
    assert [e["data"]["change_kind"] for e in r.store.events] == ["upgrade", "rollback"]
    assert r.last()["trace"] == {"audit_id": r.pin(COMPANY)["auditId"]}


def test_a_lost_answer_leaves_one_event_and_a_failed_write_none(r):
    upgraded(r)
    r.store.fail_commit = True
    with pytest.raises(OSError):
        r.emergency()
    assert len(r.store.events) == 1
    r.store.fail_commit, r.store.lose_answer = False, True
    assert r.emergency()["status"] == "moved" and r.emergency()["status"] == "moved" and len(r.store.events) == 2


def test_each_pin_has_its_event_and_no_two_share_an_id(r):
    for change in (rolled_back, draft):
        change(r)
    r.schedule("0.3.0")
    r.pin_first(tenant="t_sandbox")
    pins = [p["auditId"] for t in (COMPANY, "t_sandbox") for p in r.store.history[(t, "SA")] if p["auditId"] != "audit:seed"]
    assert sorted(e["trace"]["audit_id"] for e in r.store.events) == sorted(pins) and len(pins) == 4
    assert len({e["event_id"] for e in r.store.events}) == 4
