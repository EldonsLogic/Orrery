"""PLT-034: verified principal kind, stable session id, staff links, founder,
staff lookup by verified channel (Q-431, Q-444, Q-450, Q-451, Q-456, Q-480, Q-490,
Q-609). Synthetic data only."""
import base64
import dataclasses
import json

import pytest
from conftest import email

from identity import (Channel, IdentityError, PrincipalKind, Realm, StaffIdentity,
                      VerifiedWorkload)
from identity.errors import MESSAGES, public_text
from identity.models import RefreshRecord
from identity.repository import AUDITED
from identity.service import secret_hash
from identity.tokens import decode, encode

ISSUER = "https://workload.example.test"


def code(fn):
    with pytest.raises(IdentityError) as e:
        fn()
    return e.value.code


class Roles:
    def __init__(self, table):
        self.table = table

    def staff_roles_for(self, staff_id):
        return self.table.get(staff_id, frozenset())


def staff(w, sid, **kw):
    w.repo.put_staff(StaffIdentity(sid, sid, mfa_enrolled=True, **kw))


def admin_world(w):
    staff(w, "s-admin")
    staff(w, "s-admin2")
    staff(w, "s-2")
    staff(w, "s-3")
    w.idn.staff_roles = Roles({"s-admin": frozenset({"platform_admin"}),
                               "s-admin2": frozenset({"platform_admin"})})
    return w.staff_claims("s-admin")


def second_admin(w):
    return w.staff_claims("s-admin2")


def workload(wid="wl-1", issuer=ISSUER, ttl=300, w=None):
    return VerifiedWorkload(wid, issuer, (w.clock() if w else 1_900_000_000) + ttl)


def service(w, sid="svc-1", wid="wl-1"):
    staff(w, sid, kind=PrincipalKind.SERVICE, workload_id=wid)
    w.idn.workload_issuers = frozenset({ISSUER})


# -- kind ---------------------------------------------------------------
def test_customer_and_staff_claims_are_human(w):
    assert w.claims("p-owner").kind is PrincipalKind.HUMAN
    assert w.staff_claims().kind is PrincipalKind.HUMAN
    assert w.idn.require_human(w.claims("p-owner")).kind is PrincipalKind.HUMAN


def test_agent_kind_is_refused_everywhere(w):
    now = w.clock()
    for cfg, tenant in ((w.customer_cfg, "t-a"), (w.staff_cfg, None)):
        assert code(lambda: encode(cfg, subject="x", tenant=tenant, session_version=1,
                                   mfa_satisfied=True, auth_time=now, now=now,
                                   kind=PrincipalKind.AGENT, session_id="s")) == "IDN-070"


def test_customer_service_kind_is_refused(w):
    now = w.clock()
    assert code(lambda: encode(w.customer_cfg, subject="p", tenant="t-a", session_version=1,
                               mfa_satisfied=True, auth_time=now, now=now,
                               kind=PrincipalKind.SERVICE, session_id="s")) == "IDN-070"


def test_forged_kind_value_is_refused_on_decode(w):
    tok, _ = encode(w.staff_cfg, subject="s-1", tenant=None, session_version=1,
                    mfa_satisfied=True, auth_time=w.clock(), now=w.clock(),
                    kind=PrincipalKind.HUMAN, session_id="s")
    h, c, sig = tok.split(".")
    claims = json.loads(base64.urlsafe_b64decode(c + "=="))
    claims["kind"] = "agent"
    forged = base64.urlsafe_b64encode(json.dumps(claims, sort_keys=True,
                                                 separators=(",", ":")).encode()).rstrip(b"=").decode()
    # signature no longer matches: refused before the kind is even read
    assert code(lambda: decode(f"{h}.{forged}.{sig}", w.staff_cfg, now=w.clock(),
                               tenant=None)) == "IDN-003"


def test_service_token_flow(w):
    service(w)
    assert code(lambda: w.idn.issue_staff_token("svc-1", mfa_satisfied=True,
                                                auth_time=w.clock())) == "IDN-070"
    assert code(lambda: w.idn.issue_service_token("svc-1", workload=None,
                                                  auth_time=w.clock())) == "IDN-013"
    assert code(lambda: w.idn.issue_service_token("s-1", workload=workload(w=w),
                                                  auth_time=w.clock())) == "IDN-070"
    pair = w.idn.issue_service_token("svc-1", workload=workload(w=w), auth_time=w.clock())
    assert pair.refresh_token is None
    c = w.idn.verify_service_token(pair.access_token)
    assert c.kind is PrincipalKind.SERVICE and c.mfa_satisfied is False
    # never a human decision, never a step-up, never support grants
    assert code(lambda: w.idn.require_human(c)) == "IDN-070"
    assert code(lambda: w.idn.require_step_up(c)) == "IDN-070"
    assert code(lambda: w.support.request(c, "t-a", "why", frozenset({"read"}), 600)) == "IDN-070"


