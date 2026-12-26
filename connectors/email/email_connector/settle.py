"""The step with which Seshna's own operator settles an event that waits for a lost address-hash key (README, repair).

A waiting event normally ends by itself: the key is back, the provider sends it again, and it is applied. This step
is for the rest: the key or the event does not come back. The README says what to look at first.
"""

from .gate import address_hash, current_key, single_address
from .webhook import REVOKES, apply_event


class SettleRefused(Exception):
    pass


def settle_waiting_event(store, event_key, operator, contact_ref, now):
    """End the wait of ``event_key``, a key of the table ``events_waiting_for_key``.

    ``operator`` is the verified caller from the session: a person of Seshna, never a user of a company.
    ``contact_ref`` is the person the event is about, one this row says was mailed: the event is applied to them, under
    the current key. None says that it is about no mail of ours, or about an address nobody has any more: nothing is
    written, and those who were held may be mailed again. The audit row comes first, so nothing happens without it.
    """
    if (store.get("platform_operators", operator) or {}).get("human") is not True:
        raise SettleRefused("not an operator of Seshna")
    row = store.get("events_waiting_for_key", event_key)
    if row is None or "settledBy" in row:
        raise SettleRefused("nothing waits here")
    tenant, event, sent = event_key[0], row["event"], None
    if contact_ref is not None:
        address = (store.get("contacts", (tenant, contact_ref)) or {}).get("address")
        if contact_ref not in row["sends"] or not single_address(address) or (
                event["type"] not in REVOKES and contact_ref not in row["atAddress"]):
            raise SettleRefused("this event cannot be about that person's address")
        key_id, key = current_key(store, tenant)
        sent = dict(row["sends"][contact_ref], contactRef=contact_ref, addressHash=address_hash(key, address),
                    addressHashKeyId=key_id)
    store.append("audit", {"event": "email.webhook_event", "tenantId": tenant, "connectionRef": row["connectionRef"],
                           "scheme": row["scheme"], "code": "settled_by_operator", "waitingKey": event_key[1],
                           "operator": operator, "contactRef": contact_ref})
    if sent is not None:  # the webhook's own path, so its rules hold: a newer opt-in of the person wins (contract 5.3)
        apply_event({"store": store, "tenant": tenant, "connection": row["connectionRef"], "scheme": row["scheme"],
                     "cap": {"connectorId": row["connectorId"], "webhook": {"dedupRetentionHours": 192, "maxEventAgeHours": 168}},
                     "now": now, "sent": sent}, event)
    # the row stays, without holds: the same event does not begin to wait again while the key is still lost
    store.put("events_waiting_for_key", event_key,
              dict(row, holds={}, settledBy=operator, settledAt=now, settledFor=contact_ref))
