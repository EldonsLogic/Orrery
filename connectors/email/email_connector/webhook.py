"""Webhook receiver of the email connector (DSC-026, contracts/connector-email.md section 5).

``receive_webhook`` returns the HTTP status for one provider request. Order: endpoint binding (tenant
from the opaque endpoint id, never the body), verification by the connection's scheme, then parsing,
then per event: dedup claim, own-send lookup, age and stale-revoke rules, writes, dedup done.
A suppression and consent revoke are written before the 2xx; any store failure answers 503 and
releases the dedup claim (and the Mailgun token) so the provider's retry is processed, not dropped.

SNS (RSA, X.509 chain) and SendGrid (ECDSA) signatures need asymmetric verification, which the
standard library lacks: it is an injected ``verifiers[scheme](material, signed_bytes, signature)``
port that must return True (verifiers.real_verifiers). A check that could not be made (no verifier, one that
raises, a stored secret or limit that cannot be used) answers 503 with an alert, so the provider sends again.
Provider body field names were checked against the providers' official docs (all accessed 2026-12-16):
SES https://docs.aws.amazon.com/ses/latest/dg/notification-contents.html and
https://docs.aws.amazon.com/ses/latest/dg/event-publishing-retrieving-sns-contents.html; SNS signing
https://docs.aws.amazon.com/sns/latest/dg/sns-verify-signature-of-message-verify-message-signature.html;
Postmark https://postmarkapp.com/developer/webhooks/webhooks-overview (and its bounce, spam-complaint,
delivery and subscription-change pages); SendGrid
https://www.twilio.com/docs/sendgrid/for-developers/tracking-events/event and
https://www.twilio.com/docs/sendgrid/for-developers/tracking-events/getting-started-event-webhook-security-features;
Mailgun https://documentation.mailgun.com/docs/mailgun/user-manual/webhooks/webhook-payloads and
https://documentation.mailgun.com/docs/mailgun/user-manual/webhooks/securing-webhooks.
Still UNVERIFIED there: SendGrid documents no rule for cutting ``sg_message_id`` back to the X-Message-Id
(cut at ".filter", as in the reference's example id), and whether Mailgun's send API id carries angle brackets (the
webhook samples carry none, so both sides are compared without them, gate.message_key). A suppressing
event whose message id still fails to match is tied to our own pre-send claim (_open_claims).
"""

import base64
import hmac
import hashlib
import ipaddress
import json
import re
from datetime import datetime, timedelta, timezone

from . import sns
from .errors import Unverified, VerificationUnavailable
from .gate import (address_hash, answers, canonical_json, event_ref, held_keys, mail_ref, message_key, same_address, same_event, sha256_of,
                   single_address)
from .suppression import when

MAX_BODY = 1024 * 1024  # above SendGrid's 768 KB batch (review H1)
FUTURE_SKEW = timedelta(seconds=300)
LEASE = timedelta(minutes=5)  # an in_progress dedup claim or pending token older than this may be retaken
UNKNOWN_MESSAGE_GRACE = timedelta(minutes=10)  # an unknown message id this recent is retried (send record lag)
V1_TYPES = ("delivered", "bounced", "complained", "unsubscribed", "opened", "clicked")
REVOKES = {"complained": ("complaint", "all", "provider_block"),
           "unsubscribed": ("unsubscribe", "marketing", "contact_request")}
PROVIDER_ID = re.compile(r"[A-Za-z0-9_.:=+/<>@-]{1,200}")
SMTP_STATUS = re.compile(r"[245]\.[0-9]{1,3}\.[0-9]{1,3}")
DIGITS = re.compile(r"[0-9]{1,12}")
MATERIAL = {"sns_signature_v2": {"topicArn": str}, "ecdsa_signed_timestamp": {"publicKey": str},
            "hmac_sha256_timestamp_token": {"signingKey": bytes}, "basic_auth_ip_allowlist": {"user": str, "password": str}}
SECRET_OVERLAP = timedelta(hours=24)  # a planned change keeps the old webhook secret this long (secrets-management S13)
ODD_INPUT = (Unverified, ValueError, KeyError, TypeError, AttributeError, RecursionError)  # all refused


