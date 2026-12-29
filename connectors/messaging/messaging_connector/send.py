"""Send gate (contract sections 3, 5, 6, 7 and 12; validator rules 7 to 12, 20 to 23, 38 to 40, 43, 44, 46, 48, 51, 52).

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
# any host-like token (label.label with a letter TLD, in any script, review L7), IP address, scheme, or defanged dot
# counts as a link
LINK = re.compile(r"([a-z][a-z0-9+.-]*://|\bwww\.|\bhxxps?\b|\[\.\]|\(\.\)|"
                  r"\b[^\W_][\w-]{0,62}(\.[\w-]{1,63})*\.[^\W\d_]{2,63}\b|\b[0-9]{1,3}(\.[0-9]{1,3}){3}\b)", re.I)
INVISIBLE = re.compile("[\u00ad\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]")
SECRET = re.compile(r"(secret://|-----BEGIN|AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9_-]{16,}|xox[abprs]-|gh[pousr]_[A-Za-z0-9]{20,}"
                    r"|EAA[A-Za-z0-9]{20,}|bearer\s+[A-Za-z0-9._~+/-]{20,})", re.I)
DEFAULT_DAILY_CAP = 1000  # placeholder (Q-156)
INSTAGRAM_MAX_CHARACTERS = 999   # and capability maxTextBytes: Meta's page states both limits (rule 52)
_REF = re.compile(r"[a-z]{2,4}_[A-Za-z0-9_-]{1,64}")
AUDIT_FIELDS = {"channel": re.compile("whatsapp|instagram|messenger|sms"), "mode": re.compile("session_reply|template"),
                "origin": re.compile("human|agent_draft|auto_reply"), "channelAccountRef": _REF, "contactRef": _REF,
                "sentBy": _REF, "draftedBy": _REF, "payloadHash": re.compile("sha256:[0-9a-f]{64}")}


def execute_send(conn, send, caller, envelope=None, job=None):
    """Execute one send_request. ``caller`` is the authenticated (tenantId, userId); ``envelope`` the Tool API section 8
    envelope ({user_id, agent_id, approval_id, tainted}); ``job`` the platform job that created the send, if any."""
    try:
        try:
            return _execute(conn, send, caller, envelope or {}, job)
        except Refused:
            raise
        except StoreUnavailable:
            raise Refused("store_unavailable")
        except Exception:
            raise Refused("internal_error")
    except Refused as r:
        _audit_refusal(conn, send, caller, r.code)
        raise


def _audit_refusal(conn, send, caller, code):
    """A refused send leaves an audit record under the authenticated caller's tenant, refs only (section 10)."""
    tenant = caller[0] if isinstance(caller, tuple) and caller else None
    data = {"code": code}
    if isinstance(send, dict):   # only values of a ref, hash or enum shape: never caller text (security re-check)
        data.update({k: v for k, v in send.items() if k in AUDIT_FIELDS and isinstance(v, str)
                     and AUDIT_FIELDS[k].fullmatch(v)})
    conn.audit("message.send_refused", tenant, data)


def _send_record(send, computed, message_id):
    """The section 10 send record: refs and hashes, each read from a send_request field; never message text."""
    tpl = send.get("template") or {}
    rec = {"messageId": message_id, "payloadHash": computed, "channel": send["channel"],
           "channelAccountRef": send["channelAccountRef"], "contactRef": send["contactRef"], "mode": send["mode"],
           "origin": send["origin"], "tainted": send["tainted"], "sentBy": send["sentBy"],
           "draftedBy": send.get("draftedBy"), "confirmationId": send.get("confirmationId"),
           "approvalId": send.get("approvalId"), "templateId": tpl.get("templateId"),
           "templateLanguage": tpl.get("language"), "consentRef": send.get("consentRef"),
           "country": send.get("country")}
    if "batch" in send:
        rec["batchId"] = send["batch"]["batchId"]
    return rec


