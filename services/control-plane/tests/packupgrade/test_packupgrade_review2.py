"""CMP-053 review round 2: verified step-ups (items 6, 10), cohort roster at window close (16), tenant ahead of the
target (18)."""
from pu_support import ACC, FDR, FDR2, SVC, World, refused, staff, stamp


def _running():
    w = World()
    return w, w.create()["schedule"]["id"]


# --- item 6: step-up verified by the identity service ------------------------------------------------------------
def test_made_up_step_up_ref_is_refused_everywhere():
    w, sid = _running()
    made_up = {"ref": "stepup:made-up-01", "authTime": stamp(w.now - 5)}
    before = len(w.audit.entries)
    assert refused(w.hold, sid, step_up=made_up) == "PU-012"
    assert refused(w.rollback, sid, step_up=made_up) == "PU-012"
    w.hold(sid)
    assert refused(w.release, sid, step_up=made_up) == "PU-012"
    assert len(w.audit.entries) == before + 1  # only the real hold


def test_someone_elses_step_up_is_refused():
    w, sid = _running()
    founders = w.step_up(subject=FDR)
    assert refused(w.hold, sid, actor=staff(ACC), step_up=founders) == "PU-012"
    assert refused(w.rollback, sid, actor=staff(FDR2), step_up=founders) == "PU-012"
    assert w.store.schedules[sid]["state"] == "scheduled"


def test_freshness_uses_the_verified_auth_time_not_the_callers():
    w, sid = _running()
    stale = w.step_up(subject=ACC, age=900)
    claimed_fresh = {"ref": stale["ref"], "authTime": stamp(w.now - 5)}
    assert refused(w.hold, sid, actor=staff(ACC), step_up=claimed_fresh) == "PU-012"
    assert w.hold(sid, actor=staff(ACC), step_up=w.step_up(subject=ACC))["schedule"]["state"] == "held"


def test_step_up_verifier_error_fails_closed():
    w, sid = _running()
    w.stepups.boom = True
    assert refused(w.hold, sid) == "PU-012"
    assert w.store.schedules[sid]["state"] == "scheduled"


# --- item 10: the accountant's approval is verified as the accountant's ----------------------------------------
def test_founder_naming_the_accountant_without_the_accountants_step_up_is_refused():
    w = World()
    assert refused(w.create, actor=staff(FDR), step_up=w.step_up(subject=FDR)) == "PU-011"
    made_up = {"ref": "stepup:made-up-02", "authTime": stamp(w.now - 5)}
    assert refused(w.create, actor=staff(FDR), step_up=made_up) == "PU-011"
    assert w.audit.entries == {} and w.store.schedules == {}


def test_accountant_step_up_must_be_fresh_and_then_create_succeeds():
    w = World()
    assert refused(w.create, step_up=w.step_up(subject=ACC, age=301)) == "PU-012"
    assert w.create(step_up=w.step_up(subject=ACC))["schedule"]["approval"]["approvedBy"] == ACC
    w2 = World()
    assert w2.create(actor=staff(ACC))["schedule"]["state"] == "scheduled"  # the accountant signs and creates


def test_founder_cannot_sign_as_the_accountant():
    w = World()
    assert refused(w.create, actor=staff(FDR), approver=FDR, step_up=w.step_up(subject=FDR)) == "PU-011"


