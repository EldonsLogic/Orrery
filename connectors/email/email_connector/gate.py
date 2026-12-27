"""Send gate of the email connector (DSC-026 first slice, contracts/connector-email.md).

``execute_send`` runs the runtime checks of the schema's ``x-validator-rules`` that
apply at send execution, then hands each allowed recipient to the provider.
Any check that cannot run (store down, unknown ref, unexpected error) refuses
the send: fail closed. The message is rendered from the pinned template revision and
passes the outbound filter before the provider sees it (render.py, EML-009).
"""

import hashlib
import hmac
import json
import re
import secrets
from datetime import datetime, timezone

from .limits import refundable, send_limits
from .render import ContentRefused, outbound_filter, render, template_hash
from .sandbox_provider import ProviderRefused
from .suppression import active_matches, when

HASH_EXCLUDED = ("payloadHash", "confirmationId", "approvalId", "sentBy")
REF_FIELDS = ("connectionRef", "senderDomainRef", "replyToRef", "contactRef", "consentRef",
              "templateId", "trackingPolicyRef", "testAllowlistRef")
ENUMS = {"purpose": ("transactional", "marketing"), "mode": ("single", "campaign_batch"),
         "origin": ("human", "agent_draft")}
LOCAL_PART = re.compile(r"[a-z0-9._-]{1,64}")
CONTROL = re.compile("[\x00-\x1f\x7f-\x9f  ]")
ADDRESS = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+"
                     r"[A-Za-z]{2,63}", re.ASCII)
PROVIDER_ID = re.compile(r"[A-Za-z0-9_.:=+/<>@-]{1,200}")
# claim_counted results; any other answer (the clock went backwards or moved too far either way) is "unavailable"
CLAIM_CODES = {"claimed": None, "exists": "outcome_unknown", "over_limit": "EML-007"}
# Countries a recipient of marketing may be in. Every other country, and a contact with none, is refused.
# Saudi Arabia (SA) and the UAE (AE) stay out until LEG-011 holds the consent answer for that country and
# this connector applies it (ADR-0165, DSC-026): add a country here only together with its consent rule.
MARKETING_COUNTRIES = ("EG", "QA")
ENTERED_BY = {"complaint": "complained", "unsubscribe": "unsubscribed", "hard_bounce": "bounced"}  # reason: event type
SECRET_REF = re.compile(r"secret://tenant/(t_[a-z0-9_]{1,40})/email/([a-z0-9_-]+)/(api_key|webhook)")


class SendRefused(Exception):
    def __init__(self, code, detail=""):
        super().__init__("%s %s" % (code, detail))
        self.code = code


def canonical_json(value):
    """RFC 8785 (JCS) for the value types a send_request holds: no floats."""
    def check(v):
        if isinstance(v, float):
            raise SendRefused("invalid_request", "float in canonical payload")
        if isinstance(v, dict):
            for k, x in v.items():
                if not isinstance(k, str):
                    raise SendRefused("invalid_request", "non-string key")
                check(x)
        elif isinstance(v, list):
            for x in v:
                check(x)
    check(value)
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_of(text):
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def payload_hash(send):
    return sha256_of(canonical_json({k: v for k, v in send.items() if k not in HASH_EXCLUDED}))


def recipient_set_hash(contact_refs):
    """Assumption (not fixed by the contract): sha256 of the JCS of the sorted contactRef list."""
    return sha256_of(canonical_json(sorted(contact_refs)))


def usable_key(key):
    """At least 32 bytes, the length of the hash (RFC 2104 section 3), and more than blanks, zeros or one repeated byte."""
    return isinstance(key, bytes) and len(key) >= 32 and len(set(key.strip(b"\0 \t\r\n\v\f"))) > 1


def key_check(tenant, version, key):
    """The check value of a key version, written once when the version is made (key_rotation.record_key_check).

    It is an HMAC under the key itself, so it gives away neither key nor address: a key of 32 random bytes cannot be
    found from it by trying, and the text under it holds no address and, with its spaces and line breaks, is never
    one that ``single_address`` accepts, so it is nobody's address hash. Tenant and version are in the text: the
    value of another version or company does not fit.
    """
    return hmac.new(key, ("address-hash key check\n%s\n%s" % (tenant, version)).encode("utf-8"), hashlib.sha256).hexdigest()


