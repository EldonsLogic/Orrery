"""BPL-047 (Q-87): the control plane's real verifier for migrating a frozen Blueprint revision.

The grant is built only from a verified staff human session with a fresh, spent step-up, the migrator role and an
owner-approved support grant for the tenant; the verifier re-checks all of it, the audit record and single use."""
import dataclasses

import pytest
from conftest import OTHER, TENANT, registry

from blueprintmigration import MigrationGrantError
from migrate import migrate


def _issue(w, staff=None, gid=None, doc=None, tenant=TENANT, target="0.2.0"):
    staff = staff or w.staff()
    gid = gid or w.support_grant(staff, tenant)
    grant = w.svc.issue(staff, gid, tenant, doc or w.frozen(), target)
    return staff, gid, grant


def _run(w, staff, gid, grant, doc=None, tenant=TENANT):
    return migrate(doc or w.frozen(), "0.2.0", registry=registry(), validate_result=False, allow_non_draft=grant,
                   grant_verifier=w.svc.verifier(staff, gid, tenant))


def _code(exc):
    return exc.value.code


# --- issue -----------------------------------------------------------------------------------------------------

def test_issue_writes_the_audit_record_first_and_binds_the_grant(w):
    staff, _, grant = _issue(w)
    (event,) = w.audit.read(TENANT)
    payload = event.payload()
    assert payload["action"] == "blueprint.migration.grant_issued"
    assert (payload["operator"], payload["blueprint_id"], payload["revision"], payload["target_version"]) == (
        staff.subject, grant.blueprint_id, grant.revision, grant.target_version)
    assert grant.operator == staff.subject and grant.step_up is True
    assert grant.audit_ref == f"aud:{TENANT}:{event.seq}:{event.event_hash}"


def test_a_customer_token_cannot_issue(w):
    gid = w.support_grant(w.staff())
    with pytest.raises(MigrationGrantError) as e:
        w.svc.issue(w.owner(), gid, TENANT, w.frozen(), "0.2.0")
    assert _code(e) == "MGV-001"
    assert w.audit.read(TENANT) == ()


def test_a_service_principal_or_plain_object_cannot_issue(w):
    gid = w.support_grant(w.staff())
    for caller in (None, "s-1", {"subject": "s-1"}):
        with pytest.raises(MigrationGrantError) as e:
            w.svc.issue(caller, gid, TENANT, w.frozen(), "0.2.0")
        assert _code(e) == "MGV-001"


def test_a_revoked_staff_session_cannot_issue_or_spend(w):
    staff, gid, grant = _issue(w)
    w.idn.revoke_staff_sessions("s-1")
    assert w.svc.verifier(staff, gid, TENANT)(grant) is False
    with pytest.raises(MigrationGrantError) as e:
        w.svc.issue(staff, gid, TENANT, w.frozen(), "0.2.0")
    assert _code(e) == "MGV-001"


def test_tenant_binding_needs_an_approved_support_grant_for_that_tenant_and_scope(w):
    staff = w.staff()
    other_tenant = w.support_grant(staff, OTHER)
    wrong_scope = w.support_grant(staff, TENANT, frozenset({"read"}))
    pending = w.support.request(staff, TENANT, "x", frozenset({"blueprint.migrate"}), 600)
    for gid in (other_tenant, wrong_scope, pending, "nope"):
        with pytest.raises(MigrationGrantError) as e:
            w.svc.issue(staff, gid, TENANT, w.frozen(), "0.2.0")
        assert _code(e) == "MGV-002"
    assert w.audit.read(TENANT) == ()


def test_another_staff_members_support_grant_does_not_bind(w):
    gid = w.support_grant(w.staff("s-2"))
    with pytest.raises(MigrationGrantError) as e:
        w.svc.issue(w.staff("s-1"), gid, TENANT, w.frozen(), "0.2.0")
    assert _code(e) == "MGV-002"


@pytest.mark.parametrize("roles", [frozenset(), frozenset({"team_reviewer"}), RuntimeError("down"), {"blueprint_migrator"}])
def test_the_migrator_role_is_required_fail_closed(w, roles):
    staff = w.staff()
    gid = w.support_grant(staff)
    w.staff_roles.roles["s-1"] = roles
    with pytest.raises(MigrationGrantError) as e:
        w.svc.issue(staff, gid, TENANT, w.frozen(), "0.2.0")
    assert _code(e) == "MGV-003"


