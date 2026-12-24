"""CMP-047, second review of #1008 (N1): a company leaves its draft pack without a signed one, by a founder's audited
removal. All data is fictional."""
import json

import pytest

from pu_support import ACC, D3, FDR, OTHER, T0, stamp
from test_first_pins import _row, not_yet, r, schema_errors  # noqa: F401
from test_live_checks import nothing_written, world
from test_pinregistry import FOUNDER, PID, SVC, refused


def remove(r, rid="req:off-1", version="0.1.0", reason="reason:goes-live-in-ae", actor=FOUNDER, tenant="tenant-s"):  # noqa: F811
    return r.first.remove_draft(rid, tenant_id=tenant, country="SA", version=version, reason_ref=reason, actor=actor)


def test_a_company_on_a_draft_goes_live_elsewhere_although_the_market_has_no_approved_version(r):  # noqa: F811
    """The dead end of the review: nothing is approved in Saudi Arabia yet, so `first_pin` is no way out."""
    r.pin_repo()
    assert _row(r, "AE") == not_yet(["SA"], ["first_pin", "remove_draft"])
    refused(r.pin_first(tenant="tenant-s"), "no_approved_version", False)
    row = r.store.rows[("tenant-s", "SA")]
    out = remove(r)
    assert out == {"status": "removed", "fromVersion": "0.1.0", "rowSeq": row["rowSeq"] + 1, "auditId": out["auditId"]}
    now = r.store.rows[("tenant-s", "SA")]
    assert now == {**{k: v for k, v in row.items() if k != "pinSeq"}, "rowSeq": out["rowSeq"], "auditId": out["auditId"],
                   "changedBy": {"actorKind": "staff", "subject": FDR, "tokenId": FOUNDER["tokenId"]}}
    assert schema_errors(r, "tenant-s") == [] and r.reg.current_version("tenant-s", "SA") is None
    assert _row(r, "AE")["status"] == "written"
    refused(r.pin_repo(rid="req:repo-2"), "unsigned_repo_pack", True)  # it has real books now


def test_the_audit_entry_says_who_when_and_why(r):  # noqa: F811
    r.pin_repo()
    entry = r.audit.entries[remove(r)["auditId"]]
    assert (entry["action"], entry["phase"], entry["at"], entry["reasonRef"], entry["actor"]["subject"]) == (
        "country_pack.pin.removed", "intent", stamp(T0), "reason:goes-live-in-ae", FDR)
    assert (entry["tenantId"], entry["countryCode"], entry["source"], entry["fromVersion"], entry["toVersion"]) == (
        "tenant-s", "SA", "repo", "0.1.0", None)


def test_the_company_gets_its_own_event_in_the_same_write(r):  # noqa: F811
    r.pin_repo()
    out = remove(r)
    event = r.store.events[-1]
    assert len(r.store.events) == 2 and event["event_id"] != r.store.events[0]["event_id"]
    assert (event["type"], event["tenant_id"], event["occurred_at"], event["trace"]) == (
        "country_pack.pin_changed", "tenant-s", stamp(T0), {"audit_id": out["auditId"]})
    assert event["data"] == {"country": "SA", "pack_id": "sa", "from_version": "0.1.0", "to_version": None,
                             "source": "repo", "change_kind": "removed", "pin_seq": 1, "site_class": "sandbox"}
    assert not any(private in json.dumps(event) for private in (FDR, FOUNDER["tokenId"], "reason:"))


@pytest.mark.parametrize("fault", ["fail_put", "race"])
def test_a_removal_that_was_not_written_leaves_no_event(r, fault):  # noqa: F811
    r.pin_repo()
    if fault == "fail_put":
        r.store.fail_put = True
        with pytest.raises(OSError):
            remove(r)
    else:
        r.store.on_put_row = lambda: r.store.rows[("tenant-s", "SA")].update(rowSeq=9)
        refused(remove(r), "row_changed", False)
    assert [e["data"]["change_kind"] for e in r.store.events] == ["initial"]


def test_the_number_of_the_next_pin_goes_on(r):  # noqa: F811
    r.pin_repo()
    remove(r)
    out = r.pin_repo(rid="req:repo-2", version="0.2.0")
    assert (out["status"], out["fromVersion"], out["pinSeq"], r.pin("tenant-s")["changeKind"]) == (
        "moved", None, 2, "initial")
    remove(r, rid="req:off-2", version="0.2.0")
    r.schedule("0.3.0")
    assert r.pin_first(tenant="tenant-s")["pinSeq"] == 3 and schema_errors(r, "tenant-s") == []


def test_the_company_is_in_the_signed_rollout_again(r):  # noqa: F811
    r.pin_repo()
    assert "tenant-s" not in [x["tenantId"] for x in r.reg.cohort_rows("SA", "general")]
    remove(r)
    assert "tenant-s" in [x["tenantId"] for x in r.reg.cohort_rows("SA", "general")]
    assert r.reg.companies_on("SA", "0.3.0", D3) == []


