"""CMP-047: what the registry reads live before a pin moves: the signed pack's own upgrade policy, the company's
settings, the accountant's approval stored for exactly this version, and the newest index. All data is fictional."""
import copy

import pytest

from packupgrade import approval_statement
from pu_support import ACC, D2, D3, FDR, HOUR, OTHER, PACKS, T0, pack, stamp
from test_pinregistry import BOUNDARY, FOUNDER, PID, SCHED, SVC, WINDOWS, Reg, _wired, idx, refused

BAD_POLICY = {
    "the range starts above the current version": ({"low": "0.2.1"}, "outside_compatibility_range"),
    "the range ends at the current version": ({"high": "0.2.0"}, "outside_compatibility_range"),
    "a migration is needed": ({"migration": True}, "migration_required"),
    "migration is not a plain false": ({"migration": 0}, "migration_required"),
    "no policy": ({"upgradePolicy": None}, "migration_required"),
    "no range": ({"upgradePolicy": {"migrationRequired": False}}, "outside_compatibility_range"),
    "a range in another form": ({"upgradePolicy": {"migrationRequired": False, "compatibilityRange": "*"}},
                                "outside_compatibility_range"),
}

DAY = 24 * HOUR

@pytest.fixture
def r():
    return Reg()


def publish(r, version, cd, seq=4):
    """`version` stands in the newest signed index with this content."""
    new = idx(seq)
    new["published"] = [e for e in new["published"] if e["version"] != version] + [
        {"version": version, "contentDigest": cd, "publishId": PID[version]}]
    r.index.put(new)
    return cd


def nothing_written(r, before):
    assert [r.store.pins, r.store.rows, r.store.requests, r.audit.entries] == before


def world(r):
    return copy.deepcopy([r.store.pins, r.store.rows, r.store.requests, r.audit.entries])


# --- the policy of the signed pack ------------------------------------------------------------------------------

@pytest.mark.parametrize("name", BAD_POLICY)
def test_a_forward_move_needs_a_target_that_may_be_upgraded_from_the_current_version(r, name):
    change, code = BAD_POLICY[name]
    cd = publish(r, "0.3.0", pack("0.3.0", note=name, **{"low": "0.1.0", **change}))
    before = world(r)
    refused(r.up("req:up-1", content=cd), code, True)
    nothing_written(r, before)


@pytest.mark.parametrize("low, high", [("0.2.0", "0.2.1"), ("0.1.0", "0.10.0")])
def test_the_range_holds_its_lower_end_and_compares_numbers_not_text(r, low, high):
    cd = publish(r, "0.3.0", pack("0.3.0", low=low, high=high))
    assert r.up("req:up-1", content=cd)["status"] == "moved"


@pytest.mark.parametrize("name", BAD_POLICY)
def test_a_roll_back_is_judged_by_the_version_the_company_leaves(r, name):
    """The policy of the older version is not used: it was signed before the newer one existed."""
    change, code = BAD_POLICY[name]
    bad = pack("0.3.0", note=name, **{"low": "0.1.0", **change})
    r.store.seed_pin("t_co_c1", "SA", "sa", "0.3.0", bad, PID["0.3.0"])
    before = world(r)
    refused(r.back("req:back-1", content=bad), code, True)
    nothing_written(r, before)


def test_a_roll_back_ignores_the_older_versions_own_policy(r):
    r.up("req:up-1")
    publish(r, "0.2.0", pack("0.2.0", low="0.1.0", high="0.1.1", migration=True))
    assert r.back("req:back-1")["status"] == "moved"


@pytest.mark.parametrize("kind", ["policy", "migration"])
def test_a_roll_back_the_pack_forbids_ends_the_company_blocked_and_frees_the_market(kind):
    """ADR-0093 section 6: retrying can never help, so the company ends `rollback_blocked`, on the target, visible."""
    w, r = _wired()
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    w.advance(sid)
    bad = pack("0.3.0", low="0.2.5" if kind == "policy" else "0.1.0", migration=kind == "migration")
    r.store.pins[("t_co_c1", "SA")]["contentDigest"] = bad
    for m in r.store.schedule_moves.values():
        m["contentDigest"] = bad
    w.store.schedules[sid]["contentDigest"] = bad
    w.rollback(sid)
    s = w.advance(sid)["schedule"]
    assert (s["state"], s["moves"]["t_co_c1"]["status"]) == ("rollback_blocked", "rollback_blocked")
    assert r.pin()["version"] == "0.3.0" and w.store.open_schedule("SA") is None


# --- the bytes must be the signed content -----------------------------------------------------------------------

