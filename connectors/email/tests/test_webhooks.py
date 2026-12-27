"""DSC-026 webhook slice: verification per scheme, dedup, age rules, suppression before acknowledgement.

Synthetic data only. SNS and SendGrid signatures are asymmetric (RSA, ECDSA) and stdlib has no
verifier for them, so tests inject a fake verifier (HMAC under a test key) that checks the exact
signed bytes; with no verifier injected the receiver refuses (default fail closed).
"""

import ast
import base64
import hashlib
import hmac
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from email_connector.gate import SendRefused, _recipient_check, address_hash, execute_send  # noqa: E402
from email_connector.key_rotation import end_wait_without_key, record_key_check, rows_per_version  # noqa: E402
from email_connector.sandbox_provider import SandboxProvider  # noqa: E402
from email_connector.memory_store import MemoryStore, StoreUnavailable  # noqa: E402
from email_connector.webhook import dedup_key, receive_webhook  # noqa: E402
from test_send_gate import CONFIG as SEND_CONFIG, KEY, OTHER, ROTATED, T, base, confirm, make_store, run  # noqa: E402

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)
EP = "ep_9fQ2xLm7Zt"
FAKE_ASYM_KEY = b"fake-asymmetric-stand-in"
MG_KEY = b"synthetic-mailgun-signing-key"
TOPIC = "arn:aws:sns:me-south-1:000000000000:synthetic-ses"
CERT = "https://sns.me-south-1.amazonaws.com/SimpleNotificationService-synthetic.pem"
CONFIG = {"postmark_ip_ranges": ["192.0.2.0/24"]}
CONNECTOR = {"sns_signature_v2": "email.ses", "basic_auth_ip_allowlist": "email.postmark",
             "ecdsa_signed_timestamp": "email.sendgrid", "hmac_sha256_timestamp_token": "email.mailgun"}
SCHEMES = list(CONNECTOR)


def fake_verify(material, signed, signature):
    """Stands in for RSA or ECDSA verification: true only for the exact signed bytes."""
    expected = base64.b64encode(hmac.new(FAKE_ASYM_KEY, signed, hashlib.sha256).digest()).decode()
    return hmac.compare_digest(expected, signature)


VERIFIERS = {"sns_signature_v2": fake_verify, "ecdsa_signed_timestamp": fake_verify}


def iso(when):
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def wh_store(scheme, store=None, send=True):
    s = store or make_store()
    signed = scheme in ("ecdsa_signed_timestamp", "hmac_sha256_timestamp_token")
    cap = s.capabilities[(T, "con_main")]
    cap["connectorId"] = CONNECTOR[scheme]
    cap["webhook"] = {"scheme": scheme, "signedTimestamp": signed, "replayWindowSeconds": 300 if signed else None,
                      "maxEventAgeHours": 72, "dedupRetentionHours": 192, "dedupStore": "durable"}
    s.endpoints[EP] = {"tenantId": T, "connectionRef": "con_main"}
    s.webhook_secrets[(T, "con_main")] = {
        "sns_signature_v2": {"topicArn": TOPIC},
        "basic_auth_ip_allowlist": {"user": "hook", "password": "synthetic-pass"},
        "ecdsa_signed_timestamp": {"publicKey": "synthetic-public-key"},
        "hmac_sha256_timestamp_token": {"signingKey": MG_KEY}}[scheme]
    if send:
        run(s, confirm(s, base()))  # a real send: provider message sbx_1 to ct_a
    return s


def sns_string(env):
    keys = ["Message", "MessageId"] + (["Subject"] if "Subject" in env else []) + ["Timestamp", "TopicArn", "Type"]
    return "".join("%s\n%s\n" % (k, env[k]) for k in keys).encode()


def request(scheme, etype, eid="ev_1", when=NOW, mid="sbx_1", **kw):
    """A signed provider request carrying one event of v1 type etype (or a provider-specific raw type)."""
    headers, ip = {}, "198.51.100.7"
    to = kw.get("to", "ct_b@inbox.example.test")
    if scheme == "sns_signature_v2":
        kinds = {"bounced": ("Bounce", {"bounce": {"bounceType": kw.get("bounce", "Permanent"), "timestamp": iso(when),
                                                    "bouncedRecipients": [{"emailAddress": to,
                                                                           "status": "5.1.1"}]}}),
                 "complained": ("Complaint", {"complaint": {"timestamp": iso(when),
                                                         "complainedRecipients": [{"emailAddress": to}]}}),
                 "delivered": ("Delivery", {"delivery": {"timestamp": iso(when)}})}
        name, part = kinds.get(etype, (etype, {"x": {"timestamp": iso(when)}}))
        msg = dict(part, eventType=name, mail={"messageId": mid})
        env = {"Type": "Notification", "MessageId": eid, "TopicArn": kw.get("topic", TOPIC), "Message": json.dumps(msg),
               "Timestamp": iso(NOW), "SignatureVersion": kw.get("version", "2"),
               "SigningCertURL": kw.get("cert", CERT)}
        env["Signature"] = base64.b64encode(hmac.new(FAKE_ASYM_KEY, sns_string(env), hashlib.sha256).digest()).decode()
        body = json.dumps(env).encode()
    elif scheme == "basic_auth_ip_allowlist":
        kinds = {"bounced": {"RecordType": "Bounce", "Type": kw.get("bounce", "HardBounce"), "BouncedAt": iso(when)},
                 "complained": {"RecordType": "SpamComplaint", "Type": "SpamComplaint", "BouncedAt": iso(when)},
                 "unsubscribed": {"RecordType": "SubscriptionChange", "SuppressSending": True, "ChangedAt": iso(when)},
                 "delivered": {"RecordType": "Delivery", "DeliveredAt": iso(when)}}
        event = dict(kinds.get(etype, {"RecordType": etype, "ReceivedAt": iso(when)}), MessageID=mid,
                     Email=to)
        body = json.dumps(event).encode()
        cred = base64.b64encode(("hook:%s" % kw.get("password", "synthetic-pass")).encode()).decode()
        headers["authorization"] = "Basic " + cred
        ip = kw.get("ip", "192.0.2.10")
    elif scheme == "ecdsa_signed_timestamp":
        names = {"bounced": "bounce", "complained": "spamreport", "unsubscribed": "unsubscribe", "delivered": "delivered"}
        event = {"event": names.get(etype, etype), "sg_event_id": eid, "sg_message_id": mid + ".filter0001",
                 "timestamp": int(when.timestamp()), "email": to}
        if etype == "bounced":
            event.update(type=kw.get("bounce", "bounce"), status="5.1.1")
        body = json.dumps([event]).encode()
        ts = str(int(kw.get("signed_at", NOW).timestamp()))
        headers["x-twilio-email-event-webhook-timestamp"] = ts
        headers["x-twilio-email-event-webhook-signature"] = base64.b64encode(
            hmac.new(FAKE_ASYM_KEY, ts.encode() + body, hashlib.sha256).digest()).decode()
    else:
        names = {"bounced": "failed", "complained": "complained", "unsubscribed": "unsubscribed", "delivered": "delivered"}
        ts, token = str(int(kw.get("signed_at", NOW).timestamp())), kw.get("nonce", "tok_" + eid)
        sig = hmac.new(kw.get("key", MG_KEY), (ts + token).encode(), hashlib.sha256).hexdigest()
        data = {"id": eid, "event": names.get(etype, etype), "timestamp": when.timestamp(),
                "recipient": to, "message": {"headers": {"message-id": mid}}}
        if etype == "bounced":
            data.update(severity=kw.get("bounce", "permanent"), **{"delivery-status": {"enhanced-code": "5.1.1"}})
        body = json.dumps({"signature": {"timestamp": ts, "token": token, "signature": sig},
                           "event-data": data}).encode()
    return {"headers": headers, "body": body, "sourceIp": ip}


def receive(store, req, endpoint=EP, verifiers=VERIFIERS, now=NOW):
    return receive_webhook(store, endpoint, req, CONFIG, now, verifiers)


def active(store, reason=None):
    return [e for e in store.suppressions if e["state"] == "active" and reason in (None, e["reason"])]


def audit_codes(store):
    return [a.get("code") for a in store.audit]


def resend_refused(store):
    send = base()
    send["idempotencyKey"] = "01JF0000000000000000000009"
    with pytest.raises(SendRefused) as exc:
        run(store, confirm(store, send))
    return exc.value.code


# --- verification per scheme ---------------------------------------------------------------------------

@pytest.mark.parametrize("scheme", SCHEMES)
def test_verified_hard_bounce_suppresses_before_ack_and_blocks_next_send(scheme):
    s = wh_store(scheme)
    assert receive(s, request(scheme, "bounced")) == 200
    [entry] = active(s, "hard_bounce")
    assert entry["scope"] == "all" and entry["contactRef"] == "ct_a"
    assert entry["addressHash"] == address_hash(KEY, "ct_a@inbox.example.test")  # from our send record, not the body
    [event] = [e for e in s.delivery_events if e["eventType"] == "bounced"]
    assert event["trust"] == "untrusted" and event["suppressionId"] == entry["suppressionId"]
    assert event["webhook"]["signatureVerified"] is True and event["tenantId"] == T
    assert resend_refused(s) == "EML-005"


BAD = [
    ("sns_signature_v2", {}, {"sns_signature_v2": lambda m, s, g: False}),
    ("sns_signature_v2", {"version": "1"}, VERIFIERS),
    ("sns_signature_v2", {"cert": "https://sns.me-south-1.amazonaws.com.evil.test/x.pem"}, VERIFIERS),
    ("sns_signature_v2", {"cert": "http://sns.me-south-1.amazonaws.com/x.pem"}, VERIFIERS),
    ("sns_signature_v2", {"topic": "arn:aws:sns:me-south-1:000000000000:other"}, VERIFIERS),
    ("basic_auth_ip_allowlist", {"password": "wrong-pass"}, VERIFIERS),
    ("basic_auth_ip_allowlist", {"ip": "203.0.113.9"}, VERIFIERS),
    ("ecdsa_signed_timestamp", {}, {"ecdsa_signed_timestamp": lambda m, s, g: False}),
    ("ecdsa_signed_timestamp", {"signed_at": NOW - timedelta(seconds=301)}, VERIFIERS),
    ("hmac_sha256_timestamp_token", {"key": b"another-key"}, VERIFIERS),
    ("hmac_sha256_timestamp_token", {"signed_at": NOW - timedelta(seconds=301)}, VERIFIERS),
]