def held_keys(store, tenant):
    """{version: key} of the address-hash keys that can be used; the only reader of the table ``hash_keys``.

    A key counts only if it is usable and gives the check value stored for its version. A weak, wrong or changed key,
    or one without a check value, counts as gone: a hash under it matches nobody, and an opted-out address would
    look free.
    """
    return {version: key for version, key in (store.get("hash_keys", tenant) or {}).items()
            if usable_key(key) and store.get("hash_key_checks", (tenant, version)) == key_check(tenant, version, key)}


def address_hash(key, address):
    return "hmac-sha256:" + hmac.new(key, _normalised(address).encode("utf-8"), hashlib.sha256).hexdigest()


def mail_ref(connection, message):
    """Which mail an event is about, the same whatever key is held; ``message`` is the event's id if it names no mail."""
    return sha256_of(canonical_json([connection, message]))


def event_ref(dedup):
    """The id our own records give an event, made from its dedup key."""
    return "eev_" + dedup[len("sha256:"):][:32]


def same_event(one, other):
    """Two deliveries of one event: the same event id and time, and the same mail unless one of them names none.

    The id alone does not say so: it can come back with other content (webhook._content makes these records).
    """
    return (one["dedupKey"], one["occurred"]) == (other["dedupKey"], other["occurred"]) \
        and (one["mail"] == other["mail"] or None in (one["mail"], other["mail"]))


def _normalised(address):
    return address.strip().lower()


def same_address(one, other):
    return isinstance(one, str) and isinstance(other, str) and _normalised(one) == _normalised(other)


def single_address(address):
    """Exactly one syntactically valid address: no display name, list or header text (review M1)."""
    return isinstance(address, str) and ADDRESS.fullmatch(address) is not None


def _secret_ref_ok(ref, tenant, connection, slot):
    m = SECRET_REF.fullmatch(ref) if isinstance(ref, str) else None
    return m is not None and m.groups() == (tenant, connection, slot)


def _void(store, table, tenant, ref, claimed_hash):
    """Void a record only if it covers the payload this request claims (review L2); write it back (L3)."""
    record = store.get(table, (tenant, ref)) if ref else None
    if record is not None and record.get("payloadHash") == claimed_hash:
        store.put(table, (tenant, ref), dict(record, void=True))


def _check_fields(send):
    """Schema checks for values that reach the message (review M1, Info): the gate is the boundary."""
    for field, allowed in ENUMS.items():
        if send.get(field) not in allowed:
            raise SendRefused("invalid_request", field)
    if not isinstance(send.get("fromLocalPart"), str) or not LOCAL_PART.fullmatch(send["fromLocalPart"]):
        raise SendRefused("invalid_request", "fromLocalPart")
    params = send.get("params", [])
    if not isinstance(params, list) or len(params) > 20 or any(
            not isinstance(p, str) or len(p) > 200 or CONTROL.search(p) for p in params):
        raise SendRefused("invalid_request", "params")


def suppressed(store, tenant, address, purpose):
    """EML-005: an active entry whose scope covers the purpose, under any held key, not validly lifted.

    A complaint, unsubscribe or hard bounce that waits for a lost key (webhook._keep_open) counts like an entry, until
    the list decides for it (settled_waits). The waiting ones are read first: one that is applied meanwhile is on the
    list by the time the list is read.
    Lifts are re-validated on every read (suppression.lift_valid), so an invalid lift still suppresses.
    "No" is said only when the keys that were read cover every active entry and the current version: a key change
    between the reads moves entries to a version not read yet (key_rotation.py), so all are read again. An entry
    under a key that is gone could be anyone's: nothing is sent, and the lost version is alerted.
    """
    for _ in range(3):
        current = store.get("hash_key_current", tenant)
        keys = held_keys(store, tenant)
        waiting = [e for (owner, _), e in store.items("events_waiting_for_key") if owner == tenant]
        listed = [e for e in store.rows("suppressions") if e.get("tenantId") == tenant]
        hashes = {(k, address_hash(key, address)) for k, key in keys.items()}
        settled = settled_waits(store, tenant, waiting, listed, hashes)
        rows = [e for e in waiting if e not in settled] + listed
        if active_matches(store, tenant, rows, hashes, purpose):
            return True
        named = {e.get("addressHashKeyId") for e in rows if e.get("state") == "active"} | ({current} if current else set())
        gone = named - set(keys)
        if keys and not gone:
            return False
    _alert_lost_keys(store, tenant, gone)
    raise SendRefused("unavailable", "an address-hash key is not held")


