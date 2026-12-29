"""DSC-026 first slice: send-gate rules, sandbox provider, synthetic data only."""

import copy
from datetime import datetime, timezone
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from email_connector.gate import (SendRefused, address_hash, execute_send, payload_hash,  # noqa: E402
                                  recipient_set_hash, sha256_of)
from email_connector.key_rotation import record_key_check  # noqa: E402
from email_connector.memory_store import MemoryStore  # noqa: E402
from email_connector.render import template_hash  # noqa: E402
from email_connector.sandbox_provider import ProviderRefused, SandboxProvider  # noqa: E402

T, OTHER = "t_alpha", "t_beta"
CONFIG = {"unsubscribe_host": "unsub.example.test",
          "clock": lambda: datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc)}  # fixed send time for tests
KEY = b"synthetic-first-key-not-a-secret"
ROTATED = b"synthetic-rotated-key-not-a-secret"
# Template revisions (EML-009, EML-017): typed parts, params fill labelled body slots only.
PROMO = {"subject": "December offers", "body": [
    {"text": "Hello "}, {"slot": 0}, {"text": ", see "}, {"link": "https://shop.example.test/offers"},
    {"text": " Unsubscribe: "}, {"unsubscribeLink": True}]}
INVOICE = {"subject": "فاتورة جديدة", "body": [{"text": "مرحبا "}, {"slot": 0}]}


def make_store():
    s = MemoryStore()
    for t in (T, OTHER):
        s.capabilities[(t, "con_main")] = {
            "tenantId": t, "connectorId": "email.postmark", "environment": "sandbox", "siteClass": "sandbox",
            "apiKeyRef": "secret://tenant/%s/email/con_main/api_key" % t,
            "webhookSecretRef": "secret://tenant/%s/email/con_main/webhook" % t,
            "rateLimit": {"maxPerSecond": 500, "maxPerDay": 5000},
            "warmup": {"state": "warming", "marketingDailyCap": 50}}
        s.send_budgets[t] = {"maxPerDay": 5000, "transactionalReservePercent": 20}
        s.domains[(t, "dom_news")] = {"tenantId": t, "domain": "news.example.test", "state": "verified",
                                      "warmupDomain": "news.example.test",
                                      "warmup": {"state": "warming", "marketingDailyCap": 50}}
        s.hash_keys[t] = {"key_v1": KEY}
        s.hash_key_current[t] = "key_v1"
        record_key_check(s, t, "key_v1", KEY)
        s.users[(t, "usr_sender")] = {"human": True}
        s.users[(t, "usr_approver")] = {"human": True}
        s.allowlists[(t, "tal_test")] = {"ct_a", "ct_b", "ct_c"}
        for c in ("ct_a", "ct_b", "ct_c", "ct_x"):
            s.contacts[(t, c)] = {"address": "%s@inbox.example.test" % c, "country": "EG"}
        s.templates[(t, "tpl_promo", 1, "en")] = {"hash": template_hash(PROMO), "category": "marketing",
                                                   "source": copy.deepcopy(PROMO)}
        s.templates[(t, "tpl_inv", 1, "ar")] = {"hash": template_hash(INVOICE), "category": "transactional",
                                                 "noticeType": "invoice", "source": copy.deepcopy(INVOICE)}
        s.link_allowlists[t] = {"shop.example.test"}
        s.documents[(t, "SINV-1")] = {"noticeType": "invoice", "party": "ct_a"}
        s.segments[(t, "seg_all")] = ["ct_a", "ct_b", "ct_c", "ct_x"]
    for c in ("ct_a", "ct_b", "ct_c", "ct_x"):
        s.consents.append({"id": "cr_%s" % c, "tenantId": T, "contactRef": c, "channel": "email",
                           "country": "EG", "purpose": "marketing", "status": "granted",
                           "recordedAt": "2026-12-01T00:00:00Z", "capturedBy": "contact",
                           "capturedAt": "2026-12-01T00:00:00Z"})
    return s


