"""A person withdraws a message (contract 0.3.0, ADR-0149; validator rules 49 to 51): the words go, the proof stays."""
from datetime import timedelta

from .contract import inbound_dedup_key, instant, iso, require_schema


def record_deletion(conn, tenant, cap, method, ev, now, rejected):
    """Rules 49 to 51 (0.3.0, ADR-0149): the sender withdrew a message. The mark is written before the message is looked
    for. The event is marked seen last, after its audit line: until then a failure, or a stopped process, leaves the
    whole of it to the provider's next delivery (the audit line may then stand twice, the object is handed on once)."""
    ref, pmid, received = cap["channelAccountRef"], ev["providerMessageId"], iso(now)
    dkey = inbound_dedup_key(cap["connectorId"], ref, ev["raw_event_id"])
    obj = {"kind": "message_deletion", "tenantId": tenant, "messageId": None, "providerMessageId": pmid,
           "channel": cap["channel"], "channelAccountRef": ref,
           "webhook": {"verification": method, "signatureVerified": True, "eventType": "message_deletion",
                       "providerEventId": ev["eventId"], "providerTimestampRaw": None if rejected else ev["raw"],
                       "dedupKey": dkey, "receivedAt": received}}
    require_schema(obj)
    conn.durable.keep_withdrawal(ref, pmid, received)
    erased = erase(conn.registry, tenant, cap, pmid)
    if conn.durable.seen_inbound(dkey):
        return None
    obj["messageId"] = erased[0]["messageId"] if erased else None
    if rejected:
        conn.alert("bad_timestamp", messageId=obj["messageId"], kept="message_deletion")
        conn.audit("webhook.time_rejected", tenant, {"code": "bad_timestamp", "messageId": obj["messageId"],
                                                     "providerTimeRejected": rejected})
    conn.audit("message.withdrawn", tenant, {"messageId": obj["messageId"], "channel": cap["channel"]})
    return obj if conn.durable.claim_inbound(dkey, received) else None


def erase(reg, tenant, cap, pmid):
    """Remove the words of every stored record of one provider message on one account; hash and flags stay (rule 49)."""
    erased = []
    for (t, _), m in reg.inbound.items():
        conv = reg.conversations.get((t, m["conversationId"]))
        if (t == tenant and m["providerMessageId"] == pmid and conv is not None
                and conv["channelAccountRef"] == cap["channelAccountRef"]):
            m["content"].pop("text", None)
            m["content"].pop("payload", None)
            m["content"]["type"] = "withdrawn"
            erased.append(m)
            _pull_window_back(reg, tenant, cap, conv)
    return erased


def _pull_window_back(reg, tenant, cap, conv):
    """Rule 51: the reply window counts from the last message that still stands; it only ever moves earlier."""
    left = [min(instant(m["providerSentAt"]), instant(m["webhook"]["receivedAt"])) for (t, _), m in reg.inbound.items()
            if t == tenant and m["conversationId"] == conv["conversationId"] and m["providerSentAt"] is not None
            and m["content"]["type"] != "withdrawn" and "opt_out_keyword" not in m["content"]["flags"]]
    last = max(left, default=None)
    if conv["lastInboundAt"] is not None and (last is None or last < instant(conv["lastInboundAt"])):
        conv["lastInboundAt"] = None if last is None else iso(last)
        conv["windowOpenUntil"] = None if last is None else iso(last + timedelta(hours=cap["serviceWindowHours"]))
