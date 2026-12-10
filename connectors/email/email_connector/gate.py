"""Send gate of the email connector (DSC-026 first slice, contracts/connector-email.md).

``execute_send`` runs the runtime checks of the schema's ``x-validator-rules`` that
apply at send execution, then hands each allowed recipient to the provider.
Any check that cannot run (store down, unknown ref, unexpected error) refuses
the send: fail closed. Content rendering, the output filter, webhooks and
connect are later slices (connectors/email/README.md).
"""

import hashlib
import hmac
import json
import secrets
from datetime import datetime

from .memory_store import StoreUnavailable

HASH_EXCLUDED = ("payloadHash", "confirmationId", "approvalId", "sentBy")
REF_FIELDS = ("connectionRef", "senderDomainRef", "replyToRef", "contactRef", "consentRef",
              "templateId", "trackingPolicyRef", "testAllowlistRef")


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


def address_hash(key, address):
    normalised = address.strip().lower()
    return "hmac-sha256:" + hmac.new(key, normalised.encode("utf-8"), hashlib.sha256).hexdigest()


def _secret_tenant(ref):
    parts = ref.split("/")  # secret://tenant/<t>/email/<conn>/<slot>
    return parts[3] if len(parts) == 7 else None


def _void(store, table, tenant, ref):
    if ref:
        record = store.get(table, (tenant, ref))
        if record is not None:
            record["void"] = True


def suppressed(store, tenant, address, purpose):
    """EML-005: an active entry whose scope covers the purpose, under any held key.

    Lifts are not validated in this slice, so none is honoured: an active entry always suppresses.
    """
    keys = store.get("hash_keys", tenant) or {}
    if not keys:
        raise SendRefused("unavailable", "no address-hash key for tenant")
    hashes = {(key_id, address_hash(key, address)) for key_id, key in keys.items()}
    entries = [e for e in store.rows("suppressions") if e["tenantId"] == tenant]
    for e in entries:
        if (e["state"] == "active"
                and (e["addressHashKeyId"], e["addressHash"]) in hashes
                and (e["scope"] == "all" or e["scope"] == purpose)):
            return True
    return False


def latest_marketing_consent(store, tenant, contact, country):
    rows = [c for c in store.rows("consents")
            if (c["tenantId"], c["contactRef"], c["channel"], c["country"], c["purpose"])
            == (tenant, contact, "email", country, "marketing")]
    return max(rows, key=lambda c: datetime.fromisoformat(c["recordedAt"])) if rows else None


def execute_send(store, provider, send, bound_tenant, config):
    """Run one send_request. Returns {"sent": [...], "skipped": {code: count}}; raises SendRefused."""
    try:
        return _execute(store, provider, send, bound_tenant, config)
    except SendRefused:
        raise
    except (KeyError, TypeError, AttributeError) as exc:
        raise SendRefused("invalid_request", type(exc).__name__) from exc
    except StoreUnavailable as exc:
        raise SendRefused("unavailable", str(exc)) from exc
    except Exception as exc:  # unknown state: refuse, never send
        raise SendRefused("unavailable", type(exc).__name__) from exc


