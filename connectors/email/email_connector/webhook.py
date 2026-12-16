"""Webhook receiver of the email connector (DSC-026, contracts/connector-email.md section 5).

``receive_webhook`` returns the HTTP status for one provider request. Order: endpoint binding (tenant
from the opaque endpoint id, never the body), verification by the connection's scheme, then parsing,
then per event: dedup claim, own-send lookup, age and stale-revoke rules, writes, dedup done.
A suppression and consent revoke are written before the 2xx; any store failure answers 503 and
releases the dedup claim (and the Mailgun token) so the provider's retry is processed, not dropped.

SNS (RSA, X.509 chain) and SendGrid (ECDSA) signatures need asymmetric verification, which the
standard library lacks: it is an injected ``verifiers[scheme](material, signed_bytes, signature)``
port that must return True. With none injected those schemes refuse (EML-001). The real verifiers,
the SNS certificate fetch and chain check come with the real provider adapters (README).
Provider body field names are from the providers' docs as recalled here: UNVERIFIED until the
adapters are built against the live docs.
"""

import base64
import hmac
import hashlib
import ipaddress
import json
import re
from datetime import datetime, timedelta, timezone

from .gate import canonical_json, sha256_of
from .suppression import when

MAX_BODY = 256 * 1024
FUTURE_SKEW = timedelta(seconds=300)
LEASE = timedelta(minutes=5)  # an in_progress dedup claim or pending token older than this may be retaken
UNKNOWN_MESSAGE_GRACE = timedelta(minutes=10)  # an unknown message id this recent is retried (send record lag)
V1_TYPES = ("delivered", "bounced", "complained", "unsubscribed", "opened", "clicked")
REVOKES = {"complained": ("complaint", "all", "provider_block"),
           "unsubscribed": ("unsubscribe", "marketing", "contact_request")}
PROVIDER_ID = re.compile(r"[A-Za-z0-9_.:=+/<>@-]{1,200}")
SMTP_STATUS = re.compile(r"[245]\.[0-9]{1,3}\.[0-9]{1,3}")
SNS_CERT = re.compile(r"https://sns\.[a-z]{2}(-[a-z]+)+-[0-9]\.amazonaws\.com/[A-Za-z0-9._-]{1,200}\.pem")
DIGITS = re.compile(r"[0-9]{1,12}")


class Unverified(Exception):
    pass


class Retry(Exception):
    pass


def _call_verifier(verify, *args):
    """An injected verifier must return True; anything else, an exception included, is a refusal."""
    try:
        return verify is not None and verify(*args) is True
    except Exception:
        return False


def dedup_key(connector_id, connection_ref, provider_event_id):
    """sha256 of connector, connection and provider event id, as an unambiguous JCS list."""
    return sha256_of(canonical_json([connector_id, connection_ref, provider_event_id]))


def _iso(t):
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def receive_webhook(store, endpoint_id, request, config, now, verifiers=None):
    try:
        endpoint = store.get("endpoints", endpoint_id) if isinstance(endpoint_id, str) else None
        if endpoint is None:
            counters = store.get("platform_counters", "email.webhook_unknown_endpoint") or 0
            store.put("platform_counters", "email.webhook_unknown_endpoint", counters + 1)
            return 404
        tenant, connection = endpoint["tenantId"], endpoint["connectionRef"]
        cap = store.get("capabilities", (tenant, connection))
        material = store.get("webhook_secrets", (tenant, connection))
    except Exception:
        return 503
    if cap is None or cap.get("tenantId") != tenant or material is None:
        return 404  # unbound connection (EML-002): no tenant event
    body = request.get("body")
    if not isinstance(body, bytes) or len(body) > MAX_BODY:
        return 413
    hook, scheme = cap["webhook"], cap["webhook"]["scheme"]
    try:
        token_key = _verify(store, tenant, connection, scheme, request, material, hook, config, now, verifiers or {})
    except (Unverified, ValueError, KeyError, TypeError, AttributeError):  # odd input or material: refuse
        try:
            store.append("audit", {"event": "email.webhook_rejected", "endpoint": endpoint_id, "code": "EML-001"})
        except Exception:
            return 503
        return 401
    except Exception:
        return 503
    ctx = {"store": store, "tenant": tenant, "connection": connection, "cap": cap, "scheme": scheme, "now": now}
    try:
        events = PARSERS[scheme](body)
    except (ValueError, KeyError, TypeError, AttributeError, IndexError, OverflowError, OSError):
        events = None
    try:
        if events is None:
            _audit(ctx, None, "invalid_body", alert=True)
            return 400
        retry = False
        for event in events:  # each event on its own: one that must be retried never blocks the others
            try:
                _apply(ctx, event)
            except Exception:
                retry = True
        if retry:
            raise Retry()
        if token_key is not None:
            store.put("mailgun_tokens", token_key, {"state": "used", "at": now})
        return 200
    except Exception:
        if token_key is not None:
            try:
                store.release("mailgun_tokens", token_key)
            except Exception:
                pass
        return 503


