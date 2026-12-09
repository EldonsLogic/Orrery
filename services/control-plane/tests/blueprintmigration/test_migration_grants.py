"""BPL-047 (Q-87, ADR-0117 Proposed): the control plane migrates a tenant's stored frozen Blueprint revision.

The grant is built only from a verified staff human session with a fresh, spent step-up, the migrator role and an
owner-approved support grant for the tenant; the service reads the stored revision itself, never a caller's copy;
the verifier re-checks everything, the audit record and single use; the result is saved once, audited first."""
import dataclasses
import hashlib
import inspect
import json
import threading

import pytest
from auditstore.fake import FakeTamperer
from conftest import OTHER, STEP, TENANT

from blueprintmigration import MigrationGrantError


def _issue(w, staff=None, gid=None, tenant=TENANT, target="0.2.0", revision=1, bp_id=None):
    staff = staff or w.staff()
    gid = gid or w.support_grant(staff, tenant)
    grant = w.svc.issue(staff, gid, tenant, bp_id or w.bp_id, revision, target)
    return staff, gid, grant


def _code(exc):
    return exc.value.code


def _actions(w, tenant=TENANT):
    return [e.payload()["action"].rsplit(".", 1)[1] for e in w.audit.read(tenant)]


def _sha(doc):
    raw = json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _status(w, grant):
    return w.records.get(grant.audit_ref).status


def _status_ref(w, ref):
    return w.records.get(ref).status


# --- issue -----------------------------------------------------------------------------------------------------

def test_issue_reads_the_stored_revision_and_audits_request_then_issue(w):
    staff, _, grant = _issue(w)
    first, second = w.audit.read(TENANT)
    p = first.payload()
    assert _actions(w) == ["grant_issue_requested", "grant_issued"]
    assert (p["operator"], p["blueprint_id"], p["revision"], p["target_version"], p["previous_build_state"]) == (
        staff.subject, w.bp_id, 1, "0.2.0", "owner_approved")
    assert p["source_sha256"] == _sha(w.stored())
    assert second.payload()["grant_audit_ref"] == grant.audit_ref == f"aud:{TENANT}:0:{first.event_hash}"


@pytest.mark.parametrize("state", ["draft", "live", "future_state", None, 3])
def test_the_stored_state_decides_not_the_caller(w, state):
    w.store(state)
    with pytest.raises(MigrationGrantError) as e:
        _issue(w)
    assert _code(e) == "MGV-005" and w.audit.read(TENANT) == ()


def test_a_missing_or_mismatched_stored_revision_is_refused(w):
    for kw in ({"revision": 2}, {"bp_id": "other-blueprint"}):
        with pytest.raises(MigrationGrantError) as e:
            _issue(w, **kw)
        assert _code(e) == "MGV-005"
    w.store(revision=True)
    with pytest.raises(MigrationGrantError) as e:
        _issue(w)
    assert _code(e) == "MGV-005"


@pytest.mark.parametrize("target", ["0.1.0", "0.0.9"])
def test_a_target_not_above_the_stored_version_is_refused_before_any_write(w, target):
    assert w.stored()["meta"]["schemaVersion"] == "0.1.0"
    with pytest.raises(MigrationGrantError) as e:
        _issue(w, target=target)
    assert _code(e) == "MGV-005" and w.audit.read(TENANT) == () and w.records.count() == 0


@pytest.mark.parametrize("kw", [{"target": ""}, {"target": "0.2"}, {"target": "0.2.0​"}, {"target": 2},
                                {"revision": True}, {"revision": 0}, {"bp_id": "id‮with-bidi"}])
def test_bad_input_is_refused_before_any_write_and_keeps_the_step_up(w, kw):
    staff = w.staff()
    gid = w.support_grant(staff)
    with pytest.raises(MigrationGrantError) as e:
        _issue(w, staff=staff, gid=gid, **kw)
    assert _code(e) == "MGV-005"
    assert w.audit.read(TENANT) == () and w.records.count() == 0
    assert _issue(w, staff=staff, gid=gid)[2].operator == "s-1"


def test_a_customer_token_cannot_issue(w):
    gid = w.support_grant(w.staff())
    with pytest.raises(MigrationGrantError) as e:
        w.svc.issue(w.owner(), gid, TENANT, w.bp_id, 1, "0.2.0")
    assert _code(e) == "MGV-001" and w.audit.read(TENANT) == ()


