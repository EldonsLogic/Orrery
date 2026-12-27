"""Webhook receiver (contract sections 2, 6, 7 and 8; validator rules 0, 2, 3, 18, 19, 24 to 30, 34 to 37, 42, 45, 47,
49 to 51, 53).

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

from .contract import (FUTURE_SKEW_SECONDS, Refused, canonical, inbound_dedup_key, instant, iso, parse_provider_time,
                       require_schema, sha, status_dedup_key, withdrawal_mark)
from .consent import head_of, standing_revoke
from .durable import StoreUnavailable
from .sanitise import sanitise, scrub
from .withdrawal import erase, record_deletion

WA_STATUS = {"sent": "sent", "delivered": "delivered", "read": "read", "failed": "failed"}
SMS_STATUS = {"accepted": "accepted", "sent": "sent", "delivered": "delivered", "failed": "failed",
              "expired": "expired"}
META_CHANNEL = {"whatsapp_business_account": "whatsapp", "page": "messenger", "instagram": "instagram"}
COUNTRY_PREFIX = (("966", "SA"), ("971", "AE"), ("974", "QA"), ("20", "EG"))
MALFORMED = object()  # stands where an id should be and is none (rule 53)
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
    """The verified number country of a WhatsApp or SMS sender (E.164 digits); Messenger and Instagram have none (rule
    5)."""
    from .registry import Registry
    if channel not in ("whatsapp", "sms"):
        return None
    handle = Registry.canonical_handle(channel, handle)
    if handle is None:
        return None
    digits = handle[1:]
    return next((c for p, c in COUNTRY_PREFIX if digits.startswith(p)), None)


def _clean(value):
    """Lone surrogates in provider strings become U+FFFD (review H1); other types pass for the checks below."""
    return scrub(value) if isinstance(value, str) else value


def _id(value):
    """An id in a provider's body, always as text, so 1234 and "1234" are one account, one person and one message
    in every comparison and key (rule 53). A missing, null or blank id (empty, or only white space) is None and names
    nobody, so two messages without an id are never one message; anything else is MALFORMED."""
    if value is None or isinstance(value, str):
        return _clean(value) if value and value.strip() else None
    return str(value) if type(value) is int and value > 0 else MALFORMED   # a boolean is no int here


def _message_id(value):
    """The id of a message on any channel, as text, or None when it names no message: missing, null, blank or no id."""
    found = _id(value)
    return None if found is MALFORMED else found


def _events_meta(body):
    """Normalised events from a Meta body, one entry, change and message at a time (rule 2). An unknown object, field
    or event type, or a malformed piece, yields an MSG-013 marker for that piece only (review H1). An Instagram body may
    also be a list of objects, because Meta's pages show both (0.3.0); for every other type a list stays unknown. Each
    event names the channel of its object type, which must be the channel of its account (rule 53)."""
    listed = isinstance(body, list)
    for part in body if listed and body else [body]:   # an empty list is an unknown body
        if listed and not (isinstance(part, dict) and part.get("object") == "instagram"):
            yield {"type": "unknown"}
            continue
        for ev in _events_meta_object(part):
            yield dict(ev, channel=META_CHANNEL.get(part["object"])) if ev["type"] != "unknown" else ev


def _events_meta_object(body):
    obj = body.get("object") if isinstance(body, dict) else None
    if obj == "whatsapp_business_account":
        if not isinstance(body.get("entry"), list):
            yield {"type": "unknown"}
            return
        for entry in body["entry"]:
            changes = entry.get("changes") if isinstance(entry, dict) else None
            if not isinstance(changes, list):
                yield {"type": "unknown"}
                continue
            for change in changes:
                yield from _wa_change(change)
    elif obj in ("page", "instagram"):
        if not isinstance(body.get("entry"), list):
            yield {"type": "unknown"}
            return
        for entry in body["entry"]:
            items = entry.get("messaging") if isinstance(entry, dict) else None
            if not isinstance(items, list):
                yield {"type": "unknown"}
                continue
            for m in items:
                yield from _page_item(m, obj, _id(entry.get("id")), entry.get("time"))
    else:
        yield {"type": "unknown"}


def _wa_change(change):
    if not isinstance(change, dict) or change.get("field") != "messages":
        yield {"type": "unknown"}
        return
    v = change.get("value")
    if not isinstance(v, dict) or not isinstance(v.get("metadata"), dict):
        yield {"type": "unknown"}
        return
    account = _clean(v["metadata"].get("phone_number_id"))
    for key in ("messages", "statuses"):
        if key in v and not isinstance(v[key], list):
            yield {"type": "unknown"}
    for m in v.get("messages", []) if isinstance(v.get("messages"), list) else []:
        if not isinstance(m, dict):
            yield {"type": "unknown"}
            continue
        is_text = m.get("type") == "text" and isinstance(m.get("text"), dict)
        text = _clean(m["text"].get("body")) if is_text else None
        label, payload = _wa_button(m)
        is_button = isinstance(label, str) or isinstance(payload, str)   # a payload alone still revokes (review M1)
        ctype = "text" if is_text else "button_reply" if is_button else "unsupported"
        mid = _message_id(m.get("id"))
        yield {"type": "message", "account": account, "eventId": mid,
               "providerMessageId": mid, "from": _clean(m.get("from")), "raw": m.get("timestamp"),
               "text": text if is_text else (label if isinstance(label, str) else "") if is_button else None,
               "contentType": ctype,
               "payload": payload if ctype == "button_reply" else None}
    for st in v.get("statuses", []) if isinstance(v.get("statuses"), list) else []:
        if not isinstance(st, dict):
            yield {"type": "unknown"}
            continue
        sid, status = _message_id(st.get("id")), st.get("status")
        yield {"type": "status", "account": account, "providerMessageId": sid,
               "status": WA_STATUS.get(status) if isinstance(status, str) else None, "raw": st.get("timestamp"),
               "eventId": "%s:%s" % (sid, _clean(status))}
    for _ in set(v) - {"messaging_product", "metadata", "contacts", "messages", "statuses"}:
        yield {"type": "unknown"}


def _wa_button(m):
    """(label, payload) of a WhatsApp quick-reply button or interactive button or list reply (0.2.0, ADR-0123), else
    (None, None). The list reply's description is never read."""
    if m.get("type") == "button" and isinstance(m.get("button"), dict):
        b = m["button"]
        return (_clean(b.get("text")) if isinstance(b.get("text"), str) else None,
                _clean(b.get("payload")) if isinstance(b.get("payload"), str) else None)
    it = m.get("interactive") if m.get("type") == "interactive" else None
    kind = it.get("type") if isinstance(it, dict) else None
    if kind in ("button_reply", "list_reply") and isinstance(it.get(kind), dict):
        r = it[kind]
        return (_clean(r.get("title")) if isinstance(r.get("title"), str) else None,
                _clean(r.get("id")) if isinstance(r.get("id"), str) else None)
    return None, None


