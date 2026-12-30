"""CMP-047: where a company's first country pack version comes from, and repo pins for sandbox and test companies
(ADR-0152, Proposed). All data is fictional."""
import copy
import json
from pathlib import Path

import pytest

from packupgrade.fakes import FakeRepoPacks
from packupgrade.firstpins import FirstPins
from packupgrade.repopacks import RepoPackDir
from pu_support import D2, D3, HOUR, OTHER, PACKS, SVC as SVC_ACTOR, T0, pack, stamp
from test_live_checks import STORED, nothing_written, signed_for, world
from test_pinregistry import FOUNDER, PID, SVC, WINDOWS, Reg, _wired, idx, refused

DRAFT = {"kind": "repo_draft", "ref": "review:pr-0001"}
CONTRACTS = Path(__file__).resolve().parents[4] / "contracts"
REPO_PACKS = Path(__file__).resolve().parents[4] / "components" / "compliance" / "country_pack" / "packs"


class New(Reg):
    """A registry with three companies that have no pin yet, and the drafts 0.1.0 and 0.2.0 in the code."""

    def __init__(self):
        super().__init__()
        self.first = FirstPins(self.reg, repo_packs=FakeRepoPacks(
            *({"packId": "sa", "countryCode": "SA", "version": v} for v in ("0.1.0", "0.2.0"))))
        for t, site, cohort in (("t_co_n", "production", "general"), ("t_co_nc", "production", "canary"),
                                ("t_co_s", "sandbox", "general")):
            out = self.reg.set_row("req:row-" + t, tenant_id=t, country="SA", site_class=site, cohort=cohort,
                                   schedule_ref="upgrade:any" if cohort == "canary" else None,
                                   actor=FOUNDER if cohort == "canary" else SVC)
            assert out["status"] == "written"

    def schedule(self, version, state="completed", days=-10, request=None, content=None, **record):
        """A stored schedule the accountant approved, `days` before today."""
        s = self.approved(version, content=content, request=request or "req:create-" + version, state=state,
                          **{"holdReason": None, "createdAt": stamp(T0 + days * 24 * HOUR), **record})
        self.reg.schedules.schedules[s["id"]] = s
        return s

    def pin_first(self, rid="req:first-1", tenant="t_co_n", actor=SVC):
        return self.first.first_pin(rid, tenant_id=tenant, country="SA", actor=actor)

    def pin_repo(self, rid="req:repo-1", tenant="t_co_s", version="0.1.0", approval=DRAFT, actor=FOUNDER, country="SA"):
        return self.first.repo_pin(rid, tenant_id=tenant, country=country, version=version, approval=approval,
                                   actor=actor)


@pytest.fixture
def r():
    return New()


def schema_errors(r, tenant):
    jsonschema = pytest.importorskip("jsonschema")
    referencing = pytest.importorskip("referencing")
    docs = [json.loads(f.read_text(encoding="utf-8")) for f in CONTRACTS.glob("country-pack-*.schema.json")]
    reg = referencing.Registry().with_resources((d["$id"], referencing.Resource.from_contents(d)) for d in docs)
    return [e.message for name, doc in (("pin", r.store.pins[(tenant, "SA")]), ("registry-row", r.store.rows[(tenant, "SA")]))
            for e in jsonschema.Draft202012Validator(
                next(d for d in docs if d["$id"].startswith(f"urn:platform:contract:country-pack-{name}:")),
                registry=reg).iter_errors(doc)]


# --- the first signed version ---------------------------------------------------------------------------------------

def test_a_new_company_gets_the_version_its_market_last_completed(r):
    r.schedule("0.2.0", days=-30)
    s = r.schedule("0.3.0", days=-10)
    out = r.pin_first()
    pin = r.pin("t_co_n")
    assert (out["status"], out["fromVersion"], out["toVersion"], out["pinSeq"]) == ("moved", None, "0.3.0", 1)
    assert (pin["changeKind"], pin["source"], pin["version"], pin["contentDigest"], pin["publishId"]) == (
        "initial", "store", "0.3.0", D3, PID["0.3.0"])
    assert pin["approval"] == {"kind": "accountant_boundary", "ref": "appr:acct-01", "scheduleRef": s["id"]}
    entry = r.audit.entries[pin["auditId"]]
    assert (entry["action"], entry["phase"], entry["fromVersion"], entry["scheduleRef"]) == (
        "country_pack.pin.initial", "intent", None, s["id"])
    assert schema_errors(r, "t_co_n") == []
    assert r.pin_first() == out and r.store.commits == 1  # the same request again


