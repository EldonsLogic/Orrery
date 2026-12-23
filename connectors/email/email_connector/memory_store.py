"""In-memory store for tests and the sandbox (synthetic data only).

Every read goes through ``get`` or ``rows``; ``fail = True`` makes them raise,
so tests can show that a store outage refuses the send (fail closed); ``fail_tables`` fails one table only.
Keys are always (tenantId, ref): a ref of another tenant is simply not found.
Claims are atomic under one lock, as a real store's create-if-absent must be.
"""

import threading


class StoreUnavailable(Exception):
    pass


class MemoryStore:
    TABLES = ("capabilities", "domains", "contacts", "allowlists", "segments", "templates",
              "documents", "link_allowlists", "users", "confirmations", "approvals", "sends", "hash_keys", "hash_key_current",
              "recipient_claims", "send_budgets", "send_counts",
              "provider_messages", "endpoints", "webhook_secrets", "dedup", "mailgun_tokens",
              "platform_counters")

    def __init__(self):
        self.fail = False
        self.fail_tables = set()
        for name in self.TABLES:
            setattr(self, name, {})
        self.consents = []
        self.suppressions = []
        self.unsubscribe_tokens = []
        self.delivery_events = []
        self.audit = []
        self.unmatched_email_events = []  # platform level: suppressing webhook events no send of ours matched
        self._lock = threading.Lock()

    def _check(self, table=None):
        if self.fail or table in self.fail_tables:
            raise StoreUnavailable("store unavailable")

    def get(self, table, key):
        self._check(table)
        return getattr(self, table).get(key)

    def rows(self, table):
        self._check(table)
        return list(getattr(self, table))

    def items(self, table):
        """(key, value) pairs of a keyed table; a real store answers this from an index, not a scan."""
        self._check(table)
        return list(getattr(self, table).items())

    def put(self, table, key, value):
        self._check(table)
        getattr(self, table)[key] = value

    def append(self, table, value):
        self._check(table)
        getattr(self, table).append(value)

    def claim(self, table, key, value, may_take):
        """Atomically set key if absent, or if may_take(existing) is true; return whether it was taken."""
        with self._lock:
            self._check()
            rows = getattr(self, table)
            if key in rows and not (may_take and may_take(rows[key])):
                return False
            rows[key] = value
            return True

    def claim_counted(self, key, claim, limits, clock):
        """Take the recipient claim and count it against every limit, in one atomic step.

        ``limits`` is limits.send_limits(); ``clock`` (epoch seconds) is read inside the step. Returns
        "claimed", or "exists", "clock_backwards" or "over_limit" with nothing written. Each scope keeps
        the time of its last count, so an earlier clock is noticed.
        """
        with self._lock:
            self._check("recipient_claims")
            self._check("send_counts")
            if key in self.recipient_claims:
                return "exists"
            now, counted = clock(), {}
            for scope, window, cap in limits:
                last, hits = self.send_counts.get(scope, (now, []))
                if now < last:
                    return "clock_backwards"
                live = [hit for hit in hits if hit[0] > now - window]
                if len(live) >= cap:
                    return "over_limit"
                counted[scope] = (now, live + [(now, key)])
            self.send_counts.update(counted)
            self.recipient_claims[key] = claim
            return "claimed"

    def release_counted(self, key, scopes):
        """Undo a claim whose message was certainly not sent, and its counts in ``scopes``, in one step."""
        with self._lock:
            self._check("recipient_claims")
            self._check("send_counts")
            kept = {}
            for scope in scopes:  # a lost counter raises here, before any write: the claim then stays
                last, hits = self.send_counts[scope]
                kept[scope] = (last, [hit for hit in hits if hit[1] != key])
            self.send_counts.update(kept)
            self.recipient_claims.pop(key, None)

    def release(self, table, key):
        with self._lock:
            self._check()
            getattr(self, table).pop(key, None)