class Retry(Exception):
    pass


def _call_verifier(verify, *args):
    """An injected verifier must return True. A missing or failing one has checked nothing: that is no refusal."""
    if verify is None:
        raise VerificationUnavailable("no verifier")
    try:
        return verify(*args) is True
    except (KeyboardInterrupt, SystemExit):
        raise
    except BaseException:  # a panic in the library's Rust code is not an `Exception`
        raise VerificationUnavailable("check failed") from None


def _limit(hook, name):
    if type(hook.get(name)) is not int or hook[name] <= 0:
        raise VerificationUnavailable(name)
    return hook[name]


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
    hook = cap.get("webhook") if isinstance(cap, dict) and cap.get("tenantId") == tenant else None
    if not isinstance(hook, dict) or hook.get("scheme") not in PARSERS or material is None:
        return 404  # unbound connection (EML-002): no tenant event
    scheme = hook["scheme"]
    body = request.get("body")
    if not isinstance(body, bytes) or len(body) > MAX_BODY:
        try:  # a refused batch can hold suppressions: never refuse it without a trace (review H1)
            store.append("audit", {"event": "email.webhook_event", "tenantId": tenant, "connectionRef": connection,
                                   "scheme": scheme, "code": "body_too_large", "alert": True})
        except Exception:
            return 503
        return 413
    ctx = {"store": store, "tenant": tenant, "connection": connection, "cap": cap, "scheme": scheme, "now": now}
    try:
        token_key = _verify_any(store, tenant, connection, scheme, request, material, hook, config, now, verifiers or {})
    except ODD_INPUT:
        try:
            store.append("audit", {"event": "email.webhook_rejected", "endpoint": endpoint_id, "code": "EML-001"})
        except Exception:
            return 503
        return 401
    except VerificationUnavailable:
        return _unavailable(ctx)
    except Exception:
        return 503
    try:
        env = json.loads(body) if scheme == "sns_signature_v2" else {}
        if env.get("Type", "Notification") != "Notification":
            code, alert = sns.subscription_message(store, tenant, connection, env, (verifiers or {}).get("sns_confirm"), now)
            if code:
                _audit(ctx, None, code, alert)
            return 200
    except VerificationUnavailable:
        return _unavailable(ctx)
    except Exception:
        return 503
    try:
        events = PARSERS[scheme](body)
    except (ValueError, KeyError, TypeError, AttributeError, IndexError, OverflowError, OSError, RecursionError):
        events = None
    try:
        if events is None:
            _audit(ctx, None, "invalid_body", alert=True)
            return 400
        retry = False
        for event in events:  # each event on its own: one that must be retried never blocks the others
            try:
                apply_event(ctx, event)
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

def _unavailable(ctx):
    try:
        _audit(ctx, None, "verification_unavailable", alert=True)
    except Exception:
        pass
    return 503


def _verify_any(store, tenant, connection, scheme, request, material, hook, config, now, verifiers):
    """Try the connection's secret, then the one it replaced while that is at most 24 hours ago.

    The end of the overlap is counted here from ``replacedAt``, so no record can stretch it. After a leak the
    old secret is not written as ``previous``, so it ends at once.
    """
    if not isinstance(material, dict):
        raise VerificationUnavailable("stored secret")
    materials, old = [material], material.get("previous")
    if isinstance(old, dict):
        replaced = _parse_time(old.get("replacedAt"))
        if replaced is not None and timedelta(0) <= now - replaced < SECRET_OVERLAP:
            materials.append(old)
    for candidate in materials:
        if any(not isinstance(candidate.get(n), kind) or not candidate[n] for n, kind in MATERIAL[scheme].items()):
            raise VerificationUnavailable("stored secret")  # an empty one would let anybody sign
        try:
            return _verify(store, tenant, connection, scheme, request, candidate, hook, config, now, verifiers)
        except ODD_INPUT:
            continue
    raise Unverified()


