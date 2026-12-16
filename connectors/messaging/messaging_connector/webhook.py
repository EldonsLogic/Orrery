"""Webhook receiver (contract sections 2, 6, 7 and 8; validator rules 0, 2, 3, 18, 19, 24 to 30, 34 to 37, 42, 45, 47).

Order: verify the call over the raw bytes before parsing (MSG-001, 401, nothing processed); then, per entry of the
signed body, resolve the tenant from the bound recipient account (MSG-002) and check it against the capability's
credentialCheck (MSG-016) and verification method (MSG-001); check the timestamp format and age; deduplicate in the
durable store; sanitise and flag the text; and only then build the object. Every drop is alerted and audited and
becomes no object. Payload text never sets a tenant, a role or a recipient.
"""
import hashlib
import hmac
import json
import re
from dataclasses import dataclass, field
from datetime import timedelta

from .contract import (FUTURE_SKEW_SECONDS, Refused, inbound_dedup_key, instant, iso, parse_provider_time,
                       require_schema, status_dedup_key)
from .consent import head_of, keyword_binding_refusal, standing_revoke
from .durable import StoreUnavailable
from .sanitise import sanitise

WA_STATUS = {"sent": "sent", "delivered": "delivered", "read": "read", "failed": "failed"}
SMS_STATUS = {"accepted": "accepted", "sent": "sent", "delivered": "delivered", "failed": "failed",
              "expired": "expired"}
COUNTRY_PREFIX = (("966", "SA"), ("971", "AE"), ("974", "QA"), ("20", "EG"))
PARK_MINUTES = 10  # placeholder (section 8 item 2)


class StopRevokeFailed(Exception):
    """A STOP could not be fully revoked. Deliberately not Refused, so the call answers 500 and is retried."""


@dataclass
class Result:
    http: int
    objects: list = field(default_factory=list)
    drops: list = field(default_factory=list)


def _verify_hmac(secret, raw, header_value, prefix_payload=b""):
    if not isinstance(header_value, str) or not header_value.startswith("sha256="):
        return False
    want = hmac.new(secret, prefix_payload + raw, "sha256").hexdigest()
    return hmac.compare_digest(want.encode("ascii"), header_value[7:].encode("ascii", "replace"))


def number_country(channel, handle):
    """The verified number country of a WhatsApp or SMS sender (E.164 digits); Messenger has none (rule 5)."""
    from .registry import Registry
    handle = Registry.canonical_handle(channel, handle)
    if channel not in ("whatsapp", "sms") or not re.fullmatch(r"\+[0-9]{8,15}", handle or ""):
        return None
    digits = handle[1:]
    return next((c for p, c in COUNTRY_PREFIX if digits.startswith(p)), None)


def _events_meta(body):
    """Normalised events from a Meta body. An unknown object, field or event type yields an MSG-013 marker."""
    obj = body.get("object") if isinstance(body, dict) else None
    if obj == "whatsapp_business_account":
        for entry in body.get("entry", []):
            for change in entry.get("changes", []):
                v = change.get("value", {})
                if change.get("field") != "messages" or not isinstance(v.get("metadata"), dict):
                    yield {"type": "unknown"}
                    continue
                account = v["metadata"].get("phone_number_id")
                for m in v.get("messages", []):
                    text = (m.get("text") or {}).get("body") if m.get("type") == "text" else None
                    yield {"type": "message", "account": account, "eventId": m.get("id"), "providerMessageId": m.get("id"),
                           "from": m.get("from"), "raw": m.get("timestamp"), "text": text,
                           "contentType": "text" if m.get("type") == "text" else "unsupported"}
                for s in v.get("statuses", []):
                    yield {"type": "status", "account": account, "providerMessageId": s.get("id"),
                           "status": WA_STATUS.get(s.get("status")), "raw": s.get("timestamp"),
                           "eventId": "%s:%s" % (s.get("id"), s.get("status"))}
                for k in set(v) - {"messaging_product", "metadata", "contacts", "messages", "statuses"}:
                    yield {"type": "unknown"}
    elif obj == "page":
        for entry in body.get("entry", []):
            for m in entry.get("messaging", []):
                account = (m.get("recipient") or {}).get("id")
                if "message" in m:
                    msg = m["message"]
                    has_text = isinstance(msg.get("text"), str) and not msg.get("attachments")
                    yield {"type": "message", "account": account, "eventId": msg.get("mid"),
                           "providerMessageId": msg.get("mid"), "from": (m.get("sender") or {}).get("id"),
                           "raw": m.get("timestamp"), "text": msg.get("text") if has_text else None,
                           "contentType": "text" if has_text else "unsupported"}
                elif "delivery" in m:
                    for mid in m["delivery"].get("mids", []):
                        yield {"type": "status", "account": account,
                               "providerMessageId": mid, "status": "delivered", "raw": m.get("timestamp"),
                               "eventId": "%s:delivered" % mid}
                else:
                    yield {"type": "unknown"}
    else:
        yield {"type": "unknown"}