def test_service_token_checks_workload_against_account(w):
    service(w)
    now = w.clock()
    for bad, reason in ((workload("wl-other", w=w), "workload_not_this_account"),
                        (workload(issuer="https://evil.example.test", w=w), "workload_not_trusted"),
                        (workload(ttl=-1, w=w), "workload_expired"),
                        (workload(ttl=0, w=w), "workload_expired"),
                        ("verified", "workload_not_trusted")):
        assert code(lambda: w.idn.issue_service_token("svc-1", workload=bad,
                                                      auth_time=now)) == "IDN-013"
        assert f"reason={reason}" in w.audit.events()[-1].detail
    # an account with no registered workload accepts none; no trusted issuer accepts none
    staff(w, "svc-2", kind=PrincipalKind.SERVICE)
    assert code(lambda: w.idn.issue_service_token("svc-2", workload=workload("", w=w),
                                                  auth_time=now)) == "IDN-013"
    w.idn.workload_issuers = frozenset()
    assert code(lambda: w.idn.issue_service_token("svc-1", workload=workload(w=w),
                                                  auth_time=now)) == "IDN-013"


def test_every_service_token_issue_is_audited_with_workload_id(w):
    service(w)
    w.idn.issue_service_token("svc-1", workload=workload(w=w), auth_time=w.clock())
    ok = w.audit.events()[-1]
    assert (ok.action, ok.decision, ok.detail) == ("token.issue_service", "allow", "workload=wl-1")
    code(lambda: w.idn.issue_service_token("svc-1", workload=workload("wl-9", w=w),
                                           auth_time=w.clock()))
    assert "workload=wl-9" in w.audit.events()[-1].detail


def test_service_token_dies_when_staff_kind_changes(w):
    service(w)
    tok = w.idn.issue_service_token("svc-1", workload=workload(w=w), auth_time=w.clock())
    w.repo.put_staff_audited(dataclasses.replace(w.repo.get_staff("svc-1"),
                                                 kind=PrincipalKind.HUMAN), AUDITED,
                             expected=w.repo.get_staff("svc-1"))
    assert code(lambda: w.idn.verify_staff_human_token(tok.access_token)) == "IDN-070"


def test_gateway_and_service_verify_split(w):
    service(w)
    svc = w.idn.issue_service_token("svc-1", workload=workload(w=w), auth_time=w.clock())
    human = w.idn.issue_staff_token("s-1", mfa_satisfied=True, auth_time=w.clock())
    assert w.idn.verify_staff_human_token(human.access_token).kind is PrincipalKind.HUMAN
    assert code(lambda: w.idn.verify_staff_human_token(svc.access_token)) == "IDN-070"
    assert w.idn.verify_service_token(svc.access_token).kind is PrincipalKind.SERVICE
    assert code(lambda: w.idn.verify_service_token(human.access_token)) == "IDN-070"
    assert "reason=human_token_on_service_route" in w.audit.events()[-1].detail


def test_service_account_may_only_hold_service_roles(w):
    service(w)
    w.idn.staff_roles = Roles({"svc-1": frozenset({"evidence_reader"})})
    assert w.idn.staff_roles_of("svc-1") == frozenset({"evidence_reader"})
    w.idn.staff_roles = Roles({"svc-1": frozenset({"evidence_reader", "platform_admin"})})
    assert code(lambda: w.idn.staff_roles_of("svc-1")) == "IDN-071"
    # a human may hold platform_admin
    w.idn.staff_roles = Roles({"s-1": frozenset({"platform_admin"})})
    assert w.idn.staff_roles_of("s-1") == frozenset({"platform_admin"})


def test_service_token_cannot_refresh(w):
    service(w)
    pair = w.idn.issue_service_token("svc-1", workload=workload(w=w), auth_time=w.clock())
    assert pair.refresh_token is None
    assert code(lambda: w.idn.refresh(pair.refresh_token, "t-a")) == "IDN-020"
    assert code(lambda: w.idn.refresh(pair.access_token, "t-a")) == "IDN-020"


# -- stable session id --------------------------------------------------
def test_session_id_survives_refresh_and_differs_per_login(w):
    first = w.login("p-owner")
    sid = w.idn.verify_customer_token(first.access_token, "t-a").session_id
    second = w.idn.refresh(first.refresh_token, "t-a")
    third = w.idn.refresh(second.refresh_token, "t-a")
    for pair in (second, third):
        assert w.idn.verify_customer_token(pair.access_token, "t-a").session_id == sid
    assert w.claims("p-owner").session_id != sid
    assert w.claims("p-owner").token_id != w.claims("p-owner").session_id


def test_staff_session_id_present(w):
    assert w.staff_claims().session_id