def test_a_service_principal_or_plain_object_cannot_issue(w):
    gid = w.support_grant(w.staff())
    for caller in (None, "s-1", {"subject": "s-1"}):
        with pytest.raises(MigrationGrantError) as e:
            w.svc.issue(caller, gid, TENANT, w.bp_id, 1, "0.2.0")
        assert _code(e) == "MGV-001"


def test_a_revoked_staff_session_cannot_issue_or_spend(w):
    staff, gid, grant = _issue(w)
    w.idn.revoke_staff_sessions("s-1")
    assert w.svc.verifier(staff, gid, TENANT)(grant) is False
    with pytest.raises(MigrationGrantError) as e:
        w.svc.migrate_stored(staff, gid, TENANT, grant)
    assert _code(e) == "MGV-001"


def test_tenant_binding_needs_an_approved_support_grant_for_that_tenant_and_scope(w):
    staff = w.staff()
    other_tenant = w.support_grant(staff, OTHER)
    wrong_scope = w.support_grant(staff, TENANT, frozenset({"read"}))
    pending = w.support.request(staff, TENANT, "x", frozenset({"blueprint.migrate"}), 600)
    for gid in (other_tenant, wrong_scope, pending, "nope"):
        with pytest.raises(MigrationGrantError) as e:
            w.svc.issue(staff, gid, TENANT, w.bp_id, 1, "0.2.0")
        assert _code(e) == "MGV-002"
    assert w.audit.read(TENANT) == ()


def test_another_staff_members_support_grant_does_not_bind(w):
    gid = w.support_grant(w.staff("s-2"))
    with pytest.raises(MigrationGrantError) as e:
        w.svc.issue(w.staff("s-1"), gid, TENANT, w.bp_id, 1, "0.2.0")
    assert _code(e) == "MGV-002"


@pytest.mark.parametrize("roles", [frozenset(), frozenset({"team_reviewer"}), RuntimeError("down"), {"blueprint_migrator"}])
def test_the_migrator_role_is_required_fail_closed(w, roles):
    staff = w.staff()
    gid = w.support_grant(staff)
    w.staff_roles.roles["s-1"] = roles
    with pytest.raises(MigrationGrantError) as e:
        w.svc.issue(staff, gid, TENANT, w.bp_id, 1, "0.2.0")
    assert _code(e) == "MGV-003"


def test_a_stale_step_up_cannot_issue(w):
    staff = w.staff()
    gid = w.support_grant(staff)
    w.clock.advance(301)
    with pytest.raises(MigrationGrantError) as e:
        w.svc.issue(staff, gid, TENANT, w.bp_id, 1, "0.2.0")
    assert _code(e) == "MGV-004"


def test_one_sign_in_issues_one_grant_whatever_tokens_it_minted(w):
    staff, gid, _ = _issue(w)
    second_token = w.staff("s-1")  # same sign-in time, a new session id
    assert second_token.session_id != staff.session_id and second_token.auth_time == staff.auth_time
    for caller in (staff, second_token):
        with pytest.raises(MigrationGrantError) as e:
            w.svc.issue(caller, gid, TENANT, w.bp_id, 1, "0.2.0")
        assert _code(e) == "MGV-004"
    assert _actions(w) == ["grant_issue_requested", "grant_issued"]


def test_a_failed_audit_write_issues_nothing_and_keeps_the_step_up(w):
    staff = w.staff()
    gid = w.support_grant(staff)
    w.audit.fail_next_write()
    with pytest.raises(MigrationGrantError) as e:
        w.svc.issue(staff, gid, TENANT, w.bp_id, 1, "0.2.0")
    assert _code(e) == "MGV-006" and w.records.count() == 0
    assert w.svc.issue(staff, gid, TENANT, w.bp_id, 1, "0.2.0").operator == "s-1"


def test_a_lost_record_race_leaves_only_the_request_event(w, monkeypatch):
    staff = w.staff()
    gid = w.support_grant(staff)
    monkeypatch.setattr(w.records, "put_new", lambda rec, key: False)
    with pytest.raises(MigrationGrantError) as e:
        w.svc.issue(staff, gid, TENANT, w.bp_id, 1, "0.2.0")
    assert _code(e) == "MGV-004" and _actions(w) == ["grant_issue_requested"]