@pytest.mark.parametrize("scheme,kw,verifiers", BAD)
def test_failed_verification_is_401_nothing_processed_and_audited_with_endpoint_and_code_only(scheme, kw, verifiers):
    s = wh_store(scheme)
    assert receive(s, request(scheme, "bounced", **kw), verifiers=verifiers) == 401
    assert active(s) == [] and s.delivery_events == [] and s.dedup == {}
    assert s.audit == [{"event": "email.webhook_rejected", "endpoint": EP, "code": "EML-001"}]


def test_tampered_body_fails_where_the_body_is_signed():
    s = wh_store("hmac_sha256_timestamp_token")
    req = request("hmac_sha256_timestamp_token", "bounced")
    req["body"] = req["body"].replace(b'"sbx_1"', b'"sbx_2"')
    # Mailgun signs timestamp and token only, so the body is not covered; "own send only" still holds
    assert receive(s, req) == 503 and active(s) == []  # unknown message id, recent: retried, never acked
    s2 = wh_store("ecdsa_signed_timestamp")
    req = request("ecdsa_signed_timestamp", "bounced")
    req["body"] = req["body"].replace(b"5.1.1", b"5.1.2")
    assert receive(s2, req) == 401


def test_postmark_basic_auth_missing_header_refused():
    s = wh_store("basic_auth_ip_allowlist")
    req = request("basic_auth_ip_allowlist", "bounced")
    del req["headers"]["authorization"]
    assert receive(s, req) == 401


def test_postmark_ip_from_connection_not_forwarded_header():
    s = wh_store("basic_auth_ip_allowlist")
    req = request("basic_auth_ip_allowlist", "bounced", ip="203.0.113.9")
    req["headers"]["x-forwarded-for"] = "192.0.2.10"
    assert receive(s, req) == 401


def test_unknown_endpoint_is_404_with_platform_counter_and_no_tenant_audit():
    s = wh_store("hmac_sha256_timestamp_token")
    assert receive(s, request("hmac_sha256_timestamp_token", "bounced"), endpoint="ep_unknown") == 404
    assert s.audit == [] and s.platform_counters == {"email.webhook_unknown_endpoint": 1}


def sendgrid_signed(events_or_body, at=NOW):
    body = events_or_body if isinstance(events_or_body, bytes) else json.dumps(events_or_body).encode()
    ts = str(int(at.timestamp()))
    sig = base64.b64encode(hmac.new(FAKE_ASYM_KEY, ts.encode() + body, hashlib.sha256).digest()).decode()
    return {"headers": {"x-twilio-email-event-webhook-timestamp": ts, "x-twilio-email-event-webhook-signature": sig},
            "body": body, "sourceIp": "198.51.100.7"}


def test_oversized_body_refused_before_parsing_and_alerted():
    s = wh_store("hmac_sha256_timestamp_token")
    req = request("hmac_sha256_timestamp_token", "bounced")
    req["body"] = b"{" + b" " * (1024 * 1024) + b"}"
    assert receive(s, req) == 413 and active(s) == []
    [row] = s.audit
    assert row["code"] == "body_too_large" and row["alert"] is True and row["tenantId"] == T


def test_signed_sendgrid_batch_over_768_kb_is_applied():
    s = wh_store("ecdsa_signed_timestamp")
    complaint = json.loads(request("ecdsa_signed_timestamp", "complained")["body"])[0]
    filler = dict(complaint, sg_event_id="ev_fill", event="processed", pad="x" * (800 * 1024))
    req = sendgrid_signed([filler, complaint])
    assert 768 * 1024 < len(req["body"]) < 1024 * 1024
    assert receive(s, req) == 200 and len(active(s, "complaint")) == 1


def test_deeply_nested_json_is_refused_not_raised():
    deep = b"[" * 100000 + b"]" * 100000
    s = wh_store("ecdsa_signed_timestamp")
    assert receive(s, sendgrid_signed(deep)) in (200, 400)  # parsed or not, never raised; nothing applied
    assert active(s) == [] and set(audit_codes(s)) & {"invalid_body", "invalid_event"}
    s = wh_store("hmac_sha256_timestamp_token")
    req = request("hmac_sha256_timestamp_token", "bounced")
    assert receive(s, dict(req, body=b'{"signature":' + deep + b"}")) == 401


def test_capability_without_webhook_is_404_not_an_exception():
    s = wh_store("ecdsa_signed_timestamp")
    del s.capabilities[(T, "con_main")]["webhook"]
    assert receive(s, request("ecdsa_signed_timestamp", "bounced")) == 404


# --- replay and duplicates ------------------------------------------------------------------------------

def test_mailgun_token_reuse_refused():
    s = wh_store("hmac_sha256_timestamp_token")
    assert receive(s, request("hmac_sha256_timestamp_token", "delivered", eid="ev_1", nonce="tok_same")) == 200
    assert receive(s, request("hmac_sha256_timestamp_token", "bounced", eid="ev_2", nonce="tok_same")) == 401
    assert active(s) == []


@pytest.mark.parametrize("scheme", SCHEMES)
def test_duplicate_event_acknowledged_and_dropped(scheme):
    s = wh_store(scheme)
    assert receive(s, request(scheme, "bounced", eid="ev_dup", nonce="tok_a")) == 200
    assert receive(s, request(scheme, "bounced", eid="ev_dup", nonce="tok_b")) == 200
    assert len(active(s)) == 1 and len(s.delivery_events) == 1


def test_dedup_key_is_unambiguous_hash():
    assert dedup_key("email.ses", "con_a", "b:c") != dedup_key("email.ses", "con_a:b", "c")
    assert dedup_key("email.ses", "con_a", "x").startswith("sha256:")


# --- suppression before acknowledgement -----------------------------------------------------------------

class FlakyStore(MemoryStore):
    """Fails the next writes to one table, then recovers."""

    def __init__(self):
        super().__init__()
        self.fail_table, self.fail_times = None, 0

    def append(self, table, value):
        if table == self.fail_table and self.fail_times:
            self.fail_times -= 1
            raise StoreUnavailable("synthetic outage")
        super().append(table, value)


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("table", ["suppressions", "consents"])
def test_store_failure_before_suppression_is_5xx_and_retry_writes_it(scheme, table):
    s = make_store()
    s.__class__ = FlakyStore
    s.fail_table, s.fail_times = None, 0
    wh_store(scheme, s)
    s.fail_table, s.fail_times = table, 1
    req = request(scheme, "complained" if table == "consents" else "bounced")
    assert receive(s, req) == 503
    assert s.delivery_events == []  # nothing acknowledged
    assert receive(s, req) == 200  # the provider's retry is not dropped as a duplicate
    assert len(active(s)) == 1
    assert resend_refused(s) == "EML-005"


def test_dedup_store_outage_is_5xx():
    s = wh_store("hmac_sha256_timestamp_token")
    s.fail = True
    assert receive(s, request("hmac_sha256_timestamp_token", "bounced")) == 503


# --- own send only, untrusted content -------------------------------------------------------------------

def test_event_for_message_not_sent_on_this_connection_is_dropped():
    s = wh_store("hmac_sha256_timestamp_token")
    run(s, confirm(s, base("transactional", tenant=OTHER)), tenant=OTHER)  # OTHER's messages stay under OTHER
    del s.provider_messages[(T, "con_main", "sbx_1")]
    assert (OTHER, "con_main", "sbx_1") in s.provider_messages  # same provider id, other tenant
    old = NOW - timedelta(hours=2)
    assert receive(s, request("hmac_sha256_timestamp_token", "bounced", mid="sbx_1", when=old)) == 200
    assert active(s) == [] and audit_codes(s) == ["EML-002"]


def test_recent_event_for_unrecorded_message_is_retried_not_acked():
    s = wh_store("sns_signature_v2")
    record = s.provider_messages.pop((T, "con_main", "sbx_1"))  # send record not written yet
    req = request("sns_signature_v2", "complained")
    assert receive(s, req) == 503 and s.dedup == {}
    s.provider_messages[(T, "con_main", "sbx_1")] = record
    assert receive(s, req) == 200 and len(active(s, "complaint")) == 1


def test_unknown_message_in_batch_does_not_block_the_rest():
    s = wh_store("ecdsa_signed_timestamp")
    good = json.loads(request("ecdsa_signed_timestamp", "complained")["body"])[0]
    other = dict(good, sg_event_id="ev_other", sg_message_id="sbx_tenant_other_mail")
    undated = dict(other, sg_event_id="ev_undated", timestamp=None)
    body = json.dumps([other, undated, good]).encode()
    ts = str(int(NOW.timestamp()))
    sig = base64.b64encode(hmac.new(FAKE_ASYM_KEY, ts.encode() + body, hashlib.sha256).digest()).decode()
    req = {"headers": {"x-twilio-email-event-webhook-timestamp": ts, "x-twilio-email-event-webhook-signature": sig},
           "body": body, "sourceIp": "198.51.100.7"}
    assert receive(s, req) == 503  # the recent unknown one is retried
    assert len(active(s, "complaint")) == 1  # but the complaint was written on the first delivery
    assert audit_codes(s).count("EML-002") == 1  # the undated unknown one is acknowledged
    assert receive(s, req, now=NOW + timedelta(minutes=4)) == 503  # retry: still unknown, no duplicate writes
    assert len(active(s, "complaint")) == 1 and len(s.delivery_events) == 1


def test_stuck_in_progress_dedup_claim_is_retaken_after_lease():
    s = wh_store("sns_signature_v2")
    req = request("sns_signature_v2", "bounced")
    from email_connector.webhook import dedup_key as dk
    s.dedup[(T, dk("email.ses", "con_main", "ev_1"))] = {"state": "in_progress", "at": NOW - timedelta(minutes=1)}
    assert receive(s, req) == 503
    assert receive(s, req, now=NOW + timedelta(minutes=10)) == 200 and len(active(s)) == 1