# -- staff links and founder (dual control) ---------------------------
def test_link_needs_a_second_approver_then_is_symmetric_and_audited(w):
    admin = admin_world(w)
    notices = []
    w.idn.notifier = notices.append
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    assert w.idn.linked_staff_ids("s-2") == frozenset()  # nothing yet
    assert code(lambda: w.idn.approve_staff_change(admin, cid)) == "IDN-071"  # not self
    w.idn.approve_staff_change(second_admin(w), cid)
    assert w.idn.linked_staff_ids("s-2") == frozenset({"s-3"})
    assert w.idn.linked_staff_ids("s-3") == frozenset({"s-2"})
    assert any(e.action == "staff.change.approve" and e.decision == "allow"
               for e in w.audit.events())
    assert [n["event"] for n in notices] == ["requested", "applied"]
    assert code(lambda: w.idn.approve_staff_change(second_admin(w), cid)) == "IDN-076"  # once: already applied
    uid = w.idn.request_staff_unlink(admin, "s-2", "s-3")
    w.idn.approve_staff_change(second_admin(w), uid)
    assert w.idn.linked_staff_ids("s-2") == frozenset()
    assert w.idn.linked_staff_ids("s-3") == frozenset()


def test_link_request_refusals(w):
    admin = admin_world(w)
    assert code(lambda: w.idn.request_staff_link(admin, "s-2", "s-2")) == "IDN-071"
    assert code(lambda: w.idn.request_staff_link(admin, "s-2", "nobody")) == "IDN-010"
    staff(w, "svc-1", kind=PrincipalKind.SERVICE)
    assert code(lambda: w.idn.request_staff_link(admin, "s-2", "svc-1")) == "IDN-071"
    assert code(lambda: w.idn.linked_staff_ids("nobody")) == "IDN-010"


def test_approver_rules(w):
    admin = admin_world(w)
    staff(w, "s-founder", founder=False)
    cid = w.idn.request_staff_link(admin, "s-2", "s-admin2")
    # a party to the change cannot approve it
    assert code(lambda: w.idn.approve_staff_change(second_admin(w), cid)) == "IDN-071"
    # a plain staff member cannot approve
    assert code(lambda: w.idn.approve_staff_change(w.staff_claims("s-3"), cid)) == "IDN-071"
    # unknown or expired
    assert code(lambda: w.idn.approve_staff_change(second_admin(w), "nope")) == "IDN-073"
    cid2 = w.idn.request_staff_link(admin, "s-2", "s-3")
    w.clock.advance(24 * 3600 + 1)
    assert code(lambda: w.idn.approve_staff_change(w.staff_claims("s-admin2"), cid2)) == "IDN-073"


def test_an_existing_founder_can_approve(w):
    admin = admin_world(w)
    w.repo.put_staff_audited(dataclasses.replace(w.repo.get_staff("s-3"), founder=True), AUDITED, expected=w.repo.get_staff("s-3"))
    cid = w.idn.request_staff_link(admin, "s-2", "s-admin2")
    w.idn.approve_staff_change(w.staff_claims("s-3"), cid)
    assert w.idn.linked_staff_ids("s-2") == frozenset({"s-admin2"})


def test_restricted_changes_need_role_store_role_and_step_up(w):
    staff(w, "s-2")
    staff(w, "s-3")
    plain = w.staff_claims("s-2")
    # no staff role store: refused (fail closed)
    assert code(lambda: w.idn.request_staff_link(plain, "s-2", "s-3")) == "IDN-071"
    assert "reason=no_staff_role_store" in w.audit.events()[-1].detail
    w.idn.staff_roles = Roles({})
    assert code(lambda: w.idn.request_staff_link(plain, "s-2", "s-3")) == "IDN-071"
    assert "reason=not_platform_admin" in w.audit.events()[-1].detail
    assert code(lambda: w.idn.request_founder_change(plain, "s-3", True)) == "IDN-071"

    class Boom:
        def staff_roles_for(self, _):
            raise RuntimeError

    w.idn.staff_roles = Boom()
    assert code(lambda: w.idn.request_staff_link(plain, "s-2", "s-3")) == "IDN-071"
    assert "reason=staff_role_store_error" in w.audit.events()[-1].detail
    # stale MFA step-up is refused even for the role holder
    w.idn.staff_roles = Roles({"s-2": frozenset({"platform_admin"})})
    w.clock.advance(400)
    assert code(lambda: w.idn.request_staff_link(plain, "s-2", "s-3")) == "IDN-013"


def test_unlink_and_set_founder_by_non_admin_are_refused(w):
    admin = admin_world(w)
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    w.idn.approve_staff_change(second_admin(w), cid)
    plain = w.staff_claims("s-3")
    assert code(lambda: w.idn.request_staff_unlink(plain, "s-2", "s-3")) == "IDN-071"
    assert code(lambda: w.idn.request_founder_change(plain, "s-2", True)) == "IDN-071"
    assert w.idn.linked_staff_ids("s-2") == frozenset({"s-3"})
    assert not w.idn.is_founder("s-2")