def _in_window(ts, window, now):
    if not isinstance(ts, str) or not DIGITS.fullmatch(ts):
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
        window, retention = _limit(hook, "replayWindowSeconds"), timedelta(hours=_limit(hook, "dedupRetentionHours"))
        if not all(isinstance(v, str) for v in (token, given)) or not (1 <= len(token) <= 200):
            raise Unverified()
        _in_window(ts, window, now)
        expected = hmac.new(material["signingKey"], (ts + token).encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected.encode(), given.encode()):
            raise Unverified()
        key = (tenant, connection, token)
        if not store.claim("mailgun_tokens", key, {"state": "pending", "at": now},
                           lambda r: now - r["at"] > (LEASE if r["state"] == "pending" else retention)):
            raise Unverified()  # a seen token is refused (replay)
        return key
    if scheme == "ecdsa_signed_timestamp":
        ts = headers.get("x-twilio-email-event-webhook-timestamp")
        sig = headers.get("x-twilio-email-event-webhook-signature")
        _in_window(ts, _limit(hook, "replayWindowSeconds"), now)
        if not isinstance(sig, str) or not _call_verifier(verifiers.get(scheme), material["publicKey"], ts.encode() + body, sig):
            raise Unverified()
        return None
    if scheme == "sns_signature_v2":
        keep_hours = _limit(hook, "dedupRetentionHours")
        env, signer, signed = sns.envelope(body, material["topicArn"], now)
        if not isinstance(env["Signature"], str) or not _call_verifier(verifiers.get(scheme), (tenant, *signer), signed, env["Signature"]):
            raise Unverified()
        sns.check_time(env, now, keep_hours)  # only now: a time nobody signed says nothing about our clock
        return None
    if scheme == "basic_auth_ip_allowlist":
        try:
            ranges = [ipaddress.ip_network(r) for r in config["postmark_ip_ranges"]]
        except (KeyError, TypeError, ValueError):
            ranges = []
        if not ranges:
            raise VerificationUnavailable("source ranges")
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


def _event(eid, mid, etype, occurred, bounce_type=None, smtp=None, recipients=()):
    """``recipients`` is body text: used only as a lookup key into our own claims, never stored."""
    return {"providerEventId": eid, "providerMessageId": message_key(mid), "type": etype, "occurred": occurred,
            "bounceType": bounce_type, "smtpStatus": smtp if isinstance(smtp, str) and SMTP_STATUS.fullmatch(smtp) else None,
            "recipients": [r for r in recipients if single_address(r)][:50]}


def _parse_sns(body):
    env = json.loads(body)
    msg = json.loads(env["Message"])
    name = msg.get("eventType") or msg.get("notificationType")
    etype = {"Bounce": "bounced", "Complaint": "complained", "Delivery": "delivered",
             "Open": "opened", "Click": "clicked"}.get(name, "unknown")
    part = msg.get(name.lower(), {}) if isinstance(name, str) else {}
    bounce = smtp = None
    listed = part.get({"bounced": "bouncedRecipients", "complained": "complainedRecipients"}.get(etype)) or []
    if etype == "bounced":
        bounce = "hard" if part.get("bounceType") == "Permanent" else "soft"
        smtp = (listed or [{}])[0].get("status")
    recipients = [r.get("emailAddress") for r in listed if isinstance(r, dict)]
    return [_event(env["MessageId"], msg["mail"]["messageId"], etype, _parse_time(part.get("timestamp")), bounce, smtp,
                   recipients)]