def not_checked(store, req, verifiers=VERIFIERS, config=CONFIG):
    """Nothing is processed, an alert is written, and the provider is asked to send again: never 401."""
    status = receive_webhook(store, EP, req, config, NOW, verifiers)
    return (status == 503 and audit_codes(store) == ["verification_unavailable"] and store.audit[0]["alert"] is True
            and active(store) == [] and store.delivery_events == [] and store.dedup == {})


class Panic(BaseException):
    """As a panic in the library's Rust code: not an Exception."""


@pytest.mark.parametrize("scheme", ["sns_signature_v2", "ecdsa_signed_timestamp"])
@pytest.mark.parametrize("fault", [None, RuntimeError("can't start new thread"), ValueError("x"), KeyError("x"), MemoryError(), Panic()])
def test_a_check_that_could_not_run_is_503_with_an_alert(scheme, fault):
    def boom(*a):
        raise fault
    assert not_checked(wh_store(scheme), request(scheme, "bounced"), {scheme: boom} if fault else {})


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_stored_secret_that_cannot_be_used_is_503_and_never_lets_a_request_in(scheme):
    s = wh_store(scheme)
    good, s.webhook_secrets[(T, "con_main")] = s.webhook_secrets[(T, "con_main")], "text"
    assert not_checked(s, request(scheme, "bounced"))
    for name in good:
        for bad in (None, 7, type(good[name])()):
            s = wh_store(scheme)
            s.webhook_secrets[(T, "con_main")] = dict(good, **{name: bad})
            assert not_checked(s, request(scheme, "bounced", key=b"")), (name, bad)  # b"": signed with an empty key


@pytest.mark.parametrize("scheme,name", [("sns_signature_v2", "dedupRetentionHours"), ("hmac_sha256_timestamp_token", "dedupRetentionHours"),
                                         ("hmac_sha256_timestamp_token", "replayWindowSeconds"), ("ecdsa_signed_timestamp", "replayWindowSeconds")])
def test_a_limit_missing_from_the_connection_is_503(scheme, name):
    for bad in (None, "300", 0, True):
        s = wh_store(scheme)
        s.capabilities[(T, "con_main")]["webhook"][name] = bad
        assert not_checked(s, request(scheme, "bounced")), bad


def test_without_usable_source_ranges_a_postmark_request_is_503():
    for config in ({}, {"postmark_ip_ranges": []}, {"postmark_ip_ranges": None}, {"postmark_ip_ranges": ["x"]}):
        assert not_checked(wh_store("basic_auth_ip_allowlist"), request("basic_auth_ip_allowlist", "bounced"), config=config)


def test_one_bad_sendgrid_event_does_not_drop_the_batch():
    s = wh_store("ecdsa_signed_timestamp")
    good = json.loads(request("ecdsa_signed_timestamp", "complained")["body"])[0]
    body = json.dumps([{"event": "bounce"}, dict(good, event="delivered", timestamp=1e20, sg_event_id="ev_big"), good]).encode()
    ts = str(int(NOW.timestamp()))
    sig = base64.b64encode(hmac.new(FAKE_ASYM_KEY, ts.encode() + body, hashlib.sha256).digest()).decode()
    req = {"headers": {"x-twilio-email-event-webhook-timestamp": ts, "x-twilio-email-event-webhook-signature": sig},
           "body": body, "sourceIp": "198.51.100.7"}
    assert receive(s, req) == 200
    assert len(active(s, "complaint")) == 1 and "invalid_event" in audit_codes(s)


def test_postmark_subscription_change_for_complaint_is_not_an_unsubscribe():
    s = wh_store("basic_auth_ip_allowlist")
    req = request("basic_auth_ip_allowlist", "unsubscribed")
    event = json.loads(req["body"])
    req["body"] = json.dumps(dict(event, SuppressionReason="SpamComplaint")).encode()
    assert receive(s, req) == 200 and active(s) == [] and "EML-013" in audit_codes(s)


def test_no_body_text_is_stored():
    s = wh_store("basic_auth_ip_allowlist")
    receive(s, request("basic_auth_ip_allowlist", "bounced"))
    stored = json.dumps([s.delivery_events, s.suppressions, s.audit, s.consents], default=str)
    assert "ct_b@" not in stored and "inbox.example.test" not in stored


# --- age, stale revoke and unknown types ----------------------------------------------------------------

def test_old_delivered_dropped_but_old_hard_bounce_applied():
    s = wh_store("ecdsa_signed_timestamp")
    old = NOW - timedelta(hours=73)
    assert receive(s, request("ecdsa_signed_timestamp", "delivered", eid="ev_d", when=old)) == 200
    assert s.delivery_events == [] and "stale_event" in audit_codes(s)
    assert receive(s, request("ecdsa_signed_timestamp", "bounced", eid="ev_b", when=old - timedelta(days=30))) == 200
    assert len(active(s, "hard_bounce")) == 1


def test_future_delivered_dropped():
    s = wh_store("ecdsa_signed_timestamp")
    assert receive(s, request("ecdsa_signed_timestamp", "delivered", when=NOW + timedelta(seconds=301))) == 200
    assert s.delivery_events == []


@pytest.mark.parametrize("scheme,etype", [("basic_auth_ip_allowlist", "unsubscribed"),
                                          ("sns_signature_v2", "complained"),
                                          ("ecdsa_signed_timestamp", "complained")])
def test_revoke_predating_contacts_own_latest_opt_in_writes_nothing(scheme, etype):
    s = wh_store(scheme)  # ct_a opted in (capturedBy contact) at 2026-12-01
    before = datetime(2026, 11, 30, tzinfo=timezone.utc)
    assert receive(s, request(scheme, etype, when=before)) == 200
    assert active(s) == [] and s.delivery_events == [] and "stale_revoke" in audit_codes(s)
    assert [c["status"] for c in s.consents if c["contactRef"] == "ct_a"] == ["granted"]


def test_tenant_recorded_grant_does_not_make_complaint_stale():
    s = wh_store("sns_signature_v2")
    s.consents.append({"id": "cr_tenant", "tenantId": T, "contactRef": "ct_a", "channel": "email", "country": "EG",
                       "purpose": "marketing", "status": "granted", "recordedAt": "2026-12-10T00:00:00Z",
                       "capturedBy": "usr_sender", "capturedAt": "2026-12-10T00:00:00Z"})
    assert receive(s, request("sns_signature_v2", "complained", when=datetime(2026, 12, 5, tzinfo=timezone.utc))) == 200
    assert len(active(s, "complaint")) == 1


@pytest.mark.parametrize("scheme,etype,reason,revoked_by", [
    ("sns_signature_v2", "complained", "complaint", "provider_block"),
    ("basic_auth_ip_allowlist", "unsubscribed", "unsubscribe", "contact_request"),
    ("hmac_sha256_timestamp_token", "unsubscribed", "unsubscribe", "contact_request")])
def test_complaint_or_unsubscribe_writes_suppression_and_revoke(scheme, etype, reason, revoked_by):
    s = wh_store(scheme)
    assert receive(s, request(scheme, etype)) == 200
    [entry] = active(s, reason)
    revoke = [c for c in s.consents if c["status"] == "revoked"]
    assert len(revoke) == 1 and revoke[0]["revokedBy"] == revoked_by and revoke[0]["supersedes"] == "cr_ct_a"
    [event] = s.delivery_events
    assert event["suppressionId"] == entry["suppressionId"] and event["consentRevocationRef"] == revoke[0]["id"]
    assert resend_refused(s) == "EML-005"


@pytest.mark.parametrize("scheme", SCHEMES)
def test_unknown_event_type_acknowledged_dropped_and_audited(scheme):
    s = wh_store(scheme)
    assert receive(s, request(scheme, "deferred_magic")) == 200
    assert s.delivery_events == [] and active(s) == [] and "EML-013" in audit_codes(s)


def test_soft_bounce_recorded_without_suppression():
    s = wh_store("hmac_sha256_timestamp_token")
    assert receive(s, request("hmac_sha256_timestamp_token", "bounced", bounce="temporary")) == 200
    assert active(s) == [] and s.delivery_events[0]["bounceType"] == "soft"


# --- send record not written after a send (review Medium, fixed in full) ---------------------------------

A_ADDR = "ct_a@inbox.example.test"
LATE = NOW - timedelta(hours=1)  # past the unknown-message grace


def unrecorded(scheme, tenant=T, contact="ct_a", key="01JF0000000000000000000000", store=None,
               claimed=LATE - timedelta(minutes=30)):
    """A send that reached the provider but whose provider_messages record failed to write."""
    s = store or wh_store(scheme, send=False)
    send = base("transactional", tenant=tenant)
    send.update(contactRef=contact, idempotencyKey=key, documentRef={"noticeType": "invoice", "id": "SINV-" + contact})
    s.documents[(tenant, "SINV-" + contact)] = {"noticeType": "invoice", "party": contact}
    s.fail_tables = {"provider_messages"}
    with pytest.raises(SendRefused):
        execute_send(s, SandboxProvider(), confirm(s, send), tenant, "usr_sender",
                     dict(SEND_CONFIG, clock=lambda: claimed))
    s.fail_tables = set()
    return s


@pytest.mark.parametrize("scheme", SCHEMES)
def test_hard_bounce_for_unrecorded_send_suppresses_the_recipient_from_our_claim(scheme):
    s = unrecorded(scheme)
    assert s.provider_messages == {}
    assert receive(s, request(scheme, "bounced", when=LATE, to=A_ADDR)) == 200
    [entry] = active(s, "hard_bounce")
    assert entry["contactRef"] == "ct_a" and entry["addressHash"] == address_hash(KEY, A_ADDR)
    [event] = s.delivery_events
    assert event["contactRef"] == "ct_a" and event["sendRef"] == "snd_01JF0000000000000000000000"
    assert s.unmatched_email_events == []
    assert resend_refused(s) == "EML-005"


