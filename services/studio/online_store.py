"""Storage of the online judge demo (WEB-062, ADR-0141): spaces, their answers and the AI spending ledger, in SQLite.

One process and one connection, every statement under one lock. A cookie is stored only as its digest. Nothing here is
logged. Stored answers are untrusted: the caller reads them through `Session.from_dict`."""
from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import threading
import time
from dataclasses import dataclass
from typing import Any, Optional

DAY = 86_400
SEEN = 60  # a visit is written down once a minute: every request asks for its space, and a write costs far more than a read


class LimitReached(Exception):
    """A daily limit is used up."""


class SourceLimitReached(LimitReached):
    """One address opened its share of the day's spaces."""


class SpendRefused(Exception):
    """This AI call could pass a spending limit, so it is not sent. `limit` names which one."""

    def __init__(self, limit: str = ""):
        super().__init__(limit)
        self.limit = limit


@dataclass(frozen=True)
class Limits:
    space_micro_usd: int = 250_000
    source_micro_usd: int = 1_000_000  # all spaces one address opened on one day
    day_micro_usd: int = 3_000_000
    total_micro_usd: int = 50_000_000
    messages_per_day: int = 60      # one space
    new_spaces_per_day: int = 1000
    source_spaces_per_day: int = 40  # one address: a shared office fits, one person cannot fill the day
    keep_days: int = 30