def _quick_reply_payload(msg):
    """A Messenger quick reply's business-set payload: scanned for opt-out only, never stored (review M2)."""
    qr = msg.get("quick_reply")
    return _clean(qr["payload"]) if isinstance(qr, dict) and isinstance(qr.get("payload"), str) else None


def _page_item(m, obj, entry_id, notified):
    """One messaging item of a Page or an Instagram account (0.3.0: the same shape, with the marks below)."""
    if not isinstance(m, dict):
        yield {"type": "unknown"}
        return
    account = _id(m["recipient"].get("id")) if isinstance(m.get("recipient"), dict) else None
    sender = _id(m["sender"].get("id")) if isinstance(m.get("sender"), dict) else None
    mid = _message_id(m["message"].get("mid")) if isinstance(m.get("message"), dict) else None
    if MALFORMED in (account, sender, entry_id):
        yield {"type": "unknown"}
        return
    msg = m["message"] if obj == "instagram" and isinstance(m.get("message"), dict) else {}
    if isinstance(m.get("message"), dict) and sender in (account, entry_id):
        yield {"type": "unknown"}   # rule 53: Meta names the account itself as the sender, whatever the marks say
        return
    # an empty mark (null) counts as none, so a person's STOP beside it is never lost
    echo, own, deleted = marks = [False if msg.get(k) is None else msg[k] for k in ("is_echo", "is_self", "is_deleted")]
    if echo or own or not all(isinstance(x, bool) for x in marks):
        yield {"type": "unknown"}   # rule 53: the business's own message, or a mark that is no boolean
    elif deleted:                   # rule 49: words beside the mark are never read
        yield {"type": "message_deletion", "account": account, "providerMessageId": mid, "from": sender,
               "raw": m.get("timestamp"), "eventId": "%s:deleted" % mid}
    elif isinstance(m.get("message"), dict):
        msg = m["message"]
        # on Instagram the words count whatever is attached, so a STOP beside a picture is never lost
        has_text = isinstance(msg.get("text"), str) and (obj == "instagram" or not msg.get("attachments"))
        yield {"type": "message", "account": account, "eventId": mid,
               "providerMessageId": mid, "from": sender, "raw": m.get("timestamp"),
               "text": _clean(msg.get("text")) if has_text else None,
               "contentType": "text" if has_text else "unsupported", "optOutOnly": _quick_reply_payload(msg),
               "notified": notified}
    elif obj == "page" and isinstance(m.get("delivery"), dict) and isinstance(m["delivery"].get("mids"), list):
        for mid in m["delivery"]["mids"]:
            mid = _message_id(mid)      # a bad one is refused on its own (MSG-013)
            yield {"type": "status", "account": account, "providerMessageId": mid, "status": "delivered",
                   "raw": m.get("timestamp"), "eventId": "%s:delivered" % mid}
    else:
        yield {"type": "unknown"}


