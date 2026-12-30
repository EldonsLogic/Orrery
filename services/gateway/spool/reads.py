"""PLT-028 slice 2b-6b: the read calls and accessors of section 6 and the WAL truncation (gateway-audit-spool.md 2.3: 1,
3, 4.5, 5.4, 6.2, 6.4 and 6.6).

A read call opens the file's one read connection for its own duration, under `_read_lock`. It takes the writer
lock only to stop a file that it finds damaged, or not its own. Order of the locks: `stream_guard`, `_read_lock`, the
writer lock, the mutex. So nothing that holds the writer lock may read here. No read call takes `stream_guard`: PLT-032
holds it around them (6.1).
"""
from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
import os
import sqlite3
import stat
from typing import Any, Callable, Iterator, NamedTuple, NoReturn
import urllib.parse

from .compare import LocalSnapshot
from .constants import (
    BODY_MAX_BYTES, INTEGRITY_CHECK, OPEN_ROW_UNITS, PRAGMAS, READ_BATCH_BYTES, READ_BATCH_RECORDS, RECORD_UNITS,
    STATE_CORRUPT, STATE_FENCED, STATE_KEY_MISSING, STATE_SERVING, STATE_STARTING, USAGE_TOTAL,
    WAL_TRUNCATE_BUSY_TIMEOUT_MS, WAL_TRUNCATE_RETRIES, WAL_TRUNCATE_RETRY_SECONDS,
)
from .crypto import key_id_ok
from .errors import EpochFenced, MainFileUnseen, RecordRefused, SpoolCorrupt, SpoolError, SpoolNotServing, is_corrupt
from .recovery import VERIFY_FAILED, VERIFY_KEY_MISSING, _Fail, _check_record_binding, strict_text, verify_file
from .rows import CLOSES_WRITE_ARGS, CLOSES_WRITE_SQL, check_tenant_id
from .store import read_snapshot

_BUSY_TIMEOUT = {name: value for name, value, _ in PRAGMAS}["busy_timeout"]


class _Corrupt(_Fail):
    """7.3: `quick_check` is not ok. The read stops the file as `corrupt`, as the start does (4.4 step 2)."""


