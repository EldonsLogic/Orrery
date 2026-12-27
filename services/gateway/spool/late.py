"""PLT-028 slice 2b-8: TX10, the late file (gateway-audit-spool.md 2.3, sections 1, 2, 3, 4.1, 4.2, 6.6, 7.1 and 7.4).

Once the `tenant` file has stopped after actions ran, what it can no longer take goes to `spool-late.db`: the real
outcome of each write that `record_outcome` holds (4.2 F4), and every buffered record (4.1). Each row is written once,
outside the chain (`seq` null), authenticated by the late-row MAC under the tenant file's active key (section 1).
Identity and route fields come from the intent this run committed (kept in memory at TX1), never from the stopped file,
whose open row may be absent or tampered (F4).

Where (stricter readings, listed as questions): `failed_closed`, and `corrupt`, each only while the tenant lock file is
at its path and is the one this writer holds; never `fenced` (another writer may own the folder now) and never `preauth`
(no write-through rows; its buffer becomes counts, 4.1). The late file is this run's own: created exclusively (owner
only) with nothing beside it, under its own `.lock`, its inode pinned and compared before every TX10. Anything else
there is another writer's, and nothing is written into it. The start check of the late file is `late_start.py`
(slice 3): a start that finds one, empty or not, fails closed (4.4 step 2).

TX10 never runs inside another transaction: the wiring's `record_outcome` after its failure, the flusher (every 5 s
while something waits), `close()`, or `write_late()` call it. It takes the writer lock, which the stopped file no longer
uses, so it never runs inside a TX2 attempt.
"""
from __future__ import annotations

import contextlib
import errno
import fcntl
import os
import sqlite3
import time
import urllib.parse
from typing import Any, NamedTuple

from . import rows
from .constants import (
    CORRUPT_MARKER_SUFFIX, LATE_BATCH_ROWS, LATE_FILE_NAME, LATE_RETRY_SECONDS, LATE_ROWS_CAP, LOCK_SUFFIX, OWNER_DIFFERS, STATE_CORRUPT,
    STATE_FAILED_CLOSED, STATE_FENCED, STATE_SERVING,
)
from .crypto import canonical_body, late_row_mac, parse_body
from .errors import SpoolError, is_corrupt, is_io_error, short_error
from .file_guard import changed, look_all, why_not_ours
from .late_start import record_chain_holds
from .recovery import strict_text
from .schema import LATE_DDL, SCHEMA_SQL, expected_schema

_monotonic = time.monotonic
_SIDE_FILES = ("-wal", "-journal", "-shm")


def _connect(uri: str) -> sqlite3.Connection:
    return sqlite3.connect(uri, uri=True, isolation_level=None, check_same_thread=False)


class _Refused(Exception):
    """TX10 must not write into this late file in this run (it may be another writer's, or damaged)."""


class _LateRow(NamedTuple):
    kind: str  # "outcome" (a held write outcome) or "record" (a buffered record)
    audit_id: str
    tenant_id: str
    body: bytes