def _events_sms(body):
    account = _clean(body.get("accountId")) if isinstance(body, dict) else None
    events = body.get("events") if isinstance(body, dict) else None
    for e in events if isinstance(events, list) else [None]:
        if not isinstance(e, dict) or e.get("type") not in ("message", "status"):
            yield {"type": "unknown"}
        elif e["type"] == "message":
            mid = _message_id(e.get("id"))
            yield {"type": "message", "account": account, "eventId": mid,
                   "providerMessageId": mid, "from": _clean(e.get("from")), "raw": e.get("timestamp"),
                   "text": _clean(e.get("text")), "contentType": "text" if isinstance(e.get("text"), str) else "unsupported"}
        else:
            status = e.get("status")
            yield {"type": "status", "account": account, "providerMessageId": _message_id(e.get("messageId")),
                   "status": SMS_STATUS.get(status) if isinstance(status, str) else None, "raw": e.get("timestamp"),
                   "eventId": _clean(e.get("id"))}


# an unparseable signed body is dropped as MSG-013; bad data inside one entry becomes that entry's MSG-013 marker
SHAPE_ERRORS = (TypeError, KeyError, AttributeError, ValueError, UnicodeError, RecursionError)


def _drop(conn, result, code, endpoint_id, tenant=None):
    """Every drop is alerted and audited (review M1) and becomes no object."""
    conn.alert(code, endpoint=endpoint_id)
    conn.audit("webhook.dropped", tenant, {"code": code, "endpoint": endpoint_id})
    result.drops.append(code)