def _events_sms(body):
    account = body.get("accountId") if isinstance(body, dict) else None
    for e in (body.get("events", []) if isinstance(body, dict) else [None]):
        if not isinstance(e, dict) or e.get("type") not in ("message", "status"):
            yield {"type": "unknown"}
        elif e["type"] == "message":
            yield {"type": "message", "account": account, "eventId": e.get("id"), "providerMessageId": e.get("id"),
                   "from": e.get("from"), "raw": e.get("timestamp"), "text": e.get("text"),
                   "contentType": "text" if isinstance(e.get("text"), str) else "unsupported"}
        else:
            yield {"type": "status", "account": account, "providerMessageId": e.get("messageId"),
                   "status": SMS_STATUS.get(e.get("status")), "raw": e.get("timestamp"), "eventId": e.get("id")}


def receive(conn, endpoint_id, raw_body, headers, source_ip=None, path_secret=None):
    """Handle one webhook call. Returns a Result; 401 means nothing was processed."""
    try:
        ep = conn.registry.endpoints.get(endpoint_id)
        if ep is None or not isinstance(raw_body, (bytes, bytearray)):
            return Result(401, drops=["MSG-001"])
        now = conn.now()
        if not _verified(conn, ep, bytes(raw_body), headers or {}, source_ip, path_secret, now):
            conn.alert("MSG-001", endpoint=endpoint_id)
            return Result(401, drops=["MSG-001"])
        try:
            body = json.loads(raw_body)
            events = list(_events_meta(body) if ep["kind"] == "meta" else _events_sms(body))
        except (ValueError, TypeError, AttributeError, KeyError, RecursionError):
            conn.alert("MSG-013", endpoint=endpoint_id)   # a malformed signed body: dropped, never retried forever
            return Result(200, drops=["MSG-013"])
        result = Result(200)
        for ev in events:
            try:
                obj = _event(conn, ep, ev, now)
                if obj is not None:
                    result.objects.append(obj)
            except Refused as r:
                conn.alert(r.code, endpoint=endpoint_id)
                result.drops.append(r.code)
        return result
    except StoreUnavailable:
        return Result(503, drops=["store_unavailable"])  # rule 36: inbound processing stops until restored
    except Exception:
        return Result(500, drops=["internal_error"])     # fail closed; the provider retries


def _verified(conn, ep, raw, headers, source_ip, path_secret, now):
    if ep["kind"] == "sms_path":
        _, secret = conn.secrets.read(ep["secretRef"], "webhook_endpoint")
        if not isinstance(path_secret, str) or not hmac.compare_digest(secret, path_secret.encode("utf-8")):
            return False
        return source_ip in ep["ipAllowlist"]
    _, secret = conn.secrets.read(ep["secretRef"], "webhook_endpoint")
    headers = {str(k).lower(): v for k, v in headers.items()}
    if ep["kind"] == "meta":
        return _verify_hmac(secret, raw, headers.get("x-hub-signature-256"))
    if ep["kind"] == "sms_signature":
        ts = headers.get("x-sms-timestamp")
        if not isinstance(ts, str) or not re.fullmatch(r"[0-9]{10}", ts):
            return False
        if abs(now.timestamp() - int(ts)) > ep["replayWindowSeconds"]:
            return False
        return _verify_hmac(secret, raw, headers.get("x-sms-signature"), ts.encode("ascii") + b".")
    return False