class Store:
    def __init__(self, path: str, limits: Limits = Limits(), clock=time.time, gate: str = ""):
        self.gate = gate  # the caller's digest of the passcode: with another one, no earlier cookie opens a space
        self.limits, self._clock, self._lock = limits, clock, threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.execute("PRAGMA secure_delete = ON")  # deleted answers are overwritten, not only unlinked
        self._db.executescript("""
            CREATE TABLE IF NOT EXISTS spaces (id TEXT PRIMARY KEY, token TEXT NOT NULL UNIQUE, created INTEGER NOT NULL,
                source TEXT NOT NULL, seen INTEGER NOT NULL, stamp TEXT, answers TEXT, day INTEGER NOT NULL DEFAULT 0, messages INTEGER NOT NULL DEFAULT 0,
                practice TEXT, practice_seal TEXT, approvals TEXT, approvals_seal TEXT);
            CREATE TABLE IF NOT EXISTS opened (day INTEGER PRIMARY KEY, count INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS sources (day INTEGER NOT NULL, source TEXT NOT NULL, count INTEGER NOT NULL,
                PRIMARY KEY (day, source));
            CREATE TABLE IF NOT EXISTS alerts (day INTEGER NOT NULL, kind TEXT NOT NULL, tries INTEGER NOT NULL,
                sent INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (day, kind));
            CREATE TABLE IF NOT EXISTS spend (id INTEGER PRIMARY KEY, space TEXT NOT NULL, day INTEGER NOT NULL,
                micro_usd INTEGER NOT NULL);""")
        there = {row[1] for row in self._db.execute("PRAGMA table_info(spaces)")}
        for column in ("practice", "practice_seal", "approvals", "approvals_seal"):  # a disk of an earlier version has its table without them
            if column not in there:
                self._db.execute(f"ALTER TABLE spaces ADD COLUMN {column} TEXT")

    def _hash(self, token: str) -> str:
        return hashlib.sha256(f"{self.gate}.{token}".encode("utf-8")).hexdigest()

    def _now(self) -> int:
        return int(self._clock())

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # ----- spaces ------------------------------------------------------------------------------------------------
    def open_space(self, source: str) -> tuple:
        """(space id, cookie value) of a new space. The cookie value exists only in this return value. `source` is the
        caller's keyed digest of the visitor's address for today, never the address."""
        now = self._now()
        sid, token = secrets.token_hex(12), secrets.token_urlsafe(32)
        with self._lock:
            row = self._db.execute("SELECT count FROM opened WHERE day = ?", (now // DAY,)).fetchone()
            if row and row[0] >= self.limits.new_spaces_per_day:
                raise LimitReached()
            self._db.execute("DELETE FROM sources WHERE day < ?", (now // DAY,))
            row = self._db.execute("SELECT count FROM sources WHERE day = ? AND source = ?", (now // DAY, source)).fetchone()
            if row and row[0] >= self.limits.source_spaces_per_day:
                raise SourceLimitReached()
            self._db.execute("INSERT INTO sources VALUES (?, ?, 1) ON CONFLICT(day, source) DO UPDATE SET count = count + 1",
                             (now // DAY, source))
            self._db.execute("INSERT INTO opened VALUES (?, 1) ON CONFLICT(day) DO UPDATE SET count = count + 1", (now // DAY,))
            self._db.execute("INSERT INTO spaces (id, token, created, source, seen) VALUES (?, ?, ?, ?, ?)",
                             (sid, self._hash(token), now, source, now))
        return sid, token

    def space_of(self, token: Any) -> Optional[str]:
        if not isinstance(token, str) or not 20 <= len(token) <= 100 or not token.isascii():
            return None
        now = self._now()
        with self._lock:
            row = self._db.execute("SELECT id, seen FROM spaces WHERE token = ? AND seen > ?",
                                   (self._hash(token), now - self.limits.keep_days * DAY)).fetchone()
            if row is None:
                return None
            if now - row[1] >= SEEN:
                self._db.execute("UPDATE spaces SET seen = ? WHERE id = ?", (now, row[0]))
            return row[0]

    def count_message(self, sid: str) -> None:
        """Counts one message of the space, or raises LimitReached."""
        today = self._now() // DAY
        with self._lock:
            done = self._db.execute(
                "UPDATE spaces SET messages = CASE WHEN day = ? THEN messages + 1 ELSE 1 END, day = ? "
                "WHERE id = ? AND (day <> ? OR messages < ?)", (today, today, sid, today, self.limits.messages_per_day))
            if done.rowcount != 1:
                raise LimitReached()

    def save(self, sid: str, answers: dict, stamp: Optional[str]) -> None:
        with self._lock:
            self._db.execute("UPDATE spaces SET answers = ?, stamp = ? WHERE id = ?",
                             (json.dumps(answers, ensure_ascii=True), stamp, sid))

    def load(self, sid: str) -> tuple:
        """(answers or None, creation time of the draft or None)."""
        with self._lock:
            row = self._db.execute("SELECT answers, stamp FROM spaces WHERE id = ?", (sid,)).fetchone()
        try:
            return (json.loads(row[0]) if row and row[0] else None), (row[1] if row else None)
        except ValueError:
            return None, None

    def keep_practice(self, sid: str, answer=None, seal=None, approvals=None, approvals_seal=None) -> None:
        """The one practice company of the space and the ids approved in it, together or not at all; without values both are
        deleted. They live in the space's own row, so they are deleted with it."""
        with self._lock:
            self._db.execute("UPDATE spaces SET practice = ?, practice_seal = ?, approvals = ?, approvals_seal = ? WHERE id = ?",
                             (answer, seal, approvals, approvals_seal, sid))

    def practice(self, sid: str) -> tuple:
        """(answer, seal, approved ids, their seal), each None when there is none. Untrusted: the caller checks the seals."""
        with self._lock:
            row = self._db.execute("SELECT practice, practice_seal, approvals, approvals_seal FROM spaces WHERE id = ?", (sid,)).fetchone()
        return row or (None, None, None, None)

    def erase(self, sid: str) -> None:
        """Deletes the answers and the practice company at once. The counts and the AI cost stay, so starting again does not reset a limit."""
        with self._lock:
            self._db.execute("UPDATE spaces SET answers = NULL, stamp = NULL WHERE id = ?", (sid,))
            self.keep_practice(sid)

    def close_space(self, sid: str) -> None:
        """`erase`, and no cookie opens the space any more. The row stays until it is purged: its AI cost still counts for its address."""
        with self._lock:
            self.erase(sid)
            self._db.execute("UPDATE spaces SET token = ? WHERE id = ?", (self._hash(secrets.token_urlsafe(32)), sid))

    def count(self) -> int:
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM spaces").fetchone()[0]

    def purge(self) -> list:
        """Deletes spaces not seen for `keep_days`; the ids deleted."""
        cut = self._now() - self.limits.keep_days * DAY
        with self._lock:
            gone = [r[0] for r in self._db.execute("SELECT id FROM spaces WHERE seen <= ?", (cut,))]
            self._db.execute("DELETE FROM spaces WHERE seen <= ?", (cut,))
        return gone

    # ----- AI spending -------------------------------------------------------------------------------------------
    def spent(self, sid: Optional[str] = None) -> int:
        sql, args = "SELECT COALESCE(SUM(micro_usd), 0) FROM spend", ()
        with self._lock:
            return self._db.execute(sql + (" WHERE space = ?" if sid else ""), (sid,) if sid else args).fetchone()[0]

    def hold(self, sid: str, worst: int) -> int:
        """Charges the most one call can cost before it is sent, so calls at the same time, or a crash, cannot pass a
        limit. `settle` corrects it afterwards; a hold that is never settled stays charged."""
        if type(worst) is not int or worst <= 0:
            raise SpendRefused()
        today = self._now() // DAY
        with self._lock:
            source = self._db.execute(
                "SELECT COALESCE(SUM(micro_usd), 0) FROM spend WHERE space IN (SELECT id FROM spaces WHERE source = "
                "(SELECT source FROM spaces WHERE id = ?))", (sid,)).fetchone()[0]
            space, day, total = self._db.execute(
                "SELECT COALESCE(SUM(CASE WHEN space = ? THEN micro_usd END), 0), "
                "COALESCE(SUM(CASE WHEN day = ? THEN micro_usd END), 0), COALESCE(SUM(micro_usd), 0) FROM spend",
                (sid, today)).fetchone()
            lim = self.limits
            for name, used, most in (("total", total, lim.total_micro_usd), ("day", day, lim.day_micro_usd),
                                     ("source", source, lim.source_micro_usd), ("space", space, lim.space_micro_usd)):
                if used + worst > most:
                    raise SpendRefused(name)
            return self._db.execute("INSERT INTO spend (space, day, micro_usd) VALUES (?, ?, ?)", (sid, today, worst)).lastrowid

    # ----- alerts ------------------------------------------------------------------------------------------------
    def claim_alert(self, kind: str, tries: int) -> bool:
        """True when today's message about this limit is still to be sent, and counts the try."""
        today = self._now() // DAY
        with self._lock:
            return self._db.execute(
                "INSERT INTO alerts (day, kind, tries) VALUES (?, ?, 1) ON CONFLICT(day, kind) DO UPDATE SET tries = tries + 1 "
                "WHERE sent = 0 AND tries < ?", (today, kind, tries)).rowcount == 1

    def alert_sent(self, kind: str) -> None:
        with self._lock:
            self._db.execute("UPDATE alerts SET sent = 1 WHERE day = ? AND kind = ?", (self._now() // DAY, kind))

    def settle(self, hold: int, cost: int) -> None:
        with self._lock:
            self._db.execute("UPDATE spend SET micro_usd = ? WHERE id = ?", (cost, hold))