def _structural_code(send):
    """Catalog codes for the structural refusals the schema also enforces (contract EXPECTED table)."""
    if not isinstance(send, dict):
        return None
    if send.get("mode") == "session_reply" and send.get("channel") == "sms":
        return "MSG-003"
    if send.get("channel") == "instagram":
        if send.get("mode") == "template":
            return "MSG-003"                                # no template send exists there (0.3.0)
        if isinstance(send.get("text"), str) and len(send["text"]) > INSTAGRAM_MAX_CHARACTERS:
            return "MSG-017"
    if send.get("mode") == "template" and "consentRef" not in send:
        return "MSG-005"
    if send.get("sandbox") is True and "testAllowlistRef" not in send:
        return "MSG-012"
    return None


def outbound_refusal(texts):
    """MSG-009: engine names, links and secret patterns never leave in a message (ADR-0016; section 9)."""
    for t in texts:
        form = INVISIBLE.sub("", unicodedata.normalize("NFKC", t)).replace("\u3002", ".")   # ideographic stop
        form = "".join(ch for ch in form if unicodedata.category(ch) != "Cf")
        if ENGINE.search(form) or LINK.search(form) or SECRET.search(form):
            return "MSG-009"
    return None


def consent_refusal(conn, send):
    """MSG-005 / MSG-006: the latest record by recordedAt for the send's key is its consentRef, granted (rule 12). A
    standing contact revoke on any contact holding the same number also blocks it (one number, one person)."""
    t, ch, c, cat = send["tenantId"], send["channel"], send["country"], send["template"]["category"]
    own = head_of(conn.ledger.of_key((t, send["contactRef"], ch, c, cat)))
    for holder in conn.registry.number_holders(t, send["contactRef"], ch):
        revoke = standing_revoke(conn.ledger.of_key((t, holder, ch, c, cat)))
        # the person's own later opt-in on the sending contact lifts a revoke kept on another holder (rule 15)
        lifted = (holder != send["contactRef"] and own is not None and own["state"] == "granted"
                  and own["capturedBy"] == "contact" and revoke is not None
                  and instant(own["recordedAt"]) > instant(revoke["recordedAt"])
                  and instant(own["capturedAt"]) > instant(revoke["revokedAt"]))   # opted in after the STOP itself
        if revoke is not None and not lifted:
            return "MSG-006"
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


def _too_long(cap, text):
    """rule 52: both limits of the channel, on the exact text that is sent; bytes are not letters."""
    return "maxTextBytes" in cap and (len(text.encode("utf-8")) > cap["maxTextBytes"]
                                      or len(text) > INSTAGRAM_MAX_CHARACTERS)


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
    if _too_long(reg.capability_for(t, send["channelAccountRef"]), text["text"]):
        return "MSG-017"
    if inbound["content"]["type"] == "withdrawn":
        return "inbound was withdrawn"                      # rule 51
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
    if send["mode"] == "template" and send["channel"] in ("whatsapp", "sms"):
        if send["country"] != contact["countries"].get(send["channel"]):
            raise Refused("MSG-005")                        # the country of the number this send goes to (review M4)
    if cap["sandbox"]:
        allow = reg.tenant_ref(reg.allowlists, tenant, send["testAllowlistRef"])
        if send["contactRef"] not in allow:
            raise Refused("MSG-012")                        # rule 46
    conv = None
    if "conversationId" in send:
        conv = reg.tenant_ref(reg.conversations, tenant, send["conversationId"])
        if any(send[k] != conv[k] for k in ("contactRef", "channel", "channelAccountRef")):
            raise Refused("MSG-015")
    # Tool API: an agent call is tainted unless its run context says exactly tainted False (review M7)
    envelope_tainted = envelope.get("tainted") is True or (send["origin"] == "agent_draft"
                                                           and envelope.get("tainted") is not False)
    if must_be_tainted(conn, send) or envelope_tainted:
        if send["tainted"] is not True:
            raise Refused("taint_mismatch")                 # rule 22
    if caller[1] != send["sentBy"]:
        raise Refused("caller_not_sender")                  # before anything is voided (review L2)
    computed = payload_hash(send)
    if computed != send["payloadHash"]:
        conn.void(tenant, caller[1], send.get("confirmationId"), send.get("approvalId"), job)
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
    if _too_long(cap, send.get("text", "")):
        raise Refused("MSG-017")
    return _dispatch(conn, send, cap, computed, now)