def settled_waits(store, tenant, waiting, listed, hashes):
    """The ``waiting`` rows that say nothing more about the address of ``hashes``, whatever key they stand under.

    An entry of this very address and type decides instead, with its own lift, if it was made
    - after the row's last delivery, about the same mail or event id (an event may name no mail, and then no
      delivery_event may say which one it was), or
    - for exactly what waits: a delivery was cut off after it wrote the entry, and the same event then waited again.
      Then each event in the row has such an entry.
    Anything else leaves the address closed. What an event of the same id did to another address, or was about another
    mail or time, says nothing here. The two are compared here, as only here the address is known.
    """
    entries = [e for e in (listed if waiting else ())
               if e.get("state") == "active" and (e.get("addressHashKeyId"), e.get("addressHash")) in hashes]
    if not entries:
        return []
    entered = {e.get("sourceEventId"): when(e["createdAt"]) for e in entries}
    applied = [(ENTERED_BY.get(e.get("reason")), e.get("sourceEventId"), when(e["createdAt"])) for e in entries]
    applied += [(e["eventType"], mail_ref(e["connectionRef"], e["providerMessageId"]), entered[e["eventId"]])
                for e in store.rows("delivery_events") + store.rows("unmatched_email_events")
                if e.get("tenantId") == tenant and e.get("eventId") in entered]
    written_for = [(ENTERED_BY.get(e.get("reason")), store.get("entered_events", (tenant, e["suppressionId"]))) for e in entries]
    return [w for w in waiting
            if any(w["type"] == etype and about in (w["mail"], event_ref(w["dedupKey"])) and w["seen"] <= at
                   for etype, about, at in applied)
            or all(any(etype == w["type"] and event is not None and same_event(event, waits) for etype, event in written_for)
                   for waits in w["events"])]


def _alert_lost_keys(store, tenant, gone):
    """One alert for each key version, not for each mail: nobody of this tenant can send until it is back (README).

    The row and the mark that it was written are one step of the store, so no failure can leave the mark alone. A
    store that fails here refuses the send all the same, and the next send tries again.
    """
    for version in sorted(gone, key=str):
        store.append_once("audit", {"event": "email.send_refused", "tenantId": tenant, "code": "optout_key_missing",
                                    "addressHashKeyId": version, "alert": True}, "optout_key_alerts", (tenant, version))


def _when(value):
    return datetime.fromisoformat(value)


def marketing_consent(store, tenant, contact, country):
    """The deciding consent record, or None (EML-004, contract 6.1, review M2).

    Latest by recordedAt decides and a revoke wins a tie. After a revoke, only the contact's own
    opt-in (capturedBy contact, captured after the revoke) counts; a tenant-recorded grant does not.
    """
    rows = [c for c in store.rows("consents")
            if (c["tenantId"], c["contactRef"], c["channel"], c["country"], c["purpose"])
            == (tenant, contact, "email", country, "marketing")]
    if not rows:
        return None
    rows.sort(key=lambda c: (_when(c["recordedAt"]), c["status"] != "granted"))
    latest = rows[-1]
    if latest["status"] != "granted":
        return None
    revokes = [c for c in rows if c["status"] != "granted"]
    if revokes:
        revoked_at = _when(revokes[-1]["recordedAt"])
        if not any(c["status"] == "granted" and c.get("capturedBy") == "contact"
                   and _when(c["recordedAt"]) > revoked_at and _when(c["capturedAt"]) > revoked_at
                   for c in rows):
            return None
    return latest


