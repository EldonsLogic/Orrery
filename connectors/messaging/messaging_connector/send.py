"""Send gate (contract sections 3, 5, 6, 7 and 12; validator rules 7 to 12, 20 to 23, 38 to 40, 43, 44, 46, 48).

``execute_send`` runs every runtime check at execution, then hands the send to the provider through the send worker.
Any check that cannot run refuses the send (fail closed); refusals carry a code only. The caller is the authenticated
user passed in by the platform, never read from the payload.
"""
import re
import unicodedata

from .contract import Refused, instant, iso, manifest_hash, payload_hash, require_schema
from .consent import head_of, key_of, standing_revoke
from .durable import StoreUnavailable
from .sandbox_provider import ProviderRefused

ENGINE = re.compile(r"frappe|erp[\W_]*next", re.I)
# any host-like token (label.label with a letter TLD), IP address, scheme, or defanged dot counts as a link
LINK = re.compile(r"([a-z][a-z0-9+.-]*://|\bwww\.|\bhxxps?\b|\[\.\]|\(\.\)|"
                  r"\b[a-z0-9-]{1,63}(\.[a-z0-9-]{1,63})*\.[a-z]{2,63}\b|\b[0-9]{1,3}(\.[0-9]{1,3}){3}\b)", re.I)
INVISIBLE = re.compile("[\u00ad\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]")
SECRET = re.compile(r"(secret://|-----BEGIN|AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9_-]{16,}|xox[abprs]-|gh[pousr]_[A-Za-z0-9]{20,}"
                    r"|EAA[A-Za-z0-9]{20,}|bearer\s+[A-Za-z0-9._~+/-]{20,})", re.I)
DEFAULT_DAILY_CAP = 1000  # placeholder (Q-156)


def execute_send(conn, send, caller, envelope=None, job=None):
    """Execute one send_request. ``caller`` is the authenticated (tenantId, userId); ``envelope`` the Tool API section 8
    envelope ({user_id, agent_id, approval_id, tainted}); ``job`` the platform job that created the send, if any."""
    try:
        return _execute(conn, send, caller, envelope or {}, job)
    except Refused:
        raise
    except StoreUnavailable:
        raise Refused("store_unavailable")
    except Exception:
        raise Refused("internal_error")


def _structural_code(send):
    """Catalog codes for the structural refusals the schema also enforces (contract EXPECTED table)."""
    if not isinstance(send, dict):
        return None
    if send.get("mode") == "session_reply" and send.get("channel") == "sms":
        return "MSG-003"
    if send.get("mode") == "template" and "consentRef" not in send:
        return "MSG-005"
    if send.get("sandbox") is True and "testAllowlistRef" not in send:
        return "MSG-012"
    return None


def outbound_refusal(texts):
    """MSG-009: engine names, links and secret patterns never leave in a message (ADR-0016; section 9)."""
    for t in texts:
        form = INVISIBLE.sub("", unicodedata.normalize("NFKC", t))
        form = "".join(ch for ch in form if unicodedata.category(ch) != "Cf")
        if ENGINE.search(form) or LINK.search(form) or SECRET.search(form):
            return "MSG-009"
    return None


def consent_refusal(conn, send):
    """MSG-005 / MSG-006: the latest record by recordedAt for the send's key is its consentRef, granted (rule 12)."""
    key = (send["tenantId"], send["contactRef"], send["channel"], send["country"], send["template"]["category"])
    same = conn.ledger.of_key(key)
    if not same:
        return "MSG-005"
    head = head_of(same)
    if head["state"] == "revoked":
        return "MSG-006"
    if standing_revoke(same) is not None:
        return "MSG-006"
    return None if head["consentId"] == send["consentRef"] else "MSG-005"


def reply_blocked(conn, send):
    """rule 9: a standing contact or provider revoke of the utility purpose on that channel, in any country."""
    for r in conn.ledger.records:
        k = key_of(r)
        if k[:3] == (send["tenantId"], send["contactRef"], send["channel"]) and k[4] == "utility":
            if standing_revoke(conn.ledger.of_key(k)) is not None:
                return "MSG-006"
    return None


def must_be_tainted(conn, send):
    """rule 22: any conversation of the contact on that channel account holding inbound content taints the send."""
    reg = conn.registry
    threads = {c["conversationId"] for (t, _), c in reg.conversations.items()
               if t == send["tenantId"] and c["channelAccountRef"] == send["channelAccountRef"]
               and c["contactRef"] == send["contactRef"]}
    return any(t == send["tenantId"] and m["conversationId"] in threads for (t, _), m in reg.inbound.items())


