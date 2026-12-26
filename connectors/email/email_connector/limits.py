"""Send limits of one message (contract section 10, EML-007): rate, warm-up, tenant budget and the part for invoices.

Every number is read from the tenant's stored configuration, never from the send request. The store
counts a message against all of them in the same atomic step as its recipient claim
(``MemoryStore.claim_counted``). Windows are rolling, so no burst across a second or midnight passes a cap.
"""

from datetime import timedelta, timezone

SECOND, DAY = 1, 86400  # window lengths in seconds


class LimitsUnreadable(Exception):
    """A limit is missing or not a whole number in its range: the gate refuses the send."""


def _whole(value, low, high=None):
    if type(value) is not int or value < low or (high is not None and value > high):  # bool and float refused
        raise LimitsUnreadable()
    return value


def _marketing_cap(warmup):
    if warmup["state"] not in ("warming", "complete"):
        raise LimitsUnreadable()
    return _whole(warmup["marketingDailyCap"], 1)


def _domain_warmup(store, send, now):
    """(shared domain, daily cap): the subdomains of one parent share one count (ADR-0158).

    The parent is ``warmupDomain``, written by the platform when it verifies the domain. The lowest number of the
    tenant's records with that parent holds, so neither a second record nor a second subdomain raises it.

    When a newer public suffix list has moved that parent for one name (``warmup_moves``), the tenant's names at the
    old and at the new place send no campaign for a day: by then every mail counted before the move is a day old.
    """
    tenant, name = send["tenantId"], send["fromDomain"].lower()
    own = store.get("domains", (tenant, send["senderDomainRef"]))
    shared = own["warmupDomain"]
    if name != shared and not name.endswith("." + shared):
        raise LimitsUnreadable()
    a_day_ago = (now - timedelta(seconds=DAY)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if any(owner == tenant and moved >= a_day_ago and (name == place or name.endswith("." + place))
           for (owner, place), moved in store.items("warmup_moves")):
        return shared, 0
    siblings = [record for (owner, _), record in store.items("domains")
                if owner == tenant and record.get("warmupDomain") == shared and "warmup" in record]
    return shared, min(_marketing_cap(record["warmup"]) for record in [own] + siblings)


def send_limits(store, send, now):
    """[(scope, window, cap)] for one recipient of ``send``; every scope starts with a kind and the tenant.

    Ranges are the contract's (section 10). Marketing has four limits more: the warm-up of the connection and of the
    sender domain, and what is left of the two daily caps after the part that is closed to it. Warm-up and that part
    are never read for a transactional send. Only that part is sure for invoices: beyond it they and campaigns share
    the two caps, first come, first served. The rate of one second keeps no part for them.
    """
    tenant, connection = send["tenantId"], send["connectionRef"]
    capability, budget = store.get("capabilities", (tenant, connection)), store.get("send_budgets", tenant)
    try:
        rate = capability["rateLimit"]
        per_day = _whole(rate["maxPerDay"], 1, 5000000)
        tenant_day = _whole(budget["maxPerDay"], 0)
        limits = [(("rate", tenant, connection), SECOND, _whole(rate["maxPerSecond"], 1, 500)),
                  (("day", tenant, connection), DAY, per_day),
                  (("budget", tenant), DAY, tenant_day)]
        if send["purpose"] != "transactional":
            open_part = 100 - _whole(budget["transactionalReservePercent"], 1, 99)
            shared, domain_cap = _domain_warmup(store, send, now)
            limits += [(("marketing_day", tenant, connection), DAY, per_day * open_part // 100),
                       (("marketing_budget", tenant), DAY, tenant_day * open_part // 100),
                       (("warmup_connection", tenant, connection), DAY, _marketing_cap(capability["warmup"])),
                       (("warmup_domain", tenant, shared), DAY, domain_cap)]
    except (KeyError, TypeError):
        raise LimitsUnreadable() from None
    return limits


def refundable(limits):
    """Scopes given back when a message was certainly not sent; the call stays in the one-second window."""
    return [scope for scope, window, _ in limits if window != SECOND]