# --- verification ---------------------------------------------------------------------------------------

def _in_window(ts, window, now):
    if not isinstance(ts, str) or not DIGITS.fullmatch(ts) or not isinstance(window, int):
        raise Unverified()
    if abs(now.timestamp() - int(ts)) > window:
        raise Unverified()


def _verify(store, tenant, connection, scheme, request, material, hook, config, now, verifiers):
    """Raise Unverified unless the request passes its scheme. Returns the Mailgun token key, else None."""
    headers = {str(k).lower(): v for k, v in (request.get("headers") or {}).items()}
    body = request["body"]
    if scheme == "hmac_sha256_timestamp_token":
        sig = json.loads(body).get("signature")
        if not isinstance(sig, dict):
            raise Unverified()
        ts, token, given = sig.get("timestamp"), sig.get("token"), sig.get("signature")
        if not all(isinstance(v, str) for v in (token, given)) or not (1 <= len(token) <= 200):
            raise Unverified()
        _in_window(ts, hook["replayWindowSeconds"], now)
        expected = hmac.new(material["signingKey"], (ts + token).encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected.encode(), given.encode()):
            raise Unverified()
        key = (tenant, connection, token)
        retention = timedelta(hours=hook["dedupRetentionHours"])
        if not store.claim("mailgun_tokens", key, {"state": "pending", "at": now},
                           lambda r: now - r["at"] > (LEASE if r["state"] == "pending" else retention)):
            raise Unverified()  # a seen token is refused (replay)
        return key
    if scheme == "ecdsa_signed_timestamp":
        ts = headers.get("x-twilio-email-event-webhook-timestamp")
        sig = headers.get("x-twilio-email-event-webhook-signature")
        _in_window(ts, hook["replayWindowSeconds"], now)
        if not isinstance(sig, str) or not _call_verifier(verifiers.get(scheme), material["publicKey"], ts.encode() + body, sig):
            raise Unverified()
        return None
    if scheme == "sns_signature_v2":
        env = json.loads(body)
        fields = ("Type", "MessageId", "TopicArn", "Message", "Timestamp", "SignatureVersion", "Signature",
                  "SigningCertURL")
        if not isinstance(env, dict) or not all(isinstance(env.get(k), str) for k in fields):
            raise Unverified()
        if (env["Type"] != "Notification" or env["SignatureVersion"] != "2"
                or not SNS_CERT.fullmatch(env["SigningCertURL"])
                or not hmac.compare_digest(env["TopicArn"].encode(), material["topicArn"].encode())):
            raise Unverified()
        if "Subject" in env and not isinstance(env["Subject"], str):
            raise Unverified()
        keys = ["Message", "MessageId"] + (["Subject"] if "Subject" in env else []) + ["Timestamp", "TopicArn", "Type"]
        signed = "".join("%s\n%s\n" % (k, env[k]) for k in keys).encode()
        if not _call_verifier(verifiers.get(scheme), env["SigningCertURL"], signed, env["Signature"]):
            raise Unverified()
        return None
    if scheme == "basic_auth_ip_allowlist":
        auth = headers.get("authorization")
        if not isinstance(auth, str) or not auth.startswith("Basic "):
            raise Unverified()
        try:
            user, _, password = base64.b64decode(auth[6:], validate=True).decode().partition(":")
            source = ipaddress.ip_address(request.get("sourceIp"))
        except ValueError:
            raise Unverified() from None
        ok_user = hmac.compare_digest(user.encode(), material["user"].encode())
        ok_pass = hmac.compare_digest(password.encode(), material["password"].encode())
        ranges = [ipaddress.ip_network(r) for r in config.get("postmark_ip_ranges") or []]
        if not (ok_user & ok_pass) or not any(source in r for r in ranges):
            raise Unverified()
        return None
    raise Unverified()  # unknown scheme: fail closed


