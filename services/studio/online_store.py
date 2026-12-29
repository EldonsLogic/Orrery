"""Storage of the online judge demo (WEB-062, ADR-0141): spaces, their answers and the AI spending ledger, in SQLite.

One process and one connection, every statement under one lock. A second process cannot open the file: `Store` raises, so
the service does not start (ADR-0141, "one process serves everyone"). A cookie is stored only as its digest. Nothing here is
logged. Stored answers are untrusted: the caller reads them through `Session.from_dict`."""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, Optional

DAY = 86_400
SEEN = 60  # a visit is written down once a minute: every request asks for its space, and a write costs far more than a read
MOST = 400_000  # characters of one saved text: the interview with its conversation, or the practice company
RUNNING = 50  # seconds: every AI call has ended by then (demo_ai.TIMEOUT_S), so money that is still set aside will not come back
EMPTY = "answers = NULL, stamp = NULL, practice = NULL, practice_seal = NULL, approvals = NULL, approvals_seal = NULL"


class LimitReached(Exception):
    """A daily limit is used up."""


class SourceLimitReached(LimitReached):
    """One address opened its share of the day's spaces."""


class SpendRefused(Exception):
    """This AI call is not sent: it could pass a spending limit, or the ledger cannot tell. `limit` is the name of that limit,
    "store" after a database error, or "" for an unknown space or a wrong amount. `soon`: the money is only set aside for calls
    that are running now, so it may be free again in a moment."""

    def __init__(self, limit: str = "", soon: bool = False):
        super().__init__(limit)
        self.limit, self.soon = limit, soon


@dataclass(frozen=True)
class Limits:
    space_micro_usd: int = 250_000
    source_micro_usd: int = 1_000_000  # one address: what it spends today, and what all spaces it opened on one day may spend
    day_micro_usd: int = 3_000_000
    total_micro_usd: int = 50_000_000
    messages_per_day: int = 60      # one space
    picks_per_day: int = 20         # one space: typed questions that the AI reads, inside the messages of the day
    new_spaces_per_day: int = 1000
    source_spaces_per_day: int = 40  # one address: a shared office fits, one person cannot fill the day
    keep_days: int = 30