def test_a_stale_step_up_cannot_issue(w):
    staff = w.staff()
    gid = w.support_grant(staff)
    w.clock.advance(301)
    with pytest.raises(MigrationGrantError) as e:
        w.svc.issue(staff, gid, TENANT, w.frozen(), "0.2.0")
    assert _code(e) == "MGV-004"


def test_one_step_up_issues_one_grant_and_one_audit_event(w):
    staff, gid, _ = _issue(w)
    with pytest.raises(MigrationGrantError) as e:
        w.svc.issue(staff, gid, TENANT, w.frozen("team_reviewed"), "0.2.0")
    assert _code(e) == "MGV-004"
    assert len(w.audit.read(TENANT)) == 1  # a refused repeat writes no grant_issued event


@pytest.mark.parametrize("state", ["draft", "live", "future_state", None, 3])
def test_only_a_pre_live_frozen_revision_gets_a_grant(w, state):
    doc = w.frozen()
    doc["meta"]["buildState"] = state
    staff = w.staff()
    with pytest.raises(MigrationGrantError) as e:
        w.svc.issue(staff, w.support_grant(staff), TENANT, doc, "0.2.0")
    assert _code(e) == "MGV-005"


def test_a_failed_audit_write_issues_nothing_and_keeps_the_step_up(w):
    staff = w.staff()
    gid = w.support_grant(staff)
    w.audit.fail_next_write()
    with pytest.raises(MigrationGrantError) as e:
        w.svc.issue(staff, gid, TENANT, w.frozen(), "0.2.0")
    assert _code(e) == "MGV-006"
    assert w.records.count() == 0
    assert w.svc.issue(staff, gid, TENANT, w.frozen(), "0.2.0").operator == "s-1"


# --- verify ----------------------------------------------------------------------------------------------------

def test_a_real_grant_migrates_once_and_resets_to_draft(w):
    staff, gid, grant = _issue(w)
    r = _run(w, staff, gid, grant)
    assert r.ok and r.requires_reapproval and r.blueprint["meta"]["buildState"] == "draft"
    again = _run(w, staff, gid, grant)
    assert [i.code for i in again.errors] == ["MIG-STATE-003"]


def test_a_grant_that_was_never_issued_is_refused(w):
    staff, gid, grant = _issue(w)
    forged = type(grant)(**{f.name: getattr(grant, f.name) for f in dataclasses.fields(grant)}
                         | {"audit_ref": f"aud:{TENANT}:0:" + "0" * 64})
    assert w.svc.verifier(staff, gid, TENANT)(forged) is False
    assert _run(w, staff, gid, grant).ok  # the real one is untouched


@pytest.mark.parametrize("field,value", [("operator", "s-2"), ("revision", 2), ("blueprint_id", "other"),
                                         ("target_version", "0.3.0")])
def test_a_grant_altered_after_issue_is_refused(w, field, value):
    staff, gid, grant = _issue(w)
    assert w.svc.verifier(staff, gid, TENANT)(dataclasses.replace(grant, **{field: value})) is False


def test_the_wrong_tenant_is_refused(w):
    staff, gid, grant = _issue(w)
    other_gid = w.support_grant(staff, OTHER)
    assert w.svc.verifier(staff, other_gid, OTHER)(grant) is False


def test_another_staff_session_cannot_spend_the_grant(w):
    staff, gid, grant = _issue(w)
    w.clock.advance(1)
    assert w.svc.verifier(w.staff("s-1"), gid, TENANT)(grant) is False  # same person, another sign-in
    s2 = w.staff("s-2")
    assert w.svc.verifier(s2, w.support_grant(s2), TENANT)(grant) is False


def test_a_step_up_gone_stale_before_use_is_refused(w):
    staff, gid, grant = _issue(w)
    w.clock.advance(301)
    assert w.svc.verifier(staff, gid, TENANT)(grant) is False


def test_a_revoked_support_grant_or_role_stops_the_verifier(w):
    staff, gid, grant = _issue(w)
    w.support.revoke(w.owner(), gid)
    assert w.svc.verifier(staff, gid, TENANT)(grant) is False
    staff, gid, grant = _issue(w, staff=w.staff("s-2"))
    w.staff_roles.roles["s-2"] = frozenset()
    assert w.svc.verifier(staff, gid, TENANT)(grant) is False


