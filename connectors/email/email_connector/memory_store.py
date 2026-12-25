"""In-memory store for tests and the sandbox (synthetic data only).

Every read goes through ``get`` or ``rows``; ``fail = True`` makes them raise,
so tests can show that a store outage refuses the send (fail closed); ``fail_tables`` fails one table only.
Keys are always (tenantId, ref): a ref of another tenant is simply not found.
Claims are atomic under one lock, as a real store's create-if-absent must be.
"""

import threading
import time

CLOCK_TOLERANCE = 60  # seconds the wall clock may gain or lose against the monotonic clock


class StoreUnavailable(Exception):
    pass


class MemoryStore:
    TABLES = ("capabilities", "domains", "contacts", "allowlists", "segments", "templates",
              "documents", "link_allowlists", "users", "confirmations", "approvals", "sends", "hash_keys", "hash_key_current",
              "recipient_claims", "send_budgets", "send_counts",
              "provider_messages", "endpoints", "webhook_secrets", "dedup", "mailgun_tokens",
              "platform_counters", "sns_subscriptions", "unsubscribe_tokens", "recent", "optout_key_alerts", "domain_codes")

    def __init__(self):
        self.fail = False
        self.fail_tables = set()
        for name in self.TABLES:
            setattr(self, name, {})
        self.consents = []
        self.suppressions = []
        self.delivery_events = []
        self.audit = []
        self.unmatched_email_events = []  # platform level: suppressing webhook events no send of ours matched
        self.monotonic = time.monotonic  # replaced by tests
        self._clock_offset = None  # wall clock minus monotonic clock at the first count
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

    def append_once(self, table, value, marks, key):
        """Append ``value`` and set ``key`` in the table ``marks`` in one atomic step; nothing if the key is there."""
        with self._lock:
            self._check(table)
            self._check(marks)
            if key not in getattr(self, marks):
                getattr(self, table).append(value)
                getattr(self, marks)[key] = True

    def claim(self, table, key, value, may_take):
        """Atomically set key if absent, or if may_take(existing) is true; return whether it was taken."""
        with self._lock:
            self._check(table)
            rows = getattr(self, table)
            if key in rows and not (may_take and may_take(rows[key])):
                return False
            rows[key] = value
            return True

    def settle_domain(self, key, record, gone, row):
        """Write a checked sender domain and its audit ``row`` in one atomic step; at most one company has a name.

        Another company that has the name ``verified`` keeps it: nothing is written but an alert (EML-019), and the
        answer is False. The companies in ``gone`` have lost the registered domain: all their names under it fail in
        this same step, so they cannot stop a new owner or go on sending.
        """
        with self._lock:
            self._check("domains")
            self._check("audit")
            others = [(k, other) for k, other in self.domains.items() if k[0] != key[0]
                      and other["state"] == record["state"] == "verified"]
            if any(other["domain"] == record["domain"] and tenant not in gone for (tenant, _), other in others):
                self.audit.append(dict(row, code="EML-019", alert=True))
                return False
            lost = [k for k, other in others if k[0] in gone and (
                other["domain"] == record["domain"] or other.get("warmupDomain") == record["warmupDomain"])]
            for tenant, ref in lost:
                self.domains[(tenant, ref)] = dict(self.domains[(tenant, ref)], state="failed")
                self.audit.append(dict(row, tenantId=tenant, domainRef=ref, code="domain_moved", alert=True))
            self.domains[key] = record
            self.audit.append(row)
            return True

    def claim_counted(self, key, claim, limits, clock):
        """Take the recipient claim and count it against every limit, in one atomic step.

        ``limits`` is limits.send_limits(); ``clock`` (epoch seconds) is read inside the step, before the claim is
        written, so the caller can write that same reading into ``claim``. Returns
        "claimed", or "exists", "clock_moved", "clock_backwards" or "over_limit" with nothing written. Each
        scope keeps the time of its last count, so an earlier clock is noticed. The clock is also compared
        with the monotonic clock since the first count, and a clock that moved more than the tolerance either
        way is refused: a jump ahead would empty every window, and so would the correction of a clock set back.
        """
        with self._lock:
            self._check("recipient_claims")
            self._check("send_counts")
            if key in self.recipient_claims:
                return "exists"
            now, counted = clock(), {}
            offset = now - self.monotonic()
            if self._clock_offset is not None and abs(offset - self._clock_offset) > CLOCK_TOLERANCE:
                return "clock_moved"
            for scope, window, cap in limits:
                last, hits = self.send_counts.get(scope, (now, []))
                if now < last:
                    return "clock_backwards"
                live = [hit for hit in hits if hit[0] > now - window]
                if len(live) >= cap:
                    return "over_limit"
                counted[scope] = (now, live + [(now, key)])
            if self._clock_offset is None:
                self._clock_offset = offset
            self.send_counts.update(counted)
            self.recipient_claims[key] = claim
            return "claimed"

    def release_counted(self, key, scopes):
        """Undo a claim whose message was certainly not sent, and its counts in ``scopes``, in one step."""
        with self._lock:
            self._check("recipient_claims")
            self._check("send_counts")
            kept = {}
            for scope in scopes:
                if scope not in self.send_counts:  # raised before any write: the claim stays
                    raise StoreUnavailable("counter lost")
                last, hits = self.send_counts[scope]
                kept[scope] = (last, [hit for hit in hits if hit[1] != key])
            self.send_counts.update(kept)
            self.recipient_claims.pop(key, None)

    def count_recent(self, scope, seconds, now):
        """Add one to ``scope`` and return how many fell in the last ``seconds``, in one atomic step."""
        with self._lock:
            self._check("recent")
            hits = [t for t in self.recent.get(scope, []) if (now - t).total_seconds() < seconds] + [now]
            self.recent[scope] = hits
            return len(hits)

    def swap_rows(self, table, old, new):
        """Replace the rows ``old`` with ``new`` in one atomic step, only if every one of them is still unchanged."""
        with self._lock:
            self._check(table)
            rows = getattr(self, table)
            places = [next((i for i, r in enumerate(rows) if r is o), None) for o in old]
            if None in places:
                return False
            for i, row in zip(places, new):
                rows[i] = row
            return True

    def release(self, table, key):
        with self._lock:
            self._check()
            getattr(self, table).pop(key, None)