def _parse_postmark(body):
    e = json.loads(body)
    record = e["RecordType"]
    etype, at = {"Delivery": ("delivered", "DeliveredAt"), "Bounce": ("bounced", "BouncedAt"),
                 "SpamComplaint": ("complained", "BouncedAt"), "Open": ("opened", "ReceivedAt"),
                 "Click": ("clicked", "ReceivedAt")}.get(record, ("unknown", "ReceivedAt"))
    # Bounce and SpamComplaint carry a numeric ID per record (Postmark bounce and spam-complaint webhook pages).
    # Keyed with record type and message id too, so a forged ID can never pre-empt a real event's dedup key.
    eid = "%s:%s" % (e["MessageID"], record) + (":%d" % e["ID"] if type(e.get("ID")) is int else "")
    if record == "SubscriptionChange":
        # Bounce and complaint suppressions arrive as their own records; only an unsubscribe maps here.
        unsubscribe = e.get("SuppressSending") is True and e.get("SuppressionReason") in (None, "ManualSuppression")
        etype, at = ("unsubscribed" if unsubscribe else "unknown"), "ChangedAt"
        eid = "%s:%s" % (eid, e.get("ChangedAt"))  # one message can change subscription more than once
        if e["MessageID"] is None:  # documented as nullable here: key on the whole body, never the address itself
            eid = "pm-sub:" + hashlib.sha256(body).hexdigest()[:40]
    bounce = None
    if etype == "bounced":  # bounce types: https://postmarkapp.com/developer/api/bounce-api (2026-12-16)
        if e.get("Type") == "Unsubscribe":  # "Unsubscribe or Remove request": an unsubscribe, lifted only by opt-in
            etype = "unsubscribed"
        else:
            bounce = "hard" if e.get("Type") in ("HardBounce", "BadEmailAddress") else "soft"
    return [_event(eid, e["MessageID"], etype, _parse_time(e.get(at)), bounce, None, [e.get("Email"), e.get("Recipient")])]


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
            mid = e.get("sg_message_id")  # absent on delayed (asynchronous) bounces (SendGrid event reference)
            mid = mid.split(".filter")[0] if isinstance(mid, str) else None
            out.append(_event(e["sg_event_id"], mid, etype, _epoch(e.get("timestamp")),
                              bounce, e.get("status") if etype == "bounced" else None, [e.get("email")]))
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
    return [_event(d["id"], ((d.get("message") or {}).get("headers") or {}).get("message-id"), etype, _epoch(d.get("timestamp")), bounce, smtp,
                   [d.get("recipient")])]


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


def apply_event(ctx, ev):
    """One verified event, once. ``ctx["sent"]`` is given when our own token already names the send (unsubscribe.py)."""
    store, tenant, now = ctx["store"], ctx["tenant"], ctx["now"]
    if ev is None:
        _audit(ctx, None, "invalid_event", alert=True)
        return
    eid, mid = ev["providerEventId"], ev["providerMessageId"]
    suppressing = ev["type"] in REVOKES or (ev["type"] == "bounced" and ev["bounceType"] == "hard")
    if not (isinstance(eid, str) and PROVIDER_ID.fullmatch(eid)) or not (
            (isinstance(mid, str) and PROVIDER_ID.fullmatch(mid)) or (mid is None and suppressing)):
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
        ours = _process(ctx, ev, dkey)
        if suppressing:  # after the suppression: the gate reads this table first
            _end_waits(ctx, ev, dkey, ours)
        store.put("dedup", key, {"state": "done", "at": now})
    except BaseException:
        try:
            store.release("dedup", key)
        except Exception:
            pass
        raise


def _content(ctx, ev, dkey):
    """Which event a delivery brings, for gate.same_event: kept with a waiting row and with an entry of the list."""
    mid = ev["providerMessageId"]
    return {"dedupKey": dkey, "occurred": ev["occurred"], "mail": mail_ref(ctx["connection"], mid) if mid is not None else None}


def _waiting_rows(ctx, ev, dkey):
    """{(key version, address hash): row key}: where this event waits, for each address it names and each key held.

    The same in any delivery: a provider may send an event again under a new event id. (None, None) is the row of an
    event that came while no key was held. It goes by the event id: without a hash, an event under another id could be
    about another recipient of the mail.
    """
    held, mail = held_keys(ctx["store"], ctx["tenant"]), ev["providerMessageId"] or dkey
    places = [(None, None)] + [(version, address_hash(key, a)) for version, key in held.items() for a in ev["recipients"]]
    return {(v, hashed): (ctx["tenant"], sha256_of(canonical_json(
        [ctx["connection"], dkey if v is None else mail, ev["type"], v, hashed]))) for v, hashed in places}


def _waits(ctx, ev, dkey):
    """[(row key, row)] that wait for this mail or for this event. Found without a key: a row's own may be lost by now.

    One delivery of an event may name the mail and another not: then the event id ties them. If they name two different
    mails, nobody can tell which one is right, and the wait stays.
    """
    own, mail = [mail_ref(ctx["connection"], message) for message in (dkey, ev["providerMessageId"] or dkey)]
    return [(key, row) for key, row in ctx["store"].items("events_waiting_for_key")
            if key[0] == ctx["tenant"] and (row["mail"] == mail or (
                own in (row["mail"], mail) and any(e["dedupKey"] == dkey for e in row["events"])))]