class LateWrites:
    """Mixed into `SpoolFile`. The late file's own state changes only under the writer lock."""

    def _init_late(self) -> None:
        self._intents: dict[str, dict[str, Any]] = {}  # audit_id: identity and route fields of a write in flight
        self._active_key_id: str | None = None  # the tenant file's committed `active_key_id` (step 6, TX7)
        self._late_pin: int | None = None  # a descriptor of the late file this run created
        self._late_lock_fd: int | None = None
        self._late_conn: sqlite3.Connection | None = None
        self._late_wal_id: tuple[int, int] | None = None
        self._late_dir_id: tuple[int, int] | None = None  # the folder the late file was created in (#1112 M1)
        self._late_dir_synced = False  # #1112 L2: every try syncs the folder until one passes, before a row counts
        self._late_refused: str | None = None  # final for this run
        self._late_failing, self._late_tried_at = False, 0.0
        self._late_written = 0  # rows this run committed in the late file (6.6 `late_rows`)
        self._late_unresolved = False  # a TX10 COMMIT whose result is not known: `late_rows` cannot count
        self._main_checked: set[str] = set()  # held outcomes looked for in the stopped file and not found there

    # ------------------------------------------------------------------ public
    def write_late(self, *, at_close: bool = False) -> bool:
        """TX10 for everything that waits for the late file. True: nothing waits any more. Never raises: what is not
        written stays in memory, is paged, and is retried every 5 s and at `close()`."""
        with self._writer_lock:
            pending: list[_LateRow] = []
            try:
                pending = self._late_pending(at_close)
                if not pending:
                    return True
                refused = self._late_refused or self._late_refusal()  # an OSError looking at the lock: retried
                if refused is not None:
                    self._refuse_late(refused, len(pending))
                    return False
                if self._held_in_main_file():  # some were settled: what is left to write changed
                    pending = self._late_pending(at_close)
                    if not pending:
                        return True
                self._mark_corrupt_first()
                for start in range(0, len(pending), LATE_BATCH_ROWS):
                    self._tx10(pending[start:start + LATE_BATCH_ROWS])
                self._late_unresolved = False  # #1112 M1: every row that waited is now in the file at its path
            except _Refused as exc:
                self._refuse_late(str(exc), len(self._late_pending(at_close)))  # what earlier batches left
                return False
            except Exception as exc:  # noqa: BLE001 - kept in memory, retried in 5 s
                self._late_tried_at = _monotonic()
                if not self._late_failing:
                    self._late_failing = True
                    self._page("late_write_failing", f"{self.stream}: {short_error(exc)}")
                return False
            self._late_failing = False
            return not self._late_pending(at_close)

    # ------------------------------------------------------------------ internals
    def _retry_late(self) -> None:
        """For the flusher: TX10 when something waits, at once the first time, then every 5 s."""
        if self._late_refused is not None or not self._late_wanted():
            return
        if self._late_failing and _monotonic() - self._late_tried_at < LATE_RETRY_SECONDS:
            return
        self.write_late()

    def _late_wanted(self) -> bool:
        with self._ledger.mutex:
            return self.stream == "tenant" and self.state in (STATE_FAILED_CLOSED, STATE_CORRUPT) \
                and bool(self._kept or self._ledger.buffer)

    def _late_pending(self, at_close: bool) -> list[_LateRow]:
        """With the writer lock held. Held outcomes first, oldest first, then the buffer in arrival order. A serving
        file only at its close with records left in the buffer (4.1); else its outcomes are left to recovery (7.2)."""
        ledger = self._ledger
        with ledger.mutex:
            if self.stream != "tenant" or self._lock_fd is None:
                return []
            stopped = self.state in (STATE_FAILED_CLOSED, STATE_CORRUPT, STATE_FENCED)
            if not (stopped or (at_close and self.state == STATE_SERVING and ledger.buffer)):
                return []
            kept = sorted(self._kept.items(), key=lambda x: x[1].order)
            outcomes = [(a, k, self._intents.get(a)) for a, k in kept]
            buffered = list(ledger.buffer)
        key_id = self._active_key_id or ""
        late = [_LateRow("outcome", a, k.tenant_id,
                         self._outcome_body(intent, a, k.tenant_id, None, key_id, k.fields, k.ts))
                for a, k, intent in outcomes if intent is not None]  # an id with no intent is never kept (TX1)
        for record in buffered:
            body = dict(record.fields, **self._spool_fields(None, key_id, "outcome", record.audit_id, record.tenant_id,
                                                            "ordinary"))
            body["ts"] = record.ts
            late.append(_LateRow("record", record.audit_id, record.tenant_id, rows.encode(body)))
        return late

    def _late_refusal(self) -> str | None:
        """With the writer lock held: why TX10 may not write now, for the rest of this run; None if it may."""
        if self.state == STATE_FENCED:
            return "fenced: the folder may be another writer's"
        if self.state == STATE_CORRUPT and self.reason == OWNER_DIFFERS:
            return "the file is another writer's"
        if self._active_key_id is None:
            return "no active key"
        if not _holds(self._lock_fd, self.path + LOCK_SUFFIX):
            return "the tenant lock file at the path is not the one this writer holds"
        return None

    def _held_in_main_file(self) -> bool:
        """Brief point 2 (2b-7 open Low L6): a held outcome whose COMMIT took although the call raised is in the stopped
        file already. Looked for there once, through a fresh read-only connection (never the read connection: its lock
        comes before the writer lock), only in a `failed_closed` file still at its path. The same row there (every
        field but `seq` and `key_id` equal to the late row's, and, slice 3, its chain verifies against the row before it):
        settled as written, no late row, not lost. Anything else there (another result, or a copy whose chain does not
        verify, `outcome_unverified_in_main_file`): the held outcome
        is still written late, so the store gets both and flags the id (4.2 F4, 7.4 step 2, residual F9); paged. Not
        looked for: an outcome whose own COMMIT was unresolved, or took in a file that then left its path (4.2 sends it
        to the late file with the same result; F7 trusts no read back), and a `corrupt` file (damaged); those are
        written late, and a file that cannot be read is paged. True if any outcome was settled here."""
        ledger = self._ledger
        with ledger.mutex:
            ids = [(a, k, self._intents.get(a)) for a, k in self._kept.items()
                   if a not in self._kept_unknown and a not in self._main_checked]
        if not ids:
            return False
        found = self._main_file_outcomes([a for a, _, _ in ids]) if self.state == STATE_FAILED_CLOSED else None
        if found is None:
            self._page("late_outcomes_unchecked", f"{self.stream}: {len(ids)} outcomes not looked for in the "
                                                  f"{self.state} file")
            found = {}
        settled = False
        for audit_id, kept, intent in ids:
            body, chain_holds = found.get(audit_id, (None, False))
            equal = body is not None and intent is not None and _same_row(
                body, self._outcome_body(intent, audit_id, kept.tenant_id, None, "", kept.fields, kept.ts))
            same = equal and chain_holds  # slice 3 (2b-9 question 2, answer (a), asked, not decided)
            with ledger.mutex:
                self._main_checked.add(audit_id)
                if same:
                    self._forget(audit_id)
                    self._intents.pop(audit_id, None)
                    ledger.in_flight.pop(audit_id, None)
            if same:
                settled = True
                # Slice 2b-9 (M1 residual of the fix-check of #1112): say what is known and what is not.
                self._page("outcome_in_main_file", f"{self.stream}: {audit_id}: the same row is in the stopped tenant "
                                                   "file and its chain verifies against the row before it, so it is "
                                                   "not written late")
            elif equal:
                self._page("outcome_unverified_in_main_file", f"{self.stream}: {audit_id}: the same result is in the "
                                                              "tenant file, but its chain does not verify; the held "
                                                              "one goes to the late file too")
            elif body is not None:
                self._page("outcome_differs_from_main_file", f"{self.stream}: {audit_id}: another result is in the "
                                                             "tenant file; the held one goes to the late file too")
        return settled

    def _main_file_outcomes(self, audit_ids: list[str]) -> dict[str, Any] | None:
        """The outcome bodies the stopped file holds for these ids; None if it cannot be read as the file of this run.
        With the writer lock held: the file and its `-wal` are looked at as before every write (`_main_file_now`,
        stricter than the read connection, which does not compare the `-wal`), then read with the pragmas of every
        read (`trusted_schema` off, `cell_size_check` on). Fix round 1 of #1116: the file and each side file pass
        `file_guard.why_not_ours` first (by `lstat`: a pipe at the `-journal` hung this look with the writer lock held,
        and a `-shm` with a second name was rewritten), and again before the first statement; else None (paged
        `late_outcomes_unchecked`, the outcomes written late). So a hard-link backup of the main file made while it
        served also sends them to the late file."""
        try:
            if self._main_file_now() is not None:
                return None  # also: SQLite empties the -wal of a file under one page, also read-only (reads.py)
            main, sides = look_all(self.path, "the database file")
            if why_not_ours(main, sides) is not None:
                return None
            conn = sqlite3.connect("file:" + urllib.parse.quote(self.path) + "?mode=ro", uri=True,
                                   isolation_level=None)
            try:
                if self._main_file_now() is not None or changed(self.path, "the database file", main, sides):
                    return None  # `connect` follows a link put in after the look above
                conn.text_factory = strict_text
                self._set_pragmas(conn)
                found = {}  # no transaction needed: nothing writes a stopped file
                for audit_id in audit_ids:
                    row = conn.execute("SELECT seq, CAST(key_id AS BLOB), chain, body FROM records WHERE "
                                       "audit_id = ? AND phase = 'outcome'", (audit_id,)).fetchone()
                    if row is not None:  # slice 3: and whether its chain verifies against the row before it
                        found[audit_id] = row[3], record_chain_holds(conn, self._ring, *row)
                return found
            finally:
                conn.close()  # read-only: closing never checkpoints
        except (SpoolError, OSError, sqlite3.Error, MemoryError, ValueError):  # SpoolStartRefused: a pragma reads back
            return None

    def _mark_corrupt_first(self) -> None:
        """(P) A `corrupt` file that stopped without its `.corrupt` marker (an SQLite error, 7.3) gets it before its
        first late row, so the next start stays `corrupt` and never reads the late file as `failed_closed` (whose 7.4
        exit destroys the file). Raises, so TX10 is retried, while the marker is not durable."""
        if self.state != STATE_CORRUPT or self._late_pin is not None:
            return
        self._write_marker(CORRUPT_MARKER_SUFFIX, self.reason)
        if CORRUPT_MARKER_SUFFIX in self._ledger.unwritten_markers or not _lexists(self.path + CORRUPT_MARKER_SUFFIX):
            raise OSError("the .corrupt marker is not written yet")

    def _refuse_late(self, reason: str, waiting: int) -> None:
        first = self._late_refused is None
        self._late_refused = reason
        if self._late_conn is not None:
            with contextlib.suppress(sqlite3.Error):
                self._late_conn.close()
            self._late_conn = None
        if first:  # review L2 and slice 2b-9 (N1): some may be in the late file, or in the tenant file, after all
            with self._ledger.mutex:
                in_main = len(self._kept_unknown) + self._buffer_unknown
            how = self._unconfirmed(in_main)
            self._page("late_file_refused", f"{self.stream}: {reason}; {waiting} rows " +
                       (f"in memory, {how}" if how else "in memory only"))

    def _late_path(self) -> str:
        return os.path.join(self.directory, LATE_FILE_NAME)

    def _open_late(self) -> sqlite3.Connection:
        """The late file of this run: created on first use, then only ever the same inode, with the same `-wal`."""
        path = self._late_path()
        if self._late_pin is None:
            if self._late_lock_fd is None:
                try:
                    fd = os.open(path + LOCK_SUFFIX, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
                except OSError as exc:  # a link, a folder or a file this writer may not open: another writer's
                    if exc.errno in (errno.ELOOP, errno.EISDIR) or \
                            exc.errno in (errno.EACCES, errno.EPERM) and _lexists(path + LOCK_SUFFIX):
                        raise _Refused(f"the late lock is another writer's: {errno.errorcode[exc.errno]}") from None
                    raise  # no rights to create, a full or read-only disk: retried in 5 s
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    os.close(fd)
                    raise _Refused("the late file is locked by another writer") from None
                except BaseException:
                    os.close(fd)
                    raise
                self._late_lock_fd = fd
            for suffix in _SIDE_FILES:
                if _lexists(path + suffix):
                    raise _Refused(f"late{suffix} is there before the late file: another writer's")
            self._call_hook("late.before_create")
            folder = os.stat(self.directory)  # #1112 M1; an OSError: retried, nothing created yet
            self._late_dir_id = folder.st_dev, folder.st_ino
            try:
                self._late_pin = os.open(path, os.O_RDONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                                         0o600)
            except FileExistsError:
                raise _Refused("a late file is there that this run did not create") from None
        if not self._late_dir_synced:  # before any row counts as written; #1112 L2: again on each try until it passes
            self._sync_directory()
            self._late_dir_synced = True
            self._call_hook("late.after_create")
        changed = self._late_changed()
        if changed is not None:
            raise _Refused(changed + self._late_earlier())
        if self._late_conn is None:
            conn = _connect("file:" + urllib.parse.quote(path) + "?mode=rw")
            try:
                # As the main file (M4): closing never checkpoints, so a refused late file is left as found and its
                # `-wal` is never emptied or deleted by path (it may be another writer's by then).
                conn.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
                self._set_pragmas(conn)
            except BaseException:
                conn.close()
                raise
            self._late_conn = conn
        return self._late_conn

    def _late_earlier(self) -> str:
        return f"; the {self._late_written} rows reported written earlier in this run may no longer be at the path" \
            if self._late_written else ""

    def _late_changed(self) -> str | None:
        """With the writer lock held: what is no longer this run's late file at its path; None if nothing. By `lstat`,
        nothing opened: the folder (device and inode, so a new folder holding links to the same files is found), the
        late lock, the late file and, once pinned, its `-wal`. An OSError if a path cannot be looked at."""
        path = self._late_path()
        if self._late_dir_id is not None:
            try:
                folder = os.stat(self.directory)
            except (FileNotFoundError, NotADirectoryError):
                return "the folder of the late file is gone"
            if (folder.st_dev, folder.st_ino) != self._late_dir_id:
                return "the folder of the late file was replaced"
        if not _holds(self._late_lock_fd, path + LOCK_SUFFIX):
            return "the late lock file at the path is not the one this writer holds"
        if not _holds(self._late_pin, path):
            return "the late file at the path is not the one this run created"
        if self._late_wal_id is not None:
            try:
                found = os.lstat(path + "-wal")
            except (FileNotFoundError, NotADirectoryError):
                return "the late -wal is gone"
            if (found.st_dev, found.st_ino) != self._late_wal_id:
                return "the late -wal was replaced"
        return None

    def _tx10(self, batch: list[_LateRow]) -> None:
        """One transaction: the table on first use, then each row once. A row already there with the same bytes counts
        as written (a retry after a COMMIT whose result was not known); with other bytes the file is refused.

        #1112 M1 (section 3, "the same look runs again after `COMMIT`"): the look of `_late_changed` runs again after
        the COMMIT, before anything settles. A late file, `-wal`, lock or folder that is not this run's then: nothing is
        settled, the rows stay in memory as maybe written, and the file is refused as after a COMMIT whose result is not
        known (F7). A look that cannot be made leaves them so too, and the next try (5 s, or `close()`) finds the same
        bytes and looks again. Stricter than the main file, whose commit stands when that look cannot `stat`."""
        conn = self._open_late()
        unresolved_before = self._late_unresolved  # a look after an earlier COMMIT that could not be made
        key_id = self._active_key_id
        k_mac = self._ring.derived(key_id)[1]
        done: list[_LateRow] = []
        try:
            conn.execute("BEGIN IMMEDIATE")
            schema = set(conn.execute(SCHEMA_SQL))
            if not schema:
                conn.execute(LATE_DDL)
            elif schema != expected_schema((LATE_DDL,)):
                raise _Refused("the late file has another schema")
            if self._late_wal_id is None:  # #1112 M1: pinned before the first row, while SQLite holds it open
                try:
                    found = os.lstat(self._late_path() + "-wal")
                except FileNotFoundError:
                    raise _Refused("the late -wal is gone") from None
                self._late_wal_id = found.st_dev, found.st_ino
            (count,) = conn.execute("SELECT count(*) FROM late").fetchone()
            for row in batch:
                found = conn.execute("SELECT body FROM late WHERE audit_id = ? AND phase = 'outcome'",
                                     (row.audit_id,)).fetchone()
                if found is not None:
                    if found[0] != row.body:
                        raise _Refused(f"the late file holds another result for {row.audit_id}")
                    done.append(row)
                    continue
                if count >= LATE_ROWS_CAP:  # 7.4 item 4; the buffer and the writes in flight never reach it
                    break
                mac = late_row_mac(k_mac, instance_id=self.instance_id, audit_id=row.audit_id, phase="outcome",
                                   tenant_id=row.tenant_id, key_id=key_id, body=row.body)
                conn.execute("INSERT INTO late (audit_id, phase, tenant_id, key_id, body, row_mac) "
                             "VALUES (?, 'outcome', ?, ?, ?, ?)", (row.audit_id, row.tenant_id, key_id, row.body, mac))
                count += 1
                done.append(row)
            self._call_hook("tx10.before_commit")
        except BaseException as exc:
            with contextlib.suppress(sqlite3.Error, MemoryError):
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
            if conn.in_transaction:
                raise _Refused("tx10: ROLLBACK did not end the transaction") from exc
            if isinstance(exc, sqlite3.Error) and is_corrupt(exc):
                raise _Refused(f"tx10: {short_error(exc)}") from exc
            raise
        try:
            conn.execute("COMMIT")
        except (sqlite3.Error, MemoryError) as exc:
            if is_io_error(exc) or is_corrupt(exc):  # F7's stricter reading: whether it took is not known
                self._late_unresolved = True
                raise _Refused(f"tx10 COMMIT: {short_error(exc)}") from exc
            with contextlib.suppress(sqlite3.Error, MemoryError):
                conn.execute("ROLLBACK")
            if conn.in_transaction:
                self._late_unresolved = True
                raise _Refused("tx10 COMMIT failed and ROLLBACK did not end the transaction") from exc
            raise
        self._late_unresolved = True  # until the look below passes: a reader never counts these rows meanwhile
        self._call_hook("tx10.after_commit")
        try:
            changed = self._late_changed()
        except OSError as exc:  # kept and retried as any failing TX10 (`late_write_failing`); this page says why, once
            if not unresolved_before:
                self._page("late_rows_unconfirmed",
                           f"{self.stream}: {len(done)} rows were committed, but the late file "
                           f"could not be looked at after the COMMIT ({short_error(exc)}); kept in memory as maybe "
                           "written, and looked at again at the next try")
            raise
        if changed is not None:
            raise _Refused(f"after the late COMMIT, {changed}: {len(done)} rows are kept in memory and may or may not "
                           "be at the path" + self._late_earlier())
        self._late_unresolved = unresolved_before  # rows of an earlier unconfirmed COMMIT may wait in a later batch
        self._settle_late(done)
        if len(done) < len(batch):
            self._page("late_rows_cap", f"{self.stream}: {LATE_ROWS_CAP} rows; {len(batch) - len(done)} in memory only")

    def _settle_late(self, done: list[_LateRow]) -> None:
        ledger = self._ledger
        outcomes = [row.audit_id for row in done if row.kind == "outcome"]
        records = sum(row.kind == "record" for row in done)
        with ledger.mutex:
            unknown = len(self._kept_unknown & set(outcomes))
            unknown_records = min(records, self._buffer_unknown)  # TX10 takes the buffer from the front, as TX9 did
            self._buffer_unknown -= unknown_records
            for audit_id in outcomes:
                self._forget(audit_id)
                self._intents.pop(audit_id, None)
                ledger.in_flight.pop(audit_id, None)  # 5.4: in flight until TX2, TX3 or TX10
            ledger.dequeue(records)  # the buffer of a stopped file never changes, and TX10 takes it from the front
            self._late_written += len(done)
        detail = f"{self.stream}: {len(outcomes)} outcomes, {records} records"
        if unknown:
            detail += f"; {unknown} after a COMMIT that took or may have taken, so maybe also in the tenant file with " \
                      "the same result"
        if unknown_records:  # slice 2b-9 (N1)
            detail += f"; {unknown_records} records after a TX9 COMMIT that took or may have taken, so maybe also in " \
                      "the tenant file"
        self._page("late_rows_written", detail)

    def _close_late(self) -> None:
        """At `close()`, after the last TX10: the connection, then the pin, then the late lock."""
        if self._late_conn is not None:
            with contextlib.suppress(sqlite3.Error):
                self._late_conn.close()
            self._late_conn = None
        for name in ("_late_pin", "_late_lock_fd"):
            fd = getattr(self, name)
            if fd is not None:
                with contextlib.suppress(OSError):
                    os.close(fd)
                setattr(self, name, None)


def _holds(fd: int | None, path: str) -> bool:
    """The file at `path` (never followed) is the one `fd` holds. Absent counts as not held (stricter than
    `_lock_file_is_ours`: a folder without its lock file may be a lost volume)."""
    if fd is None:
        return False
    try:
        found = os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):  # the folder is gone, or a file is in its place
        return False
    held = os.fstat(fd)
    return (found.st_dev, found.st_ino) == (held.st_dev, held.st_ino)


def _same_row(found: Any, held: bytes) -> bool:
    """The stopped file's outcome is the late row this run would write: every field but `seq` and `key_id` equal. A
    body that is not a canonical JSON object (planted TEXT, a number, garbage) is never the same."""
    ours, theirs = parse_body(held), parse_body(found)
    if ours is None or theirs is None:
        return False
    # Compared as canonical bytes: Python's `==` takes `1` for `true` and `201.0` for `201`.
    return canonical_body({k: v for k, v in ours.items() if k not in ("seq", "key_id")}) == \
        canonical_body({k: v for k, v in theirs.items() if k not in ("seq", "key_id")})


def _lexists(path: str) -> bool:
    try:
        os.lstat(path)
    except FileNotFoundError:
        return False
    return True