def _execute(store, provider, send, bound_tenant, config):
    if send.get("kind") != "send_request" or send.get("riskClass") != "R3":
        raise SendRefused("invalid_request", "not an R3 send_request")
    tenant = send.get("tenantId")
    # tenantId comes from the verified binding, never from payload text.
    if not bound_tenant or tenant != bound_tenant:
        raise SendRefused("EML-014", "tenant differs from the verified binding")
    for field in REF_FIELDS:
        if field in send and not isinstance(send[field], str):
            raise SendRefused("invalid_request", field)
    prior = store.get("sends", (tenant, send["idempotencyKey"]))
    if prior is not None and prior["payloadHash"] != send["payloadHash"]:
        raise SendRefused("invalid_request", "idempotency key reused with another payload")
    if prior is not None and prior["done"]:
        return prior["result"]
    record = prior or {"payloadHash": send["payloadHash"], "done": False, "sent": []}

    cap = store.get("capabilities", (tenant, send["connectionRef"]))
    if cap is None or cap.get("tenantId") != tenant:
        raise SendRefused("EML-014", "connection not in tenant")
    if (_secret_tenant(cap["apiKeyRef"]) != tenant or _secret_tenant(cap["webhookSecretRef"]) != tenant
            or cap["apiKeyRef"] == cap["webhookSecretRef"]):
        raise SendRefused("EML-014", "secret refs")
    if cap["environment"] != provider.environment or (cap["siteClass"] == "production" and cap["environment"] != "live"):
        raise SendRefused("EML-012", "environment mismatch")
    if (cap["environment"] == "sandbox") != (send.get("sandbox") is True):
        raise SendRefused("EML-012", "sandbox flag differs from connection")

    domain = store.get("domains", (tenant, send["senderDomainRef"]))
    if domain is None or domain.get("state") != "verified" or domain.get("domain") != send["fromDomain"]:
        raise SendRefused("EML-003")

    # Fail closed until the EML-010 per-recipient tracking-consent gate is built.
    if send["tracking"].get("opens") or send["tracking"].get("clicks"):
        raise SendRefused("EML-010", "tracking not available in this slice")

    if payload_hash(send) != send["payloadHash"]:
        _void(store, "confirmations", tenant, send.get("confirmationId"))
        _void(store, "approvals", tenant, send.get("approvalId"))
        raise SendRefused("stale_approval_state", "payloadHash mismatch")

    user = store.get("users", (tenant, send["sentBy"]))
    confirmation = store.get("confirmations", (tenant, send["confirmationId"]))
    if (user is None or not user.get("human") or confirmation is None or confirmation.get("void")
            or confirmation["user"] != send["sentBy"] or confirmation["payloadHash"] != send["payloadHash"]):
        raise SendRefused("permission_denied", "confirmation")

    if not send["sentBy"].startswith("usr_") or (send["origin"] == "agent_draft"
                                                 and not send.get("draftedBy", "").startswith("agt_")):
        raise SendRefused("permission_denied", "sender or drafter id")
    purpose = send["purpose"]
    template = store.get("templates", (tenant, send["templateId"], send["templateVersion"], send["language"]))
    if template is None or template["hash"] != send["templateHash"]:
        _void(store, "confirmations", tenant, send["confirmationId"])
        _void(store, "approvals", tenant, send.get("approvalId"))
        raise SendRefused("EML-017")
    if template["category"] != purpose:
        raise SendRefused("EML-018", "template category")

    if purpose == "transactional":
        if send.get("mode") != "single":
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
        approval = store.get("approvals", (tenant, send["approvalId"]))
        approver = store.get("users", (tenant, approval["user"])) if approval else None
        if (approval is None or approver is None or not approver.get("human") or approval.get("void") or approval["user"] == send["sentBy"]
                or not approval.get("stepUp") or approval["payloadHash"] != send["payloadHash"]):
            _void(store, "approvals", tenant, send.get("approvalId"))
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
                _void(store, "approvals", tenant, send["approvalId"])
                raise SendRefused("stale_approval_state", "recipient set changed")

    allowlist = None
    if cap["environment"] == "sandbox":
        allowlist = store.get("allowlists", (tenant, send["testAllowlistRef"]))
        if allowlist is None:
            raise SendRefused("EML-014", "test allowlist")

    single = send["mode"] == "single"
    skipped, outgoing = {}, []
    for contact_ref in recipients:
        code = _recipient_check(store, tenant, send, contact_ref, allowlist)
        if code and single:
            raise SendRefused(code)
        if code:
            skipped[code] = skipped.get(code, 0) + 1
            continue
        outgoing.append(contact_ref)

    store.put("sends", (tenant, send["idempotencyKey"]), record)
    for contact_ref in outgoing:
        if contact_ref in record["sent"]:  # a retry after a partial provider failure
            continue
        message = {"environment": cap["environment"], "tenantId": tenant, "connectionRef": send["connectionRef"],
                   "to": store.get("contacts", (tenant, contact_ref))["address"],
                   "from": "%s@%s" % (send["fromLocalPart"], send["fromDomain"]),
                   "templateId": send["templateId"], "templateVersion": send["templateVersion"],
                   "language": send["language"], "params": list(send.get("params", []))}
        if purpose == "marketing":
            token = secrets.token_urlsafe(16)  # 128 random bits, stored hashed only
            store.append("unsubscribe_token_hashes", sha256_of(token))
            message["headers"] = {
                "List-Unsubscribe": "<https://%s/u/%s>" % (config["unsubscribe_host"], token),
                "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}
        try:
            provider.send(message)
        except Exception as exc:
            raise SendRefused("EML-008", type(exc).__name__) from exc
        record["sent"].append(contact_ref)
        store.put("sends", (tenant, send["idempotencyKey"]), record)

    record["result"] = {"sent": list(record["sent"]), "skipped": skipped}
    record["done"] = True
    store.put("sends", (tenant, send["idempotencyKey"]), record)
    return record["result"]


def _recipient_check(store, tenant, send, contact_ref, allowlist):
    """Checked at execution for each recipient; returns a refusal code or None."""
    contact = store.get("contacts", (tenant, contact_ref))
    if contact is None:
        return "EML-014"
    if allowlist is not None and contact_ref not in allowlist:
        return "EML-012"
    if suppressed(store, tenant, contact["address"], send["purpose"]):
        return "EML-005"
    if send["purpose"] == "marketing":
        latest = latest_marketing_consent(store, tenant, contact_ref, send["country"])
        if latest is None or latest["status"] != "granted":
            return "EML-004"
        if send["mode"] == "single" and latest["id"] != send.get("consentRef"):
            return "EML-004"
    return None