def _other_bytes(files):
    return {**files, "evidence.json": b'{"changed": true}'}


@pytest.mark.parametrize("which", [D3, D2])
@pytest.mark.parametrize("bad, code", [
    (lambda f: None, "registry_unavailable"), (_other_bytes, "pack_content_mismatch"),
    (lambda f: {"pack.json": f["pack.json"]}, "pack_content_mismatch"),
    (lambda f: {**f, "pack.json": b"not json"}, "pack_content_mismatch"),
    (lambda f: PACKS[pack("0.1.0", note="another version")], "pack_content_mismatch")])
def test_pack_bytes_that_are_not_the_signed_content_move_nothing(r, which, bad, code):
    """A forward move reads the target, a roll-back both versions. The store may be repaired, so none is final."""
    r.up("req:up-1") if which == D2 else None
    r.packs.packs[which] = bad(PACKS[which])
    before = world(r)
    refused(r.back("req:back-1") if which == D2 else r.up("req:up-1"), code, False)
    nothing_written(r, before)
    r.packs.packs[which] = PACKS[which]
    assert (r.back("req:back-1") if which == D2 else r.up("req:up-1"))["status"] == "moved"


def test_an_unreadable_pack_store_refuses(r):
    r.packs.boom = True
    refused(r.up("req:up-1"), "registry_unavailable", False)


@pytest.mark.parametrize("back", [False, True])
def test_another_pack_under_the_same_version_number_is_refused(r, back):
    """A company never changes packs by a version move."""
    version = "0.2.0" if back else "0.3.0"
    if back:
        r.up("req:up-1")
    cd = publish(r, version, pack(version, packId="sa_other"))
    refused(r.back("req:back-1") if back else r.up("req:up-1", content=cd), "pack_content_mismatch", False)


# --- the company's own settings ----------------------------------------------------------------------------------

@pytest.mark.parametrize("answer, code", [(False, "overrides_not_allowed"), (None, "registry_unavailable"),
                                          ("yes", "registry_unavailable"), (1, "registry_unavailable"),
                                          (0, "registry_unavailable")])
def test_settings_the_target_does_not_allow_stop_a_move_until_they_change(r, answer, code):
    r.settings.answers["t_co_c1"] = answer
    before = world(r)
    refused(r.up("req:up-1"), code, False)
    nothing_written(r, before)
    del r.settings.answers["t_co_c1"]
    assert r.up("req:up-1")["status"] == "moved"
    assert r.settings.asked[-1] == ("t_co_c1", "SA", "0.3.0")


def test_settings_are_checked_against_the_older_version_on_a_roll_back(r):
    r.up("req:up-1")
    r.settings.answers["t_co_c1"] = False
    refused(r.back("req:back-1"), "overrides_not_allowed", False)
    assert r.settings.asked[-1] == ("t_co_c1", "SA", "0.2.0") and r.pin()["version"] == "0.3.0"


def test_unreadable_settings_refuse(r):
    r.settings.boom = True
    refused(r.up("req:up-1"), "registry_unavailable", False)


# --- the accountant's approval is the stored one, for exactly this version -----------------------------------------

def _approval(**change):
    return lambda s: s["approval"].update(change)


STORED = {
    "no approval stored": (lambda s: s.update(approval=None), "approval_missing"),
    "a part of it missing": (lambda s: s["approval"].pop("requestId"), "approval_missing"),
    "another kind": (_approval(kind="founder_rollback"), "approval_missing"),
    "a founder signed for the accountant": (_approval(approvedBy=FDR), "approval_invalid"),
    "someone who is no accountant": (_approval(approvedBy=OTHER), "approval_invalid"),
    "another step-up": (_approval(stepUpRef="stepup:other"), "approval_not_bound"),
    "another request": (_approval(requestId="req:other"), "approval_not_bound"),
    "windows changed after the approval": (lambda s: s.update(cohorts=WINDOWS[:1]), "approval_not_bound"),
    "another target": (lambda s: s.update(targetVersion="0.2.0"), "approval_not_bound"),
    "another content": (lambda s: s.update(contentDigest=D2), "approval_not_bound"),
    "another publish": (lambda s: s.update(publishId=PID["0.2.0"]), "approval_not_bound"),
    "copied under another id": (lambda s: s.update(id="upgrade:other"), "approval_not_bound"),
    "the scheduler is not moving this company": (lambda s: s["moves"].clear(), "approval_not_bound"),
    "the company's move has ended": (lambda s: s["moves"]["t_co_c1"].update(status="failed"), "approval_not_bound"),
    "recorded from another version": (lambda s: s["moves"]["t_co_c1"].update(fromVersion="0.1.0"),
                                      "approval_not_bound"),
    "the roll-back has begun": (lambda s: s.update(state="rolling_back"), "schedule_ended"),
    "the schedule is over": (lambda s: s.update(state="completed"), "schedule_ended"),
}