def test_without_a_version_the_accountant_approved_there_is_none(r):
    """0.3.0 is the newest published version. That alone never pins a company."""
    before = world(r)
    refused(r.pin_first(), "no_approved_version", False)
    nothing_written(r, before)


@pytest.mark.parametrize("state", ["scheduled", "held", "rolling_back", "rolled_back", "rollback_blocked",
                                   "rollback_superseded"])
def test_only_a_completed_schedule_gives_its_version(r, state):
    r.schedule("0.2.0", days=-30)
    r.schedule("0.3.0", state=state)
    assert r.pin_first()["toVersion"] == "0.2.0"


def test_a_schedule_for_canary_only_gives_nothing_to_a_general_company(r):
    only = r.schedule("0.3.0")
    only["cohorts"] = WINDOWS[:1]
    refused(r.pin_first(), "no_approved_version", False)


def test_a_schedule_of_another_market_gives_nothing(r):
    r.schedule("0.3.0", countryCode="AE")
    refused(r.pin_first(), "no_approved_version", False)


def test_a_store_that_answers_with_another_markets_schedule_gives_nothing(r):
    """Also when that market's accountant really approved it."""
    s = r.schedule("0.3.0")
    signed_for(r, s, countryCode="AE")
    r.reg.schedules.last_completed = lambda country, cohort: copy.deepcopy(s)
    before = world(r)
    refused(r.pin_first(), "no_approved_version", False)
    nothing_written(r, before)


@pytest.mark.parametrize("change", [{"countryCode": "AE"}, {"tenantId": "t_co_x"}])
def test_a_row_of_another_company_or_market_is_refused(r, change):
    r.schedule("0.3.0")
    r.store.rows[("t_co_n", "SA")].update(change)
    refused(r.pin_first(), "registry_unavailable", False)
    if "countryCode" in change:
        with pytest.raises(ValueError):
            r.reg.cohort_rows("SA", "general")


@pytest.mark.parametrize("change", [{"withdrawn": ("0.3.0",)}, {"floor": "0.3.1"}])
def test_a_completed_version_that_is_no_longer_allowed_gives_nothing(r, change):
    r.schedule("0.3.0")
    r.index.put(idx(4, **change))
    refused(r.pin_first(), "no_approved_version", False)


def test_the_index_must_still_hold_the_approved_content(r):
    r.schedule("0.3.0", content=pack("0.3.0", note="not the published one"))
    refused(r.pin_first(), "target_not_allowed", False)


@pytest.mark.parametrize("tenant, code", [("t_co_n", "follow_up_open"), ("t_co_nc", None)])
def test_an_open_follow_up_keeps_a_first_pin_to_canary(r, tenant, code):
    r.schedule("0.3.0")
    r.index.put({**idx(4), "followUpOpen": [PID["0.3.0"]]})
    out = r.pin_first(tenant=tenant)
    assert out.get("code") == code and (code is not None or out["status"] == "moved")


WAITING = {"state": "held", "holdReason": "tenant_unpinned", "days": 0,
           "rosters": {"canary": {"tenants": ["t_co_c1", "t_co_nc"], "closed": False}}}


def test_the_open_schedule_that_waits_for_a_company_gives_it_its_version(r):
    r.schedule("0.3.0", **WAITING)
    assert r.pin_first(tenant="t_co_nc")["toVersion"] == "0.3.0"


@pytest.mark.parametrize("change", [
    {"state": "scheduled", "holdReason": None}, {"holdReason": "move_failed"}, {"holdReason": "staff"}, {"rosters": {}},
    {"rosters": {"canary": {"tenants": ["t_co_c1"], "closed": False}}},
    {"rosters": {"general": {"tenants": ["t_co_nc"], "closed": False}}}])
def test_an_open_schedule_that_does_not_wait_for_this_company_gives_nothing(r, change):
    r.schedule("0.3.0", **{**WAITING, **change})
    refused(r.pin_first(tenant="t_co_nc"), "no_approved_version", False)


