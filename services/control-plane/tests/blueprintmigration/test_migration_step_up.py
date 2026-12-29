"""SEC-026 (ADR-0047 F2): a migration grant is paid with a single-use step-up ticket bound to the session, the tenant, the
support grant and the stored revision the operator was shown. Tickets come from the real MfaService."""
import dataclasses
import hashlib
import json

import pytest
from conftest import OTHER, TENANT

from blueprintmigration import MigrationGrantError, MigrationGrantService, issue_binding
from blueprintmigration.fakes import content_sha256
from identity import IdentityError
from identity.mfa.stepup import ticket_hash, ticket_ref


def ready(w):
    staff = w.staff()
    return staff, w.support_grant(staff)


def issue(w, staff, gid, ticket):
    return w.svc.issue(staff, gid, TENANT, w.bp_id, 1, "0.2.0", ticket)


def refused(w, fn, want="MGV-004"):
    with pytest.raises(MigrationGrantError) as e:
        fn()
    assert (e.value.code, w.records.count()) == (want, 0)
    assert not [x for x in w.audit.read(TENANT) if x.payload()["action"].endswith("grant_issue_requested")]


def spent(w, claims, ticket, binding):
    try:
        w.mfa.svc.redeem_step_up(claims, ticket, *binding)
    except IdentityError as e:
        assert e.code == "IDN-065"
        return True
    return False


def test_a_ticket_pays_for_one_grant_and_the_trail_names_it(w):
    staff, gid = ready(w)
    b = w.binding(gid)
    t = w.ticket(staff, b)
    grant = issue(w, staff, gid, t)
    p = w.audit.read(TENANT)[0].payload()
    assert (p["step_up_ref"], p["issued_at"]) == (ticket_ref(t), w.clock())
    assert t not in repr(p) and ticket_hash(t) not in repr(p) and spent(w, staff, t, b)
    with pytest.raises(MigrationGrantError) as e:
        issue(w, staff, gid, t)
    assert e.value.code == "MGV-004" and w.records.count() == 1
    assert w.svc.migrate_stored(staff, gid, TENANT, grant)["meta"]["buildState"] == "draft"


def test_a_fresh_sign_in_pays_for_nothing_and_an_old_one_with_a_ticket_is_enough(w):
    staff, gid = ready(w)
    for bad in (None, "", 7, "not-a-ticket", "x" * 5000, "0" * 64):
        refused(w, lambda: issue(w, staff, gid, bad))
    pair = w.idn.issue_staff_token("s-1", mfa_satisfied=True, auth_time=w.clock() - 3000)
    old = w.idn.verify_staff_human_token(pair.access_token)
    grant = issue(w, old, gid, w.ticket(old, w.binding(gid)))
    assert w.svc.migrate_stored(old, gid, TENANT, grant)["meta"]["buildState"] == "draft"


@pytest.mark.parametrize("field, value", [
    (0, OTHER), (1, "another-support-grant"), (2, "another-blueprint"), (3, 2), (4, "0.0.9"), (5, "0.3.0"),
    (6, "signed_off"), (7, "0" * 64)],
    ids=["tenant", "support grant", "blueprint", "revision", "from version", "target", "state", "content"])
def test_the_operator_signs_everything_that_was_shown(w, field, value):
    staff, gid = ready(w)
    doc = w.stored()
    shown = [TENANT, gid, w.bp_id, 1, doc["meta"]["schemaVersion"], "0.2.0", doc["meta"]["buildState"],
             content_sha256(doc)]
    assert issue_binding(*shown) == w.binding(gid)
    shown[field] = value
    t = w.ticket(staff, issue_binding(*shown))
    refused(w, lambda: issue(w, staff, gid, t))


def test_a_ticket_for_another_act_person_or_session_is_refused(w):
    staff, gid = ready(w)
    action, target, digest = w.binding(gid)
    for claims, binding in ((staff, ("support.approve", target, digest)), (w.staff(), (action, target, digest)),
                            (w.staff("s-2"), (action, target, digest))):
        t = w.ticket(claims, binding)
        refused(w, lambda: issue(w, staff, gid, t))


def test_a_revision_that_changed_since_it_was_shown_needs_a_new_ticket(w):
    staff, gid = ready(w)
    t = w.ticket(staff, w.binding(gid))
    w.store(ownerNote="changed since")
    refused(w, lambda: issue(w, staff, gid, t))


def test_an_expired_ticket_is_refused(w):
    staff, gid = ready(w)
    t = w.ticket(staff, w.binding(gid))
    w.clock.advance(120)
    refused(w, lambda: issue(w, staff, gid, t))