def _resolve(conn, ep, ev):
    """Tenant and capability from the bound recipient account of this entry (rules 0, 2, 29, 45)."""
    if ep["kind"] == "sms_path":
        cap = conn.registry.capabilities.get(ep["channelAccountRef"])
        if cap is None:
            raise Refused("MSG-002")
        if ev.get("account") is not None and ev["account"] != cap["credentialCheck"]["providerAccountId"]:
            raise Refused("MSG-016")
        account = cap["credentialCheck"]["providerAccountId"]
    else:
        account = ev.get("account")
        if not isinstance(account, str):
            raise Refused("MSG-002")
    bound = conn.registry.account_by_provider.get(account)
    if bound is None:
        raise Refused("MSG-002")
    tenant, ref = bound
    cap = conn.registry.capabilities.get(ref)
    if cap is None or cap["tenantId"] != tenant:
        raise Refused("MSG-002")
    if cap["credentialCheck"]["providerAccountId"] != account:
        raise Refused("MSG-016")
    method = {"meta": "meta_hmac_sha256", "sms_signature": "provider_signature",
              "sms_path": "secret_path_ip_allowlist"}[ep["kind"]]
    if cap["webhook"]["verification"] != method or cap["webhookSecretRef"] != ep["secretRef"]:
        raise Refused("MSG-001")
    if ep["kind"] == "sms_path" and cap["channelAccountRef"] != ep["channelAccountRef"]:
        raise Refused("MSG-001")
    return tenant, cap, method


def _event(conn, ep, ev, now):
    if ev["type"] not in ("message", "status"):
        raise Refused("MSG-013")   # rule 47
    tenant, cap, method = _resolve(conn, ep, ev)
    try:
        sent_at = parse_provider_time(ev.get("raw"), cap["webhook"]["timestampFormat"])
    except Refused:
        raise Refused("bad_timestamp")
    if not isinstance(ev.get("eventId"), str) or not isinstance(ev.get("providerMessageId"), str):
        raise Refused("MSG-013")
    # an id outside the contract's pattern is replaced by its hash, so a signed STOP is never lost to its id format;
    # dedup keeps using the raw event id, which is what the provider resends
    ev = dict(ev, raw_event_id=ev["eventId"], eventId=_safe_id(ev["eventId"]),
              providerMessageId=_safe_id(ev["providerMessageId"]))
    if ev["type"] == "status":
        return _status(conn, tenant, cap, method, ev, sent_at, now)
    return _message(conn, tenant, cap, method, ev, sent_at, now)


def _safe_id(value):
    if re.fullmatch(r"[A-Za-z0-9_.:=+/-]{1,128}", value):
        return value
    return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()


def _age_refusal(cap, sent_at, now):
    if sent_at is None:
        return None
    max_age = cap["webhook"]["maxEventAgeHours"]
    if max_age is not None and now - sent_at > timedelta(hours=max_age):
        return "too_old"
    if (sent_at - now).total_seconds() > FUTURE_SKEW_SECONDS:
        return "in_future"
    return None