def test_a_grant_whose_issued_event_and_void_both_failed_is_refused(w, monkeypatch):
    """`grant_issued` cannot be written and the record cannot be voided: the record stays `issued`, but no verifier
    accepts it, because the verifier needs the `grant_issued` event as well as the request event."""
    s2, gid2, model = _issue(w, staff=w.staff("s-2"))  # a valid grant, only to get the grant type
    staff = w.staff("s-1")
    gid = w.support_grant(staff)

    class Flaky:
        def append(self, tenant, payload):
            if payload["action"].endswith(".grant_issued") and payload["grant_audit_ref"] != model.audit_ref:
                raise RuntimeError("audit down")
            return w.audit.append(tenant, payload)

        def read(self, tenant):
            return w.audit.read(tenant)
    w.svc._audit = Flaky()
    monkeypatch.setattr(w.records, "transition", lambda *a: (_ for _ in ()).throw(RuntimeError("down")))
    with pytest.raises(MigrationGrantError) as e:
        w.svc.issue(staff, gid, TENANT, w.bp_id, 1, "0.2.0")
    assert _code(e) == "MGV-006"
    monkeypatch.undo()
    request = w.audit.read(TENANT)[-1]
    ref = f"aud:{TENANT}:{request.seq}:{request.event_hash}"
    assert request.payload()["action"].endswith("grant_issue_requested") and _status_ref(w, ref) == "issued"
    copy_of_grant = dataclasses.replace(model, operator="s-1", audit_ref=ref)
    assert w.svc.verifier(staff, gid, TENANT)(copy_of_grant) is False
    assert _status_ref(w, ref) == "issued"


# --- verify ----------------------------------------------------------------------------------------------------

def test_a_grant_that_was_never_issued_is_refused(w):
    staff, gid, grant = _issue(w)
    forged = dataclasses.replace(grant, audit_ref=f"aud:{TENANT}:0:" + "0" * 64)
    assert w.svc.verifier(staff, gid, TENANT)(forged) is False
    assert _status(w, grant) == "issued"


@pytest.mark.parametrize("field,value", [("operator", "s-2"), ("revision", 2), ("blueprint_id", "other"),
                                         ("target_version", "0.3.0")])
def test_a_grant_altered_after_issue_is_refused(w, field, value):
    staff, gid, grant = _issue(w)
    assert w.svc.verifier(staff, gid, TENANT)(dataclasses.replace(grant, **{field: value})) is False


def test_the_wrong_tenant_is_refused(w):
    staff, gid, grant = _issue(w)
    assert w.svc.verifier(staff, w.support_grant(staff, OTHER), OTHER)(grant) is False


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


def test_an_expired_support_grant_stops_the_verifier(w):
    staff = w.staff()
    gid = w.support_grant(staff, duration=60)
    _, _, grant = _issue(w, staff=staff, gid=gid)
    w.clock.advance(61)  # step-up still fresh, support grant over
    assert w.svc.verifier(staff, gid, TENANT)(grant) is False


def test_a_revoked_support_grant_or_role_stops_the_verifier(w):
    staff, gid, grant = _issue(w)
    w.support.revoke(w.owner(), gid)
    assert w.svc.verifier(staff, gid, TENANT)(grant) is False
    staff, gid, grant = _issue(w, staff=w.staff("s-2"))
    w.staff_roles.roles["s-2"] = frozenset()
    assert w.svc.verifier(staff, gid, TENANT)(grant) is False


def test_a_suspended_tenant_stops_the_run(w):
    staff, gid, grant = _issue(w)
    w.idn.suspend_tenant(TENANT)
    with pytest.raises(MigrationGrantError):
        w.svc.migrate_stored(staff, gid, TENANT, grant)
    assert _status(w, grant) == "issued"


def test_a_removed_audit_event_is_refused(w):
    staff, gid, grant = _issue(w)
    FakeTamperer(w.audit).remove(TENANT, 0)
    assert w.svc.verifier(staff, gid, TENANT)(grant) is False