@pytest.mark.parametrize("weak", [None, b"", b"x", "synthetic-text-key-not-a-secret-at-all", b"synthetic-wrong-key-not-a-secret"])
def test_a_weak_key_beside_the_good_one_does_not_lose_a_bounce_and_matches_nothing_itself(weak):
    scheme = "ecdsa_signed_timestamp"
    s = unrecorded(scheme)
    s.hash_keys[T] = {"key_v0": weak, "key_v1": KEY}
    assert receive(s, request(scheme, "bounced", when=LATE, to=A_ADDR)) == 200
    assert [e["addressHashKeyId"] for e in active(s, "hard_bounce")] == ["key_v1"]
    if isinstance(weak, bytes):
        s = unrecorded(scheme)
        [claim] = s.recipient_claims.values()
        claim.update(addressHashKeyId="key_v0", addressHash=address_hash(weak, A_ADDR))
        s.hash_keys[T] = {"key_v0": weak, "key_v1": KEY}
        assert receive(s, request(scheme, "bounced", when=LATE, to=A_ADDR)) == 503
        assert active(s) == [] and s.unmatched_email_events == []


def lost_claim_key(scheme):
    """ct_a's send record failed, its claim is under key_v1, and that key is gone; key_v2 is current."""
    s = unrecorded(scheme)
    record_key_check(s, T, "key_v2", ROTATED)
    s.hash_keys[T], s.hash_key_current[T] = {"key_v2": ROTATED}, "key_v2"
    return s


B_ADDR, C_ADDR = "ct_b@inbox.example.test", "ct_c@inbox.example.test"
OPEN_CASES = [(scheme, *case) for scheme in SCHEMES for case in (
    ("complained", "complaint", True), ("bounced", "hard_bounce", True), ("unsubscribed", "unsubscribe", False))
    if (scheme, case[0]) != ("sns_signature_v2", "unsubscribed")]  # SES sends no unsubscribe


def stopped(store, contact="ct_a", purpose="transactional", tenant=T):
    """The answer of the send gate's own check for one person: a refusal code, or None if mail may go."""
    contact_row = store.contacts[(tenant, contact)]
    return _recipient_check(store, tenant, dict(base(purpose, tenant=tenant), consentRef="cr_" + contact), contact, contact_row, None)


def lost_event(scheme, etype, to=A_ADDR, **kw):
    return request(scheme, etype, **dict({"when": LATE, "to": to, "mid": "sbx_lost"}, **kw))


@pytest.mark.parametrize("scheme,etype,reason,invoices", OPEN_CASES)
def test_an_event_under_a_lost_key_stays_open_and_is_applied_once_the_key_is_back(scheme, etype, reason, invoices):
    s = lost_claim_key(scheme)
    s.contacts[(T, "ct_x")]["address"] = A_ADDR.upper()  # a second contact on the same address
    assert [stopped(s, c, p) for c in ("ct_a", "ct_b", "ct_x") for p in ("transactional", "marketing")].count("EML-005") == 0
    s.audit.clear()
    for n in range(3):
        assert receive(s, lost_event(scheme, etype, nonce="n%d" % n)) == 503
    [alert] = s.audit
    assert (alert["code"], alert["addressHashKeyIds"], alert["alert"]) == ("optout_key_missing", ["key_v1"], True)
    assert "@" not in repr(s.audit) + repr(s.events_waiting_for_key)
    row = dict(*s.events_waiting_for_key.values())
    assert row.pop("events") == [{"dedupKey": alert["dedupKey"], "occurred": LATE, "mail": row["mail"]}]
    assert row.pop("mail").startswith("sha256:") and row.pop("dedupKey") == alert["dedupKey"]
    assert row == {
        "at": NOW, "seen": NOW, "occurred": LATE, "type": etype, "state": "active", "addressHash": address_hash(ROTATED, A_ADDR), "addressHashKeyId": "key_v2",
        "scope": "all" if invoices else "marketing"}
    assert active(s) == [] and s.unmatched_email_events == [] and s.dedup == {}

    def held():
        for contact in ("ct_a", "ct_x"):  # what the event closes, for the people on that address, and nobody else
            assert (stopped(s, contact, "marketing"), stopped(s, contact)) == ("EML-005", "EML-005" if invoices else None)
        assert stopped(s, "ct_b") is None and stopped(s, "ct_b", "marketing") != "EML-005"
    held()
    s.hash_keys[T] = {"key_v1": KEY, "key_v2": ROTATED}
    held()  # the key is back, the event is not applied yet
    later = NOW + timedelta(hours=167)  # the claim is out of the window by now, but not when the event first came
    assert receive(s, lost_event(scheme, etype, signed_at=later), now=later) == 200
    assert [e["contactRef"] for e in active(s, reason)] == ["ct_a"] and s.events_waiting_for_key == {}
    held()


def test_a_waiting_event_ends_when_it_is_applied_in_a_delivery_with_a_new_id():
    s = lost_claim_key("sns_signature_v2")
    assert receive(s, lost_event("sns_signature_v2", "complained")) == 503 and len(s.events_waiting_for_key) == 1
    assert receive(s, lost_event("sns_signature_v2", "complained", eid="ev_again")) == 503
    assert len(s.events_waiting_for_key) == 1 and audit_codes(s).count("optout_key_missing") == 1
    s.hash_keys[T] = {"key_v1": KEY, "key_v2": ROTATED}
    assert receive(s, lost_event("sns_signature_v2", "complained", eid="ev_third")) == 200
    assert len(active(s, "complaint")) == 1 and s.events_waiting_for_key == {}


def test_a_soft_bounce_of_the_same_mail_does_not_end_a_waiting_hard_bounce():
    s = lost_claim_key("ecdsa_signed_timestamp")
    assert receive(s, lost_event("ecdsa_signed_timestamp", "bounced")) == 503
    assert receive(s, lost_event("ecdsa_signed_timestamp", "bounced", eid="ev_2", bounce="blocked")) == 200
    assert len(s.events_waiting_for_key) == 1 and stopped(s) == "EML-005"


@pytest.mark.parametrize("to", [B_ADDR, "nobody@inbox.example.test"])
@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_bounce_of_a_mail_seshna_never_sent_stops_nobody_while_a_key_is_lost(scheme, to):
    s = lost_claim_key(scheme)  # its one open claim is for ct_a
    assert receive(s, lost_event(scheme, "bounced", to=to)) == 503  # it cannot be told yet, so it stays open
    everyone = [(c, p) for c in ("ct_a", "ct_b", "ct_c") for p in ("transactional", "marketing")]
    assert "EML-005" not in [stopped(s, c, p) for c, p in everyone]
    s.hash_keys[T] = {"key_v1": KEY, "key_v2": ROTATED}
    assert receive(s, lost_event(scheme, "bounced", to=to, nonce="n2")) == 200
    assert audit_codes(s)[-1] == "EML-002" and len(s.unmatched_email_events) == 1 and s.events_waiting_for_key == {}


SES = "sns_signature_v2"
NEW_ADDR = "new@inbox.example.test"


def both_keys(store):
    store.hash_keys[T] = {"key_v1": KEY, "key_v2": ROTATED}


@pytest.mark.parametrize("before", [False, True])
@pytest.mark.parametrize("today", ["moved", "erased"])
def test_the_complained_address_stays_closed_whoever_has_it(today, before):
    """Third read: whom the event is about is not guessed. The address it names is closed, for everybody who gets it."""
    s = lost_claim_key(SES)
    if not before:
        assert receive(s, lost_event(SES, "complained")) == 503
    s.contacts[(T, "ct_a")]["address"] = NEW_ADDR if today == "moved" else None
    if before:
        assert receive(s, lost_event(SES, "complained")) == 503
    s.contacts[(T, "ct_new")] = {"address": "Ct_A@inbox.example.test", "country": "EG"}
    s.contacts[(T, "ct_b")]["address"] = A_ADDR
    for contact in ("ct_new", "ct_b"):
        assert (stopped(s, contact), stopped(s, contact, "marketing")) == ("EML-005", "EML-005")
    assert stopped(s, "ct_c") is None and stopped(s, "ct_c", "marketing") != "EML-005"
    both_keys(s)
    assert receive(s, lost_event(SES, "complained")) == 200 and s.events_waiting_for_key == {}
    assert stopped(s, "ct_new") == "EML-005"  # by the list now
    if today == "moved":  # and the person themselves by their consent, on any address
        assert [c["contactRef"] for c in s.consents if c["status"] == "revoked"] == ["ct_a"]
        assert stopped(s, "ct_a", "marketing") == "EML-004"


def test_a_complaint_of_a_stranger_closes_one_address_and_nobody_mailed_under_the_lost_key():
    s = unrecorded(SES, store=unrecorded(SES), contact="ct_b", key="01JF0000000000000000000001")
    record_key_check(s, T, "key_v2", ROTATED)
    s.hash_keys[T], s.hash_key_current[T] = {"key_v2": ROTATED}, "key_v2"
    assert receive(s, lost_event(SES, "complained", to="nobody@inbox.example.test")) == 503
    assert "EML-005" not in [stopped(s, c, p) for c in ("ct_a", "ct_b") for p in ("transactional", "marketing")]


@pytest.mark.parametrize("etype", ["complained", "bounced"])
def test_an_event_about_another_recipient_of_the_same_mail_does_not_end_the_wait(etype):
    s = lost_claim_key(SES)
    assert receive(s, lost_event(SES, etype)) == 503
    waits = dict(s.events_waiting_for_key)
    both_keys(s)
    assert receive(s, lost_event(SES, etype, to=B_ADDR, eid="ev_2")) == 200 and audit_codes(s)[-1] == "EML-002"
    assert s.events_waiting_for_key == waits and stopped(s) == "EML-005"


def test_an_event_of_another_type_does_not_end_the_wait_of_a_complaint():
    s = lost_claim_key(SES)
    assert receive(s, lost_event(SES, "complained")) == 503
    waits = dict(s.events_waiting_for_key)
    both_keys(s)
    assert receive(s, lost_event(SES, "bounced", eid="ev_2")) == 200 and len(active(s, "hard_bounce")) == 1
    assert s.events_waiting_for_key == waits  # a bounce can be lifted by a user of the company, a complaint cannot