@pytest.mark.parametrize("at, ok", [(-HOUR - 1, False), (-HOUR, True), (24 * HOUR - 1, True), (24 * HOUR, False)])
def test_the_open_schedule_gives_its_version_only_inside_the_window(r, at, ok):
    r.schedule("0.3.0", **WAITING)
    r.now = T0 + at
    out = r.pin_first(tenant="t_co_nc")
    assert out["status"] == "moved" if ok else out["code"] == "no_approved_version"


def test_a_general_company_never_overtakes_the_canary_companies(r):
    """Canary runs; the general company is on no list yet. It gets the version of the last completed schedule."""
    r.schedule("0.3.0", **WAITING)
    refused(r.pin_first(), "no_approved_version", False)
    r.schedule("0.2.0", days=-30)
    assert r.pin_first(rid="req:first-2")["toVersion"] == "0.2.0"


NOT_ABOUT_THE_APPROVAL = ("the scheduler is not moving", "the company's move", "recorded from", "the roll-back has",
                          "the schedule is over")


@pytest.mark.parametrize("name", [n for n in STORED if not n.startswith(NOT_ABOUT_THE_APPROVAL)])
def test_a_first_pin_needs_the_stored_approval_of_exactly_this_version(r, name):
    """The same request can pass later, with another schedule, so none of these is final."""
    change, code = STORED[name]
    change(r.schedule("0.3.0"))
    before = world(r)
    refused(r.pin_first(tenant="t_co_nc"), code, False)
    only_the_refusal_written(r, before, None if code == "approval_invalid" else code)


def refusals(r):
    return [e for e in r.audit.entries.values() if e["action"] == "country_pack.pin.refused"]


def only_the_refusal_written(r, before, code):
    """No pin, row or request; and one audit entry when `code` says that something was changed or tried."""
    entries = {k: e for k, e in r.audit.entries.items() if e["action"] != "country_pack.pin.refused"}
    assert [r.store.pins, r.store.rows, r.store.requests, entries] == before
    assert [e["code"] for e in refusals(r)] == ([code] if code else [])


def test_a_refusal_that_points_to_a_changed_record_is_written_down_once(r):
    """`pack_content_mismatch`: the bytes in the pack store are not the signed ones. Someone has to look at it."""
    s = r.schedule("0.3.0")
    r.packs.packs[D3] = PACKS[D2]
    for _ in range(2):  # the same request again adds nothing
        refused(r.pin_first(), "pack_content_mismatch", False)
    entry, = refusals(r)
    assert {k: entry[k] for k in ("phase", "code", "tenantId", "countryCode", "requestId", "scheduleRef")} == {
        "phase": "refused", "code": "pack_content_mismatch", "tenantId": "t_co_n", "countryCode": "SA",
        "requestId": "req:first-1", "scheduleRef": s["id"]}
    assert entry["actor"]["subject"] == SVC["subject"]


def test_a_refusal_stands_also_when_it_cannot_be_written_down(r):
    r.schedule("0.3.0")
    r.packs.packs[D3] = PACKS[D2]
    r.audit.fail = True
    refused(r.pin_first(), "pack_content_mismatch", False)
    refused(r.pin_repo(tenant="t_co_n"), "unsigned_repo_pack", True)


def test_settings_or_bytes_that_do_not_fit_stop_a_first_pin(r):
    r.schedule("0.3.0")
    r.settings.answers["t_co_n"] = False
    refused(r.pin_first(), "overrides_not_allowed", False)
    r.settings.answers.clear()
    r.packs.packs[D3] = PACKS[D2]
    refused(r.pin_first(), "pack_content_mismatch", False)


def test_a_company_with_a_signed_pin_never_gets_a_first_one_again(r):
    """This would jump over `compatibilityRange` and the canary order."""
    r.schedule("0.3.0")
    refused(r.pin_first(tenant="t_co_g1"), "already_pinned", True)


def test_a_row_that_names_a_pin_nobody_can_find_is_not_a_new_company(r):
    r.schedule("0.3.0")
    r.store.rows[("t_co_n", "SA")]["pinSeq"] = 4
    refused(r.pin_first(), "registry_unavailable", False)


@pytest.mark.parametrize("actor", [{**SVC, "subject": "svc:other"}, {**FOUNDER, "subject": OTHER},
                                   {**FOUNDER, "kind": "member"}])
def test_only_the_scheduler_service_or_a_founder_pins(r, actor):
    r.schedule("0.3.0")
    refused(r.pin_first(actor=actor), "actor_not_allowed", True)
    refused(r.pin_repo(actor=actor), "actor_not_allowed", True)
    assert r.pin_first(actor=FOUNDER)["status"] == "moved"