def _message(conn, tenant, cap, method, ev, sent_at, now):
    reg, channel, ref = conn.registry, cap["channel"], cap["channelAccountRef"]
    handle = ev.get("from")
    if not isinstance(handle, str) or not handle:
        raise Refused("MSG-013")
    hkey = reg.handle_key(channel, handle)
    if (ref, hkey) in reg.staff:
        raise Refused("MSG-010")   # rule 3: a staff binding is never a customer contact on the same account
    if ev["contentType"] == "text" and isinstance(ev.get("text"), str):
        text, flags, chash, matched = sanitise(ev["text"], cap["maxTextLength"], reg.opt_in_keywords.get(tenant))
        content = {"type": "text", "text": text, "contentHash": chash, "flags": flags, "dataClass": "C3"}
    else:
        text, flags, chash, matched = None, [], sanitise("", 1)[2], None
        content = {"type": "unsupported", "contentHash": chash, "flags": [], "dataClass": "C3"}
    age = _age_refusal(cap, sent_at, now)
    opt_out = "opt_out_keyword" in flags
    if age and not opt_out:
        raise Refused(age)         # rule 25; an opt-out is still processed as a revoke
    received = iso(now)
    dkey = inbound_dedup_key(cap["connectorId"], ref, ev["raw_event_id"])
    contact = reg.contact_by_handle.get((tenant, channel, hkey))
    conv = _find_conversation(reg, tenant, ref, contact) if contact else None
    provider_sent = iso(sent_at) if sent_at is not None else None
    msg = {"kind": "inbound_message", "tenantId": tenant, "messageId": reg.next_id("msg"),
           "providerMessageId": ev["providerMessageId"],
           "conversationId": conv["conversationId"] if conv else "conv_pending", "channel": channel,
           "providerSentAt": provider_sent, "trust": "untrusted", "retentionClass": "transcript", "content": content,
           "webhook": {"verification": method, "signatureVerified": method != "secret_path_ip_allowlist",
                       "eventType": "message", "providerEventId": ev["eventId"], "dedupKey": dkey,
                       "receivedAt": received}}
    if channel != "sms":
        msg["providerTimestampRaw"] = ev["raw"]
    require_schema(msg)            # validated before the dedup claim, so a refused body is never marked seen
    if not conn.durable.claim_inbound(dkey, received):
        return None                # a repeat: acknowledged and dropped
    try:
        return _record_message(conn, tenant, cap, msg, contact, handle, hkey, sent_at, age, opt_out, matched, now)
    except BaseException:
        conn.durable.release_inbound(dkey)   # nothing was honoured: let the provider's retry run it again
        raise


def _record_message(conn, tenant, cap, msg, contact, handle, hkey, sent_at, age, opt_out, matched, now):
    reg, channel = conn.registry, cap["channel"]
    if contact is None:
        contact = reg.next_id("ct")
        reg.add_contact(tenant, contact, channel, handle, number_country(channel, handle), verified=True)
    conv = _conversation(conn, tenant, cap, contact)
    msg["conversationId"] = conv["conversationId"]
    received, dkey, provider_sent = msg["webhook"]["receivedAt"], msg["webhook"]["dedupKey"], msg["providerSentAt"]
    chash = msg["content"]["contentHash"]
    reg.inbound[(tenant, msg["messageId"])] = msg
    if matched is not None:
        reg.keyword_match[(tenant, msg["messageId"])] = matched
    if not age and not opt_out and sent_at is not None and conv["state"] != "blocked" and cap["serviceWindowHours"]:
        t = min(sent_at, now)      # rule 24: provider time capped at our receive time
        if conv["lastInboundAt"] is None or t > instant(conv["lastInboundAt"]):
            conv["lastInboundAt"] = iso(t)
            conv["windowOpenUntil"] = iso(t + timedelta(hours=cap["serviceWindowHours"]))
    conn.audit("message.received", tenant, {"messageId": msg["messageId"], "contentHash": chash, "channel": channel})
    if opt_out:
        if provider_sent is None:
            conn.durable.keep_stop_evidence(dkey, received)
        try:
            conn.ledger.revoke_from_stop(tenant, contact, channel, msg, received)
        except Refused as r:
            # a STOP must never be acknowledged half-applied: alert, then fail the call (500) so the provider
            # retries; the dedup claim is released and revokes already appended are skipped on the retry
            conn.alert(r.code, messageId=msg["messageId"], step="stop_revoke")
            raise StopRevokeFailed(r.code) from r
    elif matched is not None:
        _keyword_grant(conn, tenant, cap, msg, conv, matched, now)
    return msg


def _find_conversation(reg, tenant, account_ref, contact):
    for (t, _), c in reg.conversations.items():
        if t == tenant and c["channelAccountRef"] == account_ref and c["contactRef"] == contact:
            return c
    return None


def _conversation(conn, tenant, cap, contact):
    reg = conn.registry
    found = _find_conversation(reg, tenant, cap["channelAccountRef"], contact)
    if found is not None:
        return found
    conv = {"kind": "conversation", "tenantId": tenant, "conversationId": reg.next_id("conv"), "channel": cap["channel"],
            "channelAccountRef": cap["channelAccountRef"], "contactRef": contact, "state": "open",
            "windowOpenUntil": None, "lastInboundAt": None, "assignedTo": None}
    reg.conversations[(tenant, conv["conversationId"])] = conv
    return conv