def execute_send(store, provider, send, bound_tenant, bound_user, config):
    """Run one send_request for the authenticated user. Returns {"sent", "skipped"}; raises SendRefused.

    Tenant and user come from the verified session, never from payload text. Cause chains and detail
    text are dropped, so provider or store text (which may hold an address) never reaches logs (L7).
    """
    try:
        return _execute(store, provider, send, bound_tenant, bound_user, config)
    except SendRefused as exc:
        code = exc.code
    except (KeyError, TypeError, AttributeError, ValueError):
        code = "invalid_request"
    except Exception:  # store outage or unknown state: refuse, never send
        code = "unavailable"
    raise SendRefused(code) from None


def _execute(store, provider, send, bound_tenant, bound_user, config):
    if send.get("kind") != "send_request" or send.get("riskClass") != "R3":
        raise SendRefused("invalid_request", "not an R3 send_request")
    tenant = send.get("tenantId")
    if not bound_tenant or tenant != bound_tenant:
        raise SendRefused("EML-014", "tenant differs from the verified binding")
    if not bound_user or send.get("sentBy") != bound_user:
        raise SendRefused("permission_denied", "caller is not sentBy")
    for field in REF_FIELDS:
        if field in send and not isinstance(send[field], str):
            raise SendRefused("invalid_request", field)
    _check_fields(send)
    key = (tenant, send["idempotencyKey"])
    prior = store.get("sends", key)
    if prior is not None and prior["payloadHash"] != send["payloadHash"]:
        raise SendRefused("invalid_request", "idempotency key reused with another payload")
    if prior is not None and prior["state"] == "done":
        return prior["result"]

    cap = store.get("capabilities", (tenant, send["connectionRef"]))
    if cap is None or cap.get("tenantId") != tenant:
        raise SendRefused("EML-014", "connection not in tenant")
    if (not _secret_ref_ok(cap["apiKeyRef"], tenant, send["connectionRef"], "api_key")
            or not _secret_ref_ok(cap["webhookSecretRef"], tenant, send["connectionRef"], "webhook")):
        raise SendRefused("EML-014", "secret refs")
    if cap["environment"] != provider.environment or (cap["siteClass"] == "production" and cap["environment"] != "live"):
        raise SendRefused("EML-012", "environment mismatch")
    if (cap["environment"] == "sandbox") != (send.get("sandbox") is True):
        raise SendRefused("EML-012", "sandbox flag differs from connection")
    if cap["environment"] != "sandbox":  # no live until a send job de-duplicates campaigns and paces batches
        raise SendRefused("EML-016", "live is not supported in this version")

    _verified_sender(store, send)

    if "replyToRef" in send:  # nothing holds a tenant's verified reply-to addresses yet, so no ref can be looked up
        raise SendRefused("EML-014", "replyToRef")

    # Fail closed until the EML-010 per-recipient tracking-consent gate is built.
    if send["tracking"].get("opens") or send["tracking"].get("clicks"):
        raise SendRefused("EML-010", "tracking not available in this slice")

    claimed = send["payloadHash"]
    if payload_hash(send) != claimed:
        _void(store, "confirmations", tenant, send.get("confirmationId"), claimed)
        _void(store, "approvals", tenant, send.get("approvalId"), claimed)
        raise SendRefused("stale_approval_state", "payloadHash mismatch")

    user = store.get("users", (tenant, send["sentBy"]))
    confirmation = store.get("confirmations", (tenant, send["confirmationId"]))
    if (user is None or not user.get("human") or confirmation is None or confirmation.get("void")
            or confirmation["user"] != send["sentBy"] or confirmation["payloadHash"] != claimed):
        raise SendRefused("permission_denied", "confirmation")

    if not send["sentBy"].startswith("usr_") or (send["origin"] == "agent_draft"
                                                 and not send.get("draftedBy", "").startswith("agt_")):
        raise SendRefused("permission_denied", "sender or drafter id")
    purpose = send["purpose"]
    template = store.get("templates", (tenant, send["templateId"], send["templateVersion"], send["language"]))
    if (template is None or template["hash"] != send["templateHash"]
            or template_hash(template["source"]) != template["hash"]):  # render exactly the pinned revision
        _void(store, "confirmations", tenant, send["confirmationId"], claimed)
        _void(store, "approvals", tenant, send.get("approvalId"), claimed)
        raise SendRefused("EML-017")
    if template["category"] != purpose:
        raise SendRefused("EML-018", "template category")

    if purpose == "transactional":
        if send["mode"] != "single":
            raise SendRefused("invalid_request", "transactional is single only")
        ref = send["documentRef"]
        doc = store.get("documents", (tenant, ref["id"]))
        if (doc is None or doc["noticeType"] != ref["noticeType"] or template.get("noticeType") != ref["noticeType"]
                or doc["party"] != send["contactRef"]):
            raise SendRefused("EML-018", "documentRef")
        recipients = [send["contactRef"]]
    else:
        if send["origin"] != "human" or not send.get("approvalId"):
            raise SendRefused("permission_denied", "marketing needs a human sender and an approval")
        headers = send.get("headers") or {}
        if (headers.get("listUnsubscribePost") != "List-Unsubscribe=One-Click"
                or headers.get("dkimSignsUnsubscribeHeaders") is not True or send.get("bodyUnsubscribeLink") is not True):
            raise SendRefused("EML-006")
        approval = _valid_approval(store, tenant, send)
        if approval is None:
            _void(store, "approvals", tenant, send["approvalId"], claimed)
            raise SendRefused("permission_denied", "approval")
        if send["mode"] == "single":
            recipients = [send["contactRef"]]
        else:
            batch = send["batch"]
            recipients = store.get("segments", (tenant, batch["segmentRef"]))
            if recipients is None:
                raise SendRefused("EML-014", "segment")
            if len(set(recipients)) != len(recipients):
                raise SendRefused("invalid_request", "duplicate recipient in segment")
            if (len(recipients) != batch["recipientCount"] or len(recipients) != approval["recipientCount"]
                    or recipient_set_hash(recipients) != batch["recipientSetHash"]
                    or batch["recipientSetHash"] != approval["recipientSetHash"]):
                _void(store, "approvals", tenant, send["approvalId"], claimed)
                raise SendRefused("stale_approval_state", "recipient set changed")

    # EML-009 before any claim: the rendered content (only the unsubscribe token differs per recipient)
    link_hosts = _link_hosts(store, tenant, config)
    _rendered(send, template, link_hosts, "https://%s/u/%s" % (config["unsubscribe_host"], "0" * 32))

    allowlist = None
    if cap["environment"] == "sandbox":
        allowlist = store.get("allowlists", (tenant, send["testAllowlistRef"]))
        if allowlist is None:
            raise SendRefused("EML-014", "test allowlist")

    # Atomic claim of the idempotency key (review M3): a second execution in flight is refused.
    record = {"payloadHash": claimed, "state": "in_progress", "sent": list(prior["sent"]) if prior else []}
    if not store.claim("sends", key, record, lambda r: r["state"] == "failed" and r["payloadHash"] == claimed):
        raise SendRefused("request_in_progress")
    try:
        result = _send_all(store, provider, send, cap, recipients, allowlist, record, config, (template, link_hosts))
    except BaseException:
        try:
            store.put("sends", key, dict(record, state="failed"))
        except Exception:
            pass  # the claim stays in_progress and later runs are refused (fail closed); lease is a later slice
        raise
    store.put("sends", key, dict(record, state="done", result=result))
    return result