def receive(conn, endpoint_id, raw_body, headers, source_ip=None, path_secret=None):
    """Handle one webhook call. Returns a Result; 401 means nothing was processed. Entries are handled one by one: a
    bad entry is dropped on its own; a transient failure in one entry still lets the others finish, then the call
    answers 500 (or 503 for a lost store) so the provider retries, and dedup skips what already went through."""
    result = Result(200)
    try:
        ep = conn.registry.endpoints.get(endpoint_id)
        if ep is None or not isinstance(raw_body, (bytes, bytearray)):
            _drop(conn, result, "MSG-001", endpoint_id)
            return Result(401, drops=result.drops)
        now = conn.now()
        if not _verified(conn, ep, bytes(raw_body), headers or {}, source_ip, path_secret, now):
            _drop(conn, result, "MSG-001", endpoint_id)
            return Result(401, drops=result.drops)
        try:
            body = json.loads(raw_body)
            events = list(_events_meta(body) if ep["kind"] == "meta" else _events_sms(body))
        except SHAPE_ERRORS:
            _drop(conn, result, "MSG-013", endpoint_id)   # an unparseable signed body: dropped, never retried forever
            return result
    except StoreUnavailable:
        conn.alert("store_unavailable", endpoint=endpoint_id)
        return Result(503, drops=["store_unavailable"])  # rule 36: inbound processing stops until restored
    except Exception:
        conn.alert("internal_error", endpoint=endpoint_id)
        return Result(500, drops=["internal_error"])     # fail closed; the provider retries
    for ev in events:
        try:
            obj = _event(conn, ep, ev, now)
            if obj is not None:
                result.objects.append(obj)
        except Refused as r:
            _drop(conn, result, r.code, endpoint_id, getattr(r, "tenant", None))
        except StoreUnavailable:
            conn.alert("store_unavailable", endpoint=endpoint_id)
            result.http = 503
            result.drops.append("store_unavailable")      # rule 36; the other entries stop on the same store too
        except StopRevokeFailed:
            result.http = max(result.http, 500)
            result.drops.append("stop_revoke_failed")     # alerted where it happened
        except Exception:
            # an unexpected error is not read as bad data: a STOP must not be lost to a bug, so this entry is retried
            conn.alert("internal_error", endpoint=endpoint_id)
            result.http = max(result.http, 500)            # fail closed for this entry; the provider retries
            result.drops.append("internal_error")
    return result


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
        windows = [c["webhook"]["replayWindowSeconds"] for c in conn.registry.capabilities.values()
                   if c["webhookSecretRef"] == ep["secretRef"] and c["webhook"]["verification"] == "provider_signature"]
        if not windows or not all(isinstance(x, int) for x in windows):
            return False
        if abs(now.timestamp() - int(ts)) > min(windows):   # the capability's window, never the endpoint's (L4)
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
    if ev["type"] not in ("message", "status", "message_deletion"):
        raise Refused("MSG-013")   # rule 47
    tenant, cap, method = _resolve(conn, ep, ev)
    try:
        if ev.get("channel", cap["channel"]) != cap["channel"]:
            raise Refused("MSG-013")   # rule 53: a Page body never reaches an Instagram account, or the reverse
        return _tenant_event(conn, tenant, cap, method, ev, now)
    except Refused as r:
        r.tenant = tenant          # the drop's audit record names the resolved tenant
        raise


def _tenant_event(conn, tenant, cap, method, ev, now):
    rejected = None
    try:
        sent_at = parse_provider_time(ev.get("raw"), cap["webhook"]["timestampFormat"])
    except Refused:
        # fail towards revoking (0.2.0, ADR-0123): an opt-out with a missing or malformed time is still recorded,
        # undated; a deletion is honoured whatever its time (rule 49); every other such event is dropped (rule 27)
        if ev["type"] != "message_deletion" and not _opts_out(ev, cap):
            raise Refused("bad_timestamp")
        sent_at, rejected = None, "missing" if ev.get("raw") is None else "malformed"
    if not isinstance(ev.get("eventId"), str) or not isinstance(ev.get("providerMessageId"), str):
        if _opts_out(ev, cap):     # the message is dropped, its sender's STOP counts (rule 53)
            _message(conn, tenant, cap, method, ev, sent_at, now, rejected)
        raise Refused("MSG-013")
    # an id outside the contract's pattern is replaced by its hash, so a signed STOP is never lost to its id format;
    # dedup keeps using the raw event id, which is what the provider resends
    ev = dict(ev, raw_event_id=ev["eventId"], eventId=_safe_id(ev["eventId"]),
              providerMessageId=_safe_id(ev["providerMessageId"]))
    if ev["type"] == "status":
        return _status(conn, tenant, cap, method, ev, sent_at, now)
    if ev["type"] == "message_deletion":
        return record_deletion(conn, tenant, cap, method, ev, now, rejected)
    return _message(conn, tenant, cap, method, ev, sent_at, now, rejected)


def _opts_out(ev, cap):
    return ev["type"] == "message" and "opt_out_keyword" in _content(ev, cap, None)[0]["flags"]