def test_customer_and_service_cannot_change_staff(w):
    admin_world(w)
    assert code(lambda: w.idn.request_staff_link(w.claims("p-owner"), "s-2", "s-3")) == "IDN-006"
    service(w)
    svc = w.idn.verify_service_token(
        w.idn.issue_service_token("svc-1", workload=workload(w=w), auth_time=w.clock()).access_token)
    assert code(lambda: w.idn.request_staff_link(svc, "s-2", "s-3")) == "IDN-070"
    assert code(lambda: w.idn.approve_staff_change(svc, "x")) == "IDN-070"


def test_set_founder_needs_approval_and_notifies_founders(w):
    admin = admin_world(w)
    w.repo.put_staff_audited(dataclasses.replace(w.repo.get_staff("s-3"), founder=True), AUDITED, expected=w.repo.get_staff("s-3"))
    notices = []
    w.idn.notifier = notices.append
    assert not w.idn.is_founder("s-2")
    cid = w.idn.request_founder_change(admin, "s-2", True)
    assert not w.idn.is_founder("s-2")
    assert notices[0]["recipients"] == ("s-3",)
    w.idn.approve_staff_change(w.staff_claims("s-3"), cid)
    assert w.idn.is_founder("s-2")
    assert notices[1]["event"] == "applied" and notices[1]["recipients"] == ("s-2", "s-3")
    # not self, not a non-bool, never a service account
    assert code(lambda: w.idn.request_founder_change(admin, "s-admin", True)) == "IDN-071"
    assert code(lambda: w.idn.request_founder_change(admin, "s-2", "yes")) == "IDN-071"
    service(w)
    assert code(lambda: w.idn.request_founder_change(admin, "svc-1", True)) == "IDN-071"
    w.repo.put_staff_audited(dataclasses.replace(w.repo.get_staff("s-2"), active=False), AUDITED, expected=w.repo.get_staff("s-2"))
    assert not w.idn.is_founder("s-2")
    assert not w.idn.is_founder("unknown")


def test_notifier_failure_does_not_block_the_change(w):
    admin = admin_world(w)

    def boom(_):
        raise RuntimeError

    w.idn.notifier = boom
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    # the change is applied; the unsent notice keeps `notice_pending` and answers IDN-074
    # so a later approve call sends it (ADR-0110, partner review M2)
    assert code(lambda: w.idn.approve_staff_change(second_admin(w), cid)) == "IDN-074"
    assert w.idn.linked_staff_ids("s-2") == frozenset({"s-3"})
    assert w.repo.get_change(cid).notice_pending is True
    assert any(e.action == "staff.change.notify" for e in w.audit.events())


# -- repository guards -----------------------------------------------
def test_repository_refuses_kind_and_founder_changes_outside_the_service(w):
    staff(w, "s-2")
    staff(w, "s-3")
    cur = w.repo.get_staff("s-2")
    for changed in (dataclasses.replace(cur, kind=PrincipalKind.SERVICE),
                    dataclasses.replace(cur, founder=True)):
        assert code(lambda: w.repo.put_staff(changed)) == "IDN-071"
        assert code(lambda: w.repo.put_staff_audited(changed, object())) == "IDN-071"
        assert code(lambda: w.repo.put_staff_pair(changed, w.repo.get_staff("s-3"), AUDITED)) == "IDN-071"
    assert code(lambda: w.repo.put_staff(StaffIdentity("s-new", "x", founder=True))) == "IDN-071"
    assert w.repo.get_staff("s-2") == cur
    w.repo.put_staff(dataclasses.replace(cur, display_name="renamed"), expected=cur)  # other fields are fine


def test_repository_normalises_channel_itself(w):
    staff(w, "s-2", verified_channels=frozenset({email("Shared@Example.test")}))
    assert w.repo.staff_by_channel(email("  SHARED@example.TEST ")) == ("s-2",)


# -- staff lookup by verified channel ----------------------------------
def test_staff_for_channel_and_person_overlap(w):
    staff(w, "s-2", verified_channels=frozenset({email("Shared@Example.test")}))
    staff(w, "s-3", verified_channels=frozenset({Channel("phone", "+10000000001")}))
    assert w.idn.staff_for_channel(email("shared@example.test")) == ("s-2",)
    assert w.idn.staff_for_channel(email("s1@example.test")) == ("s-1",)
    assert w.idn.staff_for_channel(email("none@example.test")) == ()
    w.add_person("p-shared", "SHARED@example.test", mfa=False)
    assert w.idn.staff_sharing_channels_with_person("p-shared") == ("s-2",)
    assert code(lambda: w.idn.staff_for_channel("shared@example.test")) == "IDN-072"
    assert w.audit.events()[-1].action == "staff.channel_lookup"
    assert "shared@example.test" not in w.audit.events()[-1].detail  # no address in the audit
    assert code(lambda: w.idn.staff_sharing_channels_with_person("nobody")) == "IDN-010"


def test_every_channel_lookup_is_audited(w):
    staff(w, "s-2", verified_channels=frozenset({email("a@example.test")}))
    before = len(w.audit.events())
    w.idn.staff_for_channel(email("a@example.test"))
    w.idn.staff_sharing_channels_with_person("p-owner")
    events = w.audit.events()[before:]
    assert [e.action for e in events] == ["staff.channel_lookup", "staff.channel_lookup_person"]
    assert all("example.test" not in e.detail for e in events)