def test_a_missing_or_rewritten_audit_record_is_refused(w):
    from auditstore.fake import FakeTamperer
    staff, gid, grant = _issue(w)
    FakeTamperer(w.audit).remove(TENANT, 0)
    assert w.svc.verifier(staff, gid, TENANT)(grant) is False


def test_the_verifier_never_raises_and_returns_exactly_true(w):
    staff, gid, grant = _issue(w)
    v = w.svc.verifier(staff, gid, TENANT)
    for junk in (None, 1, "x", object(), {"audit_ref": grant.audit_ref}):
        assert v(junk) is False
    w.records.fail_all = True
    assert v(grant) is False
    w.records.fail_all = False
    assert v(grant) is True


def test_two_concurrent_verifications_spend_it_once(w):
    staff, gid, grant = _issue(w)
    v = w.svc.verifier(staff, gid, TENANT)
    assert [v(grant), v(grant)] == [True, False]


# --- save ------------------------------------------------------------------------------------------------------

def test_saving_a_migrated_document_appends_a_store_record(w):
    staff, gid, grant = _issue(w)
    r = _run(w, staff, gid, grant)
    w.svc.save_migrated(staff, gid, TENANT, r, w.documents)
    saved = w.documents.get(TENANT, grant.blueprint_id, grant.revision)
    assert saved == r.blueprint and saved is not r.blueprint
    requested, last = (e.payload() for e in w.audit.read(TENANT)[-2:])
    assert (requested["action"], last["action"]) == ("blueprint.migration.save_requested", "blueprint.migration.saved")
    assert requested["content_sha256"] == last["content_sha256"]
    assert (last["grant_audit_ref"], last["from_version"], last["to_version"], last["previous_build_state"]) == (
        grant.audit_ref, "0.1.0", "0.2.0", "owner_approved")
    assert len(last["content_sha256"]) == 64


def test_a_migration_is_saved_once(w):
    staff, gid, grant = _issue(w)
    r = _run(w, staff, gid, grant)
    w.svc.save_migrated(staff, gid, TENANT, r, w.documents)
    with pytest.raises(MigrationGrantError) as e:
        w.svc.save_migrated(staff, gid, TENANT, r, w.documents)
    assert _code(e) == "MGV-010"


def test_save_refuses_an_unverified_grant_a_failed_result_or_another_tenant(w):
    staff, gid, grant = _issue(w)
    failed = migrate(w.frozen(), "0.2.0", registry=registry(), validate_result=False, allow_non_draft=grant)
    with pytest.raises(MigrationGrantError) as e:
        w.svc.save_migrated(staff, gid, TENANT, failed, w.documents)
    assert _code(e) == "MGV-010"
    r = _run(w, staff, gid, grant)
    with pytest.raises(MigrationGrantError) as e:
        w.svc.save_migrated(staff, w.support_grant(staff, OTHER), OTHER, r, w.documents)
    assert _code(e) == "MGV-010"
    r.blueprint["meta"]["buildState"] = "owner_approved"  # tampered after migrate
    with pytest.raises(MigrationGrantError) as e:
        w.svc.save_migrated(staff, gid, TENANT, r, w.documents)
    assert _code(e) == "MGV-010"
    assert w.documents.get(TENANT, grant.blueprint_id, grant.revision) is None


def test_a_failed_document_write_is_recorded_and_the_save_can_be_retried(w):
    staff, gid, grant = _issue(w)
    r = _run(w, staff, gid, grant)
    w.documents.fail_next = True
    with pytest.raises(MigrationGrantError) as e:
        w.svc.save_migrated(staff, gid, TENANT, r, w.documents)
    assert _code(e) == "MGV-007"
    assert w.documents.get(TENANT, grant.blueprint_id, grant.revision) is None
    assert [ev.payload()["action"] for ev in w.audit.read(TENANT)][-2:] == [
        "blueprint.migration.save_requested", "blueprint.migration.save_failed"]
    w.svc.save_migrated(staff, gid, TENANT, r, w.documents)
    assert w.documents.get(TENANT, grant.blueprint_id, grant.revision) == r.blueprint


def test_a_failed_audit_write_on_save_stores_nothing(w):
    staff, gid, grant = _issue(w)
    r = _run(w, staff, gid, grant)
    w.audit.fail_next_write()
    with pytest.raises(MigrationGrantError) as e:
        w.svc.save_migrated(staff, gid, TENANT, r, w.documents)
    assert _code(e) == "MGV-006"
    assert w.documents.get(TENANT, grant.blueprint_id, grant.revision) is None