def auto_reply_refusal(conn, send, now, replied):
    """rule 38 checks, for the day an AP-MSG row and a floor ADR allow auto-reply; unreachable in 0.1.0 because the
    riskClass null refusal comes first. ``replied`` holds (conversationId, windowOpenUntil) already answered."""
    reg, t = conn.registry, send["tenantId"]
    policy = reg.tenant_ref(reg.policies, t, send["autoReplyPolicyRef"])
    text = reg.tenant_ref(reg.approved_texts, t, send["approvedTextId"])
    inbound = reg.tenant_ref(reg.inbound, t, send["inboundMessageId"])
    conv = reg.tenant_ref(reg.conversations, t, send["conversationId"])
    if inbound["conversationId"] != send["conversationId"]:
        return "not the triggering message"
    if policy["channelAccountRef"] != send["channelAccountRef"] or text["policyRef"] != send["autoReplyPolicyRef"]:
        return "policy is not the account's"
    if text["intent"] != send["classifiedIntent"]:
        return "approved text is not for the intent"
    if inbound["content"]["flags"]:
        return "inbound has flags"
    if send["confidenceThreshold"] != policy["confidenceThreshold"] or send["confidence"] < policy["confidenceThreshold"]:
        return "threshold is not the policy's"
    if conv["windowOpenUntil"] is None or now >= instant(conv["windowOpenUntil"]):
        return "MSG-003"
    if (send["conversationId"], conv["windowOpenUntil"]) in replied:
        return "one per window"
    return None


def _execute(conn, send, caller, envelope, job):
    reg, now = conn.registry, conn.now()
    code = _structural_code(send)
    if code:
        raise Refused(code)
    require_schema(send)
    if send["riskClass"] is None:
        raise Refused("no_policy_row")                      # rule 23: auto_reply stays off
    tenant = send["tenantId"]
    if not isinstance(caller, tuple) or caller[0] != tenant:
        raise Refused("MSG-014")
    cap = reg.capability_for(tenant, send["channelAccountRef"])
    if send["channel"] != cap["channel"] or send["sandbox"] != cap["sandbox"]:
        raise Refused("MSG-015")                            # rule 8
    reg.check_capability(cap)                               # production hold, retention, binding (rules 10, 26)
    contact = reg.tenant_ref(reg.contacts, tenant, send["contactRef"])
    if not contact["verified"] or send["channel"] not in contact["handles"]:
        raise Refused("unknown_contact")                    # rule 48
    if (send["channelAccountRef"], contact["handles"][send["channel"]]) in reg.staff:
        raise Refused("MSG-010")
    if (send["mode"] == "template" and contact["numberCountry"] is not None
            and send["country"] != contact["numberCountry"]):
        raise Refused("MSG-005")                            # consent is keyed by the contact's verified country
    if cap["sandbox"]:
        allow = reg.tenant_ref(reg.allowlists, tenant, send["testAllowlistRef"])
        if send["contactRef"] not in allow:
            raise Refused("MSG-012")                        # rule 46
    conv = None
    if "conversationId" in send:
        conv = reg.tenant_ref(reg.conversations, tenant, send["conversationId"])
        if any(send[k] != conv[k] for k in ("contactRef", "channel", "channelAccountRef")):
            raise Refused("MSG-015")
    if must_be_tainted(conn, send) or envelope.get("tainted") is True:
        if send["tainted"] is not True:
            raise Refused("taint_mismatch")                 # rule 22
    computed = payload_hash(send)
    if computed != send["payloadHash"]:
        conn.void(tenant, send.get("confirmationId"), send.get("approvalId"))
        raise Refused("payload_mismatch")                   # rule 20
    _check_origin(conn, send, caller, envelope, computed)
    if send["mode"] == "session_reply":
        if conv["windowOpenUntil"] is None or now >= instant(conv["windowOpenUntil"]):
            raise Refused("MSG-003")                        # rule 11
        if conv["state"] == "blocked" or reply_blocked(conn, send):
            raise Refused("MSG-006")                        # rule 9
    else:
        tpl = reg.tenant_ref(reg.templates, tenant, send["template"]["templateId"])
        if (send["template"]["language"], send["template"]["category"]) not in tpl:
            raise Refused("MSG-004")
        _consent_ref_tenant(conn, send)
        why = consent_refusal(conn, send)
        if why:
            raise Refused(why)
    _check_batch_and_approval(conn, send, job, computed)
    texts = [send["text"]] if "text" in send else list(send.get("template", {}).get("params", []))
    if outbound_refusal(texts):
        raise Refused("MSG-009")
    return _dispatch(conn, send, cap, computed, now)