# -- legacy refresh record, session id --------------------------------
def test_legacy_refresh_record_without_session_id_is_refused(w):
    legacy = RefreshRecord(secret_hash("legacy-secret"), "fam-1", "p-owner", "t-a", 1, True,
                           w.clock(), w.clock() + 3600)  # session_id defaults to ""
    assert w.repo.put_refresh(legacy)
    assert code(lambda: w.idn.refresh("legacy-secret", "t-a")) == "IDN-020"


def test_empty_session_id_is_refused_on_encode_and_decode(w):
    now = w.clock()
    assert code(lambda: encode(w.staff_cfg, subject="s-1", tenant=None, session_version=1,
                               mfa_satisfied=True, auth_time=now, now=now,
                               kind=PrincipalKind.HUMAN, session_id="")) == "IDN-051"
    # a correctly signed token whose sid is empty is refused on decode
    tok, _ = encode(w.staff_cfg, subject="s-1", tenant=None, session_version=1,
                    mfa_satisfied=True, auth_time=now, now=now, kind=PrincipalKind.HUMAN,
                    session_id="abc")
    h, c, _sig = tok.split(".")
    claims = json.loads(base64.urlsafe_b64decode(c + "=="))
    claims["sid"] = ""
    body = base64.urlsafe_b64encode(json.dumps(claims, sort_keys=True, separators=(",", ":"))
                                    .encode()).rstrip(b"=").decode()
    sig = base64.urlsafe_b64encode(w.staff_cfg.signer.sign(f"{h}.{body}".encode())).rstrip(b"=").decode()
    assert code(lambda: decode(f"{h}.{body}.{sig}", w.staff_cfg, now=now, tenant=None)) == "IDN-008"


# -- plain words for the gateway ---------------------------------------
def test_plain_gateway_text_for_070_and_071():
    for c in ("IDN-070", "IDN-071", "IDN-072", "IDN-073"):
        text = public_text(c)
        assert "IDN" not in text and text.endswith(".")
        assert c in MESSAGES
    assert "Sign in again" in public_text("IDN-070")
    assert "platform admin" in public_text("IDN-071")
    assert IdentityError("IDN-071", "not_platform_admin").public_message == public_text("IDN-071")
    assert "not_platform_admin" not in public_text("IDN-071")


def test_internal_reasons_are_distinct_in_the_audit(w):
    admin = admin_world(w)
    code(lambda: w.idn.request_staff_link(admin, "s-2", "s-2"))
    first = w.audit.events()[-1].detail
    code(lambda: w.idn.request_founder_change(admin, "s-admin", True))
    second = w.audit.events()[-1].detail
    assert "reason=link_target_not_allowed" in first and "reason=founder_target_not_allowed" in second


# -- delta review round 2 --------------------------------------------
def test_failed_apply_does_not_spend_the_request_or_audit_a_deny_for_applied(w):
    admin = admin_world(w)
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    real = w.idn.repo.apply_staff_change

    def boom(*a):
        raise RuntimeError("store down")

    w.idn.repo.apply_staff_change = boom
    with pytest.raises(Exception):
        w.idn.approve_staff_change(second_admin(w), cid)
    w.idn.repo.apply_staff_change = real
    assert w.repo.get_change(cid).status.name == "PENDING"
    assert w.idn.linked_staff_ids("s-2") == frozenset()
    w.idn.approve_staff_change(second_admin(w), cid)  # retry works, once
    assert w.idn.linked_staff_ids("s-2") == frozenset({"s-3"})
    assert w.repo.get_change(cid).status.name == "APPLIED"
    assert code(lambda: w.idn.approve_staff_change(second_admin(w), cid)) == "IDN-076"


def test_first_founder_may_be_made_by_two_admins_then_a_founder_is_required(w):
    admin = admin_world(w)
    cid = w.idn.request_founder_change(admin, "s-2", True)  # bootstrap: no founder yet
    w.idn.approve_staff_change(second_admin(w), cid)
    assert w.idn.is_founder("s-2")
    cid = w.idn.request_founder_change(admin, "s-3", True)
    assert code(lambda: w.idn.approve_staff_change(second_admin(w), cid)) == "IDN-071"
    assert not w.idn.is_founder("s-3")
    w.idn.approve_staff_change(w.staff_claims("s-2"), cid)
    assert w.idn.is_founder("s-3")