# --- parsing (only after verification; only enumerated fields survive) ------------------------------------

def _epoch(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        return datetime.fromtimestamp(value, timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def _parse_time(value):
    try:
        t = when(value)
        return t if t.tzinfo is not None else None
    except (TypeError, ValueError, AttributeError):
        return None


def _event(eid, mid, etype, occurred, bounce_type=None, smtp=None):
    return {"providerEventId": eid, "providerMessageId": mid, "type": etype, "occurred": occurred,
            "bounceType": bounce_type, "smtpStatus": smtp if isinstance(smtp, str) and SMTP_STATUS.fullmatch(smtp) else None}


def _parse_sns(body):
    env = json.loads(body)
    msg = json.loads(env["Message"])
    name = msg.get("eventType") or msg.get("notificationType")
    etype = {"Bounce": "bounced", "Complaint": "complained", "Delivery": "delivered",
             "Open": "opened", "Click": "clicked"}.get(name, "unknown")
    part = msg.get(name.lower(), {}) if isinstance(name, str) else {}
    bounce = smtp = None
    if etype == "bounced":
        bounce = "hard" if part.get("bounceType") == "Permanent" else "soft"
        recipients = part.get("bouncedRecipients") or [{}]
        smtp = recipients[0].get("status")
    return [_event(env["MessageId"], msg["mail"]["messageId"], etype, _parse_time(part.get("timestamp")), bounce, smtp)]


def _parse_postmark(body):
    e = json.loads(body)
    record = e["RecordType"]
    etype, at = {"Delivery": ("delivered", "DeliveredAt"), "Bounce": ("bounced", "BouncedAt"),
                 "SpamComplaint": ("complained", "BouncedAt"), "Open": ("opened", "ReceivedAt"),
                 "Click": ("clicked", "ReceivedAt")}.get(record, ("unknown", "ReceivedAt"))
    eid = "%s:%s" % (e["MessageID"], record)
    if record == "SubscriptionChange":
        # Bounce and complaint suppressions arrive as their own records; only an unsubscribe maps here.
        unsubscribe = e.get("SuppressSending") is True and e.get("SuppressionReason") in (None, "ManualSuppression")
        etype, at = ("unsubscribed" if unsubscribe else "unknown"), "ChangedAt"
        eid = "%s:%s" % (eid, e.get("ChangedAt"))  # one message can change subscription more than once
    bounce = ("hard" if e.get("Type") == "HardBounce" else "soft") if etype == "bounced" else None
    return [_event(eid, e["MessageID"], etype, _parse_time(e.get(at)), bounce)]


def _parse_sendgrid(body):
    names = {"delivered": "delivered", "bounce": "bounced", "spamreport": "complained", "unsubscribe": "unsubscribed",
             "group_unsubscribe": "unsubscribed", "open": "opened", "click": "clicked"}
    out = []
    events = json.loads(body)
    if not isinstance(events, list):
        raise ValueError("not a batch")
    for e in events:  # one bad event is dropped and audited; the rest of the batch is still applied
        try:
            etype = names.get(e["event"], "unknown")
            bounce = ("hard" if e.get("type") == "bounce" else "soft") if etype == "bounced" else None
            out.append(_event(e["sg_event_id"], e["sg_message_id"].split(".")[0], etype, _epoch(e.get("timestamp")),
                              bounce, e.get("status") if etype == "bounced" else None))
        except (KeyError, TypeError, AttributeError):
            out.append(None)
    return out


def _parse_mailgun(body):
    d = json.loads(body)["event-data"]
    names = {"delivered": "delivered", "failed": "bounced", "complained": "complained",
             "unsubscribed": "unsubscribed", "opened": "opened", "clicked": "clicked"}
    etype = names.get(d["event"], "unknown")
    bounce = smtp = None
    if etype == "bounced":
        bounce = "hard" if d.get("severity") == "permanent" else "soft"
        smtp = (d.get("delivery-status") or {}).get("enhanced-code")
    return [_event(d["id"], d["message"]["headers"]["message-id"], etype, _epoch(d.get("timestamp")), bounce, smtp)]


PARSERS = {"sns_signature_v2": _parse_sns, "basic_auth_ip_allowlist": _parse_postmark,
           "ecdsa_signed_timestamp": _parse_sendgrid, "hmac_sha256_timestamp_token": _parse_mailgun}


# --- applying one event -----------------------------------------------------------------------------------

def _audit(ctx, dkey, code, alert=False):
    record = {"event": "email.webhook_event", "tenantId": ctx["tenant"], "connectionRef": ctx["connection"],
              "scheme": ctx["scheme"], "code": code}
    if dkey:
        record["dedupKey"] = dkey
    if alert:
        record["alert"] = True
    ctx["store"].append("audit", record)


def _apply(ctx, ev):
    store, tenant, now = ctx["store"], ctx["tenant"], ctx["now"]
    if ev is None:
        _audit(ctx, None, "invalid_event", alert=True)
        return
    eid, mid = ev["providerEventId"], ev["providerMessageId"]
    if not all(isinstance(v, str) and PROVIDER_ID.fullmatch(v) for v in (eid, mid)):
        _audit(ctx, None, "invalid_event", alert=True)
        return
    dkey = dedup_key(ctx["cap"]["connectorId"], ctx["connection"], eid)
    key = (tenant, dkey)
    retention = timedelta(hours=ctx["cap"]["webhook"]["dedupRetentionHours"])
    if not store.claim("dedup", key, {"state": "in_progress", "at": now},
                       lambda r: now - r["at"] > (retention if r["state"] == "done" else LEASE)):
        if store.get("dedup", key)["state"] == "done":
            return  # a repeat: acknowledged and dropped
        raise Retry()  # the same event is being processed: let the provider retry
    try:
        _process(ctx, ev, dkey)
        store.put("dedup", key, {"state": "done", "at": now})
    except BaseException:
        try:
            store.release("dedup", key)
        except Exception:
            pass
        raise


def _process(ctx, ev, dkey):
    store, tenant, connection, now = ctx["store"], ctx["tenant"], ctx["connection"], ctx["now"]
    etype, occurred = ev["type"], ev["occurred"]
    if etype not in V1_TYPES:
        _audit(ctx, dkey, "EML-013", alert=True)
        return
    sent = store.get("provider_messages", (tenant, connection, ev["providerMessageId"]))
    if sent is None:
        if occurred is not None and now - occurred < UNKNOWN_MESSAGE_GRACE:
            raise Retry()  # our send record may not be written yet: never ack away a possible suppression
        _audit(ctx, dkey, "EML-002", alert=True)
        return
    if etype in ("opened", "clicked"):
        _audit(ctx, dkey, "EML-010")  # tracking is refused at send in this slice: nothing to record
        return
    hard = etype == "bounced" and ev["bounceType"] == "hard"
    exempt = etype == "bounced" or etype in REVOKES  # applied past maxEventAgeHours (contract 5.3)
    max_age = timedelta(hours=ctx["cap"]["webhook"]["maxEventAgeHours"])
    if not exempt and (occurred is None or occurred < now - max_age or occurred > now + FUTURE_SKEW):
        _audit(ctx, dkey, "stale_event", alert=True)
        return
    contact_ref = sent["contactRef"]
    contact = store.get("contacts", (tenant, contact_ref)) or {}
    country = contact.get("country") or sent["country"]
    if etype in REVOKES and occurred is not None:
        opt_ins = [when(c["capturedAt"]) for c in store.rows("consents")
                   if (c.get("tenantId"), c.get("contactRef"), c.get("channel"), c.get("country"), c.get("purpose"),
                       c.get("status"), c.get("capturedBy")) == (tenant, contact_ref, "email", country, "marketing",
                                                                 "granted", "contact")]
        if opt_ins and occurred < max(opt_ins):
            _audit(ctx, dkey, "stale_revoke")  # a late revoke never cancels the contact's newer opt-in
            return
    suffix = dkey[len("sha256:"):][:32]
    event = {"kind": "delivery_event", "tenantId": tenant, "eventId": "eev_" + suffix, "connectionRef": connection,
             "sendRef": sent["sendRef"], "contactRef": contact_ref, "providerMessageId": ev["providerMessageId"],
             "eventType": etype, "providerOccurredAt": _iso(occurred or now), "trust": "untrusted",
             "webhook": {"signatureVerified": True, "scheme": ctx["scheme"], "providerEventId": ev["providerEventId"],
                         "dedupKey": dkey, "receivedAt": _iso(now)}}
    if etype == "bounced":
        event["bounceType"] = ev["bounceType"]
        if ev["smtpStatus"]:
            event["smtpStatus"] = ev["smtpStatus"]
    if hard or etype in REVOKES:
        reason, scope, revoked_by = REVOKES.get(etype, ("hard_bounce", "all", None))
        event["suppressionId"] = _suppress(store, tenant, sent, reason, scope, "sup_" + suffix, event["eventId"], now)
        if revoked_by:
            event["unsubscribeSource"] = "provider" if etype == "unsubscribed" else None
            event["consentRevocationRef"] = _revoke(store, tenant, contact_ref, country, revoked_by, "cns_" + suffix, now)
    if not any(e.get("eventId") == event["eventId"] and e.get("tenantId") == tenant for e in store.rows("delivery_events")):
        store.append("delivery_events", {k: v for k, v in event.items() if v is not None})


def _suppress(store, tenant, sent, reason, scope, sid, source_event, now):
    """Write the suppression entry (idempotent by id, so a retry after a partial failure adds none)."""
    if not any(e.get("tenantId") == tenant and e.get("suppressionId") == sid for e in store.rows("suppressions")):
        store.append("suppressions", {
            "kind": "suppression_entry", "tenantId": tenant, "suppressionId": sid, "addressHash": sent["addressHash"],
            "addressHashKeyId": sent["addressHashKeyId"], "contactRef": sent["contactRef"], "reason": reason,
            "scope": scope, "state": "active", "sourceEventId": source_event, "createdAt": _iso(now),
            "supersedes": None, "providerSync": "pending"})
    return sid


def _revoke(store, tenant, contact_ref, country, revoked_by, cid, now):
    rows = [c for c in store.rows("consents")
            if (c.get("tenantId"), c.get("contactRef"), c.get("channel"), c.get("country"), c.get("purpose"))
            == (tenant, contact_ref, "email", country, "marketing")]
    if not any(c.get("id") == cid for c in rows):
        latest = max(rows, key=lambda c: when(c["recordedAt"]), default=None)
        store.append("consents", {
            "id": cid, "tenantId": tenant, "contactRef": contact_ref, "channel": "email", "country": country,
            "purpose": "marketing", "status": "revoked", "recordedAt": _iso(now), "revokedBy": revoked_by,
            "supersedes": latest["id"] if latest else None})
    return cid