# --- item 16: the cohort's tenant list is recorded when its window closes --------------------------------------
def test_tenant_added_after_the_window_closed_is_audited_and_left_for_the_next_schedule():
    w, sid = _running()
    w.at(1.5)
    w.advance(sid)  # canary moved in its window
    w.registry.rows.append({"tenantId": "tenant-c3", "countryCode": "SA", "cohort": "canary",
                            "siteClass": "production"})
    w.mover.pins["tenant-c3"] = "0.2.0"
    w.at(4.5)
    out = w.advance(sid)
    s = out["schedule"]
    assert s["state"] == "scheduled" and s["rosters"]["canary"] == {"tenants": ["tenant-c1", "tenant-c2"],
                                                                     "closed": True}
    assert "tenant-c3" in s["lateJoiners"] and "tenant-c3" not in s["moves"]
    e = w.audit.entries[s["lateJoiners"]["tenant-c3"]]
    assert e["action"] == "country_pack.upgrade.tenant_joined_after_window" and e["cohort"] == "canary"
    assert set(out["moved"]) == {"tenant-g1", "tenant-g2"} and w.mover.pins["tenant-c3"] == "0.2.0"
    n = w.actions().count("country_pack.upgrade.tenant_joined_after_window")
    w.at(8.5)
    assert w.advance(sid)["schedule"]["state"] == "completed"
    assert w.actions().count("country_pack.upgrade.tenant_joined_after_window") == n  # audited once


def test_tenant_added_while_the_window_is_open_is_moved():
    w, sid = _running()
    w.at(1.5)
    w.advance(sid)
    w.registry.rows.append({"tenantId": "tenant-c3", "countryCode": "SA", "cohort": "canary",
                            "siteClass": "production"})
    w.mover.pins["tenant-c3"] = "0.2.0"
    w.at(2.5)
    assert w.advance(sid)["moved"] == ["tenant-c3"]
    w.at(4.5)
    assert w.advance(sid)["schedule"]["rosters"]["canary"]["tenants"] == ["tenant-c1", "tenant-c2", "tenant-c3"]


def test_late_joiner_not_recorded_when_its_audit_fails():
    w, sid = _running()
    w.at(1.5)
    w.advance(sid)
    w.registry.rows.append({"tenantId": "tenant-c3", "countryCode": "SA", "cohort": "canary",
                            "siteClass": "production"})
    w.at(4.5)
    w.audit.fail = True
    assert refused(w.advance, sid) == "PU-030"
    assert "tenant-c3" not in w.store.schedules[sid]["lateJoiners"]


# --- item 18: never move a tenant down --------------------------------------------------------------------------
def test_tenant_already_above_the_target_holds_as_tenant_ahead_without_calling_the_mover():
    w, sid = _running()
    w.mover.pins["tenant-c1"] = "0.4.0"
    w.at(1.5)
    s = w.advance(sid)["schedule"]
    assert s["state"] == "held" and s["holdReason"] == "tenant_ahead"
    assert not any(c["tenantId"] == "tenant-c1" for c in w.mover.calls)
    assert w.mover.pins["tenant-c1"] == "0.4.0"
    e = w.audit.entries[s["auditIds"][-1]]
    assert e["reasonCode"] == "tenant_ahead" and e["tenantId"] == "tenant-c1"


def test_create_refuses_a_target_below_a_tenants_pin_in_the_market():
    w = World()
    w.mover.pins["tenant-g2"] = "0.3.0"
    assert refused(w.create, version="0.2.0") == "PU-021"
    assert w.audit.entries == {} and w.store.schedules == {}
    assert w.create(version="0.3.0")["schedule"]["state"] == "scheduled"  # equal is fine


def test_create_pin_read_error_fails_closed():
    w = World()
    w.mover.pins["tenant-g1"] = "not-a-version"
    assert refused(w.create) == "PU-031"
    w2 = World()
    w2.registry.lie = {"tenant-c1": {"countryCode": "AE"}}
    assert refused(w2.create) == "PU-031"


def test_fake_mover_refuses_a_lower_target_like_the_real_one():
    w = World()
    w.mover.pins["tenant-c1"] = "0.3.0"
    r = w.mover.check_upgrade("pinmove:x", tenant_id="tenant-c1", country="SA", target_version="0.2.0",
                              content_digest="d", publish_id="p", schedule_ref="s", actor={}, approval={})
    assert r["status"] == "refused" and w.mover.pins["tenant-c1"] == "0.3.0"


def test_service_advance_unaffected_by_step_up_port():
    w, sid = _running()
    w.stepups.boom = True
    w.at(1.5)
    assert w.advance(sid, actor=SVC)["moved"] == ["tenant-c1", "tenant-c2"]
