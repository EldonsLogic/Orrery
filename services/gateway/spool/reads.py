"""PLT-028 slice 2b-6b: the read calls of section 6 (gateway-audit-spool.md 2.3: 1, 4.5, 5.4, 6.2, 6.4 and 6.6).

A read call opens the file's one read connection for its own duration, under `_read_lock`. It takes the writer
lock only to stop a file that it finds damaged. Order of the locks: `stream_guard`, `_read_lock`, the writer lock, the
mutex. So nothing that holds the writer lock may read here. No read call takes `stream_guard`: PLT-032 holds it around
them (6.1).
"""
from __future__ import annotations

from contextlib import contextmanager
import sqlite3
from typing import Any, Callable, Iterator, NamedTuple
import urllib.parse

from .compare import LocalSnapshot
from .constants import BODY_MAX_BYTES, READ_BATCH_BYTES, READ_BATCH_RECORDS, STATE_KEY_MISSING, STATE_SERVING
from .crypto import key_id_ok
from .errors import RecordRefused, SpoolError, SpoolNotServing, is_corrupt
from .recovery import _Fail, strict_text
from .store import read_snapshot


class SpoolRecord(NamedTuple):
    """One row of `records` as it is stored (2). Who may see it follows from `tenant_id` and `audit_class` (6.8)."""

    seq: int
    phase: str
    audit_id: str | None
    tenant_id: str
    key_id: str
    audit_class: str
    chain: bytes
    body: bytes


class ReadCalls:
    """Mixed into `SpoolFile`."""

    @contextmanager
    def _read_connection(self) -> Iterator[sqlite3.Connection]:
        """The read connection (1), open only while it is used. It is read-only, so closing it never checkpoints: the
        file may have failed meanwhile, and must then stay as it is (7.4)."""
        with self._read_lock:
            conn = sqlite3.connect("file:" + urllib.parse.quote(self.path) + "?mode=ro", uri=True,
                                   isolation_level=None)
            try:
                conn.text_factory = strict_text
                self._set_pragmas(conn)
                yield conn
            finally:
                conn.close()

    def _read(self, name: str, fn: Callable[[sqlite3.Connection], Any], *, key_missing: bool = False,
              forward: bool = False) -> Any:
        """One read transaction. The state is checked again after it: the file may have stopped meanwhile, also on the
        COMMIT of a row that was read. Only a corrupt or tampered file makes a read take the writer lock, to stop it."""
        self._check_readable(key_missing, forward)
        try:
            with self._read_connection() as conn:
                conn.execute("BEGIN")
                result = fn(conn)
        except (sqlite3.Error, _Fail) as exc:
            if not isinstance(exc, _Fail) and not is_corrupt(exc):
                raise SpoolError(f"{name}: {getattr(exc, 'sqlite_errorname', type(exc).__name__)}") from exc
            with self._writer_lock:
                if self.state in (STATE_SERVING, STATE_KEY_MISSING):
                    self._start_failed(name, exc)
            raise SpoolNotServing(f"{self.stream} spool is {self.state}") from exc
        self._check_readable(key_missing, forward)
        return result

    def _check_readable(self, key_missing: bool, forward: bool) -> None:
        if self._conn is None or not (self.state == STATE_SERVING or key_missing and self.state == STATE_KEY_MISSING):
            raise SpoolNotServing(f"{self.stream} spool is {self.state}")
        if forward and not self.may_forward:
            raise SpoolNotServing(f"{self.stream}: nothing may be forwarded now")

    def local_snapshot(self) -> LocalSnapshot:
        """6.2, for the 4.7 comparison, which assumes that step 4 passed (L4): so only while the file is serving."""
        return self._read("local_snapshot", read_snapshot)

    def read_batch(self, after_seq: int, max_records: int = READ_BATCH_RECORDS,
                   max_bytes: int = READ_BATCH_BYTES) -> list[SpoolRecord]:
        """6.4: the rows after `after_seq`, in `seq` order; empty only if there are none. Refused unless `may_forward`
        holds before and after the read; ask it again before sending.

        The spec's two numbers are the defaults and also the most a call may ask for. `max_bytes` counts the bodies, and
        is at least one largest body. An `after_seq` that this file has pruned past, or has not reached, is refused: the
        caller would skip rows, or wait for ever.
        """
        for name, value, low, high in (("max_records", max_records, 1, READ_BATCH_RECORDS),
                                       ("max_bytes", max_bytes, BODY_MAX_BYTES, READ_BATCH_BYTES)):
            if type(value) is not int or not low <= value <= high:
                raise RecordRefused(f"{name} must be an integer from {low} to {high}")

        def read(conn: sqlite3.Connection) -> list[SpoolRecord]:
            pruned, head = conn.execute("SELECT pruned_through, head_seq FROM checkpoint WHERE one = 1").fetchone()
            if type(after_seq) is not int or not pruned <= after_seq <= head:
                raise RecordRefused(f"after_seq must be an integer from {pruned} to {head}")
            batch, used = [], 0
            for row in conn.execute(f"SELECT {', '.join(SpoolRecord._fields)} FROM records WHERE seq > ? "
                                    "ORDER BY seq LIMIT ?", (after_seq, max_records)):
                record = SpoolRecord(*row)
                used += len(record.body)
                if used > max_bytes:
                    break
                batch.append(record)
            return batch

        return self._read("read_batch", read, forward=True)

    def key_dependents(self, key_id: str) -> int:
        """4.5, `deps(k)` of this file: its rows under the key, plus 1 if it is the active key. The caller adds up every
        file. It also answers under `key_missing`. It raises where it cannot count, and that is never a 0: in a file that
        has stopped or is closed, and while there is a late file, whose rows are not counted here (TX10)."""
        if not key_id_ok(key_id):
            raise RecordRefused("the key id is empty, not text or too long")

        def count(conn: sqlite3.Connection) -> int:
            if self._late_file_present():
                raise SpoolError("the rows of the late file cannot be counted")
            return conn.execute(
                "SELECT (SELECT count(*) FROM records WHERE key_id = :key) + (SELECT count(*) FROM open_intents "
                "WHERE key_id = :key) + (SELECT count(*) FROM checkpoint WHERE active_key_id = :key)", {"key": key_id}
            ).fetchone()[0]

        return self._read("key_dependents", count, key_missing=True)

    def oldest_unforwarded_ts(self) -> str | None:
        """6.6: the smallest `ts` of a record that is kept here, buffered ones included; None without any. Not the `ts`
        of the first row: a record that waited in the buffer is older than its `seq` says."""
        with self._ledger.mutex:  # before the file: a record flushed in between is then seen twice, never missed
            waiting = [record.ts for record in self._ledger.buffer]
        (stored,) = self._read("oldest_unforwarded_ts", lambda conn: conn.execute(
            "SELECT min(json_extract(CAST(body AS TEXT), '$.ts')) FROM records").fetchone(), key_missing=True)
        return min([*waiting, *([stored] if stored is not None else [])], default=None)