def test_an_event_of_another_connection_does_not_end_the_wait():
    s = lost_claim_key(SES)
    for table in (s.capabilities, s.webhook_secrets):
        table[(T, "con_two")] = dict(table[(T, "con_main")])
    s.endpoints["ep_two"] = {"tenantId": T, "connectionRef": "con_two"}
    [claim] = s.recipient_claims.values()
    s.recipient_claims[(T, "01JF0000000000000000000002", "ct_a")] = dict(claim, connectionRef="con_two")
    assert receive(s, lost_event(SES, "complained")) == 503
    waits = dict(s.events_waiting_for_key)
    both_keys(s)
    assert receive(s, lost_event(SES, "complained"), endpoint="ep_two") == 200 and len(active(s, "complaint")) == 1
    assert s.events_waiting_for_key == waits


def test_of_two_complaints_without_a_message_id_each_waits_for_itself():
    s = lost_claim_key("hmac_sha256_timestamp_token")
    for eid in ("ev_1", "ev_2"):
        assert receive(s, mailgun_without_message_id("complained", eid=eid, nonce=eid)) == 503
    both_keys(s)
    assert receive(s, mailgun_without_message_id("complained", eid="ev_2", nonce="n3")) == 200
    assert len(s.events_waiting_for_key) == 1


def test_an_event_that_is_applied_between_two_reads_of_the_gate_is_not_missed():
    s = lost_claim_key(SES)
    assert receive(s, lost_event(SES, "complained")) == 503
    [(key, row)] = s.events_waiting_for_key.items()
    entry = {"tenantId": T, "suppressionId": "sup_1", "supersedes": None, "createdAt": iso(NOW),
             **{k: row[k] for k in ("state", "scope", "addressHash", "addressHashKeyId")}}
    seen = []

    def then_apply(read):
        def call(table):
            found = read(table)
            if table in ("events_waiting_for_key", "suppressions") and not seen:
                seen.append(table)
                s.suppressions.append(entry)
                s.events_waiting_for_key.pop(key)
            return found
        return call
    s.items, s.rows = then_apply(s.items), then_apply(s.rows)
    assert stopped(s) == "EML-005" and seen


def test_a_key_change_while_an_event_waits_leaves_no_row_behind():
    s = lost_claim_key(SES)
    assert receive(s, lost_event(SES, "complained")) == 503
    third = ROTATED[::-1]
    record_key_check(s, T, "key_v3", third)
    s.hash_keys[T], s.hash_key_current[T] = {"key_v2": ROTATED, "key_v3": third}, "key_v3"
    later = NOW + timedelta(hours=167)
    assert receive(s, lost_event(SES, "complained", nonce="n2", signed_at=later), now=later) == 503
    assert {r["addressHashKeyId"] for r in s.events_waiting_for_key.values()} == {"key_v2", "key_v3"}
    s.hash_keys[T] = {"key_v1": KEY, "key_v2": ROTATED, "key_v3": third}
    assert receive(s, lost_event(SES, "complained", nonce="n3", signed_at=later), now=later) == 200
    assert s.events_waiting_for_key == {} and len(active(s, "complaint")) == 1


def test_the_hash_is_under_the_current_key_or_under_another_one_that_is_held():
    for current, used in (("key_v2", "key_v2"), ("key_v0", "key_v0"), ("key_v9", "key_v0")):
        s = lost_claim_key(SES)
        record_key_check(s, T, "key_v0", ROTATED[::-1])
        s.hash_keys[T], s.hash_key_current[T] = {"key_v0": ROTATED[::-1], "key_v2": ROTATED}, current
        assert receive(s, lost_event(SES, "complained")) == 503
        assert [r["addressHashKeyId"] for r in s.events_waiting_for_key.values()] == [used]


def test_a_waiting_event_whose_own_key_is_lost_too_stops_the_company_like_an_entry_of_the_list():
    s = lost_claim_key(SES)
    assert receive(s, lost_event(SES, "complained")) == 503
    assert rows_per_version(s, T)["key_v2"]["events_waiting_for_key"] == 1
    s.hash_keys[T], s.hash_key_current[T] = {"key_v1": KEY}, "key_v1"
    with pytest.raises(SendRefused) as refusal:
        stopped(s, "ct_b")
    assert refusal.value.code == "unavailable"


def test_an_event_that_comes_while_no_key_is_held_keeps_the_company_stopped_until_it_comes_again():
    s = unrecorded(SES)
    s.hash_keys[T] = {}
    assert receive(s, lost_event(SES, "complained")) == 503
    record_key_check(s, T, "key_v2", ROTATED)
    s.hash_keys[T], s.hash_key_current[T] = {"key_v2": ROTATED}, "key_v2"
    with pytest.raises(SendRefused) as refusal:  # whose complaint it is cannot be compared with any address
        stopped(s, "ct_b")
    assert refusal.value.code == "unavailable" and s.audit[-1]["addressHashKeyId"] is None and s.audit[-1]["alert"]
    assert receive(s, lost_event(SES, "complained")) == 503  # now it can
    assert stopped(s, "ct_b") is None and stopped(s) == "EML-005" and len(s.events_waiting_for_key) == 1
    s = unrecorded(SES)
    s.hash_keys[T] = {}
    assert receive(s, lost_event(SES, "complained")) == 503
    s.hash_keys[T] = {"key_v1": KEY}
    assert receive(s, lost_event(SES, "complained")) == 200
    assert s.events_waiting_for_key == {} and stopped(s, "ct_b") is None and stopped(s) == "EML-005"


def company_stopped(store):
    try:
        stopped(store, "ct_c")
    except SendRefused as refusal:
        return refusal.code == "unavailable"
    return False


@pytest.mark.parametrize("back", ["key_v1", "key_v2"])
@pytest.mark.parametrize("etype", ["complained", "bounced"])
def test_an_event_of_another_recipient_does_not_end_a_stop_that_names_no_address(etype, back):
    s = unrecorded(SES, store=unrecorded(SES), contact="ct_b", key="01JF0000000000000000000001")
    s.hash_keys[T] = {}
    assert receive(s, lost_event(SES, etype)) == 503
    record_key_check(s, T, "key_v2", ROTATED)
    s.hash_keys[T], s.hash_key_current[T] = {back: KEY if back == "key_v1" else ROTATED}, back
    answer = 200 if back == "key_v1" else 503
    assert receive(s, lost_event(SES, etype, to=B_ADDR, eid="ev_2")) == answer and company_stopped(s)
    assert receive(s, lost_event(SES, etype)) == answer and not company_stopped(s)
    assert (stopped(s), stopped(s, "ct_b")) == ("EML-005", "EML-005")


def test_of_two_events_that_came_while_no_key_was_held_each_ends_its_own_stop():
    s = unrecorded(SES)
    s.hash_keys[T] = {}
    for eid, to in (("ev_1", A_ADDR), ("ev_2", B_ADDR)):
        for n in range(2):
            assert receive(s, lost_event(SES, "complained", eid=eid, to=to)) == 503
    assert len(s.events_waiting_for_key) == 2 and audit_codes(s).count("optout_key_missing") == 2
    s.hash_keys[T] = {"key_v1": KEY}
    assert receive(s, lost_event(SES, "complained", eid="ev_2", to=B_ADDR)) == 200 and company_stopped(s)
    assert receive(s, lost_event(SES, "complained")) == 200 and not company_stopped(s)


def test_the_same_event_under_a_new_id_cannot_be_told_from_another_recipients_and_the_stop_stays():
    s = unrecorded(SES)
    s.hash_keys[T] = {}
    assert receive(s, lost_event(SES, "complained")) == 503
    s.hash_keys[T] = {"key_v1": KEY}
    assert receive(s, lost_event(SES, "complained", eid="ev_again")) == 200 and company_stopped(s)


def test_a_bounce_that_came_while_no_key_was_held_stops_the_company_only_if_a_mailed_contact_has_the_address():
    for to, stops in ((A_ADDR, True), (B_ADDR, False)):
        s = unrecorded(SES)
        s.hash_keys[T] = {}
        assert receive(s, lost_event(SES, "bounced", to=to)) == 503
        s.hash_keys[T] = {"key_v1": KEY}
        assert company_stopped(s) is stops


KEYS = {"key_v1": KEY, "key_v2": ROTATED, "key_v3": ROTATED[::-1]}
AGAIN = NOW + timedelta(hours=100)  # counted from here, the send is out of the window (maxEventAgeHours, 72 in wh_store)
ACTIVE, UNPROVED = "active", "unproved"
WAYS = {  # keys at the first delivery, keys at the next one, its event id, then where a hard bounce waits, in which state
    "no key, then a key": ((), ("key_v2",), "ev_1", {"key_v2": ACTIVE}),
    "no key, then a key, a new event id": ((), ("key_v2",), "ev_2", {None: ACTIVE, "key_v2": UNPROVED}),
    "no key twice": ((), (), "ev_1", {None: ACTIVE}),
    "a key, then none": (("key_v2",), (), "ev_1", {"key_v2": ACTIVE, None: ACTIVE}),
    "a key, then a newer one beside it": (("key_v2",), ("key_v2", "key_v3"), "ev_1", {"key_v2": ACTIVE, "key_v3": ACTIVE}),
    "a key, then only another one": (("key_v2",), ("key_v3",), "ev_1", {"key_v2": ACTIVE, "key_v3": ACTIVE}),
    "a key, then only another one, a new event id": (("key_v2",), ("key_v3",), "ev_2", {"key_v2": ACTIVE, "key_v3": UNPROVED}),
    "the same key": (("key_v2",), ("key_v2",), "ev_1", {"key_v2": ACTIVE}),
    "the same key, a new event id": (("key_v2",), ("key_v2",), "ev_2", {"key_v2": ACTIVE}),
}