def _content(ev, cap, opt_in_keywords):
    """(content, matched opt-in) of an inbound message. A button reply is scanned with no opt-in keywords, so it can
    revoke but never grant; its payload or reply id is scanned for opt-out too (0.2.0, ADR-0123)."""
    if ev["contentType"] == "text" and isinstance(ev.get("text"), str):
        text, flags, chash, matched = sanitise(ev["text"], cap["maxTextLength"], opt_in_keywords)
        if isinstance(ev.get("optOutOnly"), str) and "opt_out_keyword" in sanitise(ev["optOutOnly"], 256)[1]:
            flags = [f for f in flags if f != "opt_in_keyword"] + ["opt_out_keyword"] * ("opt_out_keyword" not in flags)
            matched = None   # a STOP payload wins over an opt-in text: the message revokes and never grants
        return {"type": "text", "text": text, "contentHash": chash, "flags": flags, "dataClass": "C3"}, matched
    if ev["contentType"] == "button_reply" and isinstance(ev.get("text"), str):
        text, flags, chash, _ = sanitise(ev["text"], cap["maxTextLength"])
        content = {"type": "button_reply", "text": text, "contentHash": chash, "flags": flags, "dataClass": "C3"}
        if isinstance(ev.get("payload"), str):
            payload, pflags, _, _ = sanitise(ev["payload"], 256)
            content["payload"] = payload
            flags.extend(f for f in pflags if f not in flags)   # every payload flag is kept (review L3)
        return content, None
    return {"type": "unsupported", "contentHash": sanitise("", 1)[2], "flags": [], "dataClass": "C3"}, None


def _safe_id(value):
    if re.fullmatch(r"[A-Za-z0-9_.:=+/-]{1,128}", value):
        return value
    return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()


def _stop_id(conn, tenant, channel, content, ev, dated):
    """Our own id for an opt-out without a usable message id: a hash of its sender, words and time. So it is never
    taken for a repeat of another message, and its own repeat adds nothing. Without a usable time, Meta's time of the
    notification and the last own opt-in of whoever holds the number stand in, so after that opt-in it counts again."""
    reg, handle = conn.registry, ev["from"]
    hkey = reg.handle_key(channel, handle)
    times = [ev.get("raw")] if dated else [ev.get("raw"), ev.get("notified")]
    parts = [hkey, content["contentHash"], *(t if isinstance(t, (str, int, float)) else None for t in times)]
    if not dated:
        holders = {reg.contact_by_handle.get((tenant, channel, hkey)),
                   *reg.contacts_with_number(tenant, channel, handle)}
        parts.append([r["consentId"] for r in conn.ledger.records
                      if r["tenantId"] == tenant and r["contactRef"] in holders
                      and (r["state"], r["capturedBy"]) == ("granted", "contact")][-1:])
    return sha(canonical(["opt-out without a message id", *parts]))


def _age_refusal(cap, sent_at, now):
    if sent_at is None:
        return None
    max_age = cap["webhook"]["maxEventAgeHours"]
    if max_age is not None and now - sent_at > timedelta(hours=max_age):
        return "too_old"
    if (sent_at - now).total_seconds() > FUTURE_SKEW_SECONDS:
        return "in_future"
    return None


def _implausible(conn, cap, sent_at, dkey, now):
    """rule 27 (0.2.0, Low b): an opt-out's well-formed time is impossible when it is more than the 300 s skew after,
    or more than maxEventAgeHours (the provider's retry horizon) before, the first receipt of its dedup key. The first
    receipt of every opt-out is kept (rule 37), so a replay after dedup expiry is aged at its first receipt: an old
    real STOP keeps its time and stays stale against the contact's later opt-in (rule 16)."""
    first = conn.durable.first_receipt(dkey)
    at = instant(first) if first else now
    max_age = cap["webhook"]["maxEventAgeHours"]
    return ((sent_at - at).total_seconds() > FUTURE_SKEW_SECONDS
            or (max_age is not None and at - sent_at > timedelta(hours=max_age)))