def test_a_rewritten_audit_event_is_refused(w):
    from auditstore import AuditEvent, canonical_payload, event_hash
    staff, gid, grant = _issue(w)
    old = w.audit.read(TENANT)[0]
    body = canonical_payload({**old.payload(), "target_version": "9.9.9"})
    FakeTamperer(w.audit).replace(TENANT, 0, AuditEvent(TENANT, 0, old.prev_hash, body,
                                                         event_hash(TENANT, 0, old.prev_hash, body)))
    assert w.svc.verifier(staff, gid, TENANT)(grant) is False
    assert _status(w, grant) == "issued"


def test_the_verifier_never_raises_and_returns_exactly_true(w):
    staff, gid, grant = _issue(w)
    v = w.svc.verifier(staff, gid, TENANT)
    for junk in (None, 1, "x", object(), {"audit_ref": grant.audit_ref}):
        assert v(junk) is False
    w.records.fail_all = True
    assert v(grant) is False
    w.records.fail_all = False
    assert v(grant) is True
    assert _actions(w)[-1] == "grant_used"


def test_the_public_verifier_has_no_resume_flag_and_spends_once(w):
    assert list(inspect.signature(w.svc.verifier).parameters) == ["staff", "support_grant_id", "tenant_id"]
    staff, gid, grant = _issue(w)
    v = w.svc.verifier(staff, gid, TENANT)
    assert v(grant) is True and v(grant) is False
    with pytest.raises(TypeError):
        w.svc.verifier(staff, gid, TENANT, resume=True)


def test_spending_is_audited_first_and_a_failed_write_spends_nothing(w):
    staff, gid, grant = _issue(w)
    w.audit.fail_next_write()
    assert w.svc.verifier(staff, gid, TENANT)(grant) is False
    assert _status(w, grant) == "issued"


