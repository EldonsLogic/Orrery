"""The saved settings of every company, in one SQLite file (WEB-009, ADR-0162).

One row per company and version; a saved row is never changed. The row and its audit event are written in one
transaction, so neither exists without the other. A save names the version it was made from: with any other one it is
refused and nothing is written, also when two servers use the file at once. Each call opens and closes its own
connection and waits at most `busy_s` for another writer; no call leaves this file while it holds the lock."""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import sqlite3
import threading
from dataclasses import dataclass
from typing import Callable, Iterator, Optional

_SCHEMA = """
CREATE TABLE IF NOT EXISTS template_versions (
    tenant_id TEXT NOT NULL, version INTEGER NOT NULL CHECK (version >= 1), settings TEXT NOT NULL,
    sha256 TEXT NOT NULL, changed_by TEXT NOT NULL, changed_at TEXT NOT NULL, PRIMARY KEY (tenant_id, version));
CREATE TABLE IF NOT EXISTS template_audit (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, tenant_id TEXT NOT NULL, event TEXT NOT NULL,
    sent INTEGER NOT NULL DEFAULT 0, refusals INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS template_audit_waiting ON template_audit (tenant_id, refusals, seq) WHERE sent = 0;
CREATE TRIGGER IF NOT EXISTS template_versions_kept BEFORE UPDATE ON template_versions
    BEGIN SELECT RAISE(ABORT, 'a saved version is never changed'); END;
CREATE TRIGGER IF NOT EXISTS template_audit_kept BEFORE UPDATE OF seq, tenant_id, event ON template_audit
    BEGIN SELECT RAISE(ABORT, 'an audit row is never changed'); END;
"""


class StoreUnavailable(Exception):
    """The file cannot be read or written, or stayed locked. Nothing was saved."""


class VersionConflict(Exception):
    """Somebody else saved since the caller read the settings. Nothing was saved."""


@dataclass(frozen=True)
class Saved:
    version: int
    settings: dict
    sha256: str
    changed_by: str


def _canon(value: dict) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def digest(settings: dict) -> str:
    return hashlib.sha256(_canon(settings).encode("utf-8")).hexdigest()


class TemplateStore:
    service = "seshna.operate"  # the outbox names its service to the relay (PLT-038)

    def __init__(self, path: str, busy_s: float = 2.0):
        self._path, self._busy_s = os.fspath(path), busy_s
        self._relaying: dict[str, threading.Lock] = {}
        with contextlib.suppress(FileExistsError):
            os.close(os.open(self._path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        with self._open() as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript(_SCHEMA)

    @contextlib.contextmanager
    def _open(self, write: bool = False) -> Iterator[sqlite3.Connection]:
        try:
            with contextlib.closing(sqlite3.connect(self._path, timeout=self._busy_s, isolation_level=None)) as db:
                db.execute("PRAGMA synchronous = FULL")  # an answered save is on the disk
                if not write:
                    yield db
                    return
                db.execute("BEGIN IMMEDIATE")  # read, compare and write as one step, for every process
                try:
                    yield db
                except BaseException:
                    db.execute("ROLLBACK")
                    raise
                db.execute("COMMIT")
        except sqlite3.Error as exc:
            raise StoreUnavailable(type(exc).__name__) from exc

    @staticmethod
    def _current(db: sqlite3.Connection, tenant_id: str) -> Optional[Saved]:
        row = db.execute("SELECT version, settings, sha256, changed_by FROM template_versions WHERE tenant_id = ? "
                         "ORDER BY version DESC LIMIT 1", (tenant_id,)).fetchone()
        if row is None:
            return None
        if hashlib.sha256(row[1].encode("utf-8")).hexdigest() != row[2]:
            raise StoreUnavailable("a saved row does not match its checksum")
        return Saved(row[0], json.loads(row[1]), row[2], row[3])

    def current(self, tenant_id: str) -> Optional[Saved]:
        with self._open() as db:
            return self._current(db, tenant_id)

    def save(self, tenant_id: str, expected: int, settings: dict, actor: str, at: str,
             event_of: Callable[[int, Optional[Saved]], dict]) -> Saved:
        """Write `settings` as version `expected + 1`, with the event `event_of(version, before)` beside it."""
        with self._open(write=True) as db:
            before = self._current(db, tenant_id)
            version, sha = (before.version if before else 0), digest(settings)
            if before and before.sha256 == sha and (
                    version == expected or (version == expected + 1 and before.changed_by == actor)):
                return before  # nothing to change, or the same save sent again because its answer was lost
            if version != expected:
                raise VersionConflict()
            new = Saved(version + 1, settings, sha, actor)
            db.execute("INSERT INTO template_versions VALUES (?, ?, ?, ?, ?, ?)",
                       (tenant_id, new.version, _canon(settings), sha, actor, at))
            self._record(db, tenant_id, event_of(new.version, before))
            return new

    @staticmethod
    def _record(db: sqlite3.Connection, tenant_id: str, event: dict) -> None:
        if event.get("tenant_id") != tenant_id:
            raise ValueError("an audit event names the company it belongs to")
        db.execute("INSERT INTO template_audit (tenant_id, event) VALUES (?, ?)", (tenant_id, _canon(event)))

    def record(self, tenant_id: str, event: dict) -> None:
        """An audit event without a change: a refused save."""
        with self._open(write=True) as db:
            self._record(db, tenant_id, event)

    def outbox(self, tenant_id: str) -> "Outbox":
        return Outbox(self, tenant_id)


class Outbox:
    """One company's audit events that the event store has not taken yet, in the shape the relay of PLT-038 reads
    (services/control-plane/reconciliation/outbox.py). An event that the event store refuses waits here and is sent
    again at a later run, with the relay's alert each time; it holds up no other event and is never given up. A run
    takes at most `BATCH` events, the least refused first and then the oldest. Dead letters and the report for R-OUTBOX
    come with the host of the routes (ADR-0162 item 7)."""

    BATCH = 100

    def __init__(self, store: TemplateStore, tenant_id: str):
        self._store, self.service, self.tenant_id = store, store.service, tenant_id
        self.relaying = store._relaying.setdefault(tenant_id, threading.Lock())  # one relay at a time for a company

    def unsent(self) -> list:
        with self._store._open() as db:
            rows = db.execute("SELECT seq, event FROM template_audit WHERE tenant_id = ? AND sent = 0 "
                              "ORDER BY refusals, seq LIMIT ?", (self.tenant_id, self.BATCH)).fetchall()
        events = [(seq, json.loads(event)) for seq, event in rows]  # none has a subject, so each is a record of its own
        return [{"seq": seq, "event": e, "record": ("", e["event_id"]), "status": "pending"} for seq, e in events]

    def refuse(self, row: dict, reason: str) -> bool:
        with self._store._open(write=True) as db:
            db.execute("UPDATE template_audit SET refusals = refusals + 1 WHERE seq = ? AND tenant_id = ?",
                       (row["seq"], self.tenant_id))
        return False  # not a dead letter: it waits, behind the events refused less often

    def mark_sent(self, row: dict) -> None:
        with self._store._open(write=True) as db:
            db.execute("UPDATE template_audit SET sent = 1 WHERE seq = ? AND tenant_id = ?", (row["seq"], self.tenant_id))