def confirm(store, send, approver="usr_approver"):
    """Seal the payload hash and record the confirmation and (marketing) the approval."""
    send["payloadHash"] = payload_hash(send)
    t = send["tenantId"]
    store.confirmations[(t, send["confirmationId"])] = {"user": send["sentBy"], "payloadHash": send["payloadHash"]}
    if send.get("approvalId"):
        batch = send.get("batch", {})
        store.approvals[(t, send["approvalId"])] = {
            "user": approver, "stepUp": True, "payloadHash": send["payloadHash"],
            "recipientCount": batch.get("recipientCount"), "recipientSetHash": batch.get("recipientSetHash")}
    return send


def base(purpose="marketing", mode="single", tenant=T):
    send = {"kind": "send_request", "tenantId": tenant, "idempotencyKey": "01JF0000000000000000000000",
            "connectionRef": "con_main", "senderDomainRef": "dom_news", "fromLocalPart": "hello",
            "fromDomain": "news.example.test", "purpose": purpose, "mode": mode, "country": "EG",
            "language": "en", "origin": "human", "sentBy": "usr_sender", "confirmationId": "cf_1",
            "riskClass": "R3", "tracking": {"opens": False, "clicks": False}, "sandbox": True,
            "testAllowlistRef": "tal_test", "params": ["Synthetic Co"]}
    if purpose == "marketing":
        send.update({"templateId": "tpl_promo", "templateVersion": 1, "templateHash": template_hash(PROMO),
                     "approvalId": "apr_1", "bodyUnsubscribeLink": True,
                     "headers": {"listUnsubscribePost": "List-Unsubscribe=One-Click",
                                 "dkimSignsUnsubscribeHeaders": True}})
    else:
        send.update({"templateId": "tpl_inv", "templateVersion": 1, "templateHash": template_hash(INVOICE),
                     "language": "ar", "documentRef": {"noticeType": "invoice", "id": "SINV-1"}})
    if mode == "single":
        send["contactRef"] = "ct_a"
        if purpose == "marketing":
            send["consentRef"] = "cr_ct_a"
    else:
        members = ["ct_a", "ct_b", "ct_c", "ct_x"]
        send["batch"] = {"batchId": "bat_1", "segmentRef": "seg_all", "recipientCount": 4,
                         "recipientSetHash": recipient_set_hash(members)}
    return send


def run(store, send, provider=None, tenant=T, user="usr_sender"):
    provider = provider or SandboxProvider()
    return execute_send(store, provider, send, tenant, user, CONFIG), provider


def refused(code, store, send, **kw):
    with pytest.raises(SendRefused) as exc:
        run(store, send, **kw)
    assert exc.value.code == code
    return exc.value


