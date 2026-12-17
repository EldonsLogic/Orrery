"""Durable deduplication for business writes (Q-613, ADR-0069 2.14, tool-api.md section 6).

One sqlite file owned by the Tool API service. The key is (tenant, tool, Idempotency-Key); the row also binds the first
authenticated subject and the input hash. `reserve` inserts the key atomically before any effect runs, so concurrent
calls with one key produce one effect. A different subject or different input gets `conflict` and no stored content.
Entries live at least 24 hours (injected clock). The engine is never re-sent a request whose key is stored, even when
its first outcome was unknown (4.2): the stored outcome, or `in_progress`, is returned. Local demo store: stored
results are business data at rest, so the file path belongs on the tenant's own volume (production: tenant database)."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time

MIN_TTL_S = 24 * 3600


class DedupError(Exception):
    """The store cannot be used. Callers fail closed."""


class DedupStore:
    def __init__(self, path: str, *, ttl_s: int = 48 * 3600, stuck_after_s: int = 600, clock=time.time):
        if not isinstance(ttl_s, int) or ttl_s < MIN_TTL_S:
            raise ValueError("ttl_s must be an integer of at least 24 hours")
        self._path, self._ttl, self._clock = path, ttl_s, clock
        self.stuck_after_s = stuck_after_s  # a pending row older than this is an unknown outcome, not a retry
        self._lock = threading.Lock()
        if path != ":memory:":
            try:
                os.close(os.open(path, os.O_CREAT | os.O_RDWR, 0o600))  # business data at rest: owner only, WAL and SHM inherit it
                os.chmod(path, 0o600)  # also tightens a file that already exists
            except OSError as e:
                raise DedupError(type(e).__name__) from None
        c = self._conn()
        try:
            c.execute("CREATE TABLE IF NOT EXISTS dedup (tenant TEXT NOT NULL, tool TEXT NOT NULL, key TEXT NOT NULL, "
                      "subject TEXT NOT NULL, input_hash TEXT NOT NULL, state TEXT NOT NULL, result TEXT, "
                      "expires REAL NOT NULL, created REAL NOT NULL, PRIMARY KEY (tenant, tool, key))")
        except sqlite3.Error as e:
            raise DedupError(type(e).__name__) from None
        finally:
            c.close()

    def _conn(self):
        try:
            c = sqlite3.connect(self._path, timeout=10, isolation_level=None)
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA synchronous=FULL")  # a committed reservation survives power loss
            return c
        except sqlite3.Error as e:
            raise DedupError(type(e).__name__) from None

    def close(self) -> None:
        pass  # a connection is opened per operation

    def reserve(self, tenant: str, tool: str, key: str, subject: str, input_hash: str):
        """Returns ("new", None), ("replay", result), ("in_progress", None), ("unknown", None) or ("conflict", None).
        `unknown`: a pending row older than `stuck_after_s`; the outcome is not known and nothing is re-sent."""
        now = self._clock()
        try:
            with self._lock:
                c = self._conn()
                try:
                    c.execute("BEGIN IMMEDIATE")
                    # done rows only: a pending row is an unknown outcome and is never forgotten, so it is never re-sent (4.2)
                    c.execute("DELETE FROM dedup WHERE expires <= ? AND state = 'done'", (now,))
                    row = c.execute("SELECT subject, input_hash, state, result, created FROM dedup WHERE tenant=? AND tool=? AND key=?",
                                    (tenant, tool, key)).fetchone()
                    if row is None:
                        c.execute("INSERT INTO dedup VALUES (?,?,?,?,?, 'pending', NULL, ?, ?)",
                                  (tenant, tool, key, subject, input_hash, now + self._ttl, now))
                        c.execute("COMMIT")
                        return "new", None
                    c.execute("COMMIT")
                finally:
                    c.close()
        except sqlite3.Error as e:
            raise DedupError(type(e).__name__) from None
        subj, h, state, result, created = row
        if subj != subject or h != input_hash:
            return "conflict", None
        if state == "done":
            return "replay", json.loads(result)
        if state == "unknown":
            return "unknown", None  # a recorded unknown outcome: never expires, never re-sent
        return ("unknown", None) if now - created > self.stuck_after_s else ("in_progress", None)

    def mark_unknown(self, tenant: str, tool: str, key: str) -> None:
        """The engine may have posted and the outcome is not known: the row keeps its key for ever (only `done` rows expire)."""
        try:
            with self._lock:
                c = self._conn()
                try:
                    cur = c.execute("UPDATE dedup SET state='unknown', result=NULL WHERE tenant=? AND tool=? AND key=? AND state='pending'",
                                    (tenant, tool, key))
                    if cur.rowcount != 1:
                        raise DedupError("row_missing")
                finally:
                    c.close()
        except sqlite3.Error as e:
            raise DedupError(type(e).__name__) from None

    def finish(self, tenant: str, tool: str, key: str, result: dict) -> None:
        try:
            with self._lock:
                c = self._conn()
                try:
                    cur = c.execute("UPDATE dedup SET state='done', result=? WHERE tenant=? AND tool=? AND key=? AND state='pending'",
                                    (json.dumps(result, sort_keys=True), tenant, tool, key))
                    if cur.rowcount != 1:
                        raise DedupError("row_missing")
                finally:
                    c.close()
        except sqlite3.Error as e:
            raise DedupError(type(e).__name__) from None

    def stuck_pending(self, tenant: str) -> int:
        """Recorded unknown outcomes plus pending rows past `stuck_after_s`: unknown outcomes that need a human (ADR-0069 2.12)."""
        try:
            c = self._conn()
            try:
                return c.execute("SELECT COUNT(*) FROM dedup WHERE tenant=? AND (state='unknown' OR (state='pending' AND created <= ?))",
                                 (tenant, self._clock() - self.stuck_after_s)).fetchone()[0]
            finally:
                c.close()
        except sqlite3.Error as e:
            raise DedupError(type(e).__name__) from None