def test_a_draft_is_pinned_by_a_person_never_by_a_service(r):
    before = copy.deepcopy((r.store.pins, r.store.rows, r.audit.entries))
    refused(r.pin_repo(actor=SVC), "actor_not_allowed", True)
    assert (r.store.pins, r.store.rows, r.audit.entries) == before
    assert r.pin_repo(actor=FOUNDER)["status"] == "moved"


@pytest.mark.parametrize("late, code", [("withdrawn", "no_approved_version"), ("rolled back", "no_approved_version"),
                                        ("a newer one", "no_approved_version")])
def test_what_changes_during_the_audit_write_stops_a_first_pin(r, late, code):
    s, real = r.schedule("0.2.0"), r.audit.write

    def slow(audit_id, entry):
        real(audit_id, entry)
        if entry["phase"] == "intent" and late == "withdrawn":
            r.index.put(idx(4, withdrawn=("0.2.0",)))
        elif entry["phase"] == "intent" and late == "rolled back":
            s["state"] = "rolling_back"
        elif entry["phase"] == "intent":
            r.schedule("0.3.0", days=-1)

    r.audit.write = slow
    refused(r.pin_first(), code, False)
    assert r.pin("t_co_n") is None
    assert [e["phase"] for e in r.audit.entries.values() if e.get("requestId") == "req:first-1"] == ["intent", "aborted"]


def test_two_first_pins_at_once_write_one(r):
    r.schedule("0.3.0")
    r.store.on_commit = lambda: r.pin_first(rid="req:first-other")
    refused(r.pin_first(), "pin_changed", False)
    assert r.pin("t_co_n")["pinSeq"] == 1 and r.store.commits == 1


def test_a_market_without_a_schedule_store_answer_refuses(r):
    r.reg.schedules.last_completed = lambda *a: 1 / 0
    refused(r.pin_first(), "registry_unavailable", False)


# --- repo pins ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("site", ["sandbox", "test"])
def test_a_sandbox_or_test_company_is_pinned_to_a_named_draft_and_moves_both_ways(r, site):
    r.store.rows[("t_co_s", "SA")]["siteClass"] = site
    out = r.pin_repo()
    pin = r.pin("t_co_s")
    assert (out["status"], out["fromVersion"], pin["changeKind"], pin["source"]) == ("moved", None, "initial", "repo")
    assert pin["approval"] == DRAFT and not {"contentDigest", "publishId", "indexSeqAtPin"} & set(pin)
    assert schema_errors(r, "t_co_s") == []
    assert r.pin_repo(rid="req:repo-2")["status"] == "current"
    for n, version in ((3, "0.2.0"), (4, "0.1.0")):  # also back to the older one, by a new pin (assumption 8)
        assert r.pin_repo(rid=f"req:repo-{n}", version=version)["status"] == "moved"
        assert (r.pin("t_co_s")["version"], r.pin("t_co_s")["changeKind"]) == (version, "upgrade")
    assert r.pin("t_co_s")["pinSeq"] == 3 and schema_errors(r, "t_co_s") == []


def test_a_production_company_never_gets_a_repo_pin(r):
    before = world(r)
    refused(r.pin_repo(tenant="t_co_n"), "unsigned_repo_pack", True)
    only_the_refusal_written(r, before, "unsigned_repo_pack")


def not_yet(countries, ways):
    """The refusal of a production row, with what helps and where."""
    return {"status": "refused", "code": "unsigned_repo_pack", "permanent": False, "countryCodes": countries, "ways": ways}


def _row(r, country, site="production", tenant="t_co_s", rid="req:row-live"):
    return r.reg.set_row(rid, tenant_id=tenant, country=country, site_class=site, cohort="general", actor=SVC)


@pytest.mark.parametrize("live", ["AE", "EG", "QA"])
def test_a_company_that_is_in_production_in_any_market_gets_no_draft(r, live):
    """Its row in this market says sandbox, but the company has real books (review of #1008, M1; Q-835)."""
    assert _row(r, live)["status"] == "written"
    before = world(r)
    refused(r.pin_repo(), "unsigned_repo_pack", True)
    only_the_refusal_written(r, before, "unsigned_repo_pack")


