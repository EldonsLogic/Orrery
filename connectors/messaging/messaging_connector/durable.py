"""Durable webhook state (contract section 8 items 2 and 3; validator rules 26, 33 to 37).

SQLite file store. ``dedup.dedupKey`` is a PRIMARY KEY, so a double apply fails on the constraint (the backstop the
contract requires because in-transaction re-reads can miss each other under READ COMMITTED). The sends registry, the
idempotency keys of the sends, the parked statuses, the undated-STOP evidence and the withdrawn-message marks live in
the same file, so the park/register/apply steps are single transactions. An in-memory database is refused
(``dedupStore: durable``). The file is made only by the explicit setup step ``DurableStore.create``; opening a missing
file is refused, so a lost store stops inbound processing, also after a restart (review M5).
"""
import os
import sqlite3
from pathlib import Path
from contextlib import contextmanager

from .contract import Refused, instant


def fixed(t):
    """Fixed-width UTC text (6 fraction digits), so SQL text order is instant order (rule 32)."""
    return instant(t).strftime("%Y-%m-%dT%H:%M:%S.%fZ")

RANK = {"accepted": 1, "sent": 2, "delivered": 3, "read": 4, "failed": 5, "expired": 5}
DELIVERED = ("delivered", "read")
FAILED = ("failed", "expired")


def moves_to(current, status):
    """A status moves forward by rank, except that a late failed or expired never replaces delivered or read (L5)."""
    if current is None:
        return True
    if current in DELIVERED and status in FAILED:
        return False
    return RANK[status] > RANK[current]
SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS dedup (dedupKey TEXT PRIMARY KEY, firstReceivedAt TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS stop_evidence (dedupKey TEXT PRIMARY KEY, firstReceivedAt TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sends (messageId TEXT PRIMARY KEY, tenantId TEXT NOT NULL, channel TEXT NOT NULL,
  channelAccountRef TEXT NOT NULL, providerMessageId TEXT NOT NULL, status TEXT, metered INTEGER NOT NULL DEFAULT 0,
  UNIQUE (channelAccountRef, providerMessageId));
CREATE TABLE IF NOT EXISTS parked (id INTEGER PRIMARY KEY AUTOINCREMENT, channelAccountRef TEXT NOT NULL,
  providerMessageId TEXT NOT NULL, tenantId TEXT NOT NULL, channel TEXT NOT NULL, status TEXT NOT NULL,
  dedupKey TEXT NOT NULL UNIQUE, costMicroUsd INTEGER, parkedAt TEXT NOT NULL, expiresAt TEXT NOT NULL);
"""
# 0.3.0: marks of withdrawn messages (rule 50, contract.withdrawal_mark), for a message that comes after its deletion;
# and the idempotency key of every send (section 3), one key space per tenant, never purged
SQL_0_3_0 = """
CREATE TABLE IF NOT EXISTS withdrawn (mark TEXT PRIMARY KEY, firstReceivedAt TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS send_keys (tenantId TEXT NOT NULL, idempotencyKey TEXT NOT NULL, payloadHash TEXT NOT NULL,
  state TEXT NOT NULL CHECK (state IN ('in_progress', 'outcome_unknown', 'done')), messageId TEXT,
  providerMessageId TEXT, claimedAt TEXT NOT NULL, PRIMARY KEY (tenantId, idempotencyKey));
PRAGMA user_version = 1;
"""
MAX_PARKED_PER_ACCOUNT = 1000


class StoreUnavailable(Exception):
    pass


def _durable_path(path):
    if not path or str(path) == ":memory:" or str(path).startswith("file:"):
        raise Refused("dedup_store_not_durable")
    return Path(path).resolve()


class DurableStore:
    @classmethod
    def create(cls, path):
        """Setup step: make a new store file. Refused when one exists, so setup never hides a lost or replaced file."""
        p = _durable_path(path)
        if p.exists():
            raise Refused("store_exists")
        db = sqlite3.connect(str(p), isolation_level=None)
        try:
            db.executescript(SCHEMA_SQL + SQL_0_3_0)
        finally:
            db.close()
        return cls(p)

    def __init__(self, path):
        p = _durable_path(path)
        self.path = str(p)
        try:
            # mode=rw never creates the file: a missing store is refused instead of silently starting empty
            self._db = sqlite3.connect(p.as_uri() + "?mode=rw", uri=True, isolation_level=None)
            tables = {r[0] for r in self._db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            if (self._db.execute("PRAGMA user_version").fetchone()[0] == 0
                    and {"dedup", "stop_evidence", "sends", "parked"} <= tables):
                self._db.executescript(SQL_0_3_0)   # a complete file made before 0.3.0 gets the new tables once
                tables |= {"withdrawn", "send_keys"}
        except sqlite3.Error:
            raise StoreUnavailable("dedup store missing")
        if not {"dedup", "stop_evidence", "sends", "parked", "withdrawn", "send_keys"} <= tables:
            raise StoreUnavailable("dedup store incomplete")
        self.applied = []   # (messageId, status) in apply order, for audit and tests
        self.dropped = []   # (channelAccountRef, providerMessageId, status) dropped as MSG-013 after expiry
        self.meter = []     # meter.message_sent events: once per messageId

    def _check(self):
        if not os.path.exists(self.path):
            raise StoreUnavailable("dedup store lost")

    @contextmanager
    def tx(self):
        self._check()
        self._db.execute("BEGIN IMMEDIATE")
        try:
            yield self._db
            self._db.execute("COMMIT")
        except BaseException:
            self._db.execute("ROLLBACK")
            raise

    # --- inbound dedup -------------------------------------------------------------------------------------------
    def claim_inbound(self, dedup_key, received_at):
        """True when the key is new (and is now recorded); False for a repeat."""
        with self.tx() as db:
            try:
                db.execute("INSERT INTO dedup VALUES (?, ?)", (dedup_key, fixed(received_at)))
                return True
            except sqlite3.IntegrityError:
                return False

    def seen_inbound(self, dedup_key):
        self._check()
        return self._db.execute("SELECT 1 FROM dedup WHERE dedupKey = ?", (dedup_key,)).fetchone() is not None

    def release_inbound(self, dedup_key):
        """Undo a claim whose message was not honoured, so the provider's retry is processed."""
        with self.tx() as db:
            db.execute("DELETE FROM dedup WHERE dedupKey = ?", (dedup_key,))

    def first_receipt(self, dedup_key):
        self._check()
        row = self._db.execute("SELECT firstReceivedAt FROM stop_evidence WHERE dedupKey = ?", (dedup_key,)).fetchone()
        return row[0] if row else None

    def keep_stop_evidence(self, dedup_key, received_at):
        """rule 37: the first receipt of an opt-out (dated or not, 0.2.0) is kept as long as the consent records; returns it."""
        with self.tx() as db:
            db.execute("INSERT OR IGNORE INTO stop_evidence VALUES (?, ?)", (dedup_key, fixed(received_at)))
            row = db.execute("SELECT firstReceivedAt FROM stop_evidence WHERE dedupKey = ?", (dedup_key,)).fetchone()
            return row[0]

    def keep_withdrawal(self, mark, received_at):
        with self.tx() as db:
            db.execute("INSERT OR IGNORE INTO withdrawn VALUES (?, ?)", (mark, fixed(received_at)))

    def is_withdrawn(self, mark):
        self._check()
        return self._db.execute("SELECT 1 FROM withdrawn WHERE mark = ?", (mark,)).fetchone() is not None

    def purge_dedup(self, older_than):
        """Evict dedup keys and withdrawal marks first received before ``older_than`` (now minus dedupRetentionHours,
        see ``Connector.purge``); STOP evidence stays."""
        with self.tx() as db:
            db.execute("DELETE FROM dedup WHERE firstReceivedAt < ?", (fixed(older_than),))
            db.execute("DELETE FROM withdrawn WHERE firstReceivedAt < ?", (fixed(older_than),))

    # --- sends registry and statuses -----------------------------------------------------------------------------
    def _apply(self, db, message_id, status, dedup_key, cost, at_text):
        try:
            db.execute("INSERT INTO dedup VALUES (?, ?)", (dedup_key, fixed(at_text)))
        except sqlite3.IntegrityError:
            return False  # a replay: dropped, never applied twice
        cur = db.execute("SELECT status, metered FROM sends WHERE messageId = ?", (message_id,)).fetchone()
        if moves_to(cur[0], status):
            db.execute("UPDATE sends SET status = ? WHERE messageId = ?", (status, message_id))
        if cost is not None and not cur[1]:
            db.execute("UPDATE sends SET metered = 1 WHERE messageId = ?", (message_id,))
            self.meter.append({"type": "meter.message_sent", "messageId": message_id, "costMicroUsd": cost})
        self.applied.append((message_id, status))
        return True

    def claim_send(self, tenant, key, payload_hash, now_text):
        """None when the key is new and is now claimed for one send; else what is known of the send that holds it."""
        with self.tx() as db:
            row = db.execute("SELECT payloadHash, state, messageId, providerMessageId FROM send_keys WHERE tenantId = ? "
                             "AND idempotencyKey = ?", (tenant, key)).fetchone()
            if row is not None:
                return dict(zip(("payloadHash", "state", "messageId", "providerMessageId"), row))
            db.execute("INSERT INTO send_keys (tenantId, idempotencyKey, payloadHash, state, claimedAt) "
                       "VALUES (?, ?, ?, 'in_progress', ?)", (tenant, key, payload_hash, fixed(now_text)))
            return None

    def release_send(self, tenant, key):
        """Free a claimed key, only when it is certain that nothing was sent under it."""
        with self.tx() as db:
            db.execute("DELETE FROM send_keys WHERE tenantId = ? AND idempotencyKey = ? AND state = 'in_progress'",
                       (tenant, key))

    def mark_unknown(self, tenant, key):
        with self.tx() as db:
            db.execute("UPDATE send_keys SET state = 'outcome_unknown' WHERE tenantId = ? AND idempotencyKey = ? AND "
                       "state = 'in_progress'", (tenant, key))

    def register_send(self, message_id, tenant, channel, account, provider_message_id, now_text, key=None):
        """Records the provider's id and closes the send's idempotency key (left open when none is named); in the same
        transaction reads and applies parked rows under the same provider id."""
        with self.tx() as db:
            db.execute("INSERT INTO sends (messageId, tenantId, channel, channelAccountRef, providerMessageId) "
                       "VALUES (?, ?, ?, ?, ?)", (message_id, tenant, channel, account, provider_message_id))
            db.execute("UPDATE send_keys SET state = 'done', messageId = ?, providerMessageId = ? WHERE tenantId = ? AND "
                       "idempotencyKey = ?", (message_id, provider_message_id, tenant, key))
            self._release(db, account, provider_message_id, now_text)

    def _release(self, db, account, pmid, at_text):
        send = db.execute("SELECT messageId, tenantId, channel FROM sends WHERE channelAccountRef = ? AND "
                          "providerMessageId = ?", (account, pmid)).fetchone()
        if send is None:
            return
        rows = db.execute("SELECT id, tenantId, channel, status, dedupKey, costMicroUsd FROM parked WHERE "
                          "channelAccountRef = ? AND providerMessageId = ? ORDER BY id", (account, pmid)).fetchall()
        for rid, tenant, channel, status, dkey, cost in rows:
            if (tenant, channel) == (send[1], send[2]):
                self._apply(db, send[0], status, dkey, cost, at_text)
            else:
                self.dropped.append((account, pmid, status))
            db.execute("DELETE FROM parked WHERE id = ?", (rid,))

    def lookup_send(self, account, pmid):
        self._check()
        row = self._db.execute("SELECT messageId, tenantId, channel, channelAccountRef, providerMessageId FROM sends "
                               "WHERE channelAccountRef = ? AND providerMessageId = ?", (account, pmid)).fetchone()
        return None if row is None else dict(zip(("messageId", "tenantId", "channel", "channelAccountRef",
                                                  "providerMessageId"), row))

    def status_callback(self, tenant, channel, account, pmid, status, dedup_key, cost, now_text, expires_text):
        """Apply a verified status for a known send, or park it; the park write re-reads the registry in the same
        transaction (rule 35). Returns 'applied', 'duplicate', 'parked' or 'mismatch' (MSG-013)."""
        with self.tx() as db:
            if db.execute("SELECT 1 FROM dedup WHERE dedupKey = ?", (dedup_key,)).fetchone():
                return "duplicate"
            if db.execute("SELECT 1 FROM parked WHERE dedupKey = ?", (dedup_key,)).fetchone():
                return "duplicate"   # a replay of a parked status never adds a row (review Low 4)
            send = db.execute("SELECT messageId, tenantId, channel FROM sends WHERE channelAccountRef = ? AND "
                              "providerMessageId = ?", (account, pmid)).fetchone()
            if send is not None:
                if (send[1], send[2]) != (tenant, channel):
                    return "mismatch"
                return "applied" if self._apply(db, send[0], status, dedup_key, cost, now_text) else "duplicate"
            n = db.execute("SELECT COUNT(*) FROM parked WHERE channelAccountRef = ?", (account,)).fetchone()[0]
            if n >= MAX_PARKED_PER_ACCOUNT:
                return "mismatch"
            db.execute("INSERT INTO parked (channelAccountRef, providerMessageId, tenantId, channel, status, dedupKey, "
                       "costMicroUsd, parkedAt, expiresAt) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (account, pmid, tenant, channel, status, dedup_key, cost, fixed(now_text), fixed(expires_text)))
            self._release(db, account, pmid, now_text)   # re-read inside the same transaction
            return "parked"

    def sweep(self, sweep_started_text):
        """Reconciliation sweep (mandatory): applies parked rows whose send is now recorded; drops, as MSG-013, only
        rows whose age limit passed before this sweep began and which still have no send."""
        with self.tx() as db:
            keys = db.execute("SELECT DISTINCT channelAccountRef, providerMessageId FROM parked").fetchall()
            for account, pmid in keys:
                self._release(db, account, pmid, sweep_started_text)
            expired = db.execute("SELECT id, channelAccountRef, providerMessageId, status FROM parked WHERE "
                                 "expiresAt < ?", (fixed(sweep_started_text),)).fetchall()
            for rid, account, pmid, status in expired:
                self.dropped.append((account, pmid, status))
                db.execute("DELETE FROM parked WHERE id = ?", (rid,))

    def parked_count(self):
        self._check()
        return self._db.execute("SELECT COUNT(*) FROM parked").fetchone()[0]

    def send_status(self, message_id):
        self._check()
        row = self._db.execute("SELECT status FROM sends WHERE messageId = ?", (message_id,)).fetchone()
        return row[0] if row else None