def test_marketing_single_sends_with_one_click_headers_and_hashed_token():
    s = make_store()
    result, provider = run(s, confirm(s, base()))
    assert result == {"sent": ["ct_a"], "skipped": {}}
    headers = provider.outbox[0]["headers"]
    assert headers["List-Unsubscribe"].startswith("<https://unsub.example.test/u/")
    assert headers["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    token = headers["List-Unsubscribe"][len("<https://unsub.example.test/u/"):-1]
    assert [r["tokenHash"] for r in s.unsubscribe_tokens.values()] == [sha256_of(token)] and token not in str(s.sends)


def test_transactional_sends_without_unsubscribe_headers():
    s = make_store()
    result, provider = run(s, confirm(s, base("transactional")))
    assert result["sent"] == ["ct_a"] and "headers" not in provider.outbox[0]


def test_idempotent_repeat_does_not_resend():
    s = make_store()
    send = confirm(s, base())
    _, provider = run(s, send)
    run(s, send, provider=provider)
    assert len(provider.outbox) == 1


def test_tenant_from_binding_not_payload():
    s = make_store()
    refused("EML-014", s, confirm(s, base(tenant=OTHER)))  # bound tenant is T


def test_ref_of_other_tenant_is_not_followed():
    s = make_store()
    del s.capabilities[(T, "con_main")]
    refused("EML-014", s, confirm(s, base()))


@pytest.mark.parametrize("purpose", ["marketing", "transactional"])
def test_a_reply_to_is_refused_until_it_can_be_looked_up_in_the_tenant(purpose):
    s, provider = make_store(), SandboxProvider()
    for ref in ("rt_of_another_tenant", "rt_own", ""):
        send = confirm(s, dict(base(purpose), replyToRef=ref))
        refused("EML-014", s, send, provider=provider)
    assert provider.outbox == [] and s.recipient_claims == {}


def test_secret_ref_tenant_segment_must_match():
    s = make_store()
    s.capabilities[(T, "con_main")]["apiKeyRef"] = "secret://tenant/t_beta/email/con_main/api_key"
    refused("EML-014", s, confirm(s, base()))


def test_unverified_or_mismatched_sender_domain_refused():
    s = make_store()
    s.domains[(T, "dom_news")]["state"] = "pending"
    refused("EML-003", s, confirm(s, base()))
    s = make_store()
    send = base()
    send["fromDomain"] = "other.example.test"
    refused("EML-003", s, confirm(s, send))


def test_marketing_single_needs_latest_consent_granted():
    s = make_store()
    s.consents.append({"id": "cr_rev", "tenantId": T, "contactRef": "ct_a", "channel": "email", "country": "EG",
                       "purpose": "marketing", "status": "revoked", "recordedAt": "2026-12-05T00:00:00Z"})
    refused("EML-004", s, confirm(s, base()))


def test_consent_of_other_tenant_does_not_count():
    s = make_store()
    for c in s.consents:
        c["tenantId"] = OTHER
    refused("EML-004", s, confirm(s, base()))


def test_suppressed_recipient_refused_under_any_held_key_and_invalid_lift_not_honoured():
    s = make_store()
    s.hash_keys[T] = {"key_v1": KEY, "key_v2": ROTATED}
    record_key_check(s, T, "key_v2", ROTATED)
    entry = {"tenantId": T, "suppressionId": "sup_1", "addressHashKeyId": "key_v1", "state": "active",
             "addressHash": address_hash(KEY, " CT_A@inbox.example.test"), "scope": "marketing", "supersedes": None}
    s.suppressions.append(entry)
    refused("EML-005", s, confirm(s, base()))
    tx = base("transactional")
    tx["idempotencyKey"] = "01JF0000000000000000000002"  # the refused marketing run keeps its own key
    assert run(s, confirm(s, tx))[0]["sent"] == ["ct_a"]  # scope marketing only
    s.suppressions.append(dict(entry, suppressionId="sup_2", state="lifted", supersedes="sup_1"))
    send = base()
    send["idempotencyKey"] = "01JF0000000000000000000001"
    refused("EML-005", s, confirm(s, send))  # the lift names no basis or lifter: invalid, still suppresses


def test_batch_skips_and_counts_refused_recipients():
    s = make_store()
    s.suppressions.append({"tenantId": T, "suppressionId": "sup_1", "addressHashKeyId": "key_v1",
                           "state": "active", "scope": "all", "supersedes": None,
                           "addressHash": address_hash(KEY, "ct_b@inbox.example.test")})
    s.consents.append({"id": "cr_r", "tenantId": T, "contactRef": "ct_c", "channel": "email", "country": "EG",
                       "purpose": "marketing", "status": "revoked", "recordedAt": "2026-12-06T00:00:00Z"})
    result, provider = run(s, confirm(s, base(mode="campaign_batch")))
    assert result == {"sent": ["ct_a"], "skipped": {"EML-005": 1, "EML-004": 1, "EML-012": 1}}
    assert [m["to"] for m in provider.outbox] == ["ct_a@inbox.example.test"]


def test_batch_recipient_set_change_voids_approval():
    s = make_store()
    send = confirm(s, base(mode="campaign_batch"))
    s.segments[(T, "seg_all")].append("ct_new")
    refused("stale_approval_state", s, send)
    assert s.approvals[(T, "apr_1")]["void"] is True


def test_sandbox_recipient_must_be_on_allowlist():
    s = make_store()
    s.allowlists[(T, "tal_test")] = {"ct_b"}
    refused("EML-012", s, confirm(s, base("transactional")))


def test_sandbox_flag_must_match_connection():
    s = make_store()
    send = base()
    send["sandbox"] = False
    del send["testAllowlistRef"]
    refused("EML-012", s, confirm(s, send))


def test_payload_change_after_confirmation_voids_both():
    s = make_store()
    send = confirm(s, base())
    send["params"] = ["Changed"]
    refused("stale_approval_state", s, send)
    assert s.confirmations[(T, "cf_1")]["void"] and s.approvals[(T, "apr_1")]["void"]


def test_approver_must_differ_from_sender_and_pass_step_up():
    s = make_store()
    refused("permission_denied", s, confirm(s, base(), approver="usr_sender"))
    s = make_store()
    send = confirm(s, base())
    s.approvals[(T, "apr_1")]["stepUp"] = False
    refused("permission_denied", s, send)


def test_approver_must_be_a_human_of_the_tenant():
    s = make_store()
    del s.users[(T, "usr_approver")]
    refused("permission_denied", s, confirm(s, base()))


def test_marketing_never_agent_drafted():
    s = make_store()
    send = base()
    send.update(origin="agent_draft", draftedBy="agt_writer")
    refused("permission_denied", s, confirm(s, send))


def test_agent_draft_needs_agent_drafter_id():
    s = make_store()
    send = base("transactional")
    send.update(origin="agent_draft", draftedBy="usr_sender")
    refused("permission_denied", s, confirm(s, send))
    s = make_store()
    send.update(draftedBy="agt_writer")
    assert run(s, confirm(s, send))[0]["sent"] == ["ct_a"]


def test_duplicate_segment_member_refused():
    s = make_store()
    s.segments[(T, "seg_all")] = ["ct_a", "ct_a", "ct_b", "ct_c"]
    send = base(mode="campaign_batch")
    send["batch"]["recipientSetHash"] = recipient_set_hash(["ct_a", "ct_a", "ct_b", "ct_c"])
    refused("invalid_request", s, confirm(s, send))


def test_consent_order_uses_parsed_time():
    s = make_store()
    s.consents.append({"id": "cr_rev", "tenantId": T, "contactRef": "ct_a", "channel": "email", "country": "EG",
                       "purpose": "marketing", "status": "revoked", "recordedAt": "2026-12-01T01:00:00+02:00"})
    assert run(s, confirm(s, base()))[0]["sent"] == ["ct_a"]  # 23:00Z the day before: older than the grant


def test_confirmation_must_be_by_sender():
    s = make_store()
    send = confirm(s, base())
    s.confirmations[(T, "cf_1")]["user"] = "usr_someone_else"
    refused("permission_denied", s, send)


def test_template_pin_and_category():
    s = make_store()
    send = confirm(s, base())
    s.templates[(T, "tpl_promo", 1, "en")]["hash"] = sha256_of("edited")
    refused("EML-017", s, send)
    s = make_store()
    s.templates[(T, "tpl_promo", 1, "en")]["category"] = "transactional"
    refused("EML-018", s, confirm(s, base()))


def test_document_party_must_be_the_contact():
    s = make_store()
    s.documents[(T, "SINV-1")]["party"] = "ct_b"
    refused("EML-018", s, confirm(s, base("transactional")))


def test_tracking_refused_until_consent_gate_exists():
    s = make_store()
    send = base()
    send["tracking"] = {"opens": True, "clicks": False}
    send["trackingPolicyRef"] = "tp_1"
    refused("EML-010", s, confirm(s, send))


def test_store_outage_fails_closed():
    s = make_store()
    send = confirm(s, base())
    s.fail = True
    _, provider = None, SandboxProvider()
    refused("unavailable", s, send, provider=provider)
    assert provider.outbox == []


def test_malformed_request_refused():
    s = make_store()
    send = confirm(s, base())
    broken = copy.deepcopy(send)
    del broken["senderDomainRef"]
    refused("invalid_request", s, broken)


def test_provider_failure_then_retry_sends_only_the_rest():
    s = make_store()
    send = confirm(s, base(mode="campaign_batch"))

    class FailSecond(SandboxProvider):
        def send(self, message):
            if len(self.outbox) == 1 and not getattr(self, "recovered", False):
                raise ProviderRefused("synthetic refusal")
            return super().send(message)

    s.allowlists[(T, "tal_test")] = {"ct_a", "ct_b", "ct_c", "ct_x"}
    provider = FailSecond()
    refused("EML-008", s, send, provider=provider)
    provider.recovered = True
    result, _ = run(s, send, provider=provider)
    assert [m["to"].split("@")[0] for m in provider.outbox] == ["ct_a", "ct_b", "ct_c", "ct_x"]
    assert result["sent"] == ["ct_a", "ct_b", "ct_c", "ct_x"]


def test_sandbox_provider_refuses_live_message():
    with pytest.raises(RuntimeError):
        SandboxProvider().send({"environment": "live"})


# Security review of #680 (Sonnet): one test per finding, written before the fix.

@pytest.mark.parametrize("local", ["a>\r\nBcc: x@evil.test", "Hello", "a b", "x" * 65])
def test_m1_from_local_part_must_match_schema(local):
    s = make_store()
    send = base()
    send["fromLocalPart"] = local
    refused("invalid_request", s, confirm(s, send))


@pytest.mark.parametrize("param", ["x" * 201, "line\r\nBcc: x@evil.test", "a\u2028b", 7])
def test_m1_params_must_match_schema(param):
    s = make_store()
    send = base()
    send["params"] = [param]
    refused("invalid_request", s, confirm(s, send))


def test_m1_too_many_params_refused():
    s = make_store()
    send = base()
    send["params"] = ["p"] * 21
    refused("invalid_request", s, confirm(s, send))


@pytest.mark.parametrize("address", ["ct_a@inbox.example.test, victim@other.test", "Name <ct_a@inbox.example.test>",
                                     "ct_a@inbox.example.test\r\nBcc: x@evil.test", "no-at-sign", "a@b@c.test"])
def test_m1_contact_address_must_be_exactly_one_address(address):
    s = make_store()
    s.contacts[(T, "ct_a")]["address"] = address
    _, provider = None, SandboxProvider()
    refused("invalid_request", s, confirm(s, base()), provider=provider)
    assert provider.outbox == []


def _consent(status, at, by="contact", cid="cr_x"):
    rec = {"id": cid, "tenantId": T, "contactRef": "ct_a", "channel": "email", "country": "EG",
           "purpose": "marketing", "status": status, "recordedAt": at}
    if status == "granted":
        rec.update(capturedBy=by, capturedAt=at)
    return rec


def test_m2_tenant_grant_does_not_lift_contact_revoke():
    s = make_store()
    s.consents.append(_consent("revoked", "2026-12-05T00:00:00Z", cid="cr_rev"))
    s.consents.append(_consent("granted", "2026-12-06T00:00:00Z", by="usr_sender", cid="cr_tenant"))
    send = base()
    send["consentRef"] = "cr_tenant"
    refused("EML-004", s, confirm(s, send))


def test_m2_contact_own_later_opt_in_lifts_revoke():
    s = make_store()
    s.consents.append(_consent("revoked", "2026-12-05T00:00:00Z", cid="cr_rev"))
    s.consents.append(_consent("granted", "2026-12-06T00:00:00Z", cid="cr_own"))
    send = base()
    send["consentRef"] = "cr_own"
    assert run(s, confirm(s, send))[0]["sent"] == ["ct_a"]


def test_m2_revoke_wins_a_tie():
    s = make_store()
    s.consents[:] = [_consent("granted", "2026-12-05T00:00:00Z", cid="cr_ct_a"),
                     _consent("revoked", "2026-12-05T00:00:00Z", cid="cr_rev")]
    refused("EML-004", s, confirm(s, base()))


def test_m3_concurrent_execution_cannot_send_twice():
    s = make_store()
    send = confirm(s, base())
    inner = []

    class Reentrant(SandboxProvider):
        def send(self, message):
            if not inner:
                inner.append("called")
                with pytest.raises(SendRefused) as exc:
                    execute_send(s, self, send, T, "usr_sender", CONFIG)
                inner.append(exc.value.code)
            return super().send(message)

    provider = Reentrant()
    run(s, send, provider=provider)
    assert len(provider.outbox) == 1 and inner == ["called", "request_in_progress"]


def test_m3_recipient_claimed_before_send_is_not_resent():
    s = make_store()
    send = confirm(s, base())

    class CrashAfterSend(SandboxProvider):
        def send(self, message):
            super().send(message)
            raise RuntimeError("timeout after the provider accepted")

    provider = CrashAfterSend()
    refused("EML-008", s, send, provider=provider)
    refused("outcome_unknown", s, send, provider=provider)
    assert len(provider.outbox) == 1  # at most once per recipient


def test_m3_store_loss_after_claim_blocks_retry():
    s = make_store()
    send = confirm(s, base())

    class StoreLost(SandboxProvider):
        def send(self, message):
            s.fail = True
            raise RuntimeError("crash")

    refused("EML-008", s, send, provider=StoreLost())
    s.fail = False
    provider = SandboxProvider()
    refused("request_in_progress", s, send, provider=provider)
    assert provider.outbox == []


def test_m4_unsubscribe_token_bound_to_recipient():
    s = make_store()
    send = confirm(s, base(mode="campaign_batch"))
    s.allowlists[(T, "tal_test")] = {"ct_a", "ct_b", "ct_c", "ct_x"}
    run(s, send)
    rows = list(s.unsubscribe_tokens.values())
    assert sorted(r["contactRef"] for r in rows) == ["ct_a", "ct_b", "ct_c", "ct_x"]
    assert all(r["tenantId"] == T and r["idempotencyKey"] == send["idempotencyKey"]
               and r["connectionRef"] == "con_main" and r["purpose"] == "marketing" for r in rows)
    assert len({r["tokenHash"] for r in rows}) == 4


def test_l1_marketing_needs_unsubscribe_headers_and_body_link():
    s = make_store()
    send = base()
    del send["headers"]
    refused("EML-006", s, confirm(s, send))
    s = make_store()
    send = base()
    send["bodyUnsubscribeLink"] = False
    refused("EML-006", s, confirm(s, send))


def test_l2_junk_hash_cannot_void_others_records():
    s = make_store()
    good = confirm(s, base())
    junk = dict(good, params=["other"], payloadHash="sha256:" + "0" * 64)
    refused("stale_approval_state", s, junk)
    assert not s.confirmations[(T, "cf_1")].get("void") and not s.approvals[(T, "apr_1")].get("void")
    assert run(s, good)[0]["sent"] == ["ct_a"]


def test_l2_caller_must_be_sent_by():
    s = make_store()
    refused("permission_denied", s, confirm(s, base()), user="usr_approver")


def test_l3_void_is_written_back():
    s = make_store()
    send = confirm(s, base())
    send["params"] = ["Changed"]
    puts = []
    original = s.put
    s.put = lambda table, key, value: (puts.append(table), original(table, key, value))
    refused("stale_approval_state", s, send)
    assert "confirmations" in puts and "approvals" in puts


@pytest.mark.parametrize("ref", ["https://x/t_alpha/other/other_conn/z/api_key",
                                 "secret://tenant/t_alpha/email/con_other/api_key"])
def test_l4_secret_ref_full_pattern_and_connection(ref):
    s = make_store()
    s.capabilities[(T, "con_main")]["apiKeyRef"] = ref
    refused("EML-014", s, confirm(s, base()))


def test_l5_unsubscribe_mid_batch_is_honoured():
    s = make_store()
    s.allowlists[(T, "tal_test")] = {"ct_a", "ct_b", "ct_c", "ct_x"}
    send = confirm(s, base(mode="campaign_batch"))

    class RevokeAfterFirst(SandboxProvider):
        def send(self, message):
            if not self.outbox:
                s.consents.append({"id": "cr_late", "tenantId": T, "contactRef": "ct_b", "channel": "email",
                                   "country": "EG", "purpose": "marketing", "status": "revoked",
                                   "recordedAt": "2026-12-09T00:00:00Z"})
            return super().send(message)

    result, _ = run(s, send, provider=RevokeAfterFirst())
    assert "ct_b" not in result["sent"] and result["skipped"] == {"EML-004": 1}


def test_l6_consent_country_comes_from_contact():
    s = make_store()
    s.contacts[(T, "ct_a")]["country"] = "QA"
    refused("EML-004", s, confirm(s, base()))


def test_l7_store_error_text_not_kept():
    s = make_store()
    send = confirm(s, base())
    s.fail = True
    err = refused("unavailable", s, send)
    assert err.__cause__ is None and "store" not in str(err)


@pytest.mark.parametrize("field,value", [("mode", "broadcast"), ("origin", "robot"), ("purpose", "other")])
def test_info_unknown_enum_values_refused(field, value):
    s = make_store()
    send = base()
    send[field] = value
    refused("invalid_request", s, confirm(s, send))


def test_provider_without_usable_message_id_is_refused_and_not_resent():
    class NoId(SandboxProvider):
        def send(self, message):
            super().send(message)
            return None
    s = make_store()
    send = confirm(s, base())
    provider = NoId()
    refused("unavailable", s, send, provider=provider)
    refused("outcome_unknown", s, send, provider=provider)  # the claim stays: never resent
    assert len(provider.outbox) == 1 and s.provider_messages == {}


def test_send_record_uses_the_explicit_current_key_not_dict_order():
    s = make_store()
    s.hash_keys[T] = {"key_v2": ROTATED, "key_v1": KEY}  # v1 current though listed last
    record_key_check(s, T, "key_v2", ROTATED)
    run(s, confirm(s, base("transactional")))
    [record] = s.provider_messages.values()
    assert record["addressHashKeyId"] == "key_v1"
    del s.hash_key_current[T]
    tx = base("transactional")
    tx["idempotencyKey"] = "01JF0000000000000000000003"
    refused("unavailable", s, confirm(s, tx))  # no current key: fail closed


class LiveProvider(SandboxProvider):
    """A stand-in for a live adapter: it would accept any message it is given."""

    environment = "live"

    def send(self, message):
        self.outbox.append(dict(message))
        return "live_%d" % len(self.outbox)


def test_live_is_refused_before_anything_is_claimed_or_counted():
    s, provider = make_store(), LiveProvider()
    s.capabilities[(T, "con_main")].update(environment="live", siteClass="production")
    send = base()
    del send["sandbox"], send["testAllowlistRef"]  # a live send names neither
    refused("EML-016", s, confirm(s, send), provider=provider)
    assert provider.outbox == [] and s.sends == {} and s.recipient_claims == {} and s.send_counts == {}
    assert s.unsubscribe_tokens == {}


@pytest.mark.parametrize("environment", [
    "Sandbox", "SANDBOX", " sandbox", "sandbox ", "sandbox\n", "sandbox\u200b",
    "\u0455andbox", "sandb\u043ex", "\uff53andbox", "",  # Cyrillic dze and o, full-width s
])
def test_only_the_exact_word_sandbox_passes(environment):
    s, provider = make_store(), LiveProvider()
    provider.environment = environment  # provider and connection agree, so only the exact-word check is left
    s.capabilities[(T, "con_main")]["environment"] = environment
    send = base()
    del send["sandbox"], send["testAllowlistRef"]
    refused("EML-016", s, confirm(s, send), provider=provider)
    assert provider.outbox == [] and s.sends == {} and s.recipient_claims == {} and s.send_counts == {}


# --- marketing by the recipient's country (ADR-0165, LEG-011) --------------------------------------------

def country_store(country):
    """ct_a's contact, consent and send all name ``country``, so only the country itself can refuse."""
    s = make_store()
    s.contacts[(T, "ct_a")]["country"] = country
    for c in s.consents:
        if c["contactRef"] == "ct_a":
            c["country"] = country
    return s


def country_send(country, purpose="marketing"):
    send = base(purpose)
    send["country"] = country
    return send


NOT_ALLOWED = ["SA", "AE", None, "", "XX", "sa", "eg", " EG", "KSA", ["EG"]]


@pytest.mark.parametrize("country", NOT_ALLOWED, ids=repr)
def test_marketing_refused_where_consent_rule_is_not_confirmed_or_country_not_established(country):
    s = country_store(country)
    provider = SandboxProvider()
    refused("EML-004", s, confirm(s, country_send(country)), provider=provider)
    assert provider.outbox == [] and s.unsubscribe_tokens == {} and s.recipient_claims == {}


def test_marketing_refused_when_the_contact_has_no_country_field():
    s = country_store(None)
    del s.contacts[(T, "ct_a")]["country"]
    refused("EML-004", s, confirm(s, country_send(None)))


@pytest.mark.parametrize("country", ["EG", "QA"])
def test_marketing_sent_in_an_allowed_country(country):
    s = country_store(country)
    result, provider = run(s, confirm(s, country_send(country)))
    assert result["sent"] == ["ct_a"] and len(provider.outbox) == 1


@pytest.mark.parametrize("country", ["SA", "AE"])
def test_marketing_country_is_the_contacts_not_the_one_the_send_names(country):
    s = make_store()
    s.contacts[(T, "ct_a")]["country"] = country
    refused("EML-004", s, confirm(s, country_send("EG")))


def test_batch_skips_and_counts_recipients_in_a_country_not_allowed():
    s = make_store()
    s.allowlists[(T, "tal_test")] = {"ct_a", "ct_b", "ct_c", "ct_x"}
    s.contacts[(T, "ct_a")]["country"] = "SA"
    s.contacts[(T, "ct_b")]["country"] = "AE"
    del s.contacts[(T, "ct_c")]["country"]
    result, provider = run(s, confirm(s, base(mode="campaign_batch")))
    assert result == {"sent": ["ct_x"], "skipped": {"EML-004": 3}} and len(provider.outbox) == 1


@pytest.mark.parametrize("country", ["SA", "AE", None])
def test_a_batch_that_names_the_country_not_allowed_itself_mails_nobody(country):
    """Contacts, consents and the campaign all name ``country``, so only the country itself can refuse."""
    s = make_store()
    for row in [s.contacts[(T, c)] for c in ("ct_a", "ct_b", "ct_c", "ct_x")] + s.consents:
        row["country"] = country
    s.allowlists[(T, "tal_test")] = {"ct_a", "ct_b", "ct_c", "ct_x"}
    result, provider = run(s, confirm(s, dict(base(mode="campaign_batch"), country=country)))
    assert result == {"sent": [], "skipped": {"EML-004": 4}} and provider.outbox == []


@pytest.mark.parametrize("country", ["SA", "AE", "EG", "XX", None])
def test_transactional_does_not_depend_on_the_contacts_country(country):
    s = country_store(country)
    result, _ = run(s, confirm(s, country_send("SA", "transactional")))
    assert result["sent"] == ["ct_a"]