def test_a_row_of_another_market_that_is_not_valid_stops_a_draft(r):
    _row(r, "AE", site="sandbox")
    r.store.rows[("t_co_s", "AE")]["siteClass"] = "productoin"
    refused(r.pin_repo(), "registry_unavailable", False)


def test_a_company_on_a_draft_never_gets_a_production_row_in_another_market(r):
    """The other way into the same state. Rows of different site classes alone stay possible (Q-835 is open)."""
    r.pin_repo()
    assert _row(r, "AE") == not_yet(["SA"], ["first_pin", "remove_draft"])
    assert _row(r, "AE", site="sandbox")["status"] == "written"
    r.store.seed_pin("t_co_s", "AE", "ae", "0.2.0", D2, PID["0.2.0"])  # signed there, so only the draft here stops it

    def go_live():
        return r.reg.set_row("req:live-1", tenant_id="t_co_s", country="AE", site_class="production",
                             cohort="general", actor=FOUNDER)

    assert go_live() == not_yet(["SA"], ["first_pin", "remove_draft"])
    r.schedule("0.3.0")
    assert r.pin_first(tenant="t_co_s")["status"] == "moved"  # it leaves the draft for the approved version
    assert _row(r, "QA")["status"] == go_live()["status"] == "written"


@pytest.mark.parametrize("late, code", [("goes live elsewhere", "unsigned_repo_pack"),
                                        ("joins a rollout", "in_open_schedule")])
def test_what_changes_during_the_audit_write_stops_a_draft_pin(r, late, code):
    real = r.audit.write

    def slow(audit_id, entry):
        r.audit.write = real
        real(audit_id, entry)
        if late == "joins a rollout":
            r.schedule("0.3.0", state="scheduled", rosters={"general": {"tenants": ["t_co_s"], "closed": False}})
        else:
            assert _row(r, "AE")["status"] == "written"

    r.audit.write = slow
    assert r.pin_repo()["code"] == code and r.pin("t_co_s") is None
    assert [e["phase"] for e in r.audit.entries.values() if e.get("requestId") == "req:repo-1"][:2] == [
        "intent", "aborted"]


def test_the_site_class_comes_from_the_row_and_a_missing_or_bad_row_refuses(r):
    refused(r.pin_repo(tenant="t_co_none"), "row_missing", False)
    r.store.rows[("t_co_s", "SA")]["siteClass"] = "sandpit"
    refused(r.pin_repo(), "registry_unavailable", False)


def test_a_version_the_code_does_not_hold_is_refused(r):
    refused(r.pin_repo(version="0.3.0"), "repo_pack_missing", False)
    for wrong in ({"version": "0.2.0"}, {"countryCode": "AE"}, {"packId": None}):
        r.first.repo_packs.packs[("SA", "0.1.0")] = {"packId": "sa", "countryCode": "SA", "version": "0.1.0", **wrong}
        refused(r.pin_repo(), "repo_pack_missing", False)
    assert r.pin("t_co_s") is None


@pytest.mark.parametrize("approval", [
    None, {"kind": "repo_draft"}, {**DRAFT, "scheduleRef": "upgrade:any"}, {**DRAFT, "ref": ""},
    {"kind": "accountant_boundary", "ref": "appr:acct-01"}])
def test_a_repo_pin_takes_only_the_draft_approval(r, approval):
    refused(r.pin_repo(approval=approval), "approval_invalid", True)


def test_a_signed_pin_is_never_replaced_by_a_draft(r):
    r.schedule("0.3.0")
    assert r.pin_first(tenant="t_co_s")["status"] == "moved"
    refused(r.pin_repo(), "pin_not_repo", True)


def test_a_sandbox_company_leaves_its_draft_for_the_approved_version_and_can_then_go_live(r):
    r.pin_repo()
    s = r.schedule("0.3.0")

    def go_live(rid):
        return r.reg.set_row(rid, tenant_id="t_co_s", country="SA", site_class="production", cohort="general",
                             actor=FOUNDER)

    assert go_live("req:live-1") == not_yet(["SA"], ["first_pin"])
    out, pin = r.pin_first(tenant="t_co_s"), r.pin("t_co_s")
    assert (out["fromVersion"], pin["version"], pin["pinSeq"], pin["source"]) == ("0.1.0", "0.3.0", 2, "store")
    assert pin["approval"]["scheduleRef"] == s["id"] and schema_errors(r, "t_co_s") == []
    assert go_live("req:live-2")["status"] == "written"


