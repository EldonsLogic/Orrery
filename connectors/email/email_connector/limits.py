"""Send limits of one message (contract section 10, EML-007): rate, warm-up and tenant budget.

Every number is read from the tenant's stored configuration, never from the send request. The store
counts a message against all of them in the same atomic step as its recipient claim
(``MemoryStore.claim_counted``). Windows are rolling, so no burst across a second or midnight passes a cap.
"""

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


def send_limits(store, send):
    """[(scope, window, cap)] for one recipient of ``send``; every scope starts with a kind and the tenant.

    Ranges are the capability schema's. All groups must be readable for either purpose, though warm-up
    caps marketing only. The connection and the sender domain each have their own warm-up record: the
    domain's holds over all connections, so the choice of connection never raises it.
    """
    tenant, connection, domain = send["tenantId"], send["connectionRef"], send["fromDomain"].lower()
    capability, budget = store.get("capabilities", (tenant, connection)), store.get("send_budgets", tenant)
    try:
        rate = capability["rateLimit"]
        per_second = _whole(rate["maxPerSecond"], 1, 500)
        per_day = _whole(rate["maxPerDay"], 1, 5000000)
        connection_marketing = _marketing_cap(capability["warmup"])
        domain_marketing = _marketing_cap(store.get("domain_warmups", (tenant, domain)))
        tenant_day = _whole(budget["maxPerDay"], 0)
    except (KeyError, TypeError):
        raise LimitsUnreadable() from None
    limits = [(("rate", tenant, connection), SECOND, per_second),
              (("day", tenant, connection), DAY, per_day),
              (("budget", tenant), DAY, tenant_day)]
    if send["purpose"] == "marketing":
        limits += [(("warmup_connection", tenant, connection), DAY, connection_marketing),
                   (("warmup_domain", tenant, domain), DAY, domain_marketing)]
    return limits


def refundable(limits):
    """Scopes given back when a message was certainly not sent; the call stays in the one-second window."""
    return [scope for scope, window, _ in limits if window != SECOND]
