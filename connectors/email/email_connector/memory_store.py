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
    TABLES = ("capabilities", "domains", "warmup_moves", "contacts", "allowlists", "segments", "templates",
              "documents", "link_allowlists", "users", "confirmations", "approvals", "sends", "hash_keys", "hash_key_current",
              "hash_key_checks", "events_waiting_for_key", "entered_events", "platform_operators",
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

    def append_once(self, table, value, marks, key, mark=True):
        """Append ``value`` and set ``key`` to ``mark`` in the table ``marks`` in one atomic step; nothing if it is there."""
        with self._lock:
            self._check(table)
            self._check(marks)
            if key not in getattr(self, marks):
                getattr(self, table).append(value)
                getattr(self, marks)[key] = mark

    def claim(self, table, key, value, may_take):
        """Atomically set key if absent, or if may_take(existing) is true; return whether it was taken."""
        with self._lock:
            self._check(table)
            rows = getattr(self, table)
            if key in rows and not (may_take and may_take(rows[key])):
                return False
            rows[key] = value
            return True

    def settle_domain(self, key, old, record, row, proof=None):
        """Write a sender domain and its audit ``row`` in one atomic step; at most one company has a name.

        ``old`` is the record the caller started from (None: there was none). ``proof``: ``at`` (registered domain),
        ``code`` (the company's own code there when DNS was asked), ``seen`` (companies whose code there was in the
        answer), ``before`` (a wait that began by then is over), ``fresh`` (makes a new code). Returns what happened:
        "changed": the record or the code is another one by now, so the answer is too old; nothing is written.
        "taken": another company has the name (EML-019); only an alert is written.
        "taken_wait": the same, but that holder's code was not in the answer. Its names there are warned, and a check
        that still misses the code when the wait is over takes them; an answer that has the code ends the wait.
        "new_code": the company would push out a holder, with a code from before that holder's proof. An old zone can
        still hold it, so it proves nothing about today: the company gets a new code, the holder stays.
        "written": the record is kept (None, an answer that is still open: only the waits of ``seen`` end). A company new at the registered domain pushes out at once the holders there
        whose code is missing. Who is pushed out loses all its names there and its code is replaced, so an old zone
        cannot bring it back.
        """
        with self._lock:
            for table in ("domains", "domain_codes", "audit", "warmup_moves"):
                self._check(table)
            codes, tenant = self.domain_codes, key[0]
            if self.domains.get(key) != old or proof and codes[(tenant, proof["at"])]["code"] != proof["code"]:
                return "changed"
            for owner in proof["seen"] if proof else ():
                self._end_wait(owner, proof["at"], row)
            if record is None:
                return "written"
            if record["state"] == "verified":
                at, seen = record["warmupDomain"], proof["seen"]
                held = {k: r for k, r in self.domains.items() if r["state"] == "verified"}
                joins = not any(k[0] == tenant and r["warmupDomain"] == at for k, r in held.items())
                gone = {k[0] for k, r in held.items()
                        if joins and r["warmupDomain"] == at and k[0] not in seen and (k[0], at) in codes}
                for (owner, ref), r in held.items():
                    if owner == tenant or owner in gone or r["domain"] != record["domain"]:
                        continue
                    done = "taken"  # its code is there, or lost in our own store
                    if owner not in seen and (r["warmupDomain"] != at or (owner, at) in codes):
                        done = self._wait(owner, at, record["domain"], row, proof)
                    if done:
                        self.audit.append(dict(row, code="EML-019", alert=True))
                        return done
                    gone.add(owner)
                if joins and gone and codes[(tenant, at)].get("old"):
                    codes[(tenant, at)] = proof["fresh"]()
                    self.audit.append(dict(row, code="new_code", alert=True))
                    return "new_code"
                if old["state"] != "verified" or joins:  # a new proof: codes of others from before it are old
                    codes.update({k: dict(c, old=True) for k, c in codes.items() if k[1] == at and k[0] != tenant})
                for k in self._names(gone, at, record["domain"]):
                    self.domains[k] = dict(self.domains[k], state="failed")
                    self.domains[k].pop("failingSince", None)
                    codes[(k[0], at)] = proof["fresh"]()
                    self._tell(k, row, "domain_moved", True)
            places = {(old or record).get("warmupDomain"), record.get("warmupDomain")} - {None}
            if len(places) == 2:  # a newer list moved the registered domain (limits._domain_warmup)
                self.warmup_moves.update({(tenant, at): row["at"] for at in places})
            self.domains[key] = record
            self.audit.append(row)
            return "written"

    def _names(self, owners, at, domain):
        """The verified names of ``owners`` that rest on the registered domain ``at``, and ``domain`` itself."""
        return [k for k, r in self.domains.items() if k[0] in owners and r["state"] == "verified"
                and (r["warmupDomain"] == at or r["domain"] == domain)]

    def _tell(self, key, row, code, alert):
        """An audit row for a company whose record another one's check changed: it names nobody else."""
        self.audit.append(dict(row, tenantId=key[0], domainRef=key[1], user=None, code=code, alert=alert))

    def _wait(self, owner, at, domain, row, proof):
        """Another company proved ``domain``, the holder's code is missing: warn it once; None when the wait is over."""
        code = self.domain_codes.setdefault((owner, at), proof["fresh"]())
        if "missedSince" not in code:
            self.domain_codes[(owner, at)] = code = dict(code, missedSince=row["at"])
            for k in self._names({owner}, at, domain):
                self.domains[k] = {"failingSince": row["at"]} | self.domains[k]  # an earlier failure stays
                self._tell(k, row, "failing", True)
        return None if code["missedSince"] <= proof["before"] else "taken_wait"

    def _end_wait(self, owner, at, row):
        """The holder's code is there after all: the wait ends, and so do the warnings that began with it."""
        code = dict(self.domain_codes.get((owner, at), {}))
        since = code.pop("missedSince", None)
        if since:
            self.domain_codes[(owner, at)] = code
            for k in [k for k, r in self.domains.items() if k[0] == owner and r.get("failingSince") == since]:
                self.domains[k] = {field: v for field, v in self.domains[k].items() if field != "failingSince"}
                self._tell(k, row, "found_again", False)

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

    def release(self, table, key, was=None):
        """Remove ``key``; with ``was``, only a row that still says what it said when it was read."""
        with self._lock:
            self._check()
            if was is None or getattr(self, table).get(key) == was:
                getattr(self, table).pop(key, None)