def _end_waits(ctx, ev, dkey, ours):
    """The event was answered: its own wait ends, for each address it names, under every key held now.

    Nothing else ends (gate.answers): not the wait of another address, or of one under a key that is lost, as nobody can
    compare its address then (the list still decides for the address it was applied to: gate.settled_waits), and not
    that of another event about the same mail, older or newer. An event without a time, or with one still to come, fits
    no send for that reason alone, so it ends nothing. A wait that another delivery of this event wrote with, or
    without, the message id ends only if ``ours``, the address of the send of ours the event is about, is one it names.
    In a row without an address nobody can compare that, so there id, time and mail are all the same.
    """
    if ev["occurred"] is None or ev["occurred"] > ctx["now"] + FUTURE_SKEW:
        return
    named, content = _waiting_rows(ctx, ev, dkey), _content(ctx, ev, dkey)
    for key, row in _waits(ctx, ev, dkey):
        place = (row["addressHashKeyId"], row["addressHash"])
        if place in named and row["type"] == ev["type"]:
            _leave(ctx["store"], key, lambda waits: waits == content or (
                place != (None, None) and answers(content, waits, later=True) and (waits["mail"] == content["mail"] or ours in named)))


def _leave(store, key, ended):
    """The events that ``ended`` leave their waiting row, and the row goes with the last one. Not if a delivery has written it since."""
    row = store.get("events_waiting_for_key", key)
    left = [waits for waits in row["events"] if not ended(waits)] if row is not None else None
    if left:
        store.claim("events_waiting_for_key", key, dict(row, events=left), lambda found: found == row)
    elif row is not None:
        store.release("events_waiting_for_key", key, row)