@pytest.mark.parametrize("name", STORED)
def test_the_registry_refuses_any_other_accountant_approval_and_writes_nothing(r, name):
    change, code = STORED[name]
    before = world(r)
    refused(r.up("req:up-1", change=change), code, True)
    nothing_written(r, before)


def test_a_call_that_names_another_approval_than_the_stored_one_is_refused(r):
    refused(r.up("req:up-1", approval={**BOUNDARY, "ref": "appr:made-up"}), "approval_not_bound", True)


def test_an_approval_for_another_version_does_not_carry_over(r):
    """The accountant approved 0.2.0; the record and its digest now say 0.3.0, as someone with write access could."""
    def swap(s):
        s["approval"] = r.approved("0.2.0")["approval"]
        s["approval"]["statementDigest"] = approval_statement("SA", "0.3.0", D3, PID["0.3.0"], WINDOWS, "appr:acct-01",
                                                              "req:create-given")
    refused(r.up("req:up-1", change=swap), "approval_not_bound", True)


def signed_for(r, s, **other):
    """Changes the stored schedule and has the accountant of its market really approve it as it is now."""
    s.update(other)
    a = s["approval"]
    statement = approval_statement(s["countryCode"], s["targetVersion"], s["contentDigest"], s["publishId"],
                                   s["cohorts"], a["ref"], a["requestId"])
    a["stepUpRef"] = "stepup:" + statement[7:23]
    r.reg.trusted.accountants[(s["countryCode"], ACC)] = "Fictional Accountant"
    r.reg.stepups.add(a["stepUpRef"], ACC, stamp(T0))
    assert r.reg.stepups.consume(a["stepUpRef"], ACC, statement)


@pytest.mark.parametrize("other", [{"countryCode": "AE"}, {"targetVersion": "0.2.0"}, {"contentDigest": D2},
                                   {"publishId": PID["0.2.0"]}])
def test_a_genuine_approval_for_something_else_moves_nothing(r, other):
    """Nothing is forged here: the approval is whole, but the call asks for another market, version or content."""
    before = world(r)
    refused(r.up("req:up-1", change=lambda s: signed_for(r, s, **other)), "approval_not_bound", True)
    nothing_written(r, before)
    assert r.up("req:up-1", change=lambda s: signed_for(r, s))["status"] == "moved"


# --- the cohort and the window that the accountant approved ---------------------------------------------------------

WHEN = {
    "the last second before the canary window": ("t_co_c1", -HOUR - 1, "window_not_open"),
    "the start of the canary window": ("t_co_c1", -HOUR, None),
    "the last second of the canary window": ("t_co_c1", DAY - 1, None),
    "the end of the canary window": ("t_co_c1", DAY, "window_ended"),
    "a general company in the canary window": ("t_co_g1", 0, "window_not_open"),
    "the start of the general window": ("t_co_g1", 4 * DAY, None),
    "the end of the general window": ("t_co_g1", 5 * DAY, "window_ended"),
}


@pytest.mark.parametrize("name", WHEN)
def test_a_forward_move_needs_the_open_window_of_the_companys_own_cohort(r, name):
    tenant, seconds, code = WHEN[name]
    r.now, before = T0 + seconds, world(r)
    out = r.up("req:up-1", tenant=tenant)
    if code is None:
        assert out["status"] == "moved"
    else:
        refused(out, code, code == "window_ended")  # a window opens later, a closed one never opens again
        nothing_written(r, before)


def test_the_registry_row_names_the_cohort_and_not_the_schedule_record(r):
    before = world(r)
    refused(r.up("req:up-1", tenant="t_co_g1", change=lambda s: s["moves"]["t_co_g1"].update(cohort="canary")),
            "window_not_open", False)
    nothing_written(r, before)


def test_a_schedule_without_the_companys_cohort_moves_nothing(r):
    r.now, before = T0 + 4 * DAY, world(r)
    refused(r.up("req:up-1", tenant="t_co_g1", change=lambda s: signed_for(r, s, cohorts=WINDOWS[:1])),
            "approval_not_bound", True)
    nothing_written(r, before)


@pytest.mark.parametrize("wrong", ["2030-03-18", "2030-13-45T99:00:00Z", "203\u0660-03-18T17:46:40Z", None, 5])
@pytest.mark.parametrize("which", ["start", "end"])
def test_a_window_without_a_clear_time_is_never_open(r, which, wrong):
    before = world(r)
    windows = [{**WINDOWS[0], which: wrong}, WINDOWS[1]]
    refused(r.up("req:up-1", change=lambda s: signed_for(r, s, cohorts=windows)), "approval_not_bound", True)
    nothing_written(r, before)