def _message(conn, tenant, cap, method, ev, sent_at, now, rejected=None):
    reg, channel, ref = conn.registry, cap["channel"], cap["channelAccountRef"]
    handle = ev.get("from")
    if not isinstance(handle, str) or not handle:
        raise Refused("MSG-013")
    hkey = reg.handle_key(channel, handle)
    if (ref, hkey) in reg.staff:
        raise Refused("MSG-010")   # rule 3: a staff binding is never a customer contact on the same account
    no_id = "raw_event_id" not in ev   # only an opt-out comes here without a message id
    content, matched = _content(ev, cap, reg.opt_in_keywords.get(tenant))
    flags = content["flags"]
    opt_out = "opt_out_keyword" in flags
    event_id = _stop_id(conn, tenant, channel, content, ev, sent_at is not None) if no_id else ev["raw_event_id"]
    dkey = inbound_dedup_key(cap["connectorId"], ref, event_id)
    if opt_out and sent_at is not None and _implausible(conn, cap, sent_at, dkey, now):
        sent_at, rejected = None, "implausible"   # Low b (0.2.0, ADR-0123): revoked undated, never skipped as stale
        if no_id:
            event_id = _stop_id(conn, tenant, channel, content, ev, False)
            dkey = inbound_dedup_key(cap["connectorId"], ref, event_id)
    if no_id:                      # the record that the revokes name: hash and flags, no words
        ev = dict(ev, eventId=event_id, providerMessageId=event_id)
        content = {**{k: v for k, v in content.items() if k not in ("text", "payload")}, "type": "unsupported"}
    age = _age_refusal(cap, sent_at, now)
    if age and not opt_out:
        raise Refused(age)         # rule 25; an opt-out is still processed as a revoke
    received = iso(now)
    contact = reg.contact_by_handle.get((tenant, channel, hkey))
    if contact is None:
        # the same number on the other numbered channel is the same contact (review H2), but only a contact with no
        # number on this channel yet: this number is then bound to it, never written onto another number's records
        contact = next((c for c in reg.contacts_with_number(tenant, channel, handle)
                        if channel not in reg.contacts[(tenant, c)]["handles"]), None)
    conv = _find_conversation(reg, tenant, ref, contact) if contact else None
    provider_sent = iso(sent_at) if sent_at is not None else None
    msg = {"kind": "inbound_message", "tenantId": tenant, "messageId": reg.next_id("msg"),
           "providerMessageId": ev["providerMessageId"],
           "conversationId": conv["conversationId"] if conv else "conv_pending", "channel": channel,
           "providerSentAt": provider_sent, "trust": "untrusted", "retentionClass": "transcript", "content": content,
           "webhook": {"verification": method, "signatureVerified": method != "secret_path_ip_allowlist",
                       "eventType": "message", "providerEventId": ev["eventId"], "dedupKey": dkey,
                       "receivedAt": received}}
    if rejected:
        msg["providerTimeRejected"] = rejected   # no raw value and no time presented as the provider's
    elif channel != "sms":
        msg["providerTimestampRaw"] = ev["raw"]
    msg = _earlier_record(reg, tenant, msg) or msg
    require_schema(msg)            # validated before the dedup claim, so a refused body is never marked seen
    if rejected:                   # still alerted and audited like the drop it replaces (rule 27, 0.2.0)
        conn.alert("bad_timestamp", messageId=msg["messageId"], kept="opt_out")
        detail = {"code": "bad_timestamp", "messageId": msg["messageId"], "providerTimeRejected": rejected}
        if rejected == "implausible":
            detail["providerTimestampRaw"] = ev["raw"]   # a format-checked value, kept as evidence in the audit
        conn.audit("webhook.time_rejected", tenant, detail)
    if opt_out:
        # a STOP is applied on every delivery and marked seen only after its revokes, so neither a crash between the
        # two nor a restart that lost the in-memory ledger can turn a provider retry into a lost STOP (review M6);
        # its revokes are keyed on the provider event, so a repeat appends nothing new
        seen = conn.durable.seen_inbound(dkey)
        obj = _record_message(conn, tenant, cap, msg, contact, handle, sent_at, age, opt_out, matched, now, not no_id)
        conn.durable.claim_inbound(dkey, received)
        return None if seen else obj
    if not conn.durable.claim_inbound(dkey, received):
        return None                # a repeat: acknowledged and dropped
    try:
        return _record_message(conn, tenant, cap, msg, contact, handle, sent_at, age, opt_out, matched, now)
    except BaseException:
        conn.durable.release_inbound(dkey)   # nothing was honoured: let the provider's retry run it again
        raise