class _LoadedKeys:
    """The keys this instance has already loaded, and only those (#1145 round 5): a read never asks the key provider,
    so it changes nothing. A key that is not loaded counts as missing, as in step 4."""

    def __init__(self, ring: Any) -> None:
        self._pairs = dict(ring._derived)  # the ring's cache, copied; never filled from here

    def loads(self, key_id: str) -> bool:
        return key_id in self._pairs

    def derived(self, key_id: str) -> tuple[bytes, bytes]:
        return self._pairs[key_id]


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
        """The read connection (1), open only while it is used, in one read transaction of this writer's own file. It is
        read-only, so closing it never checkpoints: the file may have failed meanwhile, and must then stay as it is
        (7.4)."""
        with self._read_lock:
            found = self._find_main_file()
            if (found.st_dev, found.st_ino) != self._main_file_id:  # a copy has the same owner row
                self._main_file_replaced()
            conn = sqlite3.connect("file:" + urllib.parse.quote(self.path) + "?mode=ro", uri=True,
                                   isolation_level=None)
            try:
                again = self._find_main_file()  # #1044 L1: `connect` follows a link put in after the look above;
                if (again.st_dev, again.st_ino) != self._main_file_id:  # looked at again before SQLite reads
                    self._main_file_replaced()
                conn.text_factory = strict_text
                self._set_pragmas(conn)
                conn.execute("BEGIN")
                self._check_owner(conn)
                if conn.execute("SELECT 1 FROM checkpoint WHERE one = 1").fetchone() is None:
                    raise _Fail("checkpoint_missing")  # as in step 4; else `key_dependents` would answer 0
                yield conn
            finally:
                conn.close()

    def _find_main_file(self) -> os.stat_result:
        """Refuses a main file that is gone or smaller than one page, before SQLite opens it: SQLite deletes the `-wal`
        of one of 0 or 1 byte, also on a read-only connection. By `stat` only: opening and closing the file here would
        end the locks of the writer's connection."""
        try:
            found = os.stat(self.path, follow_symlinks=False)
        except FileNotFoundError:
            self._main_file_lost("gone")
        except OSError as exc:
            raise MainFileUnseen.of("the database file", exc) from exc
        if stat.S_ISLNK(found.st_mode):  # #1034 item 3: never followed; another file, not a cut one
            self._main_file_replaced()
        if found.st_size < self._page_bytes:
            self._main_file_lost(f"only {found.st_size} bytes long")
        self._main_file_paged = False
        return found

    def _main_file_lost(self, how: str) -> NoReturn:
        """Pages once, until the file is found whole again.
        A read stops nothing for this; the next write does (Q-927 (5))."""
        if not self._main_file_paged:
            self._main_file_paged = True
            self._page("main_file_lost", f"{self.stream}: {how}")
        raise SpoolError(f"the database file is {how}")

    def _main_file_replaced(self) -> NoReturn:
        """Another file is at the path (device and inode). It is never opened: SQLite would take it for another database
        on the same `-shm`, and cut that `-shm` while the writer has it mapped, which can end the process. This writer
        stops as the check of every write does (`_stop_for`: `fenced` with the marker of card 2, behind the lock-file
        check); during the start, before its first write, without a marker, as the start's own look does."""
        with self._writer_lock:
            if self._lock_fd is not None and self.state == STATE_STARTING:
                self._stop_writer(STATE_FENCED, "main_file_replaced")
            elif self._lock_fd is not None and self.state in (STATE_SERVING, STATE_KEY_MISSING):
                self._stop_for("replaced")
        raise EpochFenced(f"{self.stream}: another file is at the path of this writer's file")

    def _check_owner(self, conn: sqlite3.Connection) -> None:
        """A read opens the file by its path, and the writer keeps the one it opened first. If another file is there
        now, this writer stops as in TX0 fencing: without a marker, which would stop that file's owner. Low 1 of the
        first read of #1191: this file's own owner row with a lower epoch is an older copy written over it in place
        (each start raises the epoch), so a running file stops as the check of every write does: `corrupt`,
        `main_file_rewritten`, with the marker behind the lock-file check (`_stop_for`)."""
        owner = conn.execute("SELECT instance_id, stream, epoch FROM owner WHERE one = 1").fetchone()
        if owner == (self.instance_id, self.stream, self.epoch):
            return
        older = owner is not None and tuple(owner[:2]) == (self.instance_id, self.stream) \
            and isinstance(owner[2], int) and owner[2] < self.epoch
        with self._writer_lock:
            if older and self._lock_fd is not None and self.state in (STATE_SERVING, STATE_KEY_MISSING):
                self._stop_for("rewritten")  # `_epoch_moved` on the writer's own connection may still say fenced
                raise (EpochFenced if self.state == STATE_FENCED else SpoolCorrupt)(
                    f"{self.stream}: an older copy of this writer's file is at its path")
            if self._lock_fd is not None and self.state in (STATE_STARTING, STATE_SERVING, STATE_KEY_MISSING):
                self._stop_writer(STATE_FENCED, "read_owner_differs")
        raise EpochFenced(f"{self.stream}: the file that was read is not this writer's")

    def _read(self, name: str, fn: Callable[[sqlite3.Connection], Any], *, key_missing: bool = False,
              forward: bool = False) -> Any:
        """One read transaction. The state is checked again after it: the file may have stopped meanwhile, also on the
        COMMIT of a row that was read. Only a corrupt or tampered file, or one of another writer, makes a read take the
        writer lock, to stop it. After `close()` nothing is stopped: the marker would stop the next owner."""
        self._check_readable(key_missing, forward)
        try:
            with self._read_connection() as conn:
                result = fn(conn)
        except (sqlite3.Error, _Fail) as exc:
            if not isinstance(exc, _Fail) and not is_corrupt(exc):
                raise SpoolError(f"{name}: {getattr(exc, 'sqlite_errorname', type(exc).__name__)}") from exc
            with self._writer_lock:
                if self._lock_fd is not None and self.state in (STATE_SERVING, STATE_KEY_MISSING):
                    if isinstance(exc, _Corrupt):
                        self._stop_damaged(f"{name}:{exc}")
                    else:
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
        caller would skip rows, or wait for ever. TX5 prunes only from the start, so a hole after it is damage. So is a
        row whose columns differ from its body, as in step 4. `chain` needs a key and is not checked here.
        """
        for name, value, low, high in (("max_records", max_records, 1, READ_BATCH_RECORDS),
                                       ("max_bytes", max_bytes, BODY_MAX_BYTES, READ_BATCH_BYTES)):
            if type(value) is not int or not low <= value <= high:
                raise RecordRefused(f"{name} must be an integer from {low} to {high}")

        def read(conn: sqlite3.Connection) -> list[SpoolRecord]:
            pruned, head = conn.execute("SELECT pruned_through, head_seq FROM checkpoint WHERE one = 1").fetchone()
            if type(after_seq) is not int or not pruned <= after_seq <= head:
                raise RecordRefused(f"after_seq must be an integer from {pruned} to {head}")
            end = min(head, after_seq + max_records)
            batch, used = [], 0
            for row in conn.execute(f"SELECT {', '.join(SpoolRecord._fields)} FROM records WHERE seq > ? "
                                    "ORDER BY seq LIMIT ?", (after_seq, max_records)):
                record = SpoolRecord(*row)
                if record.seq != after_seq + len(batch) + 1:
                    raise _Fail("seq_not_contiguous_with_checkpoint")  # as in step 4
                used += len(record.body)
                if used > max_bytes:
                    return batch
                _check_record_binding(record._asdict(), self.instance_id, self.stream)
                batch.append(record)
            if after_seq + len(batch) != end:
                raise _Fail("seq_not_contiguous_with_checkpoint")
            return batch

        return self._read("read_batch", read, forward=True)

    def _check_whole(self, conn: sqlite3.Connection) -> None:
        """#1145 round 5: before a count of the probe says "none", in its own read transaction. Damage that makes the
        file show fewer rows than it holds refuses, never a lower count:
        - step 4 again (`verify_file`, 4.4), with the keys this instance has loaded: the rows are exactly
          `(pruned_through, head_seq]`, each row's columns are its body's, the key sequence, the open rows against
          their intents, `used_keys`, every chain and `row_mac` under a loaded key. A failure is a local-volume failure
          (4.4 step 4, 7.4), so the read fails the file closed, as one that meets a gap does (6.3);
        - a key of a row that is not loaded here and was not missing at start, and `usage` that differs from the rows
          (the only check that counts an open row whose intent is pruned): refused, nothing stopped (4.4 step 4: a
          `usage` mismatch alone is no failure, and is not corrected under `key_missing`);
        - `INTEGRITY_CHECK`, every index against its table: if `quick_check` then fails too, the file is `corrupt`
          (7.3); else the probe is refused (4.5: refuse; alert). Index damage that step 4 reads through (the open rows
          by `seq`) fails it closed above, and which damage `quick_check` sees depends on the SQLite version (3.50.4
          counts an index's entries, 3.45.1 does not), so only damage that both pass refuses without a stop.
        It reads the whole file, the start's step 4 again. The numbers are measurements, not a limit: a full tenant
        file of 65,536 rows with plain bodies took about 5.5 s (5.2 to 5.6 s) and about 600 MiB more peak memory here
        (SQLite 3.45.1 and 3.50.4); a review measured 7.0 s and 1.43 GiB more for 40,000 rows with long role lists
        (SQLite 3.45.1). No memory limit for the gateway is stated in the repository yet: it must be set with this
        check in mind. It is pure Python, so the instance's other threads waited up to 80 to 230 ms at a time; writers
        take no lock for it. It runs on the read connection, never under the writer lock: the other reads and
        `truncate_wal` wait for `_read_lock` (and `apply_ack` while a `truncate_wal` waits, which holds
        `stream_guard`); the open read keeps the `-wal` from being reset, and its size counts in the 5.3 cap.
        What it cannot see: a file that is whole and consistent but lost its newest rows reads as if those rows never
        existed, whether rewritten through SQLite (rows, checkpoint and `usage` together) or an older copy written over
        the file in place with its `-wal` empty, any number of rows back. Nothing here asks the store: the 4.7
        comparison (the next start, the drain) tells only if the store was told of the lost rows; an open row whose
        intent is pruned, deleted with its `usage` units, only the store's open-intent list of 4.4 step 7 (the next
        start); else not caught. Under `key_missing`, a row naming a key that is not loaded, whose tenant was changed
        in its column, body, index and `usage` units together, passes: no chain is checked under that key, so only its
        chain tells, once the key loads (a start's step 4, or the drain where it loads). A key id changed on one row
        fails the key sequence."""
        result = verify_file(conn, _LoadedKeys(self._ring), self.instance_id, self.stream)
        if result.status == VERIFY_FAILED:
            raise _Fail(result.reason)
        if result.status == VERIFY_KEY_MISSING and not set(result.missing_keys) <= set(self.missing_keys):
            raise SpoolError("a key of the file is not loaded: its rows cannot be checked")
        if not result.usage_ok:
            raise SpoolError("usage differs from the rows")
        if conn.execute(INTEGRITY_CHECK).fetchall() != [("ok",)]:
            if conn.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise _Corrupt("quick_check")
            raise SpoolError("integrity_check: an index differs from its table")

    def key_dependents(self, key_id: str) -> int:
        """4.5, `deps(k)` of this file: its rows under the key, plus 1 if it is the active key, in the file or in this
        instance's memory (TX7 moves it on commit, so one of the two names it). The caller adds up every file. It also
        answers under `key_missing`. It raises where it cannot count, and that is never a 0: in a file that has stopped
        or is closed, while there is a late file, whose rows are not counted here (TX10), and over damage
        (`_check_whole`). Buffered records have no key yet: TX9 chains them under the active key, counted here."""
        if not key_id_ok(key_id):
            raise RecordRefused("the key id is empty, not text or too long")

        def count(conn: sqlite3.Connection) -> int:
            if self._late_file_present():
                raise SpoolError("the rows of the late file cannot be counted")
            self._check_whole(conn)
            rows, active = conn.execute(
                "SELECT (SELECT count(*) FROM records NOT INDEXED WHERE key_id = :key) + (SELECT count(*) FROM "
                "open_intents NOT INDEXED WHERE key_id = :key), (SELECT active_key_id FROM checkpoint WHERE one = 1)",
                {"key": key_id}).fetchone()
            return rows + (key_id in (active, self._active_key_id))

        return self._read("key_dependents", count, key_missing=True)

    def tenant_dependents(self, tenant_id: str) -> int:
        """Slice 7 (ADR-0069 5.5, GLB-T44): this file's records still buffered for this tenant, then its rows of
        `records` and `open_intents` whose `tenant_id` is this one (`preauth`: the host-tenant field). The buffer is
        read first: a flush in between moves a record into the file, never out of both. Raises where it cannot count,
        as `key_dependents` (damage too, `_check_whole`), never a 0."""
        check_tenant_id(tenant_id, allow_empty=False)
        buffered = self.buffered_units().get(tenant_id, 0)

        def count(conn: sqlite3.Connection) -> int:
            if self._late_file_present():
                raise SpoolError("the rows of the late file cannot be counted")
            self._check_whole(conn)
            return conn.execute(
                "SELECT (SELECT count(*) FROM records NOT INDEXED WHERE tenant_id = :t) + (SELECT count(*) FROM "
                "open_intents NOT INDEXED WHERE tenant_id = :t)", {"t": tenant_id}).fetchone()[0]

        return buffered + self._read("tenant_dependents", count, key_missing=True)

    def oldest_unforwarded_ts(self) -> str | None:
        """6.6: the smallest `ts` of a record that is kept here, buffered ones included; None without any. Not the `ts`
        of the first row: a record that waited in the buffer is older than its `seq` says. The spool puts a `ts` in
        every body, so a row that is gone, has none or is not JSON is damage, never "nothing waits"."""
        def oldest(conn: sqlite3.Connection) -> str | None:
            kept, dated, ts = conn.execute(
                "SELECT (SELECT head_seq - pruned_through FROM checkpoint), "
                "count(*) FILTER (WHERE json_type(doc, '$.ts') = 'text'), min(json_extract(doc, '$.ts')) "
                "FROM (SELECT CASE WHEN json_valid(CAST(body AS TEXT)) THEN CAST(body AS TEXT) END AS doc FROM records)"
            ).fetchone()
            if dated != kept:
                raise _Fail("rows_or_ts_missing")
            return ts

        with self._ledger.mutex:  # before the file: a record flushed in between is then seen twice, never missed
            waiting = [record.ts for record in self._ledger.buffer]
        stored = self._read("oldest_unforwarded_ts", oldest, key_missing=True)
        return min([*waiting, *([stored] if stored is not None else [])], default=None)

    def units_per_tenant(self) -> dict[tuple[str, str], int]:
        """6.6: `(tenant_id, audit_class)`: units, as `usage` defines them (2), with the `'*'` totals. Counted from the
        rows: under `key_missing` the mirror is empty and start has not corrected `usage`. Buffered records are not in
        it: ask `buffered_units` first, and one that is flushed in between counts twice, never not at all."""
        def count(conn: sqlite3.Connection) -> dict[tuple[str, str], int]:
            (kept,) = conn.execute("SELECT (SELECT head_seq - pruned_through FROM checkpoint)").fetchone()
            rows = conn.execute(  # Q-910 (a), fix round 1: a write's `security` outcome counts in `write_through`
                f"SELECT tenant_id, CASE WHEN audit_class = 'security' AND {CLOSES_WRITE_SQL} THEN 'write_through' "
                "ELSE audit_class END, count(*) FROM records GROUP BY 1, 2", CLOSES_WRITE_ARGS).fetchall()
            if sum(n for _, _, n in rows) != kept:
                raise _Fail("seq_not_contiguous_with_checkpoint")  # as in step 4
            units: Counter[tuple[str, str]] = Counter()
            costs = [(tenant, audit_class, n * RECORD_UNITS) for tenant, audit_class, n in rows]
            costs += [(tenant, "write_through", n * OPEN_ROW_UNITS) for tenant, n in conn.execute(
                "SELECT tenant_id, count(*) FROM open_intents GROUP BY 1")]
            for tenant_id, audit_class, n in costs:
                units[(tenant_id, audit_class)] += n
                units[(USAGE_TOTAL, audit_class)] += n
            return dict(units)

        return self._read("units_per_tenant", count, key_missing=True)

    def late_rows(self) -> int:
        """6.6: the rows that this run wrote into the late file (TX10), which holds rows of the `tenant` file only (1).
        Counted in memory, never by opening the file: 0 while there is none; an error while there is one that this run
        did not create (from an earlier run, or another writer's), or where nobody can tell. It also answers in a file
        that has failed, which is when late rows are written.

        #1112 L5 (spec 5.4, "Reads off the lock"): never takes the writer lock, so a pager called while TX10 holds it
        can call this. It reads what TX10 sets under that lock: `_late_unresolved` is set before anything is counted
        and cleared only after the look after COMMIT, and `_late_written` grows under the buffer mutex. Read in the
        instant between the late file's create and its pin, it may say "cannot be counted" (an error, never a
        number)."""
        if self._lock_fd is None or self.state == STATE_FENCED:  # the directory may be another writer's now
            raise SpoolNotServing(f"{self.stream} spool is {self.state}")
        with self._ledger.mutex:
            unresolved, pinned, written = self._late_unresolved, self._late_pin is not None, self._late_written
        if unresolved:  # a TX10 COMMIT whose result is not known, or whose look after it has not passed
            raise SpoolError("the rows of the late file cannot be counted")
        if pinned:
            return written
        if self._late_file_present():  # never opened: SQLite would create it, and the next start would fail closed
            with self._ledger.mutex:  # or created by TX10 since the read above: looked at once more
                unresolved, pinned, written = self._late_unresolved, self._late_pin is not None, self._late_written
            if pinned and not unresolved:
                return written
            raise SpoolError("the rows of the late file cannot be counted")
        try:
            os.stat(self.path)  # without the volume every file looks absent
        except OSError as exc:
            raise SpoolError(f"late_rows: {type(exc).__name__}") from exc
        return 0

    # ------------------------------------------------------------------ M6
    def truncate_wal(self) -> None:
        """Section 3, M6: empty the WAL, so that it keeps no bytes of rows that were deleted. Returns only after the
        result `(busy = 0, log = 0)`; otherwise 10 more attempts, 1 s apart, then it pages and raises.

        It says nothing about a drain: the caller checks that the rows are gone first. It holds `stream_guard`
        throughout, so never call it with that held; the writer lock is free between the attempts.
        """
        with self.stream_guard:
            why = self._truncate_once()
            for _ in range(WAL_TRUNCATE_RETRIES):
                if why is None:
                    return
                self._truncate_wait(WAL_TRUNCATE_RETRY_SECONDS)
                why = self._truncate_once()
        if why is not None:
            self._page("wal_not_truncated", f"{self.stream}: {why}")
            raise SpoolError(f"the WAL is not truncated: {why}")

    def _truncate_once(self) -> str | None:
        """None: done. Never waits for a reader, because every write would wait too (5.4). The truncation is a write:
        the check of every write (Q-927 (5)) runs first, or a gone file would only be retried by the read, and again
        before and after the checkpoint."""
        with self._writer_lock:
            why = self._truncate_check() if self.state == STATE_SERVING and self._conn is not None else None
        if why is not None:
            return why
        try:  # the file at the path is still this writer's: its own connection would not notice
            self._read("truncate_wal", lambda conn: None)
        except SpoolNotServing:
            raise
        except SpoolError as exc:
            return str(exc)
        with self._read_lock, self._writer_lock:  # no read connection is open
            if self.state != STATE_SERVING or self._conn is None or self._stopping:  # others stay as found (7.3, 7.4)
                raise SpoolNotServing(f"{self.stream} spool is {'closing' if self._stopping else self.state}")
            version = self._carried_version("truncate_wal")  # (`_checkpointed`)
            why = self._truncate_check()
            if why is not None:
                return why
            self._seen = None  # README 20 (a): an own write; the look after it records the files again
            try:
                self._conn.execute(f"PRAGMA busy_timeout={WAL_TRUNCATE_BUSY_TIMEOUT_MS}")
                try:
                    busy, log, _ = self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
                finally:
                    self._conn.execute(f"PRAGMA busy_timeout={_BUSY_TIMEOUT}")
            except sqlite3.Error as exc:
                name = getattr(exc, "sqlite_errorname", type(exc).__name__)
                self._resee("truncate_wal")  # a checkpoint that failed may have moved pages already
                if is_corrupt(exc):
                    self._stop_damaged(f"truncate_wal:{name}")
                    raise SpoolCorrupt(f"truncate_wal: {name}") from exc
                return name
            why = self._truncate_check()
            how = self._checkpointed(version, "truncate_wal") if why is None and version is not None else None
            if how is not None:  # an outside commit since the last own write: stops as the look after it would
                self._stop_for(how)
                raise (EpochFenced if self.state == STATE_FENCED else SpoolCorrupt)(
                    f"{self.stream}: truncate_wal: the file at the path is {how}")
        return why if why is not None or (busy, log) == (0, 0) else f"busy = {busy}, log = {log}"

    def _truncate_check(self) -> str | None:
        """With the writer lock held: a file that is gone, cut or replaced stops the writer and raises; one that cannot
        be looked at is retried, as before."""
        try:
            self._check_main_file("truncate_wal")
        except SpoolNotServing:
            raise
        except SpoolError as exc:
            return str(exc)
        return None

    def _truncate_wait(self, seconds: float) -> None:
        """`close()` ends it early. A file that stopped is seen when it ends. The next attempt then raises."""
        with self._ledger.mutex:
            self._ledger.mutex.wait_for(lambda: self._stopping or self.state != STATE_SERVING, seconds)