def _keyword_grant(conn, tenant, cap, msg, conv, matched, now):
    """A contact's keyword opt-in becomes a grant only when bound to a signed, dated message (rules 5, 18, 19)."""
    contact = conn.registry.contacts[(tenant, conv["contactRef"])]
    # the opt-in arrived on a numbered channel, so the number country applies; Messenger has none (rule 5)
    country = contact["numberCountry"] if cap["channel"] in ("whatsapp", "sms") else None
    if (country is None or msg["providerSentAt"] is None or not msg["webhook"]["signatureVerified"]
            or instant(msg["providerSentAt"]) > now):   # a future-dated opt-in would make a real STOP look stale
        conn.audit("consent.grant_refused", tenant, {"messageId": msg["messageId"]})
        return None
    purpose, text_version = matched
    key = (tenant, conv["contactRef"], cap["channel"], country, purpose)
    same = conn.ledger.of_key(key)
    head = head_of(same)
    target = standing_revoke(same) or (head if head is not None and head["state"] == "revoked" else None)
    grant = {"kind": "consent_record", "tenantId": tenant, "consentId": conn.registry.next_id("cns"),
             "contactRef": conv["contactRef"], "channel": cap["channel"], "country": country, "purpose": purpose,
             "state": "granted", "capturedAt": msg["providerSentAt"], "recordedAt": msg["providerSentAt"],
             "capturedBy": "contact", "method": "sms_keyword" if cap["channel"] == "sms" else "chat_keyword",
             "textVersion": text_version, "language": "ar", "evidenceHash": msg["content"]["contentHash"],
             "supersedes": head["consentId"] if head else None, "sourceMessageId": msg["messageId"],
             "providerSentAt": msg["providerSentAt"]}
    if target is not None:
        grant["afterRevocation"] = {"consentId": target["consentId"], "revokedBy": target["revokedBy"],
                                    "revokedAt": target["revokedAt"]}
    if keyword_binding_refusal(grant, msg, conv, matched) is not None:
        conn.audit("consent.grant_refused", tenant, {"messageId": msg["messageId"]})
        return None
    try:
        return conn.ledger.append(grant, "contact_keyword")
    except Refused:
        conn.audit("consent.grant_refused", tenant, {"messageId": msg["messageId"]})
        return None


def _status(conn, tenant, cap, method, ev, sent_at, now):
    status = ev.get("status")
    if status is None:
        raise Refused("MSG-013")
    if _age_refusal(cap, sent_at, now) == "too_old":
        raise Refused("too_old")   # rule 25 covers statuses too
    ref, channel = cap["channelAccountRef"], cap["channel"]
    raw = ev.get("raw")
    dkey = status_dedup_key(channel, ref, ev["providerMessageId"], status, raw)
    outcome = conn.durable.status_callback(tenant, channel, ref, ev["providerMessageId"], status, dkey, None,
                                           iso(now), iso(now + timedelta(minutes=PARK_MINUTES)))
    if outcome == "mismatch":
        raise Refused("MSG-013")   # rule 33
    if outcome != "applied":
        return None
    send = conn.durable.lookup_send(ref, ev["providerMessageId"])
    st = {"kind": "delivery_status", "tenantId": tenant, "messageId": send["messageId"],
          "providerMessageId": ev["providerMessageId"], "channel": channel, "channelAccountRef": ref, "status": status,
          "occurredAt": iso(sent_at) if sent_at is not None else iso(now), "costMicroUsd": None,
          "webhook": {"verification": method, "signatureVerified": method != "secret_path_ip_allowlist",
                      "eventType": "status", "providerEventId": ev["eventId"], "providerTimestampRaw": raw,
                      "dedupKey": dkey, "receivedAt": iso(now)}}
    if status == "failed":
        st["errorCode"] = "MSG-008"
    require_schema(st)
    conn.audit("message.status_changed", tenant, {"messageId": send["messageId"], "status": status})
    return st