def _verified_sender(store, send):
    domain = store.get("domains", (send["tenantId"], send["senderDomainRef"]))
    if domain is None or domain.get("state") != "verified" or domain.get("domain") != send["fromDomain"]:
        raise SendRefused("EML-003")


def _link_hosts(store, tenant, config):
    """Hosts a link may point at: the tenant's allowlist, the deployment's, and the unsubscribe host."""
    hosts = set(store.get("link_allowlists", tenant) or ()) | set(config.get("platform_link_hosts", ()))
    return {h.casefold() for h in hosts | {config["unsubscribe_host"]}}


def _rendered(send, template, link_hosts, unsubscribe_url):
    """Render and filter the full message; raises SendRefused with the code only (no content in it)."""
    try:
        content = render(template["source"], list(send.get("params", [])), send["purpose"], unsubscribe_url)
        fields = dict(content, **{"from": "%s@%s" % (send["fromLocalPart"], send["fromDomain"])})
        if send["purpose"] == "marketing":
            fields["list-unsubscribe"] = "<%s>" % unsubscribe_url
        outbound_filter(fields, send["tenantId"], link_hosts)
    except ContentRefused as exc:
        raise SendRefused(exc.code) from None
    return content


def _valid_approval(store, tenant, send):
    approval = store.get("approvals", (tenant, send["approvalId"]))
    approver = store.get("users", (tenant, approval["user"])) if approval else None
    if (approval is None or approver is None or not approver.get("human") or approval.get("void")
            or approval["user"] == send["sentBy"] or not approval.get("stepUp")
            or approval["payloadHash"] != send["payloadHash"]):
        return None
    return approval