def hold(store, *versions):
    """These keys are held from now on; the last one is the current one."""
    store.hash_keys[T] = {v: KEYS[v] for v in versions}
    store.hash_key_current[T] = versions[-1] if versions else "key_v1"


def mailed_under_the_first_key(scheme=SES, recorded=False):
    s = wh_store(scheme) if recorded else unrecorded(scheme)
    for version in ("key_v2", "key_v3"):
        record_key_check(s, T, version, KEYS[version])
    return s


def waits(store):
    """{key version: (first delivery, state, whether the row holds the address the event names)}"""
    return {r["addressHashKeyId"]: (r["at"], r["state"], r["addressHash"] == address_hash(KEYS[r["addressHashKeyId"]], A_ADDR)
                                    if r["addressHashKeyId"] else r["addressHash"]) for r in store.events_waiting_for_key.values()}


@pytest.mark.parametrize("etype,reason", [("complained", "complaint"), ("bounced", "hard_bounce")])
@pytest.mark.parametrize("way", WAYS)
def test_a_waiting_event_keeps_its_first_time_its_state_and_its_address(way, etype, reason):
    first, then, eid, places = WAYS[way]
    s = mailed_under_the_first_key()
    hold(s, *first)
    assert receive(s, lost_event(SES, etype)) == 503
    s.contacts[(T, "ct_a")]["address"] = NEW_ADDR  # nobody who was mailed has the address any more
    s.contacts[(T, "ct_new")] = {"address": A_ADDR, "country": "EG"}
    hold(s, *then)
    assert receive(s, lost_event(SES, etype, eid=eid), now=AGAIN) == 503
    assert waits(s) == {v: (NOW, ACTIVE if etype == "complained" else state, True if v else None) for v, state in places.items()}
    later = AGAIN + timedelta(hours=1)
    hold(s, "key_v1", *then)  # the key of the send is back, a key lost in between is not
    assert receive(s, lost_event(SES, etype, eid=eid), now=later) == 200
    assert [(e["contactRef"], e["addressHash"]) for e in active(s, reason)] == [("ct_a", address_hash(KEY, A_ADDR))]
    assert set(waits(s)) == {v for v in places if v not in then and (v or eid == "ev_2")}  # only what it cannot compare
    hold(s, *KEYS)
    assert company_stopped(s) or stopped(s, "ct_new") == "EML-005"


@pytest.mark.parametrize("failing", ["events_waiting_for_key", "audit"])
@pytest.mark.parametrize("first,then", [((), ("key_v2",)), (("key_v2",), ("key_v3",))])
def test_a_stop_of_the_service_while_a_wait_moves_loses_nothing(first, then, failing):
    s = mailed_under_the_first_key()
    hold(s, *first)
    assert receive(s, lost_event(SES, "bounced")) == 503
    s.contacts[(T, "ct_a")]["address"] = NEW_ADDR
    before = waits(s)
    hold(s, *then)
    if failing == "audit":
        s.fail_tables = {"audit"}  # nothing of the new row is written
    else:
        s.release = lambda *a: (_ for _ in ()).throw(StoreUnavailable("stopped here"))  # written, the old one still there
    assert receive(s, lost_event(SES, "bounced"), now=AGAIN) == 503
    moved = {then[0]: (NOW, ACTIVE, True)}
    assert waits(s) == (before if failing == "audit" else dict(before, **moved))
    restarted = MemoryStore()
    for table in (*MemoryStore.TABLES, "consents", "suppressions", "delivery_events", "audit", "unmatched_email_events"):
        setattr(restarted, table, getattr(s, table))
    restarted.dedup.clear()  # the lease of the delivery that was cut off is over
    assert receive(restarted, lost_event(SES, "bounced"), now=AGAIN) == 503
    assert waits(restarted) == dict({v: row for v, row in before.items() if v}, **moved)


@pytest.mark.parametrize("first,then", [((), ()), ((), ("key_v2",)), (("key_v2",), ("key_v2",)), (("key_v2",), ("key_v3",))])
def test_a_hard_bounce_closes_its_address_from_the_first_delivery_at_which_a_mailed_contact_has_it(first, then):
    s = mailed_under_the_first_key()
    s.contacts[(T, "ct_a")]["address"] = NEW_ADDR
    hold(s, *first)
    assert receive(s, lost_event(SES, "bounced")) == 503 and {state for _, state, _ in waits(s).values()} == {UNPROVED}
    hold(s, *then)
    assert receive(s, lost_event(SES, "bounced"), now=AGAIN) == 503 and {state for _, state, _ in waits(s).values()} == {UNPROVED}
    s.contacts[(T, "ct_a")]["address"] = A_ADDR
    assert receive(s, lost_event(SES, "bounced"), now=AGAIN) == 503
    assert waits(s)[then[0] if then else None][:2] == (NOW, ACTIVE)
    assert company_stopped(s) if not then else stopped(s) == "EML-005"


def test_of_two_times_for_one_mail_the_earlier_counts():
    """Two deliveries at once can each find no row and write their own time."""
    s = mailed_under_the_first_key()
    hold(s, "key_v2", "key_v3")
    assert receive(s, lost_event(SES, "complained")) == 503
    [((_, key), row)] = s.events_waiting_for_key.items()
    s.events_waiting_for_key[(T, "sha256:other")] = dict(row, at=AGAIN, dedupKey="sha256:other")
    assert receive(s, lost_event(SES, "complained"), now=AGAIN) == 503 and s.events_waiting_for_key[(T, key)]["at"] == NOW


@pytest.mark.parametrize("whose", ["another company", "another connection"])
def test_the_first_time_is_never_read_from_another_company_or_connection(whose):
    s = lost_claim_key(SES)
    assert receive(s, lost_event(SES, "complained")) == 503
    [((_, key), row)] = s.events_waiting_for_key.items()
    [claim] = s.recipient_claims.values()
    claim["claimedAt"] = iso(NOW - timedelta(hours=80))  # out of the window, unless it is counted from the row's time
    s.events_waiting_for_key = {(OTHER if whose == "another company" else T, key): dict(row, at=NOW - timedelta(hours=50))}
    if whose == "another connection":
        s.capabilities[(T, "con_two")], s.webhook_secrets[(T, "con_two")] = s.capabilities[(T, "con_main")], s.webhook_secrets[(T, "con_main")]
        s.endpoints["ep_two"], claim["connectionRef"] = {"tenantId": T, "connectionRef": "con_two"}, "con_two"
    assert receive(s, lost_event(SES, "complained"), endpoint="ep_two" if whose == "another connection" else EP) == 200
    assert audit_codes(s)[-1] == "EML-002" and len(s.events_waiting_for_key) == 1


def test_a_bounce_of_another_address_on_the_same_mail_does_not_take_over_the_state():
    s = lost_claim_key(SES)
    assert receive(s, lost_event(SES, "bounced")) == 503
    assert receive(s, lost_event(SES, "bounced", to=B_ADDR, eid="ev_2")) == 503
    assert (stopped(s), stopped(s, "ct_b")) == ("EML-005", None)


OPERATOR, DECISION = "op_synthetic", "https://github.com/EldonsLogic/Orrery/pull/1#issuecomment-1"


def stopped_for_good():
    """(store, key of the row): a complaint came while no key was held, the key is back, and the event is not coming."""
    s = unrecorded(SES)
    s.platform_operators.update({OPERATOR: {"human": True}, "op_job": {"human": False}})
    s.hash_keys[T] = {}
    assert receive(s, lost_event(SES, "complained")) == 503
    s.hash_keys[T] = {"key_v1": KEY}
    assert company_stopped(s)
    [alert] = [a for a in s.audit if a["code"] == "optout_key_missing" and a["event"] == "email.webhook_event"]
    assert alert["addressHashKeyId"] is None and (T, alert["waitingKey"]) in s.events_waiting_for_key
    s.audit.clear()
    return s, alert["waitingKey"]


def test_our_operator_ends_one_wait_without_an_address_by_a_written_decision():
    s, waiting = stopped_for_good()
    s.suppressions.append({"tenantId": T, "suppressionId": "sup_1", "addressHashKeyId": "key_v1", "state": "active",
                           "addressHash": address_hash(KEY, B_ADDR), "scope": "all", "supersedes": None})
    listed = [dict(e) for e in s.suppressions]
    row = s.events_waiting_for_key[(T, waiting)]  # what an operator has to find the event at the provider
    assert (row["at"], row["dedupKey"]) == (NOW, dedup_key(CONNECTOR[SES], "con_main", "ev_1"))
    end_wait_without_key(s, T, waiting, OPERATOR, DECISION)
    assert s.audit == [{"event": "email.wait_ended", "tenantId": T, "code": "ended_by_operator", "waitingKey": waiting,
                        "operator": OPERATOR, "decisionRef": DECISION}]
    assert not company_stopped(s) and s.events_waiting_for_key == {}
    assert s.suppressions == listed and stopped(s, "ct_b") == "EML-005"  # it frees nobody on the list
    assert receive(s, lost_event(SES, "complained")) == 200 and stopped(s) == "EML-005"  # and if it does come, it counts


def test_the_operator_ends_no_other_row():
    s, waiting = stopped_for_good()
    s.hash_keys[T] = {}
    assert receive(s, lost_event(SES, "complained", eid="ev_2", to=B_ADDR)) == 503
    s.hash_keys[T] = {"key_v1": KEY}
    end_wait_without_key(s, T, waiting, OPERATOR, DECISION)
    assert company_stopped(s) and len(s.events_waiting_for_key) == 1
    s = lost_claim_key(SES)
    s.platform_operators[OPERATOR] = {"human": True}
    assert receive(s, lost_event(SES, "complained")) == 503
    [(_, with_address)] = s.events_waiting_for_key
    with pytest.raises(ValueError):
        end_wait_without_key(s, T, with_address, OPERATOR, DECISION)
    assert stopped(s) == "EML-005" and "email.wait_ended" not in [a["event"] for a in s.audit]