def _consent_ref_tenant(conn, send):
    for r in conn.ledger.records:
        if r["consentId"] == send["consentRef"] and r["tenantId"] != send["tenantId"]:
            raise Refused("MSG-014")


def _check_origin(conn, send, caller, envelope, computed):
    reg, tenant = conn.registry, send["tenantId"]
    if caller[1] != send["sentBy"]:
        raise Refused("caller_not_sender")
    user = reg.tenant_ref(reg.users, tenant, send["sentBy"])
    if not user.get("human"):
        raise Refused("sender_not_human")                   # rule 21
    cnf = reg.tenant_ref(reg.confirmations, tenant, send["confirmationId"])
    if cnf.get("void") or cnf["userId"] != send["sentBy"] or cnf["payloadHash"] != computed:
        raise Refused("confirmation_mismatch")
    if envelope:
        if envelope.get("user_id") != send["sentBy"] or envelope.get("approval_id") != send.get("approvalId"):
            raise Refused("envelope_mismatch")
        if envelope.get("agent_id") != send.get("draftedBy"):
            raise Refused("envelope_mismatch")
    elif send["origin"] == "agent_draft":
        raise Refused("envelope_mismatch")                  # an agent draft always runs under a Tool API envelope


def _check_batch_and_approval(conn, send, job, computed):
    reg, tenant = conn.registry, send["tenantId"]
    batch_job = job is not None and job.get("kind") in ("campaign", "batch")
    if batch_job:
        b = send.get("batch")
        if b is None:
            raise Refused("batch_missing")                  # rule 39
        if (b["batchId"], b["manifestHash"]) != (job["batchId"], job["approvedManifestHash"]):
            raise Refused("batch_mismatch")
        if computed not in job["payloadHashes"] or manifest_hash(job["payloadHashes"]) != b["manifestHash"]:
            raise Refused("batch_mismatch")                 # rule 40
        if b["size"] != len(job["payloadHashes"]):
            raise Refused("batch_mismatch")
    elif "batch" in send:
        raise Refused("batch_not_from_job")
    needs_approval = batch_job or (send["mode"] == "template" and send["template"]["category"] == "marketing")
    if send.get("approvalId") is None:
        if needs_approval:
            raise Refused("approval_missing")
        return
    apr = reg.tenant_ref(reg.approvals, tenant, send["approvalId"])
    bound = send["batch"]["manifestHash"] if "batch" in send else computed
    approver = reg.users.get((tenant, apr["approverId"]), {})
    if apr.get("void") or apr["boundHash"] != bound or not approver.get("human"):
        raise Refused("approval_mismatch")
    if needs_approval and not apr.get("stepUp"):
        raise Refused("step_up_missing")                    # interim R3 rule (section 3, Q-720)


def _dispatch(conn, send, cap, computed, now):
    tenant, key = send["tenantId"], (send["tenantId"], send["idempotencyKey"])
    prior = conn.idempotency.get(key)
    if prior is not None:
        if prior["payloadHash"] != computed:
            raise Refused("idempotency_conflict")
        if prior["state"] != "done":
            raise Refused("request_in_progress")
        return dict(prior["result"])
    day = iso(now)[:10]
    used = conn.sent_today.get((tenant, day), 0)
    if used >= conn.registry.daily_cap.get(tenant, DEFAULT_DAILY_CAP):
        raise Refused("MSG-007")
    token = conn.send_worker.token_for_send(cap, now, conn.registry)   # rule 44, MSG-016
    conn.idempotency[key] = {"payloadHash": computed, "state": "in_progress"}
    message = {"to": send["contactRef"], "channelAccountRef": send["channelAccountRef"], "mode": send["mode"],
               "text": send.get("text"), "template": send.get("template"), "environment": "sandbox"}
    try:
        pmid = conn.provider.send(token, message)
    except ProviderRefused:
        del conn.idempotency[key]
        raise Refused("MSG-008")
    except Exception:
        conn.idempotency[key]["state"] = "outcome_unknown"
        raise
    conn.sent_today[(tenant, day)] = used + 1
    message_id = conn.registry.next_id("msg")
    conn.durable.register_send(message_id, tenant, send["channel"], send["channelAccountRef"], pmid, iso(now))
    result = {"messageId": message_id, "providerMessageId": pmid}
    conn.idempotency[key] = {"payloadHash": computed, "state": "done", "result": result}
    conn.audit("message.send_requested", tenant, {"messageId": message_id, "payloadHash": computed,
                                                  "origin": send["origin"], "tainted": send["tainted"]})
    return dict(result)