@pytest.mark.parametrize("change, code", [
    ({"actor": SVC}, "actor_not_allowed"), ({"actor": {**FOUNDER, "subject": OTHER}}, "actor_not_allowed"),
    ({"actor": {**FOUNDER, "subject": ACC}}, "actor_not_allowed"), ({"reason": None}, "input_invalid"),
    ({"reason": ""}, "input_invalid"), ({"version": None}, "input_invalid")])
def test_it_takes_a_founder_and_a_reason(r, change, code):  # noqa: F811
    r.pin_repo()
    before = world(r)
    refused(remove(r, **change), code, True)
    nothing_written(r, before)


def test_a_signed_pin_is_never_removed(r):  # noqa: F811
    r.schedule("0.3.0")
    assert r.pin_first(tenant="tenant-s")["status"] == "moved"  # still a sandbox company
    before = world(r)
    for tenant, version in (("tenant-s", "0.3.0"), ("tenant-c1", "0.2.0")):
        refused(remove(r, tenant=tenant, version=version), "pin_not_repo", True)
    nothing_written(r, before)


def test_a_production_row_never_loses_its_pin(r):  # noqa: F811
    r.pin_repo()
    r.store.rows[("tenant-s", "SA")]["siteClass"] = "production"  # a damaged record: never without a trace
    refused(remove(r), "pin_not_repo", True)


def test_only_the_draft_that_was_named_is_removed(r):  # noqa: F811
    r.pin_repo(version="0.2.0")
    before = world(r)
    refused(remove(r), "pin_changed", False)
    nothing_written(r, before)


def test_the_same_request_again_changes_nothing(r):  # noqa: F811
    r.pin_repo()
    out = remove(r)
    before = world(r)
    assert remove(r) == {"status": "current", "rowSeq": out["rowSeq"], "auditId": out["auditId"]}
    nothing_written(r, before)


def test_without_its_audit_entry_nothing_is_removed(r):  # noqa: F811
    r.pin_repo()
    r.audit.fail = True
    refused(remove(r), "audit_failed", False)
    r.audit.fail = False
    assert r.reg.current_version("tenant-s", "SA") == "0.1.0"


def test_another_change_of_the_same_company_wins_the_race(r):  # noqa: F811
    r.pin_repo()
    r.store.on_put_row = lambda: r.pin_repo(rid="req:repo-2", version="0.2.0")
    refused(remove(r), "row_changed", False)
    assert r.reg.current_version("tenant-s", "SA") == "0.2.0"
    assert [e["phase"] for e in r.audit.entries.values() if e["action"] == "country_pack.pin.removed"] == [
        "intent", "aborted"]


def test_a_lost_answer_is_looked_up(r):  # noqa: F811
    r.pin_repo()
    r.store.lose_put = True
    assert remove(r)["status"] == "removed" and r.reg.current_version("tenant-s", "SA") is None


def test_a_row_that_names_no_pin_beside_a_signed_one_is_damaged(r):  # noqa: F811
    """Only a draft can be taken away, so this is never read as a company without a pin."""
    r.store.rows[("tenant-g1", "SA")].pop("pinSeq")
    r.schedule("0.3.0")
    refused(r.pin_first(tenant="tenant-g1"), "registry_unavailable", False)
    assert r.pin("tenant-g1")["publishId"] == PID["0.2.0"]


@pytest.mark.parametrize("damage", ["no object", {"pinSeq": "2"}, {"pinSeq": 0}])
def test_a_damaged_record_of_a_removed_draft_stops_the_next_pin(r, damage):  # noqa: F811
    """The next number comes from it, so it is never guessed."""
    r.pin_repo()
    remove(r)
    pins = r.store.pins
    pins[("tenant-s", "SA")] = damage if isinstance(damage, str) else {**pins[("tenant-s", "SA")], **damage}
    refused(r.pin_repo(rid="req:repo-2"), "registry_unavailable", False)
    assert r.store.commits == 1


def test_the_cohort_stays_and_its_schedule_reference_belongs_to_the_cohort_change(r):  # noqa: F811
    r.pin_repo()
    assert r.reg.set_row("req:row-c", tenant_id="tenant-s", country="SA", site_class="sandbox", cohort="canary",
                         schedule_ref="upgrade:any", actor=FOUNDER)["status"] == "written"
    assert remove(r)["status"] == "removed"
    row = r.store.rows[("tenant-s", "SA")]
    assert row["cohort"] == "canary" and "scheduleRef" not in row


def test_every_market_with_a_draft_is_named(r):  # noqa: F811
    r.pin_repo()
    assert _row(r, "EG", site="sandbox")["status"] == "written"
    r.first.repo_packs.packs[("EG", "0.1.0")] = {"packId": "eg", "countryCode": "EG", "version": "0.1.0"}
    assert r.pin_repo(rid="req:repo-eg", country="EG")["status"] == "moved"
    assert _row(r, "AE") == not_yet(["SA", "EG"], ["first_pin", "remove_draft"])