@pytest.mark.parametrize("change", [
    {"decision": None}, {"decision": ""}, {"decision": "   "}, {"decision": "ct_a@inbox.example.test"}, {"decision": 1007},
    {"decision": "x" * 201}, {"decision": "said yes on the phone"}, {"decision": DECISION + "\n"},
    {"operator": "usr_sender"}, {"operator": "usr_approver"}, {"operator": "op_unknown"}, {"operator": "op_job"},
    {"operator": None}, {"tenant": OTHER}, {"row": "sha256:" + "0" * 64}, {"row": None}], ids=str)
def test_without_a_reference_an_operator_and_the_right_company_no_wait_ends(change):
    s, waiting = stopped_for_good()
    with pytest.raises(ValueError):
        end_wait_without_key(s, change.get("tenant", T), change.get("row", waiting), change.get("operator", OPERATOR),
                             change.get("decision", DECISION))
    assert company_stopped(s) and "email.wait_ended" not in [a["event"] for a in s.audit]


def test_no_wait_ends_without_its_audit_row():
    s, waiting = stopped_for_good()
    s.fail_tables = {"audit"}
    with pytest.raises(StoreUnavailable):
        end_wait_without_key(s, T, waiting, OPERATOR, DECISION)
    s.fail_tables = set()
    assert company_stopped(s)


def test_no_route_of_a_customer_reaches_the_step():
    """The gate, the webhooks, the unsubscribe page and the lifts are what a customer or a provider can call."""
    for f in (Path(__file__).resolve().parents[1] / "email_connector").glob("*.py"):
        for node in ast.walk(ast.parse(f.read_text())):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [getattr(node, "module", None) or ""] + [alias.name for alias in node.names]
                assert not any(name.endswith("key_rotation") for name in names), f.name


def test_a_row_that_calls_itself_a_lift_does_not_end_a_wait():
    s = lost_claim_key(SES)
    assert receive(s, lost_event(SES, "complained")) == 503
    [row] = s.events_waiting_for_key.values()
    s.suppressions.append(dict(row, kind="suppression_entry", tenantId=T, suppressionId="sup_x", state="lifted", supersedes=None,
                               reason="hard_bounce", liftBasis="address_reverified", liftedBy="usr_sender", providerSync="pending"))
    assert stopped(s) == "EML-005"


@pytest.mark.parametrize("etype", ["complained", "bounced"])
def test_an_event_in_the_first_ten_minutes_under_a_lost_key_already_holds(etype):
    """Low 1 of the second read: the provider may give up before the grace for our own send record is over."""
    when = NOW - timedelta(minutes=5)
    s = unrecorded("sns_signature_v2", claimed=NOW - timedelta(minutes=6))
    recent = lost_event("sns_signature_v2", etype, when=when)
    assert receive(s, recent) == 503 and s.events_waiting_for_key == {}  # the key is held: our record may only be late
    record_key_check(s, T, "key_v2", ROTATED)
    s.hash_keys[T], s.hash_key_current[T] = {"key_v2": ROTATED}, "key_v2"
    assert receive(s, recent) == 503 and stopped(s) == "EML-005"


def test_an_open_event_holds_back_its_own_company_only():
    s = lost_claim_key("sns_signature_v2")
    assert receive(s, lost_event("sns_signature_v2", "complained")) == 503
    assert stopped(s) == "EML-005" and stopped(s, tenant=OTHER) is None


def test_a_campaign_leaves_out_the_person_and_goes_on():
    s = lost_claim_key("sns_signature_v2")
    assert receive(s, lost_event("sns_signature_v2", "complained")) == 503
    config = dict(SEND_CONFIG, clock=lambda: NOW)
    s._clock_offset = None
    result = execute_send(s, SandboxProvider(), confirm(s, dict(base(mode="campaign_batch"), idempotencyKey="01JF0000000000000000000009")),
                          T, "usr_sender", config)
    assert "ct_a" not in result["sent"] and result["sent"] and result["skipped"]["EML-005"] == 1


@pytest.mark.parametrize("change", ["claim too old", "claim of another company", "names nobody"])
def test_an_event_that_no_lost_key_could_match_is_not_kept_open(change):
    scheme = "sns_signature_v2"
    s = lost_claim_key(scheme)
    [(key, claim)] = s.recipient_claims.items()
    if change == "claim too old":
        claim["claimedAt"] = iso(NOW - timedelta(hours=169))
    if change == "claim of another company":
        s.recipient_claims = {(OTHER, *key[1:]): claim}
    to = "not an address" if change == "names nobody" else A_ADDR
    assert receive(s, request(scheme, "complained", when=LATE, to=to, mid="sbx_lost")) == 200
    assert s.events_waiting_for_key == {} and audit_codes(s)[-1] == "EML-002"


@pytest.mark.parametrize("scheme", SCHEMES)
def test_complaint_for_unrecorded_send_suppresses_and_revokes(scheme):
    s = unrecorded(scheme)
    assert receive(s, request(scheme, "complained", when=LATE, to=A_ADDR)) == 200
    assert len(active(s, "complaint")) == 1
    assert [c["contactRef"] for c in s.consents if c["status"] == "revoked"] == ["ct_a"]


@pytest.mark.parametrize("scheme", SCHEMES)
def test_unmatched_suppressing_event_is_recorded_and_alerted_never_silently_dropped(scheme):
    s = unrecorded(scheme)
    assert receive(s, request(scheme, "bounced", when=LATE, to="nobody@elsewhere.example.test")) == 200
    assert active(s) == [] and s.delivery_events == []
    [row] = s.unmatched_email_events
    assert row["tenantId"] == T and row["connectionRef"] == "con_main" and row["alert"] is True
    assert row["eventType"] == "bounced" and row["providerMessageId"] == "sbx_1"
    assert "EML-002" in audit_codes(s)
    stored = json.dumps([s.unmatched_email_events, s.audit, s.suppressions], default=str)
    assert "elsewhere.example.test" not in stored and "nobody" not in stored


def test_claim_of_another_tenant_is_never_matched():
    s = wh_store("hmac_sha256_timestamp_token", send=False)
    s.endpoints["ep_other"] = {"tenantId": OTHER, "connectionRef": "con_main"}
    unrecorded("hmac_sha256_timestamp_token", tenant=OTHER, store=s)
    assert receive(s, request("hmac_sha256_timestamp_token", "bounced", when=LATE, to=A_ADDR)) == 200
    assert active(s) == [] and len(s.unmatched_email_events) == 1


def test_claim_already_bound_to_a_message_id_is_not_matched():
    s = wh_store("hmac_sha256_timestamp_token")  # recorded send sbx_1 to ct_a
    assert receive(s, request("hmac_sha256_timestamp_token", "bounced", when=LATE, mid="sbx_99", to=A_ADDR)) == 200
    assert active(s) == [] and len(s.unmatched_email_events) == 1


def test_store_outage_during_claim_lookup_is_5xx_then_applied():
    s = unrecorded("ecdsa_signed_timestamp")
    req = request("ecdsa_signed_timestamp", "bounced", when=LATE, to=A_ADDR)
    s.fail_tables = {"recipient_claims"}
    assert receive(s, req) == 503 and s.unmatched_email_events == []
    s.fail_tables = set()
    assert receive(s, req) == 200 and len(active(s, "hard_bounce")) == 1


def test_late_delivered_for_unknown_message_is_dropped_without_unmatched_row():
    s = unrecorded("ecdsa_signed_timestamp")
    assert receive(s, request("ecdsa_signed_timestamp", "delivered", when=LATE, to=A_ADDR)) == 200
    assert s.unmatched_email_events == [] and audit_codes(s) == ["EML-002"]


def test_shared_address_on_two_contacts_suppresses_the_address_and_alerts():
    s = wh_store("hmac_sha256_timestamp_token", send=False)
    s.contacts[(T, "ct_b")]["address"] = A_ADDR
    unrecorded("hmac_sha256_timestamp_token", store=s)
    unrecorded("hmac_sha256_timestamp_token", contact="ct_b", key="01JF0000000000000000000001", store=s)
    assert receive(s, request("hmac_sha256_timestamp_token", "complained", when=LATE, to=A_ADDR)) == 200
    [entry] = active(s, "complaint")
    assert entry["contactRef"] is None and entry["addressHash"] == address_hash(KEY, A_ADDR)
    assert [c for c in s.consents if c["status"] == "revoked"] == []  # no single contact to revoke
    [row] = s.unmatched_email_events
    assert row["code"] == "ambiguous_recipient" and row["alert"] is True
    assert resend_refused(s) == "EML-005"


# --- provider field names checked against the official docs (2026-12-16) -------------------------------

def test_mailgun_message_id_matches_with_or_without_angle_brackets():
    s = wh_store("hmac_sha256_timestamp_token")
    assert receive(s, request("hmac_sha256_timestamp_token", "bounced", mid="<sbx_1>")) == 200
    assert len(active(s, "hard_bounce")) == 1


def mailgun_without_message_id(etype, to=A_ADDR, **kw):
    req = request("hmac_sha256_timestamp_token", etype, to=to, **kw)  # the signature covers timestamp and token only
    body = json.loads(req["body"])
    del body["event-data"]["message"]
    return dict(req, body=json.dumps(body).encode())


def test_mailgun_complaint_without_message_id_takes_the_no_id_path_not_a_400():
    s = wh_store("hmac_sha256_timestamp_token")
    assert receive(s, mailgun_without_message_id("complained")) == 200
    [entry] = active(s, "complaint")
    assert entry["contactRef"] == "ct_a"


def test_mailgun_complaint_without_message_id_for_an_unknown_address_is_alerted():
    s = wh_store("hmac_sha256_timestamp_token")
    assert receive(s, mailgun_without_message_id("complained", to="nobody@elsewhere.example.test")) == 200
    assert active(s) == [] and len(s.unmatched_email_events) == 1


def test_sendgrid_blocked_is_a_soft_bounce():
    s = wh_store("ecdsa_signed_timestamp")
    assert receive(s, request("ecdsa_signed_timestamp", "bounced", bounce="blocked")) == 200
    assert active(s) == [] and [e["bounceType"] for e in s.delivery_events] == ["soft"]


def postmark(event):
    req = request("basic_auth_ip_allowlist", "delivered")  # its verified headers, with this body
    return dict(req, body=json.dumps(event).encode())