def test_no_redeemer_an_error_or_an_odd_answer_is_refused(w):
    staff, gid = ready(w)
    bare = MigrationGrantService(identity=w.idn, support=w.support, audit=w.audit, records=w.records, documents=w.documents)
    t = w.ticket(staff, w.binding(gid))
    refused(w, lambda: bare.issue(staff, gid, TENANT, w.bp_id, 1, "0.2.0", t))

    def down(*a):
        raise RuntimeError("store down")
    for redeemer in (down, lambda *a: True, lambda *a: False):
        w.svc._step_up = redeemer
        refused(w, lambda: issue(w, staff, gid, "0" * 64))


def test_a_refusal_before_the_payment_costs_no_code(w):
    staff, gid = ready(w)
    b = w.binding(gid)
    t = w.ticket(staff, b)
    refused(w, lambda: w.svc.issue(staff, "nope", TENANT, w.bp_id, 1, "0.2.0", t), "MGV-002")
    refused(w, lambda: w.svc.issue(staff, gid, TENANT, w.bp_id, 1, "0.0.9", t), "MGV-005")
    w.staff_roles.roles["s-1"] = frozenset()
    refused(w, lambda: issue(w, staff, gid, t), "MGV-003")
    assert not spent(w, staff, t, b)


@pytest.mark.parametrize("change, want", [
    (lambda w, gid: w.staff_roles.roles.update({"s-1": frozenset()}), "MGV-003"),
    (lambda w, gid: w.repo.bump_staff_session("s-1", None), "MGV-001"),
    (lambda w, gid: w.revoke_grant(gid), "MGV-002")], ids=["role", "sessions", "support grant"])
def test_a_right_lost_while_identity_answered_issues_nothing(w, change, want):
    staff, gid = ready(w)
    b = w.binding(gid)
    t, redeem = w.ticket(staff, b), w.svc._step_up

    def slow(*a):
        redeem(*a)
        change(w, gid)
    w.svc._step_up = slow
    refused(w, lambda: issue(w, staff, gid, t), want)
    assert w.audit.read(TENANT)[-1].payload()["code"] == want


@pytest.mark.parametrize("change", [lambda w: w.store(buildState="live"), lambda w: w.store(ownerNote="changed since"),
                                    lambda w: w.documents._docs.clear()], ids=["live", "content", "gone"])
def test_a_revision_that_changed_while_identity_answered_gets_no_grant(w, change):
    staff, gid = ready(w)
    b = w.binding(gid)
    t, redeem = w.ticket(staff, b), w.svc._step_up

    def slow(*a):
        redeem(*a)
        change(w)
    w.svc._step_up = slow
    refused(w, lambda: issue(w, staff, gid, t), "MGV-005")
    assert spent(w, staff, t, b)


@pytest.mark.parametrize("field, value", [("issued_at", 2_000_000_000), ("step_up_ref", "0" * 16)])
def test_a_grant_record_with_another_time_or_ticket_is_refused(w, field, value):
    """Both are in the sealed request event, so a record that was made younger does not run."""
    staff, gid = ready(w)
    grant = issue(w, staff, gid, w.ticket(staff, w.binding(gid)))
    if field == "issued_at":
        value = w.clock() + 100
        w.clock.advance(150)
    w.records._records[grant.audit_ref] = dataclasses.replace(w.records.get(grant.audit_ref), **{field: value})
    with pytest.raises(MigrationGrantError) as e:
        w.svc.migrate_stored(staff, gid, TENANT, grant)
    assert e.value.code == "MGV-010" and w.stored()["meta"]["buildState"] == "owner_approved"


def test_a_grant_from_the_future_does_not_run(w):
    staff, gid = ready(w)
    w.clock.advance(10)
    grant = issue(w, staff, gid, w.ticket(staff, w.binding(gid)))
    w.clock.advance(-1)
    with pytest.raises(MigrationGrantError) as e:
        w.svc.migrate_stored(staff, gid, TENANT, grant)
    assert e.value.code == "MGV-004"
    w.clock.advance(1)
    assert w.svc.migrate_stored(staff, gid, TENANT, grant)["meta"]["buildState"] == "draft"


def test_the_digest_is_pinned():
    shown = ["blueprint.migrate/v1", "t-é", "sg-1", "bp-1", 3, "0.1.0", "0.2.0", "owner_approved", "a" * 64]
    raw = json.dumps(shown, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    assert issue_binding(*shown[1:]) == ("blueprint.migrate", "bp-1", hashlib.sha256(raw).hexdigest())