def _process(ctx, ev, dkey):
    """Returns (key version, address hash) of the one send of ours the event is about, also if it is stale; else None."""
    store, tenant, connection, now = ctx["store"], ctx["tenant"], ctx["connection"], ctx["now"]
    etype, occurred = ev["type"], ev["occurred"]
    if etype not in V1_TYPES:
        _audit(ctx, dkey, "EML-013", alert=True)
        return
    mid = ev["providerMessageId"]
    sent = ctx.get("sent") or (store.get("provider_messages", (tenant, connection, mid)) if mid is not None else None)
    if sent is None:
        if not (etype in REVOKES or (etype == "bounced" and ev["bounceType"] == "hard")):
            _audit(ctx, dkey, "EML-002", alert=True)  # never retried: may be mail Seshna did not send (review M3)
            return
        waiting = [row for _, row in _waits(ctx, ev, dkey)]
        since = min([row["at"] for row in waiting], default=now)
        claims, gone = _open_claims(ctx, ev, since)
        found, keys = {(c["addressHashKeyId"], c["addressHash"]) for c in claims}, held_keys(store, tenant)
        if gone and any(found.isdisjoint((v, address_hash(k, a)) for v, k in keys.items()) for a in ev["recipients"]):
            # somebody the event names could be the one of a lost key: it is applied to all of them or waits for all
            _keep_open(ctx, ev, dkey, gone, since, bool(claims) or any(
                row["state"] == "active" and row["dedupKey"] == dkey for row in waiting))
            raise Retry()
        if mid is not None and occurred is not None and -FUTURE_SKEW < now - occurred < UNKNOWN_MESSAGE_GRACE:
            raise Retry()  # our send record may not be written yet: never ack away a possible suppression
        sent = _unrecorded_send(ctx, ev, dkey, claims)
        if sent is None:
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
    contact_ref, ours = sent["contactRef"], (sent["addressHashKeyId"], sent["addressHash"])
    contact = store.get("contacts", (tenant, contact_ref)) or {}
    country = contact.get("country") or sent["country"]
    # The contact's current country and the country the mail was sent for are both revoked (review L4).
    countries = [country] + ([sent["country"]] if sent["country"] not in (None, country) else [])
    if etype in REVOKES and occurred is not None:
        def stale(cty):
            opt_ins = [when(c["capturedAt"]) for c in store.rows("consents")
                       if (c.get("tenantId"), c.get("contactRef"), c.get("channel"), c.get("country"),
                           c.get("purpose"), c.get("status"), c.get("capturedBy"))
                       == (tenant, contact_ref, "email", cty, "marketing", "granted", "contact")]
            return bool(opt_ins) and occurred < max(opt_ins)
        if stale(country):  # contract 5.3: judged on the contact's current country, which gates everything
            _audit(ctx, dkey, "stale_revoke")  # a late revoke never cancels the contact's newer opt-in
            return ours
        countries = [cty for cty in countries if not stale(cty)]
    suffix = dkey[len("sha256:"):][:32]
    event = {"kind": "delivery_event", "tenantId": tenant, "eventId": event_ref(dkey), "connectionRef": connection,
             "sendRef": sent["sendRef"], "contactRef": contact_ref,
             "providerMessageId": ev["providerMessageId"] or sent.get("providerMessageId"),
             "eventType": etype, "providerOccurredAt": _iso(occurred or now), "trust": "untrusted",
             "webhook": {"signatureVerified": True, "scheme": ctx["scheme"], "providerEventId": ev["providerEventId"],
                         "dedupKey": dkey, "receivedAt": _iso(now)}}
    if etype == "bounced":
        event["bounceType"] = ev["bounceType"]
        if ev["smtpStatus"]:
            event["smtpStatus"] = ev["smtpStatus"]
    if hard or etype in REVOKES:
        reason, scope, revoked_by = REVOKES.get(etype, ("hard_bounce", "all", None))
        for other in sent.get("otherAddresses", ()):
            _suppress(store, tenant, other, reason, scope, "sup_" + suffix, event["eventId"], now, _content(ctx, ev, dkey))
        event["suppressionId"] = _suppress(store, tenant, sent, reason, scope, "sup_" + suffix, event["eventId"], now,
                                           _content(ctx, ev, dkey))
        if revoked_by:
            event["unsubscribeSource"] = ctx.get("source", "provider") if etype == "unsubscribed" else None
            refs = [_revoke(store, tenant, contact_ref, cty, revoked_by, "cns_" + suffix + ("" if i == 0 else "_" + cty),
                            now) for i, cty in enumerate(countries)]
            event["consentRevocationRef"] = refs[0]
    if event["providerMessageId"] is None:  # an unbound claim, no message id anywhere: no valid delivery_event
        _audit(ctx, dkey, "applied_without_message_id", alert=True)
        return ours
    if not any(e.get("eventId") == event["eventId"] and e.get("tenantId") == tenant for e in store.rows("delivery_events")):
        store.append("delivery_events", {k: v for k, v in event.items() if v is not None})
    _audit(ctx, dkey, "applied")  # one audit record per applied webhook event (contract section 12, review L5)
    return ours