def test_postmark_bounce_dedups_on_its_record_id():
    s = wh_store("basic_auth_ip_allowlist")
    event = json.loads(request("basic_auth_ip_allowlist", "bounced")["body"])
    assert receive(s, postmark(dict(event, ID=4323372036854775807))) == 200
    [event_row] = s.delivery_events
    assert event_row["webhook"]["providerEventId"] == "sbx_1:Bounce:4323372036854775807"


def test_forged_postmark_id_cannot_pre_empt_the_real_bounce():
    s = unrecorded("basic_auth_ip_allowlist")
    real = json.loads(request("basic_auth_ip_allowlist", "bounced", when=LATE, to=A_ADDR)["body"])
    forged = dict(real, MessageID="sbx_forged", BouncedAt=None, Email="nobody@elsewhere.example.test")
    assert receive(s, postmark(dict(forged, ID=12345))) == 200
    assert receive(s, postmark(dict(real, ID=12345))) == 200
    assert len(active(s, "hard_bounce")) == 1


def test_postmark_subscription_change_without_message_id_is_alerted_not_matched():
    s = unrecorded("basic_auth_ip_allowlist")
    change = {"RecordType": "SubscriptionChange", "MessageID": None, "SuppressSending": True,
              "SuppressionReason": "ManualSuppression", "ChangedAt": iso(LATE), "Recipient": A_ADDR}
    assert receive(s, postmark(change)) == 200
    assert active(s) == [] and [c for c in s.consents if c["status"] == "revoked"] == []
    [row] = s.unmatched_email_events
    assert row["eventType"] == "unsubscribed" and row["alert"] is True
    assert "inbox.example" not in json.dumps([s.unmatched_email_events, s.delivery_events, s.audit], default=str)


@pytest.mark.parametrize("claimed,occurred", [
    (NOW - timedelta(hours=73), NOW - timedelta(hours=1)),  # claim older than maxEventAgeHours
    (LATE, LATE - timedelta(minutes=30)),  # event before the claim: not that send
])
def test_claim_outside_the_event_window_is_not_matched(claimed, occurred):
    s = unrecorded("ecdsa_signed_timestamp", claimed=claimed)
    assert receive(s, request("ecdsa_signed_timestamp", "bounced", when=occurred, to=A_ADDR)) == 200
    assert active(s) == [] and len(s.unmatched_email_events) == 1


def test_far_future_event_for_unknown_message_is_not_retried_forever():
    s = unrecorded("ecdsa_signed_timestamp")
    req = request("ecdsa_signed_timestamp", "bounced", when=NOW + timedelta(days=2), to=A_ADDR)
    assert receive(s, req) == 200 and active(s) == [] and len(s.unmatched_email_events) == 1



# --- round-1 review (sayegh9): provider mappings and retry scope ----------------------------------------

@pytest.mark.parametrize("bounce_type,reason", [("BadEmailAddress", "hard_bounce"), ("Unsubscribe", "unsubscribe")])
def test_postmark_bad_address_is_hard_and_unsubscribe_bounce_is_an_unsubscribe(bounce_type, reason):
    s = wh_store("basic_auth_ip_allowlist")
    assert receive(s, request("basic_auth_ip_allowlist", "bounced", bounce=bounce_type)) == 200
    assert [e["reason"] for e in active(s)] == [reason]


def test_sendgrid_id_is_cut_at_filter_not_at_the_first_dot():
    s = wh_store("ecdsa_signed_timestamp")
    short = "14c5d75ce93.dfd.64b469"  # the event reference's own example
    s.provider_messages[(T, "con_main", short)] = s.provider_messages.pop((T, "con_main", "sbx_1"))
    event = json.loads(request("ecdsa_signed_timestamp", "bounced")["body"])[0]
    event["sg_message_id"] = short + ".filter0001.16648.5515E0B88.0"
    assert receive(s, sendgrid_signed([event])) == 200 and len(active(s, "hard_bounce")) == 1


def test_sendgrid_async_bounce_without_message_id_is_matched_by_our_send_record():
    s = wh_store("ecdsa_signed_timestamp")  # recorded send to ct_a at 10:00
    event = json.loads(request("ecdsa_signed_timestamp", "bounced", to=A_ADDR)["body"])[0]
    del event["sg_message_id"]
    assert receive(s, sendgrid_signed([event])) == 200
    [entry] = active(s, "hard_bounce")
    assert entry["contactRef"] == "ct_a" and s.unmatched_email_events == []


def test_message_id_less_bounce_for_an_address_we_never_mailed_is_alerted():
    s = wh_store("ecdsa_signed_timestamp")
    event = json.loads(request("ecdsa_signed_timestamp", "bounced", to="nobody@elsewhere.example.test")["body"])[0]
    del event["sg_message_id"]
    assert receive(s, sendgrid_signed([event])) == 200
    assert active(s) == [] and len(s.unmatched_email_events) == 1


@pytest.mark.parametrize("scheme", SCHEMES)
def test_recent_delivered_for_mail_we_did_not_send_is_not_retried(scheme):
    s = wh_store(scheme)
    assert receive(s, request(scheme, "delivered", mid="sbx_not_ours")) == 200
    assert audit_codes(s) == ["EML-002"]


def test_complaint_revokes_the_send_country_as_well_as_the_contacts_current_one():
    s = wh_store("hmac_sha256_timestamp_token")  # mailed for EG
    s.contacts[(T, "ct_a")]["country"] = "AE"
    assert receive(s, request("hmac_sha256_timestamp_token", "complained")) == 200
    assert {c["country"] for c in s.consents if c["status"] == "revoked" and c["contactRef"] == "ct_a"} == {"EG", "AE"}


@pytest.mark.parametrize("scheme", SCHEMES)
def test_applied_event_is_audited(scheme):
    s = wh_store(scheme)
    assert receive(s, request(scheme, "bounced")) == 200
    [row] = [a for a in s.audit if a.get("code") == "applied"]
    assert row["dedupKey"].startswith("sha256:") and row["tenantId"] == T


# --- review L8 and M2: checks the earlier suite did not pin ---------------------------------------------

@pytest.mark.parametrize("scheme", ["ecdsa_signed_timestamp", "hmac_sha256_timestamp_token"])
def test_signed_timestamp_too_far_in_the_future_refused(scheme):
    s = wh_store(scheme)
    assert receive(s, request(scheme, "bounced", signed_at=NOW + timedelta(seconds=301))) == 401


def test_sns_message_that_is_not_a_notification_refused():
    s = wh_store("sns_signature_v2")
    req = request("sns_signature_v2", "bounced")
    env = json.loads(req["body"])
    env["Type"] = "SubscriptionConfirmation"
    env["Signature"] = base64.b64encode(hmac.new(FAKE_ASYM_KEY, sns_string(env), hashlib.sha256).digest()).decode()
    assert receive(s, dict(req, body=json.dumps(env).encode())) == 401 and active(s) == []


def test_done_dedup_key_outlives_the_in_progress_lease():
    s = wh_store("ecdsa_signed_timestamp")
    req = request("ecdsa_signed_timestamp", "delivered")
    assert receive(s, req) == 200
    later = NOW + timedelta(minutes=6)
    assert receive(s, sendgrid_signed(json.loads(req["body"]), at=later), now=later) == 200
    assert audit_codes(s).count("applied") == 1  # past the 5-minute lease, still a repeat: not processed again


def test_capability_of_another_tenant_behind_an_endpoint_is_404():
    s = wh_store("ecdsa_signed_timestamp")
    s.capabilities[(T, "con_main")]["tenantId"] = OTHER
    assert receive(s, request("ecdsa_signed_timestamp", "bounced")) == 404 and active(s) == []


def test_mailgun_retry_of_the_same_signed_request_after_the_window_is_refused_and_audited():
    """Pins today's behaviour (review M2): whether Mailgun re-signs retries is UNVERIFIED (README)."""
    s = wh_store("hmac_sha256_timestamp_token")
    s.fail_tables = {"suppressions"}
    req = request("hmac_sha256_timestamp_token", "bounced")
    assert receive(s, req) == 503
    s.fail_tables = set()
    assert receive(s, req, now=NOW + timedelta(minutes=10)) == 401
    assert active(s) == [] and "EML-001" in audit_codes(s)


def test_late_complaint_for_old_country_never_cancels_the_contacts_newer_opt_in_elsewhere():
    s = wh_store("hmac_sha256_timestamp_token")  # mailed for EG
    s.contacts[(T, "ct_a")]["country"] = "AE"
    s.consents.append({"id": "cr_ae", "tenantId": T, "contactRef": "ct_a", "channel": "email", "country": "AE",
                       "purpose": "marketing", "status": "granted", "recordedAt": iso(NOW), "capturedBy": "contact",
                       "capturedAt": iso(NOW)})
    assert receive(s, request("hmac_sha256_timestamp_token", "complained", when=NOW - timedelta(hours=1))) == 200
    assert active(s) == [] and [c for c in s.consents if c["status"] == "revoked"] == []
    assert "stale_revoke" in audit_codes(s)


def test_message_id_less_bounce_takes_the_message_id_from_our_record():
    s = wh_store("ecdsa_signed_timestamp")
    event = json.loads(request("ecdsa_signed_timestamp", "bounced", to=A_ADDR)["body"])[0]
    del event["sg_message_id"]
    assert receive(s, sendgrid_signed([event])) == 200
    assert [e["providerMessageId"] for e in s.delivery_events] == ["sbx_1"]  # schema requires it


def test_message_id_less_bounce_on_an_unbound_claim_suppresses_without_an_event_and_alerts():
    s = unrecorded("ecdsa_signed_timestamp")
    event = json.loads(request("ecdsa_signed_timestamp", "bounced", when=LATE, to=A_ADDR)["body"])[0]
    del event["sg_message_id"]
    assert receive(s, sendgrid_signed([event])) == 200
    assert len(active(s, "hard_bounce")) == 1 and s.delivery_events == []
    assert any(a.get("code") == "applied_without_message_id" and a.get("alert") for a in s.audit)