def test_two_threads_spend_it_once(w):
    staff, gid, grant = _issue(w)
    v = w.svc.verifier(staff, gid, TENANT)
    out, gate = [], threading.Barrier(2)

    def run():
        gate.wait()
        out.append(v(grant))
    threads = [threading.Thread(target=run) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(out) == [False, True]


# --- run and save ----------------------------------------------------------------------------------------------

def test_the_stored_revision_is_migrated_saved_once_and_reset_to_draft(w):
    staff, gid, grant = _issue(w)
    source = _sha(w.stored())
    saved = w.svc.migrate_stored(staff, gid, TENANT, grant)
    assert saved == w.stored() and saved["meta"]["buildState"] == "draft" and saved["x_marker"] == "a"
    assert _actions(w) == ["grant_issue_requested", "grant_issued", "grant_used", "save_requested", "saved"]
    requested, last = (e.payload() for e in w.audit.read(TENANT)[-2:])
    assert requested["source_sha256"] == source and requested["content_sha256"] == _sha(saved) == last["content_sha256"]
    with pytest.raises(MigrationGrantError) as e:
        w.svc.migrate_stored(staff, gid, TENANT, grant)
    assert _code(e) == "MGV-010"


def test_stored_content_changed_after_issue_is_refused_and_the_grant_kept(w):
    staff, gid, grant = _issue(w)
    w.store(state="owner_approved", updatedAt="2026-12-09T00:00:00Z")
    with pytest.raises(MigrationGrantError) as e:
        w.svc.migrate_stored(staff, gid, TENANT, grant)
    assert _code(e) == "MGV-010" and _status(w, grant) == "issued"


def test_a_stored_revision_turned_live_is_refused(w):
    staff, gid, grant = _issue(w)
    w.store("live")
    with pytest.raises(MigrationGrantError) as e:
        w.svc.migrate_stored(staff, gid, TENANT, grant)
    assert _code(e) == "MGV-010" and w.stored()["meta"]["buildState"] == "live"


def test_no_caller_document_or_result_is_accepted(w):
    staff, gid, grant = _issue(w)
    for junk in (w.frozen(), {"blueprint": w.frozen()}, None):
        with pytest.raises(MigrationGrantError) as e:
            w.svc.migrate_stored(staff, gid, TENANT, junk)
        assert _code(e) == "MGV-010"
    assert not hasattr(w.svc, "save_migrated")


def test_a_revision_changed_during_the_run_is_not_overwritten(w):
    """The save is conditional on the stored content still having the hash the run started from."""
    staff, gid, grant = _issue(w)
    STEP["during"] = lambda: w.store("live")
    with pytest.raises(MigrationGrantError) as e:
        w.svc.migrate_stored(staff, gid, TENANT, grant)
    assert _code(e) == "MGV-010" and w.stored()["meta"]["buildState"] == "live"
    assert _status(w, grant) == "used" and _actions(w)[-2:] == ["save_requested", "save_failed"]


def test_a_failed_saved_event_means_stored(w):
    """MGV-006 at the last step: the document is stored and the record saved; only the `saved` event is missing."""
    staff, gid, grant = _issue(w)

    class Flaky:
        def append(self, tenant, payload):
            if payload["action"].endswith(".saved"):
                raise RuntimeError("audit down")
            return w.audit.append(tenant, payload)

        def read(self, tenant):
            return w.audit.read(tenant)
    w.svc._audit = Flaky()
    with pytest.raises(MigrationGrantError) as e:
        w.svc.migrate_stored(staff, gid, TENANT, grant)
    assert _code(e) == "MGV-006" and w.stored()["meta"]["buildState"] == "draft" and _status(w, grant) == "saved"
    assert _actions(w)[-1] == "save_requested"
    with pytest.raises(MigrationGrantError) as e:
        w.svc.migrate_stored(staff, gid, TENANT, grant)
    assert _code(e) == "MGV-010"


def test_a_failed_document_write_is_recorded_and_a_retry_resumes(w):
    staff, gid, grant = _issue(w)
    w.documents.fail_next = True
    with pytest.raises(MigrationGrantError) as e:
        w.svc.migrate_stored(staff, gid, TENANT, grant)
    assert _code(e) == "MGV-007" and w.stored()["meta"]["buildState"] == "owner_approved"
    assert _actions(w)[-2:] == ["save_requested", "save_failed"] and _status(w, grant) == "used"
    assert w.svc.migrate_stored(staff, gid, TENANT, grant)["meta"]["buildState"] == "draft"
    assert _actions(w).count("grant_used") == 1


def test_a_failed_audit_write_on_save_stores_nothing_and_a_retry_resumes(w):
    staff, gid, grant = _issue(w)
    calls = {"n": 0}

    class Flaky:  # the audit store, failing once at save_requested
        def append(self, tenant, payload):
            if payload["action"].endswith("save_requested") and not calls["n"]:
                calls["n"] += 1
                w.audit.fail_next_write()
            return w.audit.append(tenant, payload)

        def read(self, tenant):
            return w.audit.read(tenant)
    w.svc._audit = Flaky()
    with pytest.raises(MigrationGrantError) as e:
        w.svc.migrate_stored(staff, gid, TENANT, grant)
    assert _code(e) == "MGV-006" and w.stored()["meta"]["buildState"] == "owner_approved"
    assert _status(w, grant) == "used"
    assert w.svc.migrate_stored(staff, gid, TENANT, grant)["meta"]["buildState"] == "draft"


def test_content_json_cannot_hold_keeps_the_grant_usable(w):
    staff, gid, grant = _issue(w)
    for bad in (float("nan"), "\ud800"):
        STEP["value"] = bad
        with pytest.raises(MigrationGrantError) as e:
            w.svc.migrate_stored(staff, gid, TENANT, grant)
        assert _code(e) == "MGV-010" and _status(w, grant) == "used"
    STEP["value"] = "a"
    assert w.svc.migrate_stored(staff, gid, TENANT, grant)["x_marker"] == "a"


def test_a_retry_after_the_support_grant_or_session_is_revoked_is_refused(w):
    staff, gid, grant = _issue(w)
    w.documents.fail_next = True
    with pytest.raises(MigrationGrantError):
        w.svc.migrate_stored(staff, gid, TENANT, grant)
    w.support.revoke(w.owner(), gid)
    with pytest.raises(MigrationGrantError) as e:
        w.svc.migrate_stored(staff, gid, TENANT, grant)
    assert _code(e) == "MGV-002"
    w.idn.revoke_staff_sessions("s-1")
    with pytest.raises(MigrationGrantError) as e:
        w.svc.migrate_stored(staff, gid, TENANT, grant)
    assert _code(e) == "MGV-001"
    assert w.stored()["meta"]["buildState"] == "owner_approved"
