"""A person withdraws a message (contract 0.3.0, ADR-0149; validator rules 49 to 51): the words go, the proof stays."""
from datetime import timedelta

from .contract import Refused, inbound_dedup_key, instant, iso, require_schema, withdrawal_mark


def record_deletion(conn, tenant, cap, method, ev, now, rejected):
    """Rules 49 to 51 (0.3.0, ADR-0149): the sender withdrew a message. The mark is written before the message is looked
    for. The event is marked seen last, after its audit line: until then a failure, or a stopped process, leaves the
    whole of it to the provider's next delivery, and the audit line may stand twice. The object is handed on at every
    delivery, so a caller that stopped before it told anybody is told again."""
    reg, ref, pmid, received = conn.registry, cap["channelAccountRef"], ev["providerMessageId"], iso(now)
    sender = ev.get("from")
    if not isinstance(sender, str) or not sender or conn.durable.lookup_send(ref, pmid) is not None:
        raise Refused("MSG-013")   # it names nobody, or a message of ours: only a person's own message is withdrawn
    conn.durable.keep_withdrawal(withdrawal_mark(ref, pmid, sender), received)   # it counts for this sender only
    found = [m for (t, _), m in reg.inbound.items() if t == tenant and m["providerMessageId"] == pmid
             and reg.conversations.get((t, m["conversationId"]), {}).get("channelAccountRef") == ref]
    if any(not _written_by(reg, tenant, cap, m, sender) for m in found):
        raise Refused("MSG-013")   # somebody else's message (rule 49)
    for m in found:
        erase(reg, tenant, cap, m)
    dkey = inbound_dedup_key(cap["connectorId"], ref, ev["raw_event_id"])
    message_id = found[-1]["messageId"] if found else None
    obj = {"kind": "message_deletion", "tenantId": tenant, "messageId": message_id, "providerMessageId": pmid,
           "channel": cap["channel"], "channelAccountRef": ref,
           "webhook": {"verification": method, "signatureVerified": True, "eventType": "message_deletion",
                       "providerEventId": ev["eventId"], "providerTimestampRaw": None if rejected else ev["raw"],
                       "dedupKey": dkey, "receivedAt": received}}
    try:
        require_schema(obj)
    except Refused as r:           # a fault of ours, never bad data: the call answers 500 and is repeated
        raise RuntimeError("deletion object refused") from r
    if conn.durable.seen_inbound(dkey):
        return obj
    if rejected:
        conn.alert("bad_timestamp", messageId=message_id, kept="message_deletion")
        conn.audit("webhook.time_rejected", tenant, {"code": "bad_timestamp", "messageId": message_id,
                                                     "providerTimeRejected": rejected})
    conn.audit("message.withdrawn", tenant, {"messageId": message_id, "providerMessageId": pmid,
                                             "channel": cap["channel"]})
    conn.durable.claim_inbound(dkey, received)
    return obj


def _written_by(reg, tenant, cap, msg, sender):
    """True when ``sender`` is the contact of the message's conversation."""
    contact = reg.contacts.get((tenant, reg.conversations[(tenant, msg["conversationId"])]["contactRef"]), {})
    return contact.get("handles", {}).get(cap["channel"]) == reg.handle_key(cap["channel"], sender)


def erase(reg, tenant, cap, msg):
    """Remove the words of one stored message; hash and flags stay (rule 49)."""
    msg["content"].pop("text", None)
    msg["content"].pop("payload", None)
    msg["content"]["type"] = "withdrawn"
    _pull_window_back(reg, tenant, cap, reg.conversations[(tenant, msg["conversationId"])])


def _pull_window_back(reg, tenant, cap, conv):
    """Rule 51: the reply window counts from the last message that still stands; it only ever moves earlier."""
    left = [min(instant(m["providerSentAt"]), instant(m["webhook"]["receivedAt"])) for (t, _), m in reg.inbound.items()
            if t == tenant and m["conversationId"] == conv["conversationId"] and m["providerSentAt"] is not None
            and m["content"]["type"] != "withdrawn" and "opt_out_keyword" not in m["content"]["flags"]]
    last = max(left, default=None)
    if conv["lastInboundAt"] is not None and (last is None or last < instant(conv["lastInboundAt"])):
        conv["lastInboundAt"] = None if last is None else iso(last)
        conv["windowOpenUntil"] = None if last is None else iso(last + timedelta(hours=cap["serviceWindowHours"]))