def test_a_company_on_a_draft_is_outside_the_signed_rollout(r):
    """It cannot be moved by a schedule, so it must not hold one (review of #744, finding 3)."""
    assert "t_co_s" in [x["tenantId"] for x in r.reg.cohort_rows("SA", "general")]
    r.pin_repo()
    assert [x["tenantId"] for x in r.reg.cohort_rows("SA", "general")] == ["t_co_g1", "t_co_n"]
    refused(r.up("req:up-1", tenant="t_co_s", expected="0.1.0"), "pin_not_store", True)


def test_a_draft_pin_on_a_production_row_is_not_hidden(r):
    r.pin_repo()
    r.store.rows[("t_co_s", "SA")]["siteClass"] = "production"
    assert "t_co_s" in [x["tenantId"] for x in r.reg.cohort_rows("SA", "general")]


def test_a_company_on_the_list_of_a_running_schedule_gets_no_draft(r):
    r.schedule("0.3.0", state="held", holdReason="tenant_unpinned",
               rosters={"general": {"tenants": ["t_co_s"], "closed": False}})
    refused(r.pin_repo(), "in_open_schedule", False)
    assert r.pin("t_co_s") is None


def test_the_drafts_in_this_repo_are_read_from_their_folder():
    packs = RepoPackDir(REPO_PACKS)
    for country in ("SA", "AE", "EG", "QA"):
        p = packs.pack(country, "0.1.0")
        assert (p["countryCode"], p["version"]) == (country, "0.1.0")
    assert packs.pack("SA", "9.9.9") is None
    with pytest.raises(Exception):
        packs.pack("SA", "../0.1.0")


# --- with the real scheduler ---------------------------------------------------------------------------------------

def test_a_schedule_that_met_a_company_without_a_pin_goes_on_after_its_first_pin():
    w, r = _wired()
    first = FirstPins(r.reg, repo_packs=FakeRepoPacks())
    assert r.reg.set_row("req:row-n", tenant_id="t_co_a", country="SA", site_class="production", cohort="canary",
                         schedule_ref="upgrade:any", actor=FOUNDER)["status"] == "written"
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    held = w.advance(sid)["schedule"]
    assert (held["state"], held["holdReason"]) == ("held", "tenant_unpinned") and r.pin("t_co_a") is None
    out = first.first_pin("req:first-1", tenant_id="t_co_a", country="SA", actor=SVC)
    assert (out["status"], out["toVersion"]) == ("moved", "0.3.0")
    w.release(sid)
    moves = w.advance(sid)["schedule"]["moves"]
    assert (moves["t_co_a"]["status"], moves["t_co_c1"]["status"]) == ("current", "moved")


def test_the_very_first_version_of_a_market_is_tested_by_first_pins():
    """Every canary company got its first pin under this schedule, so none was moved from an older version. In a market
    where no company ever had another version that is the canary test (ADR-0152, question A); in this one t_co_g1 is on
    0.2.0, so general stays closed. All limits: `test_first_version_of_a_market.py`."""
    for other_version in (True, False):
        w, r = _wired()
        for t in ("t_co_c1",) if other_version else ("t_co_c1", "t_co_g1"):
            del r.store.pins[(t, "SA")], r.store.history[(t, "SA")], r.store.rows[(t, "SA")]["pinSeq"]
        sid = w.create()["schedule"]["id"]
        w.at(1.5)
        assert w.advance(sid)["schedule"]["holdReason"] == "tenant_unpinned"
        first = FirstPins(r.reg, repo_packs=FakeRepoPacks())
        assert first.first_pin("req:first-1", tenant_id="t_co_c1", country="SA", actor=SVC)["status"] == "moved"
        w.release(sid)
        w.advance(sid)
        w.at(4.5)
        s = w.advance(sid, actor=SVC_ACTOR)["schedule"]
        assert (s["state"], s["holdReason"]) == ("held", "canary_untested" if other_version else "tenant_unpinned")
        assert (r.pin("t_co_g1") or {}).get("version") == ("0.2.0" if other_version else None)


def test_pins_and_rows_of_the_first_pin_belong_together(r):
    r.schedule("0.3.0")
    r.pin_first()
    row = copy.deepcopy(r.store.rows[("t_co_n", "SA")])
    assert (row["pinSeq"], row["rowSeq"], row["auditId"]) == (1, 2, r.pin("t_co_n")["auditId"])