def _send_all(store, provider, send, cap, recipients, allowlist, record, config, content_inputs):
    """Check each recipient just before its own send (review L5) and claim it before the provider call.

    At most once per recipient: a provider call that ends other than in a clear refusal (crash, timeout)
    keeps the recipient's claim, so a retry never resends it; it is counted as outcome_unknown.
    A cap reached (EML-007) stops the run, single or batch: a retry after the window mails only the rest.
    """
    tenant, purpose, single = send["tenantId"], send["purpose"], send["mode"] == "single"
    connector = cap["connectorId"]
    skipped = {}
    for contact_ref in recipients:
        if contact_ref in record["sent"]:
            continue
        contact = store.get("contacts", (tenant, contact_ref))  # read once: the address checked is the one mailed
        code = _recipient_check(store, tenant, send, contact_ref, contact, allowlist)
        if code is None and purpose == "marketing" and _valid_approval(store, tenant, send) is None:
            raise SendRefused("permission_denied", "approval voided during the batch")
        if code is None:
            _verified_sender(store, send)  # again for each recipient: a domain can be lost during the batch
        claim_key = (tenant, send["idempotencyKey"], contact_ref)
        claim = _claim_record(store, send, contact_ref, contact["address"]) if code is None else None
        if code is None:  # limits read again for each recipient, so a lowered cap applies at once
            limits = send_limits(store, send, _now(config))
            claim["countedIn"] = [list(scope) for scope in refundable(limits)]  # lost counts are rebuilt from the claims
            code = CLAIM_CODES.get(store.claim_counted(claim_key, claim, limits, lambda: _stamped(claim, config)),
                                   "unavailable")
        if code and (single or code in ("EML-007", "unavailable")):
            raise SendRefused(code)
        if code:
            skipped[code] = skipped.get(code, 0) + 1
            continue
        # 128 random bits in hex (no "_" a filter could read as an id), stored hashed only, bound to the recipient
        token = secrets.token_hex(16) if purpose == "marketing" else None
        url = "https://%s/u/%s" % (config["unsubscribe_host"], token) if token else None
        try:
            content = _rendered(send, content_inputs[0], content_inputs[1], url)
        except SendRefused:
            store.release_counted(claim_key, refundable(limits))  # no provider call: certainly not sent
            raise
        message = {"environment": cap["environment"], "tenantId": tenant, "connectionRef": send["connectionRef"],
                   "to": contact["address"],
                   "from": "%s@%s" % (send["fromLocalPart"], send["fromDomain"]),
                   "templateId": send["templateId"], "templateVersion": send["templateVersion"],
                   "language": send["language"], "subject": content["subject"], "body": content["body"]}
        if token:
            store.put("unsubscribe_tokens", sha256_of(token), dict(
                {k: claim[k] for k in ("sendRef", "country", "addressHash", "addressHashKeyId")},
                tokenHash=sha256_of(token), tenantId=tenant, connectorId=connector,
                connectionRef=send["connectionRef"], idempotencyKey=send["idempotencyKey"], contactRef=contact_ref,
                purpose=purpose))
            message["headers"] = {"List-Unsubscribe": "<%s>" % url, "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}
        try:
            provider_message_id = provider.send(message)
        except ProviderRefused:
            store.release_counted(claim_key, refundable(limits))  # certainly not sent: a retry may send it
            raise SendRefused("EML-008")
        except Exception:
            raise SendRefused("EML-008")
        _record_message(store, send, claim, provider_message_id)
        try:  # bind the claim to its message; if this fails, the message-id record above still wins
            store.put("recipient_claims", claim_key, dict(claim, providerMessageId=message_key(provider_message_id)))
        except Exception:
            pass
        record["sent"].append(contact_ref)
        store.put("sends", (tenant, send["idempotencyKey"]), dict(record))
    return {"sent": list(record["sent"]), "skipped": skipped}


def message_key(provider_message_id):
    """A provider message id without one enclosing pair of angle brackets (Mailgun webhooks carry none)."""
    pid = provider_message_id
    if isinstance(pid, str) and len(pid) > 2 and pid[0] == "<" and pid[-1] == ">":
        return pid[1:-1]
    return pid


def current_key(store, tenant):
    """The tenant's current address-hash key, named explicitly (a store need not keep key order, review L7)."""
    key_id = store.get("hash_key_current", tenant)
    key = held_keys(store, tenant).get(key_id)
    if not isinstance(key_id, str) or key is None:
        raise SendRefused("unavailable", "no current address-hash key")
    return key_id, key


def _now(config):
    now = (config.get("clock") or (lambda: datetime.now(timezone.utc)))()
    if not isinstance(now, datetime) or now.utcoffset() is None:  # a naive time means another moment on each host
        raise SendRefused("unavailable", "clock")
    return now


def _stamped(claim, config):
    """The clock for ``claim_counted``: the reading the counts use is also written as the claim's time."""
    now = _now(config)
    claim["claimedAt"] = now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return now.timestamp()


def _claim_record(store, send, contact_ref, address):
    """The recipient claim, written before the provider call: what the send record will hold, never the address.

    If the send record then fails to write, a bounce, complaint or unsubscribe for the message is still
    tied to this claim by the recipient's address hash (webhook._open_claims), never dropped.
    """
    key_id, key = current_key(store, send["tenantId"])
    return {"state": "claimed", "claimedAt": None,  # written by claim_counted's clock (_stamped)
            "connectionRef": send["connectionRef"],
            "sendRef": "snd_" + send["idempotencyKey"],
            "contactRef": contact_ref, "purpose": send["purpose"], "country": send["country"],
            "addressHash": address_hash(key, address), "addressHashKeyId": key_id, "providerMessageId": None}


def _record_message(store, send, claim, provider_message_id):
    """Seshna's own send record per recipient, so a webhook never takes the recipient from its body.

    Keyed (tenant, connection, provider message id); copies the claim, so the address is held only as the
    same keyed hash under the tenant's explicit current key. A store failure here is after the send: the claim stays
    (no resend), the receiver answers 503 for an unknown message id within its grace window, and after it
    matches a suppressing event to the claim (``_claim_record``).
    """
    tenant = send["tenantId"]
    if not isinstance(provider_message_id, str) or not PROVIDER_ID.fullmatch(provider_message_id):
        raise SendRefused("unavailable", "provider returned no usable message id")
    store.put("provider_messages", (tenant, send["connectionRef"], message_key(provider_message_id)),
              {k: claim[k] for k in ("sendRef", "contactRef", "purpose", "country", "addressHash", "addressHashKeyId",
                                     "claimedAt")})


def _recipient_check(store, tenant, send, contact_ref, contact, allowlist):
    """Checked at execution for each recipient; returns a refusal code or None."""
    if contact is None:
        return "EML-014"
    if not single_address(contact.get("address")):
        return "invalid_request"
    if allowlist is not None and contact_ref not in allowlist:
        return "EML-012"
    if suppressed(store, tenant, contact["address"], send["purpose"]):
        return "EML-005"
    if send["purpose"] == "marketing":
        if contact.get("country") not in MARKETING_COUNTRIES:  # whatever consent is on record
            return "EML-004"
        if contact.get("country") != send["country"]:  # consent country from the contact (review L6)
            return "EML-004"
        consent = marketing_consent(store, tenant, contact_ref, send["country"])
        if consent is None or (send["mode"] == "single" and consent["id"] != send.get("consentRef")):
            return "EML-004"
    return None