class Store:
    def __init__(self, path: str, limits: Limits = Limits(), clock=time.time, gate: str = ""):
        self._held, self._lost = deque(), 0  # (when, number) of the last holds, and the last number that is older than RUNNING
        self.gate = gate  # the caller's digest of the passcode: with another one, no earlier cookie opens a space
        self.limits, self._clock, self._lock = limits, clock, threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        if path != ":memory:":
            os.chmod(path, 0o600)  # SQLite gives its journal file the same mode
        self._db.execute("PRAGMA secure_delete = ON")  # deleted answers are overwritten, not only unlinked
        self._db.execute("PRAGMA journal_mode = TRUNCATE")  # under a kept lock the usual mode leaves them in the journal file
        # The lock taken here is kept until `close` or the end of the process, however it ends. A second one waits 5 seconds, then raises.
        self._db.executescript("""
            BEGIN EXCLUSIVE;
            PRAGMA locking_mode = EXCLUSIVE;
            CREATE TABLE IF NOT EXISTS spaces (id TEXT PRIMARY KEY, token TEXT NOT NULL UNIQUE, created INTEGER NOT NULL,
                source TEXT NOT NULL, seen INTEGER NOT NULL, stamp TEXT, answers TEXT, day INTEGER NOT NULL DEFAULT 0, messages INTEGER NOT NULL DEFAULT 0, picks INTEGER NOT NULL DEFAULT 0,
                practice TEXT, practice_seal TEXT, approvals TEXT, approvals_seal TEXT, closed INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS opened (day INTEGER PRIMARY KEY, count INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS sources (day INTEGER NOT NULL, source TEXT NOT NULL, count INTEGER NOT NULL,
                PRIMARY KEY (day, source));
            CREATE TABLE IF NOT EXISTS alerts (day INTEGER NOT NULL, kind TEXT NOT NULL, tries INTEGER NOT NULL,
                sent INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (day, kind));
            CREATE TABLE IF NOT EXISTS spend (id INTEGER PRIMARY KEY, space TEXT NOT NULL, day INTEGER NOT NULL,
                micro_usd INTEGER NOT NULL, settled INTEGER NOT NULL DEFAULT 0, source TEXT NOT NULL DEFAULT '');
            COMMIT;""")
        flag = "INTEGER NOT NULL DEFAULT 0"
        for table, column, kind in (("spaces", "practice", "TEXT"), ("spaces", "practice_seal", "TEXT"), ("spaces", "approvals", "TEXT"),
                                    ("spaces", "approvals_seal", "TEXT"), ("spaces", "closed", flag), ("spaces", "picks", flag), ("spend", "settled", flag),
                                    ("spend", "source", "TEXT NOT NULL DEFAULT ''")):
            if column not in {row[1] for row in self._db.execute(f"PRAGMA table_info({table})")}:  # a disk of an earlier version
                self._db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
        self._db.execute("UPDATE spend SET settled = 1 WHERE settled = 0")  # calls of an earlier run: nobody settles them now, so they stay charged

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

    def count_message(self, sid: str, chat: bool = False) -> None:
        """Counts one message, build or approval of the space, or raises LimitReached. A chat message shares the day's messages with
        the questions the AI read. A build or an approval doesn't, so no question can take its place."""
        self._count(sid, "messages", "picks", "messages + picks < ?" if chat else "messages < ?", self.limits.messages_per_day)

    def count_pick(self, sid: str) -> None:
        """Counts one typed question for the AI, or raises LimitReached."""
        self._count(sid, "picks", "messages", "messages + picks < ? AND picks < ?", self.limits.messages_per_day, self.limits.picks_per_day)

    def _count(self, sid: str, one: str, other: str, room: str, *most: int) -> None:
        today = self._now() // DAY
        with self._lock:
            done = self._db.execute(
                f"UPDATE spaces SET {one} = CASE WHEN day = ? THEN {one} + 1 ELSE 1 END, {other} = CASE WHEN day = ? THEN {other} ELSE 0 END, day = ? "
                f"WHERE id = ? AND (day <> ? OR ({room}))", (today, today, today, sid, today, *most))
            if done.rowcount != 1:
                raise LimitReached()

    def save(self, sid: str, answers: dict, stamp: Optional[str]) -> None:
        """Nothing is written after `close_space`, nor over MOST characters (ValueError; counted as typed: in the file an
        Arabic letter takes six). After Start again (`erase`) a late answer is still taken: the service must stop it."""
        if len(json.dumps(answers, ensure_ascii=False)) > MOST:
            raise ValueError("the saved interview is too long")
        with self._lock:
            self._db.execute("UPDATE spaces SET answers = ?, stamp = ? WHERE id = ? AND closed = 0",
                             (json.dumps(answers, ensure_ascii=True), stamp, sid))

    def load(self, sid: str) -> tuple:
        """(answers or None, creation time of the draft or None)."""
        with self._lock:
            row = self._db.execute("SELECT answers, stamp FROM spaces WHERE id = ?", (sid,)).fetchone()
        try:
            return (json.loads(row[0]) if row and row[0] else None), (row[1] if row else None)
        except (ValueError, RecursionError):  # damaged, or nested too deeply
            return None, None

    def keep_practice(self, sid: str, answer=None, seal=None, approvals=None, approvals_seal=None) -> None:
        """The one practice company of the space and the ids approved in it, together or not at all; without values both are
        deleted. They live in the space's own row, so they are deleted with it. Refused as in `save`."""
        if any(len(text) > MOST for text in (answer, seal, approvals, approvals_seal) if text):
            raise ValueError("the practice company is too long")
        with self._lock:
            self._db.execute("UPDATE spaces SET practice = ?, practice_seal = ?, approvals = ?, approvals_seal = ? WHERE id = ? AND closed = 0",
                             (answer, seal, approvals, approvals_seal, sid))

    def practice(self, sid: str) -> tuple:
        """(answer, seal, approved ids, their seal), each None when there is none. Untrusted: the caller checks the seals."""
        with self._lock:
            row = self._db.execute("SELECT practice, practice_seal, approvals, approvals_seal FROM spaces WHERE id = ?", (sid,)).fetchone()
        return row or (None, None, None, None)

    def erase(self, sid: str) -> None:
        """Deletes the answers and the practice company at once. The counts and the AI cost stay, so starting again does not reset a limit."""
        with self._lock:
            self._db.execute(f"UPDATE spaces SET {EMPTY} WHERE id = ?", (sid,))

    def close_space(self, sid: str) -> None:
        """`erase`, and no cookie opens the space any more and nothing is saved in it. The row stays until it is purged: its AI
        cost still counts for its address."""
        with self._lock:
            self._db.execute(f"UPDATE spaces SET {EMPTY}, closed = 1, token = ? WHERE id = ?", (self._hash(secrets.token_urlsafe(32)), sid))

    def count(self) -> int:
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM spaces").fetchone()[0]

    def purge(self) -> list:
        """Deletes spaces not seen for `keep_days`, and what was kept per address for earlier days; the ids of the spaces."""
        now = self._now()
        cut = now - self.limits.keep_days * DAY
        with self._lock:
            self._db.execute("DELETE FROM sources WHERE day < ?", (now // DAY,))
            self._db.execute("UPDATE spend SET source = '' WHERE day < ? AND source <> ''", (now // DAY,))
            gone = [r[0] for r in self._db.execute("SELECT id FROM spaces WHERE seen <= ?", (cut,))]
            self._db.execute("DELETE FROM spaces WHERE seen <= ?", (cut,))
        return gone

    # ----- AI spending -------------------------------------------------------------------------------------------
    def spent(self, sid: Optional[str] = None) -> int:
        sql, args = "SELECT COALESCE(SUM(micro_usd), 0) FROM spend", ()
        with self._lock:
            return self._db.execute(sql + (" WHERE space = ?" if sid else ""), (sid,) if sid else args).fetchone()[0]

    def hold(self, sid: str, worst: int, source: str, turn: bool = True) -> int:
        """Charges the most one call can cost before it is sent, so calls at the same time, or a crash, cannot pass a
        limit. `settle` corrects it afterwards; a hold that is never settled stays charged. `source` is the digest for today of
        the address that asks: its share is counted by who spends today and also by who opened the space, whichever is more.
        Without `turn` somebody else waits for the same money, so nothing is charged and the refusal says whether to wait.
        SpendRefused means no call, also for a space without a row, a missing address, a full disk and any other database
        error; so does whatever else is raised here."""
        if type(worst) is not int or worst <= 0 or type(source) is not str or not source:
            raise SpendRefused()
        today = self._now() // DAY
        try:
            with self._lock:
                if self._db.execute("SELECT 1 FROM spaces WHERE id = ? AND closed = 0", (sid,)).fetchone() is None:
                    raise SpendRefused()
                passed = self._passed(sid, worst, source, today, False)
                if passed or not turn:
                    raise SpendRefused(passed, soon=not self._passed(sid, worst, source, today, True))
                hold = self._db.execute("INSERT INTO spend (space, day, micro_usd, source) VALUES (?, ?, ?, ?)", (sid, today, worst, source)).lastrowid
                self._held.append((self._now(), hold))
                return hold
        except sqlite3.Error as exc:
            raise SpendRefused("store") from exc

    def _passed(self, sid: str, worst: int, source: str, today: int, spent: bool) -> str:
        """The limit that `worst` more would pass, or "". `spent`: without what is set aside for the calls that are running."""
        while self._held and self._held[0][0] <= self._now() - RUNNING:
            self._lost = self._held.popleft()[1]
        counts = "(settled >= ? OR id <= ?)"
        opened = self._db.execute(
            f"SELECT COALESCE(SUM(micro_usd), 0) FROM spend WHERE {counts} AND space IN (SELECT id FROM spaces WHERE source = "
            "(SELECT source FROM spaces WHERE id = ?))", (spent, self._lost, sid)).fetchone()[0]
        space, here, day, total = self._db.execute(
            "SELECT COALESCE(SUM(CASE WHEN space = ? THEN micro_usd END), 0), "
            "COALESCE(SUM(CASE WHEN day = ? AND source = ? THEN micro_usd END), 0), "
            "COALESCE(SUM(CASE WHEN day = ? THEN micro_usd END), 0), COALESCE(SUM(micro_usd), 0) FROM spend WHERE " + counts,
            (sid, today, source, today, spent, self._lost)).fetchone()
        lim = self.limits
        return next((name for name, used, most in (("total", total, lim.total_micro_usd), ("day", day, lim.day_micro_usd),
                                                   ("source", max(opened, here), lim.source_micro_usd), ("space", space, lim.space_micro_usd))
                     if used + worst > most), "")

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
        """Puts the real cost in the place of an open hold, once. A cost above its hold counts in full, because it is spent: the
        next hold meets it. ValueError for any other amount or hold, and what was held stays charged."""
        if type(hold) is not int or type(cost) is not int or cost < 0:
            raise ValueError("a hold and its cost are whole numbers, the cost zero or more")
        with self._lock:
            if self._db.execute("UPDATE spend SET micro_usd = ?, settled = 1 WHERE id = ? AND settled = 0", (cost, hold)).rowcount != 1:
                raise ValueError("no open hold with this number")