def _open_claims(ctx, ev, since):
    """(our claims the event fits, our claims in its window under a key that is gone), each from old to new.

    The send gate writes a recipient claim (with the address hash) before every provider call, and binds
    it to the message id after the send record is written. An unbound claim of this tenant and connection
    whose address hash matches a recipient the event names, claimed within maxEventAgeHours and not after
    the event, is that send: recipient and contactRef come from the claim, the body address is only the
    lookup key (contract 5 rule 2). A signed event with no message id also searches our recorded sends. The window
    counts from ``since``, the first delivery of an event that waits, so the wait for a key does not use it up.
    """
    store, tenant, connection, now = ctx["store"], ctx["tenant"], ctx["connection"], ctx["now"]
    occurred, max_age = ev["occurred"], timedelta(hours=ctx["cap"]["webhook"]["maxEventAgeHours"])
    claims, gone = [], []
    # An event needs a time and, if unsigned (Postmark), a message id: a Postmark body without one is
    # alert-only. A signed event without a message id (a SendGrid delayed bounce) may also match our
    # recorded sends in the window, since it names no message we could otherwise find (review M1).
    no_id = ev["providerMessageId"] is None
    if (occurred is not None and occurred <= now + FUTURE_SKEW
            and not (no_id and ctx["scheme"] == "basic_auth_ip_allowlist")):
        keys = held_keys(store, tenant)
        hashes = {(kid, address_hash(k, a)) for kid, k in keys.items() for a in ev["recipients"]}
        pool = [(k[0], c) for k, c in store.items("recipient_claims")
                if isinstance(c, dict) and c.get("connectionRef") == connection and c.get("providerMessageId") is None]
        if no_id:
            pool += [(k[0], dict(c, connectionRef=k[1], providerMessageId=k[2]))
                     for k, c in store.items("provider_messages") if k[1] == connection]
        for owner, c in pool:
            version = c.get("addressHashKeyId")
            if owner != tenant or (version in keys and (version, c.get("addressHash")) not in hashes):
                continue
            claimed = _parse_time(c.get("claimedAt"))
            if claimed is not None and since - max_age <= claimed and claimed - FUTURE_SKEW <= occurred:
                (claims if version in keys else gone).append((claimed, c))
    return tuple([c for _, c in sorted(found, key=lambda pair: pair[0])] for found in (claims, gone))


def _keep_open(ctx, ev, dkey, gone, since, closed):
    """The event could be about one of the sends ``gone``, whose key is lost: it stays open, alerted once.

    Until it is applied, the gate reads the address it names like an entry of the opt-out list, by a hash under a key
    held now. If no key is held, the row names none, and the company stays stopped until this event comes again or our
    operator ends the wait (key_rotation.end_wait_without_key). A hard bounce counts from the first delivery at which
    somebody in ``gone`` has that address: until then it may be about a mail Seshna never sent.

    When the keys change, the row for the new key takes over ``since``, the time of the first delivery, and ``closed``,
    that this event counted already. A row under a key that is lost stays, as nobody can compare its address. ``events``
    is each event that waits in the row, and ``seen`` its last delivery, whether that one counted or not:
    gate.settled_waits compares both with the entries of the address it is asked about. No entry is read here: the key
    that would tell whose it is may be the lost one.
    """
    store, tenant, current = ctx["store"], ctx["tenant"], ctx["store"].get("hash_key_current", ctx["tenant"])
    rows = _waiting_rows(ctx, ev, dkey)
    version = max((v for v, _ in rows), key=lambda v: (v is not None, v == current))  # the current one if it is held
    mailed = [(store.get("contacts", (tenant, c["contactRef"])) or {}).get("address") for c in gone]
    counts = closed or ev["type"] in REVOKES or any(same_address(m, a) for m in mailed for a in ev["recipients"])
    _, scope, _ = REVOKES.get(ev["type"], ("hard_bounce", "all", None))
    content = _content(ctx, ev, dkey)
    for (v, hashed), key in rows.items():
        if v == version:
            row = {"at": since, "seen": ctx["now"], "events": [content],
                   "state": "active" if counts else "unproved", "addressHash": hashed, "addressHashKeyId": v,
                   "type": ev["type"], "dedupKey": dkey, "scope": scope,
                   "mail": mail_ref(ctx["connection"], ev["providerMessageId"] or dkey)}
            audit = {"event": "email.webhook_event", "tenantId": tenant, "connectionRef": ctx["connection"],
                     "scheme": ctx["scheme"], "code": "optout_key_missing", "dedupKey": dkey,
                     "waitingKey": key[1], "addressHashKeyId": v,
                     "addressHashKeyIds": sorted({c.get("addressHashKeyId") for c in gone}, key=str), "alert": True}
            store.append_once("audit", audit, "events_waiting_for_key", key, row)
            old = store.get("events_waiting_for_key", key) or row
            if counts and old["state"] != "active":  # it did not count until now
                store.append("audit", dict(audit, code="optout_wait_counts"))
            new = dict(row if counts else old, seen=max(old["seen"], row["seen"]),
                       events=old["events"] + ([content] if content not in old["events"] else []))
            if not store.claim("events_waiting_for_key", key, new, lambda found: found == old):
                raise Retry()  # another delivery wrote it meanwhile: this one comes again
    if version is not None:  # it waits under a key now
        _leave(store, rows[None, None], lambda waits: waits == content)