def test_the_last_active_founder_cannot_be_unfounded(w):
    admin = admin_world(w)
    w.repo.put_staff_audited(dataclasses.replace(w.repo.get_staff("s-3"), founder=True), AUDITED, expected=w.repo.get_staff("s-3"))
    assert code(lambda: w.idn.request_founder_change(admin, "s-3", False)) == "IDN-071"
    cid = w.idn.request_founder_change(admin, "s-2", True)
    w.idn.approve_staff_change(w.staff_claims("s-3"), cid)
    cid = w.idn.request_founder_change(admin, "s-3", False)  # two founders: fine
    w.idn.approve_staff_change(w.staff_claims("s-2"), cid)
    assert not w.idn.is_founder("s-3") and w.idn.is_founder("s-2")
    assert code(lambda: w.idn.request_founder_change(admin, "s-2", False)) == "IDN-071"


def test_repository_refuses_workload_id_change_outside_audited_path(w):
    service(w)
    cur = w.repo.get_staff("svc-1")
    changed = dataclasses.replace(cur, workload_id="wl-other")
    assert code(lambda: w.repo.put_staff(changed)) == "IDN-071"
    assert code(lambda: w.repo.put_staff_pair(changed, w.repo.get_staff("s-1"), AUDITED)) == "IDN-071"
    assert w.repo.get_staff("svc-1") == cur
    w.repo.put_staff_audited(changed, AUDITED, expected=cur)
    assert w.repo.get_staff("svc-1").workload_id == "wl-other"


def test_service_token_expiry_is_capped_by_the_workload_credential(w):
    service(w)
    pair = w.idn.issue_service_token("svc-1", workload=workload(ttl=60, w=w),
                                     auth_time=w.clock())
    assert pair.expires_at <= w.clock() + 60
    c = w.idn.verify_service_token(pair.access_token)
    assert c.expires_at <= w.clock() + 60


# -- delta review round 3 --------------------------------------------
def test_inactive_sole_founder_does_not_reopen_bootstrap(w):
    admin = admin_world(w)
    cid = w.idn.request_founder_change(admin, "s-2", True)
    w.idn.approve_staff_change(second_admin(w), cid)  # true bootstrap: no founder ever existed
    w.repo.put_staff_audited(dataclasses.replace(w.repo.get_staff("s-2"), active=False), AUDITED, expected=w.repo.get_staff("s-2"))
    assert w.repo.founder_ids() == ()
    cid = w.idn.request_founder_change(admin, "s-3", True)
    assert code(lambda: w.idn.approve_staff_change(second_admin(w), cid)) == "IDN-071"
    assert not w.idn.is_founder("s-3")
    assert w.repo.get_change(cid).status.name == "PENDING"


def test_stale_second_approver_cannot_reapply_after_unlink(w):
    admin = admin_world(w)
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    stale = w.repo.get_change(cid)  # what a slow second approver read
    w.idn.approve_staff_change(second_admin(w), cid)
    cid2 = w.idn.request_staff_unlink(admin, "s-2", "s-3")
    w.idn.approve_staff_change(second_admin(w), cid2)
    assert w.idn.linked_staff_ids("s-2") == frozenset()
    real = w.repo.get_change
    w.repo.get_change = lambda i: stale if i == cid else real(i)
    try:
        assert code(lambda: w.idn.approve_staff_change(second_admin(w), cid)) == "IDN-073"
    finally:
        w.repo.get_change = real
    assert w.idn.linked_staff_ids("s-2") == frozenset()
    assert w.idn.linked_staff_ids("s-3") == frozenset()


def test_failed_apply_reverts_applying_to_pending(w):
    admin = admin_world(w)
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    real = w.repo.apply_staff_change
    w.repo.apply_staff_change = lambda *a: (_ for _ in ()).throw(RuntimeError("down"))
    with pytest.raises(Exception):
        w.idn.approve_staff_change(second_admin(w), cid)
    w.repo.apply_staff_change = real
    assert w.repo.get_change(cid).status.name == "PENDING"


def test_concurrent_approvals_apply_once(w):
    import threading
    admin = admin_world(w)
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    staff(w, "s-admin3")
    w.idn.staff_roles = Roles({"s-admin": frozenset({"platform_admin"}),
                               "s-admin2": frozenset({"platform_admin"}),
                               "s-admin3": frozenset({"platform_admin"})})
    real, calls, gate = w.repo.apply_staff_change, [], threading.Event()

    def slow(*a):
        calls.append(1)
        gate.wait(0.3)
        return real(*a)

    w.repo.apply_staff_change = slow
    results = []

    def go(sid):
        try:
            w.idn.approve_staff_change(w.staff_claims(sid), cid)
            results.append("ok")
        except IdentityError as e:
            results.append(e.code)

    ts = [threading.Thread(target=go, args=(s,)) for s in ("s-admin2", "s-admin3")]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(results) == ["IDN-076", "ok"] and len(calls) == 1
    assert w.repo.get_change(cid).status.name == "APPLIED"