def _earlier_record(reg, tenant, new):
    """rule 49: the record an earlier delivery of the same message left (it failed, or a STOP is repeated), so one
    message has one record and one messageId. Same event, thread and words: an SMS provider may use an event id again."""
    return next((m for (t, _), m in reg.inbound.items() if t == tenant
                 and m["webhook"]["dedupKey"] == new["webhook"]["dedupKey"]
                 and m["conversationId"] == new["conversationId"]
                 and m["content"]["contentHash"] == new["content"]["contentHash"]), None)


def _record_message(conn, tenant, cap, msg, contact, handle, sent_at, age, opt_out, matched, now, handed_on=True):
    reg, channel = conn.registry, cap["channel"]
    # both looked up again here: another delivery may have made the contact, or this record of a STOP, in the meantime
    known = reg.contact_by_handle.get((tenant, channel, reg.handle_key(channel, handle)))
    contact = known or contact or reg.next_id("ct")
    if known is None:
        reg.add_contact(tenant, contact, channel, handle, number_country(channel, handle), verified=True)
    conv = _conversation(conn, tenant, cap, contact)
    msg["conversationId"] = conv["conversationId"]
    msg = _earlier_record(reg, tenant, msg) or msg
    received, dkey = msg["webhook"]["receivedAt"], msg["webhook"]["dedupKey"]
    chash = msg["content"]["contentHash"]
    reg.inbound[(tenant, msg["messageId"])] = msg
    if matched is not None:
        reg.keyword_match[(tenant, msg["messageId"])] = matched
    if not age and not opt_out and sent_at is not None and conv["state"] != "blocked" and cap["serviceWindowHours"]:
        t = min(sent_at, now)      # rule 24: provider time capped at our receive time
        if conv["lastInboundAt"] is None or t > instant(conv["lastInboundAt"]):
            conv["lastInboundAt"] = iso(t)
            conv["windowOpenUntil"] = iso(t + timedelta(hours=cap["serviceWindowHours"]))
    if conn.durable.is_withdrawn(withdrawal_mark(cap["channelAccountRef"], msg["providerMessageId"], handle)):
        erase(reg, tenant, cap, msg)   # rule 50: its deletion came first
    if handed_on:                  # a dropped message is never announced; its STOP is, by the consent events
        conn.audit("message.received", tenant,
                   {"messageId": msg["messageId"], "contentHash": chash, "channel": channel})
    if opt_out:
        conn.durable.keep_stop_evidence(dkey, received)   # every opt-out, dated or not (rule 37, Low b)
        # every contact of the tenant holding this number, on either numbered channel, is revoked (review H2)
        holders = [contact] + [c for c in reg.contacts_with_number(tenant, channel, handle) if c != contact]
        failed = None
        for holder in holders:     # every holder is revoked before a refusal fails the call
            try:
                conn.ledger.revoke_from_stop(tenant, holder, channel, msg, received)
            except Refused as r:
                failed = failed or r
        if failed is not None:
            r = failed
            # a STOP must never be acknowledged half-applied: alert, then fail the call (500) so the provider
            # retries; the dedup claim is released and revokes already appended are skipped on the retry
            conn.alert(r.code, messageId=msg["messageId"], step="stop_revoke")
            raise StopRevokeFailed(r.code) from r
    elif matched is not None:
        _keyword_grant(conn, tenant, cap, msg, conv, matched, handle, now)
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


def _keyword_grant(conn, tenant, cap, msg, conv, matched, handle, now):
    """A contact's keyword opt-in becomes a grant only when bound to a signed, dated message (rules 5, 18, 19)."""
    # the country of the number that wrote, never another number of the contact; Messenger and Instagram
    # have none (rule 5, M4)
    country = number_country(cap["channel"], handle)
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
    try:
        return conn.ledger.append(grant, "contact_keyword", tenant)   # the ledger checks the binding (rules 18, 19)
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
    before = len(conn.durable.dropped)
    outcome = conn.durable.status_callback(tenant, channel, ref, ev["providerMessageId"], status, dkey, None,
                                           iso(now), iso(now + timedelta(minutes=PARK_MINUTES)))
    conn.report_dropped(before)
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