def _unrecorded_send(ctx, ev, dkey, claims):
    """A suppressing event whose message id we never recorded: the send of its claim, else an alert.

    One contact with several addresses the event names: ``otherAddresses`` holds a claim for each further one.
    Several contacts on one address: the address itself is suppressed (contactRef null), no consent is revoked, and
    it is alerted. No match: a platform-level unmatched row and an alert (EML-002), so nothing is dropped silently.
    """
    store, tenant, connection, now = ctx["store"], ctx["tenant"], ctx["connection"], ctx["now"]
    contacts = {c["contactRef"] for c in claims}
    if len(contacts) == 1:  # the latest such send of that contact, and the latest to each other address
        keys = held_keys(store, tenant)
        latest = {a.lower(): c for c in claims for a in ev["recipients"] if c["addressHash"] == address_hash(keys[c["addressHashKeyId"]], a)}
        return dict(claims[-1], otherAddresses=[c for c in latest.values() if c is not claims[-1]])
    suffix = dkey[len("sha256:"):][:32]
    code = "EML-002"
    if claims:
        code = "ambiguous_recipient"
        reason, scope, _ = REVOKES.get(ev["type"], ("hard_bounce", "all", None))
        distinct = {(c["addressHashKeyId"], c["addressHash"]): c for c in claims}
        for i, c in enumerate(sorted(distinct.values(), key=lambda c: c["addressHash"])):
            _suppress(store, tenant, dict(c, contactRef=None), reason, scope, "sup_%s_%d" % (suffix, i),
                      event_ref(dkey), now, _content(ctx, ev, dkey))
    if not any(r.get("dedupKey") == dkey for r in store.rows("unmatched_email_events")):
        store.append("unmatched_email_events", {
            "tenantId": tenant, "connectionRef": connection, "scheme": ctx["scheme"], "dedupKey": dkey, "eventId": event_ref(dkey),
            "providerMessageId": ev["providerMessageId"], "eventType": ev["type"], "code": code, "alert": True,
            "receivedAt": _iso(now)})
    _audit(ctx, dkey, code, alert=True)
    return None


def _suppress(store, tenant, sent, reason, scope, sid, source_event, now, content):
    """Write the suppression entry and return its id. A retry after a partial failure finds the entry and adds none.

    An event id that comes back about another address, type, mail or time gets an entry of its own: the first one, or
    its lift, says nothing about it. What the entry was written for is stored first, so no entry is without it.
    """
    listed = [e for e in store.rows("suppressions") if e.get("tenantId") == tenant]
    for e in listed:
        if (e.get("sourceEventId"), e.get("reason")) == (source_event, reason):
            was = store.get("entered_events", (tenant, e["suppressionId"]))
            if was is not None and same_event(was, content) and _one_address(store, tenant, e, sent):
                return e["suppressionId"]
    taken, first, n = {e.get("suppressionId") for e in listed}, sid, 2
    while sid in taken:
        sid, n = "%s_r%d" % (first, n), n + 1
    store.claim("entered_events", (tenant, sid), content, lambda _: True)  # one an entry was never written for is replaced
    store.append("suppressions", {
        "kind": "suppression_entry", "tenantId": tenant, "suppressionId": sid, "addressHash": sent["addressHash"],
        "addressHashKeyId": sent["addressHashKeyId"], "contactRef": sent["contactRef"], "reason": reason,
        "scope": scope, "state": "active", "sourceEventId": source_event, "createdAt": _iso(now),
        "supersedes": None, "providerSync": "pending"})
    return sid


def _one_address(store, tenant, entry, sent):
    """Whether both hashes are of one address. Under two key versions only the address the entry's contact has today shows it."""
    pairs = {(row["addressHashKeyId"], row["addressHash"]) for row in (entry, sent)}
    address = (store.get("contacts", (tenant, entry.get("contactRef"))) or {}).get("address")
    keys = held_keys(store, tenant)
    return len(pairs) == 1 or (single_address(address) and all(
        version in keys and hashed == address_hash(keys[version], address) for version, hashed in pairs))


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