def test_concurrent_unfounds_never_leave_zero_founders(w):
    import threading
    admin = admin_world(w)
    for sid in ("s-2", "s-3"):
        w.repo.put_staff_audited(dataclasses.replace(w.repo.get_staff(sid), founder=True), AUDITED, expected=w.repo.get_staff(sid))
    c_x = w.idn.request_founder_change(admin, "s-2", False)
    c_y = w.idn.request_founder_change(admin, "s-3", False)
    real, gate = w.repo.put_staff_audited, threading.Event()

    def slow(s, a):
        gate.wait(0.3)
        real(s, a)

    w.repo.put_staff_audited = slow
    results = []

    def go(sid, cid):
        try:
            w.idn.approve_staff_change(w.staff_claims(sid), cid)
            results.append("ok")
        except IdentityError as e:
            results.append(e.code)

    ts = [threading.Thread(target=go, args=("s-3", c_x)),
          threading.Thread(target=go, args=("s-2", c_y))]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(w.repo.founder_ids()) == 1 and results.count("ok") == 1


# -- review fixes: linked approvers, direct field changes, service tokens at support ---
def _same_person(w, a, b):
    """Link two staff accounts directly in the store (test setup only)."""
    ra, rb = w.repo.get_staff(a), w.repo.get_staff(b)
    w.repo.put_staff_pair(
        dataclasses.replace(ra, linked_staff_ids=ra.linked_staff_ids | {b}),
        dataclasses.replace(rb, linked_staff_ids=rb.linked_staff_ids | {a}), AUDITED, expected=(ra, rb))


def _third_admin(w):
    staff(w, "s-admin3")
    w.idn.staff_roles = Roles({"s-admin": frozenset({"platform_admin"}),
                               "s-admin2": frozenset({"platform_admin"}),
                               "s-admin3": frozenset({"platform_admin"})})
    return w.staff_claims("s-admin3")


def test_approver_linked_to_requester_is_refused_unlinked_accepted(w):
    admin = admin_world(w)
    third = _third_admin(w)
    _same_person(w, "s-admin", "s-admin2")
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    assert code(lambda: w.idn.approve_staff_change(second_admin(w), cid)) == "IDN-071"
    w.idn.approve_staff_change(third, cid)
    assert w.idn.linked_staff_ids("s-2") == frozenset({"s-3"})


def test_approver_linked_to_a_party_is_refused(w):
    admin = admin_world(w)
    third = _third_admin(w)
    _same_person(w, "s-3", "s-admin2")
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    assert code(lambda: w.idn.approve_staff_change(second_admin(w), cid)) == "IDN-071"
    w.idn.approve_staff_change(third, cid)


def test_founder_bootstrap_refuses_linked_approver(w):
    admin = admin_world(w)
    third = _third_admin(w)
    _same_person(w, "s-admin", "s-admin2")
    assert not w.repo.any_founder_ever()
    cid = w.idn.request_founder_change(admin, "s-2", True)
    assert code(lambda: w.idn.approve_staff_change(second_admin(w), cid)) == "IDN-071"
    assert not w.idn.is_founder("s-2")
    w.idn.approve_staff_change(third, cid)
    assert w.idn.is_founder("s-2")


def test_put_staff_refuses_direct_link_and_active_changes(w):
    staff(w, "s-2")
    staff(w, "s-3")
    cur = w.repo.get_staff("s-2")
    for changed in (dataclasses.replace(cur, linked_staff_ids=frozenset({"s-3"})),
                    dataclasses.replace(cur, active=False)):
        assert code(lambda: w.repo.put_staff(changed)) == "IDN-071"
    assert code(lambda: w.repo.put_staff_pair(
        dataclasses.replace(cur, active=False), w.repo.get_staff("s-3"), AUDITED)) == "IDN-071"
    assert code(lambda: w.repo.put_staff(
        StaffIdentity("s-new", "x", linked_staff_ids=frozenset({"s-3"})))) == "IDN-071"
    assert w.repo.get_staff("s-2") == cur


def test_inactive_founder_cannot_be_reactivated_or_made_founder_directly(w):
    staff(w, "s-2")
    w.repo.put_staff_audited(dataclasses.replace(w.repo.get_staff("s-2"), founder=True), AUDITED, expected=w.repo.get_staff("s-2"))
    w.repo.put_staff_audited(dataclasses.replace(w.repo.get_staff("s-2"), active=False), AUDITED, expected=w.repo.get_staff("s-2"))
    off = w.repo.get_staff("s-2")
    assert code(lambda: w.repo.put_staff(dataclasses.replace(off, active=True))) == "IDN-071"
    staff(w, "s-3", active=False)
    assert code(lambda: w.repo.put_staff_audited(
        dataclasses.replace(w.repo.get_staff("s-3"), founder=True), AUDITED)) == "IDN-071"
    assert not w.repo.get_staff("s-3").founder


def test_support_entry_points_refuse_a_service_token(w):
    service(w)
    svc = w.idn.verify_service_token(
        w.idn.issue_service_token("svc-1", workload=workload(w=w), auth_time=w.clock()).access_token)
    assert not hasattr(w.idn, "verify_staff_token")
    assert code(lambda: w.support.request(svc, "t-a", "why", frozenset({"read:invoices"}),
                                          60)) == "IDN-070"
    assert code(lambda: w.support.check_access(svc, "g", "t-a", "read:invoices")) == "IDN-070"