def test_a_window_that_ends_during_the_audit_write_stops_the_move(r):
    real = r.audit.write

    def slow(audit_id, entry):
        real(audit_id, entry)
        r.now = T0 + DAY
    r.audit.write = slow
    refused(r.up("req:up-1"), "window_ended", True)
    assert r.pin()["version"] == "0.2.0" and [e["phase"] for e in list(r.audit.entries.values())[-2:]] == [
        "intent", "aborted"]


def test_a_move_that_landed_is_still_answered_after_its_window(r):
    out = r.up("req:up-1")
    r.now = T0 + DAY
    assert r.up("req:up-1") == out and r.store.commits == 1


def test_a_call_that_arrives_after_the_window_moves_nothing_and_holds_the_schedule():
    w, r = _wired()
    sid = w.create()["schedule"]["id"]
    w.at(2.9)
    real = r.reg.check_upgrade

    def late(*a, **k):
        w.at(3)
        return real(*a, **k)
    r.reg.check_upgrade = late
    s = w.advance(sid)["schedule"]
    m = s["moves"]["t_co_c1"]
    assert (s["state"], s["holdReason"], m["status"], m["refusalCode"]) == ("held", "move_failed", "failed", "window_ended")
    assert m["permanent"] is True and r.pin()["version"] == "0.2.0"


def test_an_accountant_who_is_also_a_founder_approves_nothing(r):
    r.reg.trusted.founders[ACC] = "fictional-login"
    refused(r.up("req:up-1"), "approval_invalid", True)


def test_a_schedule_of_another_market_or_none_is_refused(r):
    refused(r.up("req:up-1", change=lambda s: s.update(countryCode="AE")), "approval_invalid", True)
    out = r.reg.check_upgrade("req:up-2", tenant_id="t_co_c1", country="SA", target_version="0.3.0",
                              content_digest=D3, publish_id=PID["0.3.0"], schedule_ref=SCHED, actor=FOUNDER,
                              approval=BOUNDARY, expected_version="0.2.0")
    refused(out, "approval_missing", True)


def test_a_held_schedule_refuses_until_it_is_released(r):
    refused(r.up("req:up-1", change=lambda s: s.update(state="held")), "schedule_held", False)
    assert r.up("req:up-1")["status"] == "moved"


def test_an_unreadable_step_up_service_refuses(r):
    def down(s):
        r.reg.stepups.boom = True
    refused(r.up("req:up-1", change=down), "registry_unavailable", False)


# --- the same again just before the write (review of #744, finding 2) ------------------------------------------------

@pytest.mark.parametrize("name, code", [("held", "schedule_held"), ("withdrawn", "target_not_allowed"),
                                        ("floor raised", "target_not_allowed"), ("follow-up", "follow_up_open")])
def test_what_changes_during_the_audit_write_stops_a_forward_move(r, name, code):
    tenant = "t_co_g1" if name == "follow-up" else "t_co_c1"
    r.now = T0 + 4 * DAY if name == "follow-up" else T0  # a follow-up stops the general cohort only
    late = {"withdrawn": idx(4, withdrawn=("0.3.0",)), "floor raised": idx(4, floor="0.3.1"),
            "follow-up": {**idx(4), "followUpOpen": [PID["0.3.0"]]}}
    real, pins = r.audit.write, copy.deepcopy(r.store.pins)

    def slow(audit_id, entry):
        real(audit_id, entry)
        if entry["phase"] == "intent" and name == "held":
            r.reg.schedules.schedules[SCHED]["state"] = "held"
        elif entry["phase"] == "intent":
            r.index.put(late[name])

    r.audit.write = slow
    assert r.up("req:up-1", tenant=tenant)["code"] == code
    assert r.store.pins == pins and r.store.get_request("req:up-1") is None
    assert [e["phase"] for e in r.audit.entries.values() if e.get("requestId") == "req:up-1"] == ["intent", "aborted"]


def test_an_older_version_withdrawn_during_the_audit_write_stops_the_roll_back(r):
    r.up("req:up-1")
    real = r.audit.write

    def slow(audit_id, entry):
        real(audit_id, entry)
        r.index.put(idx(4, withdrawn=("0.2.0",)))

    r.audit.write = slow
    refused(r.back("req:back-1"), "target_not_allowed", True)
    assert r.pin()["version"] == "0.3.0"