def _consent_ref_tenant(conn, send):
    """A consentRef found only under another tenant is MSG-014; ids are unique per tenant, so another tenant's record
    with the same id never blocks this tenant's own (review M3)."""
    mine = theirs = False
    for r in conn.ledger.records:
        if r["consentId"] == send["consentRef"]:
            mine, theirs = mine or r["tenantId"] == send["tenantId"], theirs or r["tenantId"] != send["tenantId"]
    if theirs and not mine:
        raise Refused("MSG-014")


def _check_origin(conn, send, caller, envelope, computed):
    reg, tenant = conn.registry, send["tenantId"]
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
    if apr["approverId"] == send["sentBy"]:
        raise Refused("approver_is_sender")                 # AP-MSG-03 SOD-DIFF: a different approver (review L8)
    if needs_approval and not apr.get("stepUp"):
        raise Refused("step_up_missing")                    # interim R3 rule (section 3, Q-720)


def _dispatch(conn, send, cap, computed, now):
    """The key is claimed in the durable store before the token is read, so one key reaches the provider once, also in
    parallel and after a restart. It is freed only when it is certain that nothing was sent."""
    tenant, key = send["tenantId"], send["idempotencyKey"]
    prior = conn.durable.claim_send(tenant, key, computed, iso(now))
    if prior is not None:
        if prior["payloadHash"] != computed:
            raise Refused("idempotency_conflict")
        if prior["state"] != "done":                        # a stopped process leaves its key in progress for good
            raise Refused("outcome_unknown" if prior["state"] == "outcome_unknown" else "request_in_progress")
        return {"messageId": prior["messageId"], "providerMessageId": prior["providerMessageId"]}
    day = (tenant, iso(now)[:10])
    try:
        if conn.sent_today.get(day, 0) >= conn.registry.daily_cap.get(tenant, DEFAULT_DAILY_CAP):
            raise Refused("MSG-007")
        token = conn.send_worker.token_for_send(cap, now, conn.registry)   # rule 44, MSG-016
    except Exception:
        conn.durable.release_send(tenant, key)
        raise
    message = {"to": send["contactRef"], "channelAccountRef": send["channelAccountRef"], "mode": send["mode"],
               "text": send.get("text"), "template": send.get("template"), "environment": "sandbox"}
    try:
        pmid = conn.provider.send(token, message)
    except ProviderRefused:
        conn.durable.release_send(tenant, key)
        raise Refused("MSG-008")
    except Exception:
        _outcome_unknown(conn, send, computed, None, "provider")
        raise
    conn.sent_today[day] = conn.sent_today.get(day, 0) + 1
    message_id = conn.registry.next_id("msg")
    before = len(conn.durable.dropped)
    try:
        conn.durable.register_send(message_id, tenant, send["channel"], send["channelAccountRef"], pmid, iso(now), key)
    except Exception:
        # the provider accepted it: the message is out, so it is alerted and audited, never silent (review L1)
        _outcome_unknown(conn, send, computed, message_id, "store")
        raise
    conn.report_dropped(before)
    conn.audit("message.send_requested", tenant, _send_record(send, computed, message_id))
    return {"messageId": message_id, "providerMessageId": pmid}


def _outcome_unknown(conn, send, computed, message_id, step):
    conn.alert("send_outcome_unknown", tenantId=send["tenantId"], messageId=message_id, step=step)
    conn.audit("message.send_outcome_unknown", send["tenantId"], dict(_send_record(send, computed, message_id),
                                                                      step=step))
    conn.durable.mark_unknown(send["tenantId"], send["idempotencyKey"])   # if this fails the key stays in progress