def test_put_staff_pair_needs_marker_and_symmetric_link(w):
    staff(w, "s-2")
    staff(w, "s-3")
    a, b = w.repo.get_staff("s-2"), w.repo.get_staff("s-3")
    la = dataclasses.replace(a, linked_staff_ids=frozenset({"s-3"}))
    lb = dataclasses.replace(b, linked_staff_ids=frozenset({"s-2"}))
    assert code(lambda: w.repo.put_staff_pair(la, lb, object())) == "IDN-071"
    assert code(lambda: w.repo.put_staff_pair(la, b, AUDITED, expected=(a, b))) == "IDN-071"  # one-way
    assert code(lambda: w.repo.put_staff_pair(a, lb, AUDITED, expected=(a, b))) == "IDN-071"  # one-way
    assert w.repo.get_staff("s-2") == a and w.repo.get_staff("s-3") == b
    w.repo.put_staff_pair(la, lb, AUDITED, expected=(a, b))
    assert w.repo.get_staff("s-2") == la


def test_transitive_link_chain_blocks_approver(w):
    admin = admin_world(w)
    third = _third_admin(w)
    staff(w, "s-x")
    _same_person(w, "s-admin", "s-x")
    _same_person(w, "s-x", "s-admin2")
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    assert code(lambda: w.idn.approve_staff_change(second_admin(w), cid)) == "IDN-071"
    w.idn.approve_staff_change(third, cid)


def reason(fn):
    with pytest.raises(IdentityError) as e:
        fn()
    return e.value.code, e.value.reason


def _one_way(w, a, b):
    """A one-way link, as a partial write in a real store could leave it."""
    w.repo._store_staff(dataclasses.replace(w.repo.get_staff(a),
                                            linked_staff_ids=w.repo.get_staff(a).linked_staff_ids | {b}))


def test_one_way_link_from_requester_blocks_approver(w):
    admin = admin_world(w)
    third = _third_admin(w)
    _one_way(w, "s-admin", "s-admin2")  # requester lists the approver, not the reverse
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    assert reason(lambda: w.idn.approve_staff_change(second_admin(w), cid)) == (
        "IDN-071", "approver_linked_to_party")
    w.idn.approve_staff_change(third, cid)


def test_one_way_links_into_a_shared_account_block_approver(w):
    admin = admin_world(w)
    third = _third_admin(w)
    staff(w, "s-x")
    _one_way(w, "s-admin", "s-x")
    _one_way(w, "s-admin2", "s-x")
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    assert code(lambda: w.idn.approve_staff_change(second_admin(w), cid)) == "IDN-071"
    w.idn.approve_staff_change(third, cid)


def test_shared_verified_channel_blocks_approver(w):
    admin = admin_world(w)
    third = _third_admin(w)
    phone = frozenset({Channel("phone", "+10000000077")})
    for sid in ("s-admin", "s-admin2"):
        cur = w.repo.get_staff(sid)
        w.repo.put_staff(dataclasses.replace(cur, verified_channels=phone), expected=cur)
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    assert code(lambda: w.idn.approve_staff_change(second_admin(w), cid)) == "IDN-071"
    w.idn.approve_staff_change(third, cid)


def test_dangling_link_fails_closed(w):
    admin = admin_world(w)
    third = _third_admin(w)
    _one_way(w, "s-admin2", "s-gone")  # links to a record that does not exist
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    assert reason(lambda: w.idn.approve_staff_change(second_admin(w), cid)) == (
        "IDN-071", "link_lookup_failed")
    w.idn.approve_staff_change(third, cid)


def test_founder_request_for_own_linked_account_is_refused(w):
    admin = admin_world(w)
    _same_person(w, "s-admin", "s-2")
    assert code(lambda: w.idn.request_founder_change(admin, "s-2", True)) == "IDN-071"
    _one_way(w, "s-3", "s-admin")
    assert code(lambda: w.idn.request_founder_change(admin, "s-3", True)) == "IDN-071"


def test_put_staff_audited_cannot_change_links(w):
    staff(w, "s-2")
    staff(w, "s-3")
    cur = w.repo.get_staff("s-2")
    assert code(lambda: w.repo.put_staff_audited(
        dataclasses.replace(cur, linked_staff_ids=frozenset({"s-3"})), AUDITED)) == "IDN-071"
    assert w.repo.get_staff("s-2") == cur


def test_third_account_listing_both_blocks_approver(w):
    admin = admin_world(w)
    third = _third_admin(w)
    staff(w, "s-z")
    _one_way(w, "s-z", "s-admin")  # neither admin lists s-z back
    _one_way(w, "s-z", "s-admin2")
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    assert reason(lambda: w.idn.approve_staff_change(second_admin(w), cid)) == (
        "IDN-071", "approver_linked_to_party")
    w.idn.approve_staff_change(third, cid)
    assert w.repo.staff_linking_to("s-admin") == ("s-z",)