def test_the_pin_names_the_index_it_was_last_checked_against(r):
    real = r.audit.write

    def slow(audit_id, entry):
        real(audit_id, entry)
        r.index.put(idx(4))

    r.audit.write = slow
    assert r.up("req:up-1")["status"] == "moved" and r.pin()["indexSeqAtPin"] == 4


# --- records that are not valid (review of #744, findings 1, 7, 8, 10, 11) --------------------------------------------

@pytest.mark.parametrize("bad", [
    {"withdrawn": ["0.3.0"]}, {"withdrawn": [{"version": None}]}, {"published": [{"version": "0.3.0"}]},
    {"published": [{"version": "0.3.0", "contentDigest": D3, "publishId": "x"}]}, {"followUpOpen": None}])
def test_an_index_with_an_entry_that_is_not_valid_refuses(r, bad):
    r.index.put({**idx(4), **bad})
    refused(r.up("req:up-1"), "registry_unavailable", False)


@pytest.mark.parametrize("version", ["0.3.0", "0.2.0"])
def test_a_withdrawn_version_is_withdrawn_also_when_it_is_still_listed_as_published(r, version):
    back = version == "0.2.0"
    if back:
        r.up("req:up-1")
    r.index.put({**idx(4), "withdrawn": idx(4, withdrawn=(version,))["withdrawn"]})
    refused(r.back("req:back-1") if back else r.up("req:up-1"), "target_not_allowed", True)


def test_another_index_at_the_floors_number_refuses(r):
    r.index.put(idx(3, floor="0.2.0"))
    refused(r.up("req:up-1"), "registry_unavailable", False)


def test_a_floor_is_never_set_again_to_another_index_of_the_same_number(r):
    r.index.put(idx(3, floor="0.2.0"))
    refused(r.reg.raise_floor("req:floor-2", country="SA", min_index_seq=3, actor=FOUNDER), "floor_equivocation", True)


@pytest.mark.parametrize("where, change", [
    ("rows", {"tenantId": "t_co_g1"}), ("rows", {"countryCode": "AE"}), ("rows", {"pinSeq": 2}),
    ("pins", {"tenantId": "t_co_g1"}), ("pins", {"countryCode": "AE"}), ("pins", {"source": "else"})])
def test_a_row_and_a_pin_that_do_not_belong_together_refuse(r, where, change):
    getattr(r.store, where)[("t_co_c1", "SA")].update(change)
    refused(r.up("req:up-1"), "registry_unavailable", False)


def test_a_company_member_with_a_founders_subject_may_not_move_a_pin(r):
    refused(r.up("req:up-1", actor={**FOUNDER, "kind": "member"}), "actor_not_allowed", True)


def test_a_store_write_that_failed_with_readable_records_raises_and_is_no_refusal(r):
    r.store.fail_put = True
    with pytest.raises(OSError):
        r.reg.set_row("req:row-u", tenant_id="t_co_g1", country="SA", site_class="production", cohort="general",
                      actor=SVC)


def test_only_staff_change_the_site_class_and_only_on_a_pin_of_this_company(r):
    def row(rid, site, actor):
        return r.reg.set_row(rid, tenant_id="t_co_t", country="SA", site_class=site, cohort="general", actor=actor)

    row("req:row-1", "sandbox", SVC)
    r.store.seed_pin("t_co_t", "SA", "sa", "0.2.0", D2, PID["0.2.0"])
    refused(row("req:row-2", "test", SVC), "actor_not_allowed", True)
    refused(row("req:row-3", "production", SVC), "actor_not_allowed", True)
    r.store.pins[("t_co_t", "SA")]["tenantId"] = "t_co_g1"
    refused(row("req:row-4", "production", FOUNDER), "registry_unavailable", False)
    r.store.pins[("t_co_t", "SA")]["tenantId"] = "t_co_t"
    assert row("req:row-5", "test", FOUNDER)["status"] == row("req:row-6", "production", FOUNDER)["status"] == "written"


def test_a_registry_row_that_is_not_valid_is_never_skipped_silently(r):
    r.store.rows[("t_co_g1", "SA")]["cohort"] = "generl"
    with pytest.raises(ValueError):
        r.reg.cohort_rows("SA", "canary")


def test_the_stored_approval_time_is_not_judged_again(r):
    """As for the roll-back (Q-792): the accountant signed once, days before the general window."""
    assert r.reg.stepups.verify(r.approved("0.3.0")["approval"]["stepUpRef"], ACC) == stamp(T0)
    r.now = T0 + 5 * DAY - 1
    assert r.up("req:up-1", tenant="t_co_g1")["status"] == "moved"
