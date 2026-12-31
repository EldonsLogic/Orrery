"""PLT-028 slices 1, 2a and 2b-1 to 2b-6b: one spool file (docs/specs/gateway-audit-spool.md revision 2.3).

Built here: start (section 1 version check and pragmas; 4.4 steps 1 to 4 and 6), the first key of a fresh file,
TX0, TX1, TX2 and TX6; slice 2a adds TX3, TX4, TX7 and TX12 (`writes.py`); slice 2b-1 adds admission W, T, G, K
and S and the 5.3 guard (`admission.py`); slice 2b-2 adds path R, the buffer and TX9 (`buffer.py`), the in-memory
mirror, the in-flight cap and the FIFO writer lock (`ledger.py`); slice 2b-3 adds path S before the lock
(`security.py`), the 60 s aggregates (`aggregates.py`) and the 4.8 stops (`stops.py`); slice 2b-4 adds recovery step 5
(`store.py`); slice 2b-5 adds step 7, path X and TX11 (`reconcile.py`); slice 2b-6b adds the read calls and the WAL
truncation (`reads.py`); slice 2b-6c adds TX5 (`prune.py`) and the ids that the spool issues itself (Q-925, option (a));
slice 2b-7 adds the retry of a failed TX2 (`outcomes.py`) and `report_confirmed` (`confirm.py`); slice 2b-8 adds
TX10, the late file (`late.py`); slice 3 adds the start check of the late file (`late_start.py`). Not built: the
7.4 drain of a failed file, and a real store. This
module is not wired into the edge
gateway; the PLT-024 in-memory audit sink is unchanged.
"""
from __future__ import annotations

import contextlib
from datetime import datetime, timezone
import errno
import fcntl
import os
import sqlite3
import stat
import threading
import time
from typing import Any, Callable, Mapping
import urllib.parse
import uuid

from .constants import (
    CHAIN_ZERO, CORRUPT_MARKER_SUFFIX, DESTROY_MARKER_SUFFIX, FAILED_MARKER_SUFFIX, FILE_NAMES, FILE_TIME_ROUNDING_NS,
    IDENTITY_FIELDS, INSTANCE_ID_MAX_BYTES,
    ISSUED_UNUSED_CAP, KEY_ID_MAX_BYTES, LATE_FILE_NAME, LOCK_SUFFIX, MAIN_FILE_REPLACED, MAIN_FILE_SYMLINK,
    OPEN_ROW_RESERVED_UNITS,
    OPEN_ROW_UNITS, OUTCOME_RETRY_MIN_SECONDS,
    OWNER_DIFFERS, PRAGMAS, RECORD_UNITS, RECOVERY_SEQ_BOUND, ROUTE_FIELDS, SCHEMA_VERSION, STATE_CLOSED, STATE_CORRUPT,
    STATE_FAILED_CLOSED, STATE_FENCED, STATE_KEY_MISSING, STATE_SERVING, STATE_STARTING, STREAMS,
    TEST_ENVIRONMENTS, UNKNOWN_AFTER_RESTART, UNRECORDED_PAGE_NS,
)

from .admission import PhysicalGuard, admit
from .aggregates import AggregateLoop
from .buffer import BufferWrites
from .confirm import Confirmation
from .crypto import KeyProvider, KeyRing, KeyUnavailable, canonical_body, chain_next, open_row_mac
from .late import LateWrites
from .late_start import LateStart
from .ledger import AuditIdsExhausted, FifoLock, Ledger
from .recovery import (
    VERIFY_FAILED, VERIFY_KEY_MISSING, _Fail, check_open_row_binding, check_open_row_mac, strict_text, verify_file,
)
from . import rows
from .errors import (
    EpochFenced, MainFileUnseen, RecordRefused, SpoolCorrupt, SpoolError, SpoolFailedClosed, SpoolLocked,
    SpoolNotServing, StartInterrupted,
    SpoolFull, SpoolStartRefused, check_sqlite_version, is_corrupt, is_full, is_io_error, is_passing_read,
)
from .file_guard import tombstone_suffix
from .schema import SCHEMA_SQL, SPOOL_DDL, expected_schema
from .reads import ReadCalls
from .reconcile import Reconcile
from .security import SecurityBuckets, SecurityRefusals
from .signin import SigninWindow
from .outcomes import OutcomeRetry
from .prune import Pruning
from .stops import WriteStops
from .store import AuditStore, StoreComparison
from .writes import SliceTwoWrites


def _utc_ms() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _mode(path: str, what: str) -> int | None:
    """`st_mode` by `lstat`, None if absent. Only `FileNotFoundError` means absent; any other error is no answer and
    raises `MainFileUnseen`, which ends the start with one page and no marker (items 15 and 17 of #947: before, it
    counted as present, and one failing look at the late file wrote `.failed` for good)."""
    try:
        return os.lstat(path).st_mode
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise MainFileUnseen.of(what, exc) from exc


def _present(path: str, what: str) -> bool:
    return _mode(path, what) is not None


def _is_link(path: str) -> bool:
    """Review L1: a symbolic link at the file's path, live or dangling."""
    mode = _mode(path, "the database file")
    return mode is not None and stat.S_ISLNK(mode)


def _under_one_page(fd: int | str) -> bool:
    """The main file is smaller than one of its own pages (bytes 16 and 17 of its header; 1 means 65,536). SQLite makes
    no such file, and opening one of 0 or 1 byte would empty its `-wal`. `_open` passes its pinned descriptor, so the
    file judged is the file opened; a path is for the tests, before SQLite has the file."""
    if isinstance(fd, str):
        pinned = os.open(fd, os.O_RDONLY | os.O_CLOEXEC)
        try:
            return _under_one_page(pinned)
        finally:
            os.close(pinned)
    size = os.fstat(fd).st_size
    page = int.from_bytes(os.pread(fd, 18, 0)[16:], "big")  # an error is a failing look (#1034 L6), never "small"
    return size < max(65_536 if page == 1 else page, 512)


def _identity(found: os.stat_result) -> tuple[int, int]:
    return found.st_dev, found.st_ino


def _at_path(path: str, pinned: os.stat_result) -> str | None:
    """None if the file at the path is the pinned one; else `gone` or `replaced`. A `MainFileUnseen` if the path cannot
    be looked at, which ends the start without a marker, as at TX0."""
    try:
        found = os.stat(path, follow_symlinks=False)  # #1034 item 3: a link put in its place is another file
    except FileNotFoundError:
        return "gone"
    except OSError as exc:
        raise MainFileUnseen.of("the database file", exc) from exc
    return None if _identity(found) == _identity(pinned) else "replaced"


def _pin(path: str) -> int | None:
    """Item 14 of #934: a descriptor held open across `sqlite3.connect`, so its inode cannot be freed and reused (ext4
    reuses a freed inode number at once, probed). None if nothing is there. The main file's pin is closed before
    SQLite's first statement: `connect` takes no lock (probed in /proc/locks), and closing any descriptor of the file
    after that would end the locks of the writer's connection. The `-wal`'s pin stays open until it is compared after
    `quick_check`: SQLite holds POSIX locks only on the main file and the `-shm` (probed), none on the `-wal`.

    Item 9 of #947 (M1, L3): `O_NONBLOCK`, so a pipe there opens at once instead of hanging the start with the lock held,
    and then anything but a regular file is refused as `corrupt`, without a marker (`_Fail`); so is a symbolic link
    (`ELOOP`), which is planted, not a disk fault. Any other error ends the start without a marker, as a look at TX0."""
    wal = path.endswith("-wal")
    what, name = ("the -wal file", "wal") if wal else ("the database file", "main_file")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOCTTY | os.O_CLOEXEC)
    except FileNotFoundError:
        return None
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise _Fail("wal_symlink" if wal else MAIN_FILE_SYMLINK) from exc
        if exc.errno == errno.ENXIO:  # a socket
            raise _Fail(f"{name}_not_regular") from exc
        raise MainFileUnseen.of(what, exc) from exc
    try:
        regular = stat.S_ISREG(os.fstat(fd).st_mode)
    except OSError as exc:
        os.close(fd)
        raise MainFileUnseen.of(what, exc) from exc
    if not regular:
        os.close(fd)
        raise _Fail(f"{name}_not_regular")
    return fd


def _create_pinned(path: str) -> int:
    """A fresh file is pinned by its exclusive create. One planted after the look that found none is `corrupt`, without
    a marker (item 11 of #947, our L2); any other error of the create ends the start as a failing look does."""
    try:
        return os.open(path, os.O_RDONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    except FileExistsError as exc:
        raise _Fail("main_file_planted") from exc
    except OSError as exc:
        raise MainFileUnseen.of("the database file", exc) from exc


class _FoundUnderLock(Exception):
    """Round 2 of #1180: what the look after `BEGIN` found (`_main_file_now`); `_transaction` rolls back, then stops."""

    def __init__(self, how: str) -> None:
        super().__init__(how)
        self.how = how


class SpoolFile(BufferWrites, AggregateLoop, SecurityRefusals, WriteStops, StoreComparison, Reconcile,
                ReadCalls, Pruning, OutcomeRetry, LateWrites, LateStart, Confirmation, SigninWindow, SliceTwoWrites):
    """One `tenant` or `preauth` spool file of one gateway instance. Use `SpoolFile.start(...)`."""

    def __init__(self) -> None:  # use start()
        self.state = STATE_STARTING
        self.reason = ""
        self.pages: list[tuple[str, str]] = []
        self.missing_keys: tuple[str, ...] = ()
        self.epoch = 0
        self._conn: sqlite3.Connection | None = None
        self._lock_fd: int | None = None
        self._writer_lock = FifoLock()
        self._ledger = Ledger()
        self._flusher: threading.Thread | None = None
        self._stopping = False
        self._buckets = SecurityBuckets()
        self._source_key: bytes | None = None
        self._unrecorded_paged_at: int | None = None
        self._too_large_paged_at: float | None = None  # Q-914 (b): `buffer.py`
        self.audit_ids_refused = 0  # fix round 1, M1: `issue_audit_id` calls refused at the cap; under the mutex
        self._exhausted_paged_at: int | None = None
        self._aggregated_at = time.monotonic()
        self._aggregates_lock = threading.Lock()  # taken before the writer lock, never inside it
        self._windows: dict[str, str] = {}  # window starts of refused aggregates, by tenant
        self._last_counts = False  # #1114 N1: set by the stop drain; before it no TX4 starts once `_stopping` is set
        self._close_flush = False  # Q-915: set by the stop drain once its first counts are tried; TX9 then keeps 16 MiB
        self._marker_tried_at = 0.0
        self.stream_guard = threading.Lock()  # 6.1; taken before the writer lock, never inside it
        self._read_lock = threading.Lock()  # the read connection; after `stream_guard`, before the writer lock
        self._page_bytes, self._main_file_id = 0, (0, 0)  # set when the file is opened
        self._main_file_size = 0  # Q-927 (5): the largest size seen of the file opened at start; writer lock
        self._wal_id = (0, 0)  # Q-927 (5): device and inode of the `-wal` that the writer's connection holds
        # README 20 (a): size and `st_mtime_ns` of the main file and the `-wal` after this writer's own last write;
        # None while an own write runs or after one whose end was not looked at: the next look records. Writer lock.
        self._seen: tuple[int, int, int, int] | None = None
        # The gap left in #1180: `PRAGMA data_version` read once the last own write held SQLite's lock (or recorded
        # with `_seen`); the next write compares it under its lock. None: the next one records, uncompared. Writer lock.
        self._version: int | None = None
        self._set_back_paged_at: int | None = None  # README 20 (a): moves inside the allowance page once a minute
        self._set_back_found: str | None = None  # Eldon's D: the files whose time went back, paged by `_stop_for`
        self._main_file_paged = False  # under `_read_lock`
        self._main_file_unseen = False  # review L3, Eldon's D14: the last look could not `stat`; writer lock
        self._unseen_paged_at: int | None = None  # D14: `main_file_unseen` pages at most once a minute; writer lock
        self._store: AuditStore | None = None
        self._created = False  # this run made the file
        self._compared = False  # step 5 passed; set under the mutex
        self._fresh_kept = False  # step 5 of a file this start created: no store answer, or its stop marker written
        self._reconciled = False  # step 7 had an answer, whatever it found; set under the mutex
        self._h0 = 0  # 4.4 step 6: the head after recovery, fixed for this run
        self._missing: dict[str, str] = {}  # audit_id: tenant; changes under both locks
        self._undeleted_stops: set[str] = set()  # ended, but the marker is still there; writer lock
        self._step7_wanted, self._deferred_running = 0, False  # under the mutex
        self._platform_stream: Callable[[str, Mapping[str, Any]], None] | None = None
        self._store_failure = "no answer"
        self._undecided_since: float | None = None  # since when step 5 or 7 waits for an answer; None: neither does
        self._undecided_sent: set[str] = set()
        self.guard_refusal: str | None = None  # condition 10: why path R, the first to be refused, is refused now
        self.audit_drop_count = 0  # admitted records lost outside a crash; must stay 0 (5.2)
        self._hook: Callable[[str], None] | None = None
        self._open_ids: tuple[str, ...] = ()
        self.receipt_rejected_total = 0  # 6.3: `rejected` and `conflict` receipts applied by TX5; under the mutex
        self._kept: dict[str, Any] = {}  # 4.2: audit_id: `Kept`, in arrival order; under the mutex (`outcomes.py`)
        self._kept_failed: set[str] = set()  # the kept outcomes that failed at least once; under the mutex
        self._kept_due, self._kept_delay = 0.0, OUTCOME_RETRY_MIN_SECONDS  # the next retry; under the mutex
        self._kept_unknown: set[str] = set()  # kept outcomes whose COMMIT took or may have taken; under the mutex
        self._buffer_unknown = 0  # slice 2b-9: the first records of the buffer, whose TX9 COMMIT took or may have
        # taken (unresolved, or into a file that then left the path); under the mutex
        self._in_commit: str | None = None  # slice 2b-9: the TX whose COMMIT this writer runs now; writer lock
        # #1114 F4: what that transaction carries, if a stop during its COMMIT must mark it: TX9's batch size, or the
        # audit_id of a kept outcome's TX2 (never a direct `write_outcome`, F6); reset at each BEGIN; writer lock
        self._commit_carries: int | str | None = None
        self._init_late()  # TX10 (`late.py`)
        self._init_confirmation()  # 6.5: nothing counts as confirmed in a new run (`confirm.py`)
        self._init_signin()  # 4.6: the sign-in window, `preauth` only (`signin.py`)

    # ------------------------------------------------------------------ start
    @classmethod
    def start(
        cls,
        directory: str | os.PathLike[str],
        *,
        stream: str,
        instance_id: str,
        keys: KeyProvider,
        environment: str = "production",
        test_hook: Callable[[str], None] | None = None,
        clock: Callable[[], str] = _utc_ms,
        pager: Callable[[str, str], None] | None = None,
        sqlite_version: tuple[int, ...] | None = None,
        tenant_file: "SpoolFile | None" = None,
        store: AuditStore | None = None,
        platform_stream: Callable[[str, Mapping[str, Any]], None] | None = None,
    ) -> "SpoolFile":
        """Recovery steps 1 to 7 (4.4). Without `store` steps 5 and 7 never run: the file serves as with a store that
        never answers, so the wiring must pass one. `platform_stream(event, fields)` takes the calls of
        `reconcile_missing` (6.8), raises if it did not, and without it every such call is refused."""
        if test_hook is not None and environment not in TEST_ENVIRONMENTS:
            raise SpoolStartRefused("test hooks are refused outside dev and test (ADR-0041 pattern)")
        if sqlite_version is not None and environment not in TEST_ENVIRONMENTS:
            raise SpoolStartRefused("the SQLite version override is a test hook (review L9)")
        check_sqlite_version(sqlite_version)
        if stream not in STREAMS:
            raise SpoolStartRefused(f"unknown stream {stream!r}")
        if not (tenant_file is None or (stream == "preauth" and tenant_file.stream == "tenant")):
            raise SpoolStartRefused("tenant_file is the `tenant` file, and only for starting `preauth` (5.3)")
        if not isinstance(instance_id, str) or not instance_id:
            raise SpoolStartRefused("instance_id is required")
        try:  # it is in every body, so it is measured as it is written there
            id_bytes = len(canonical_body([instance_id])) - 4
        except ValueError as exc:  # a lone surrogate
            raise SpoolStartRefused("instance_id is not valid text") from exc
        if id_bytes > INSTANCE_ID_MAX_BYTES:
            raise SpoolStartRefused(f"instance_id is over {INSTANCE_ID_MAX_BYTES} encoded bytes")
        if tenant_file is not None and tenant_file.instance_id != instance_id:  # slice 6: 4.6 reads its flags
            raise SpoolStartRefused("tenant_file belongs to another instance")

        self = cls()
        self.directory = os.fspath(directory)
        self.stream, self.instance_id = stream, instance_id
        self.path = os.path.join(self.directory, FILE_NAMES[stream])
        # `preauth` only: the `tenant` file of this instance, whose open rows the volume floor must count (5.3).
        self._guard = PhysicalGuard(self.path, stream, *([tenant_file.held_rows] if tenant_file is not None else []))
        self._tenant_file = tenant_file  # whose store, reports, key and backlog the window reads too (4.6, Q-1025)
        self._ring, self._store = KeyRing(keys), store
        self._hook, self._clock, self._pager = test_hook, clock, pager
        self._platform_stream = platform_stream
        self._window_start = clock()
        try:
            self._take_lock()  # step 1, guarded (#1034 item 7): a failing look at the lock file pages as any other
            self._open()  # step 2 (and creation of a fresh file)
            if self.state == STATE_STARTING:
                self._tx0()  # step 3
            if self.state == STATE_STARTING:
                self._step4()
            if self.state == STATE_STARTING:
                self._step5()
            if self.state == STATE_STARTING:
                self._step6()
            if self._compared:  # 4.4: with the store up the file serves after step 7
                if self._step7(STATE_STARTING):
                    self._undecided_since = None
            if self.state == STATE_STARTING:
                self._set_state(STATE_SERVING, "")
            self._start_deferred()
            self._signin_tick()  # slice 6 (4.6): a `preauth` file that starts with a missing key has its window open
        except BaseException as exc:
            if isinstance(exc, StartInterrupted):  # #1034 item 19: one page, no marker; the next start checks again
                self._page("start_interrupted", f"{self.stream}: {exc}")
            elif isinstance(exc, MainFileUnseen):  # items 10 and 17 of #947: from any step, one page (a step that paged
                self._unseen(exc, "start")  # already is inside the minute) and no marker; the next start looks again
            elif isinstance(exc, MemoryError):  # #1063 L2: in the open or TX0 (steps 4 to 7 raise `StartInterrupted`)
                self._page("start_interrupted", f"{self.stream}: start:MemoryError")
            self.close()
            raise
        return self

    def _take_lock(self) -> None:
        """Only `BlockingIOError` is another writer. Any other error (a read-only, full or gone disk, no rights,
        ENOLCK) is a failing look: one page, no marker, nothing served, and the next start looks again (#1034 item 7)."""
        try:
            fd = os.open(self.path + LOCK_SUFFIX, os.O_RDWR | os.O_CREAT, 0o600)
        except OSError as exc:
            raise MainFileUnseen.of("the lock file", exc) from exc
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            raise SpoolLocked(f"{self.path} is locked by another writer") from None
        except OSError as exc:
            os.close(fd)
            raise MainFileUnseen.of("the lock file", exc) from exc
        self._lock_fd = fd

    def _open(self) -> None:
        if _present(self.path + DESTROY_MARKER_SUFFIX, "the .destroying marker"):  # slice 7: 7.4 step 3 began here
            self._stop_writer(STATE_FAILED_CLOSED, "destroy_marker_present")
            return
        if _present(self.path + tombstone_suffix(self.instance_id), "the .destroyed marker"):  # #1145 L7
            self._stop_writer(STATE_FAILED_CLOSED, "instance_destroyed")  # its files are gone: never a new seq 1
            return
        if _present(self.path + CORRUPT_MARKER_SUFFIX, "the .corrupt marker"):  # first; `quick_check` may find nothing
            self._stop_writer(STATE_CORRUPT, "corrupt_marker_present")
            return
        if _present(self.path + FAILED_MARKER_SUFFIX, "the .failed marker"):
            self._stop_writer(STATE_FAILED_CLOSED, "failed_marker_present")
            self._late_at_start(report_only=True)  # slice 3: what the late file holds, paged (`late_start.py`)
            return
        self._read_stop_markers()
        if _is_link(self.path):  # review L1: SQLite would put the `-wal` next to the target; refused, no marker
            self._stop_writer(STATE_CORRUPT, MAIN_FILE_SYMLINK)
            return
        if self._late_at_start(report_only=False):  # 4.4 step 2, slice 3 (`late_start.py`): True if it stopped
            return
        journal = _mode(self.path + "-journal", "the -journal file")
        if journal is not None and not stat.S_ISREG(journal):  # SQLite opens it at once to look for a hot journal,
            self._stop_writer(STATE_CORRUPT, "journal_not_regular")  # and a pipe there would hang the start (#947)
            return
        if self._hard_link_refused():  # #1034 item 33: before the `-wal` is opened (closing a descriptor of a file
            return  # that is another log's main file would end that log's locks) and before a fresh file is created
        fresh = not _present(self.path, "the database file")  # item 15: `exists` said False for a path not seen
        if fresh and (journal is not None or _present(self.path + "-wal", "the -wal file")):
            self._stop_writer(STATE_CORRUPT, "journal_without_database")
            return
        if fresh:
            try:  # the first key must load before anything is created (F9)
                active_key_id = self._ring.current_key_id()
                self._ring.derived(active_key_id)
            except KeyUnavailable as exc:
                raise SpoolStartRefused(f"first key of a fresh file does not load: {exc}") from exc
        # Item 14 of #934: the file is pinned before SQLite opens it, and the path is compared with the pin after the
        # open, so a file swapped in during the open is never served. The `-wal` is pinned first, so a fresh file is
        # created as late as possible: a start killed between its create and the COMMIT of `_create` leaves a file
        # that every later start refuses (the runbook, item 11 of #947); a passing error there removes it (`_unmake`).
        main = wal = made = None
        try:
            wal = _pin(self.path + "-wal")  # SQLite opens it at its first statement; compared after `quick_check`
            main = _create_pinned(self.path) if fresh else _pin(self.path)
            if main is None:  # gone since `fresh` was decided: as a look at TX0 that finds it gone
                self._stop_writer(STATE_CORRUPT, "main_file_gone")
                return
            pinned = os.fstat(main)
            made = pinned if fresh else None
            if not fresh and _under_one_page(main):  # created owner-only above; SQLite gives -wal and -shm its mode
                self._stop_writer(STATE_CORRUPT, "file_under_one_page")
                return
            if wal is None and not fresh:  # item 13 of #947: paged before SQLite makes a new one, and only for a file
                self._page("wal_missing_at_start", self.stream)  # that can hold records; no stop (README 18)
            self._call_hook("open.before_connect")
            uri = "file:" + urllib.parse.quote(self.path) + "?mode=rw"
            conn = sqlite3.connect(uri, uri=True, isolation_level=None, check_same_thread=False)
            self._conn = conn
            self._call_hook("open.after_connect")
            how = _at_path(self.path, pinned)
            os.close(main)
            main = None
            if how is not None:
                self._stop_for_start(how)
                return
            self._main_file_id = pinned.st_dev, pinned.st_ino
            # Closing never checkpoints, so a corrupt or failed file keeps its bytes and its WAL (7.3, 7.4; M4).
            if not hasattr(conn, "setconfig"):
                raise SpoolStartRefused("Python 3.12 or later is needed (SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE)")
            conn.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
            conn.text_factory = strict_text
            if self._hard_link_refused():  # again before SQLite's first statement opens the `-wal` and `-shm` (#1034
                return  # item 33): the first connection cuts the `-shm` and rebuilds it
            self._set_pragmas(conn)
            if fresh:
                self._create(active_key_id)
                self._created = True
            (self._page_bytes,) = conn.execute("PRAGMA page_size").fetchone()
            try:  # one look that never follows a link (#1044 L3, L4)
                found = os.stat(self.path, follow_symlinks=False)
            except FileNotFoundError:
                self._main_file_lost("gone")
            if _identity(found) != self._main_file_id:  # another file, a link too: as the compare above, returned
                self._stop_for_start("replaced")
                return
            if found.st_size < self._page_bytes:  # a page field of 0 passes `_under_one_page`, and SQLite reads
                self._stop_writer(STATE_CORRUPT, "file_under_one_page")  # page 1 from the log (N1)
                return
            self._main_file_size = found.st_size
            self._check_opened()
            try:  # `quick_check` has read the file, so the connection holds its `-wal`; a link is never followed
                found = os.stat(self.path + "-wal", follow_symlinks=False)
                pinned_wal = None if wal is None else _identity(os.fstat(wal))  # #1034 L9: named as the -wal
            except FileNotFoundError:  # never seen: refused, without a marker, so the next start looks again
                if self.state == STATE_STARTING:
                    self._stop_writer(STATE_CORRUPT, "wal_gone")
                return
            except OSError as exc:  # item 13 of #947: not a raw `OSError`
                raise MainFileUnseen.of("the -wal file", exc) from exc
            if pinned_wal is not None and (found.st_dev, found.st_ino) != pinned_wal:
                if self.state == STATE_STARTING:  # swapped during the open: the connection may hold the pinned one
                    self._stop_writer(STATE_CORRUPT, "wal_replaced")
                return
            if not stat.S_ISREG(found.st_mode):  # a link put in after the pin found none: never taken as the `-wal`
                if self.state == STATE_STARTING:
                    self._stop_writer(STATE_CORRUPT, "wal_symlink" if stat.S_ISLNK(found.st_mode) else "wal_not_regular")
                return
            self._wal_id = found.st_dev, found.st_ino
        except sqlite3.DatabaseError as exc:
            if is_passing_read(exc) and self._unmake(made, wal):
                raise StartInterrupted(f"create:{_classify(exc)}") from exc
            self._stop_writer(STATE_CORRUPT, f"sqlite:{getattr(exc, 'sqlite_errorname', type(exc).__name__)}")
        except MemoryError as exc:
            if self._unmake(made, wal):
                raise StartInterrupted("create:MemoryError") from exc
            raise
        except _Fail as exc:
            self._stop_writer(STATE_CORRUPT, str(exc))
        except MainFileUnseen:  # a failing look keeps its page (`main_file_unseen`)
            self._unmake(made, wal)
            raise
        except OSError as exc:  # the main file's `fstat`, `pread` or size look: ends the start as a failing look
            raise MainFileUnseen.of("the database file", exc) from exc
        finally:
            for fd in (main, wal):
                if fd is not None:
                    os.close(fd)

    def _unmake(self, made: os.stat_result | None, wal: int | None) -> bool:
        """#1063 F1 (the partner's answer of 2026-12-26 14:11Z): a passing error before the create of a file this start
        made has committed (`_created`) removes that file, so the next start is a first start again and asks the store.
        It holds no record (records come after the start); the connection still holds its inode, so the look before each
        removal cannot match a reused number. Only under this writer's lock, and only if there was no `-wal` when the
        start began (else it is not ours). Side files first, the main file last: a removal that fails half way leaves
        the main file (the cut-off first start, or, if the create's COMMIT took, an empty file the next start serves),
        never a `-wal` without its main file. Safe against writers that respect the lock, not against the folder being
        changed by hand during the removal (the runbook's known limits). False: nothing more removed."""
        if made is None or wal is not None or self._created:
            return False
        try:
            if not self._lock_file_is_ours():
                return False
            for suffix in ("-journal", "-wal", "-shm", ""):
                if _at_path(self.path, made) is not None:  # swapped, or gone: not ours to remove
                    return False
                with contextlib.suppress(FileNotFoundError):
                    os.unlink(self.path + suffix)
        except (OSError, MainFileUnseen):
            return False
        with contextlib.suppress(OSError):  # without it a power cut may bring the cut-off file back (the runbook)
            self._sync_directory()
        return True

    def _stop_for_start(self, how: str) -> None:
        """Item 14: the file at the path after the open is not the pinned one. No marker, as for every refusal of
        `_open`, so the next start looks again; replaced is `fenced`, as the check of every write has it."""
        if how == "replaced":
            self._stop_writer(STATE_FENCED, "main_file_replaced")
        else:
            self._stop_writer(STATE_CORRUPT, "main_file_gone")

    def _late_file_present(self) -> bool:
        """The late file or any of its side files (#1116 L1: a `-wal` left alone may hold the rows)."""
        path = os.path.join(self.directory, LATE_FILE_NAME)
        return self.stream == "tenant" and any(_present(path + side, "the late file") for side in
                                               ("", "-wal", "-journal", "-shm"))

    @staticmethod
    def _set_pragmas(conn: sqlite3.Connection) -> None:
        for name, value, expected in PRAGMAS:
            conn.execute(f"PRAGMA {name}={value}").fetchall()
        for name, _, expected in PRAGMAS:
            row = conn.execute(f"PRAGMA {name}").fetchone()
            got = row[0] if row else None
            if isinstance(got, str):
                got = got.lower()
            if got != expected:
                raise SpoolStartRefused(f"pragma {name} reads back {got!r}, expected {expected!r}")

    def _create(self, active_key_id: str) -> None:
        """First key of a fresh file (F9): schema, `owner` (epoch 1) and `checkpoint` in one transaction."""
        conn = self._conn
        conn.execute("BEGIN IMMEDIATE")
        try:
            for statement in SPOOL_DDL:
                conn.execute(statement)
            conn.execute(
                "INSERT INTO owner (one, instance_id, stream, epoch, boot_id, schema_version) "
                "VALUES (1, ?, ?, 1, ?, ?)",
                (self.instance_id, self.stream, uuid.uuid4().hex, SCHEMA_VERSION),
            )
            conn.execute(
                "INSERT INTO checkpoint (one, head_seq, head_chain, pruned_through, pruned_chain, "
                "prune_receipt_version, active_key_id) VALUES (1, 0, ?, 0, ?, 0, ?)",
                (CHAIN_ZERO, CHAIN_ZERO, active_key_id),
            )
            conn.execute("INSERT INTO used_keys (key_id) VALUES (?)", (active_key_id,))  # Q-925 (a)
            conn.execute("COMMIT")
        except BaseException as first:  # #1063 F1: a ROLLBACK error that is not passing (damage) replaces the first,
            try:  # so damage is never hidden in either order and the file this start made is kept
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
            except (sqlite3.Error, MemoryError) as second:
                if isinstance(second, sqlite3.Error) and not is_passing_read(second):
                    raise second from first
            raise
        self._page("spool_created", f"{self.stream} fresh file, key {active_key_id}")

    def _check_opened(self) -> None:
        conn = self._conn
        result = conn.execute("PRAGMA quick_check").fetchall()
        if result != [("ok",)]:
            self._stop_writer(STATE_CORRUPT, "quick_check")
            return
        if set(conn.execute(SCHEMA_SQL)) != expected_schema():  # no planted trigger, view or index (L7)
            self._stop_writer(STATE_CORRUPT, "schema_objects")
            return
        owner = conn.execute("SELECT instance_id, stream, schema_version FROM owner WHERE one = 1").fetchone()
        if owner is None or owner[2] != SCHEMA_VERSION:
            self._stop_writer(STATE_CORRUPT, "schema_version")
        elif owner[0] != self.instance_id or owner[1] != self.stream:
            self._stop_writer(STATE_CORRUPT, OWNER_DIFFERS)

    def _tx0(self) -> None:
        conn, committing = self._conn, False
        try:
            self._call_hook("tx0.before_begin")
            self._check_main_file("tx0")
            self._seen = None  # README 20 (a): an own write; the look after it records the files again
            conn.execute("BEGIN IMMEDIATE")
            self._version = self._data_version()  # the first TX compares with it; fails as TX0's other statements
            conn.execute("UPDATE owner SET epoch = epoch + 1, boot_id = ? WHERE one = 1", (uuid.uuid4().hex,))
            (epoch,) = conn.execute("SELECT epoch FROM owner WHERE one = 1").fetchone()
            self._call_hook("tx0.before_commit")
            committing = True
            conn.execute("COMMIT")
            self._check_main_file("tx0")  # and after it, as in `_transaction` (review T1)
        except SpoolNotServing:  # the check of every write stopped it, and paged
            return
        except sqlite3.DatabaseError as exc:
            self._rollback(conn)  # a ROLLBACK that fails no longer escapes the start without a page
            # c287 item 3: a passing error before COMMIT, rolled back, is no proof of damage. No marker either way; only
            # the page's word changes. A COMMIT error keeps `corrupt` (whether it took is not known).
            if not committing and not conn.in_transaction and is_passing_read(exc):
                raise StartInterrupted(f"tx0:{_classify(exc)}") from exc
            self._stop_writer(STATE_CORRUPT, f"tx0:{getattr(exc, 'sqlite_errorname', '')}")
            return
        self.epoch = epoch

    def _step4(self) -> None:
        try:
            result = verify_file(self._conn, self._ring, self.instance_id, self.stream)
        except Exception as exc:  # noqa: BLE001 - never escapes start() (#789 L17)
            self._start_failed("step4", exc)
            return
        if result.status == VERIFY_FAILED:
            self._fail_closed(result.reason)
            return
        self._ledger.unclosed = len(result.open_audit_ids)
        if result.status == VERIFY_KEY_MISSING:
            self.missing_keys = result.missing_keys
            self._set_state(STATE_KEY_MISSING, "key_missing:" + ",".join(result.missing_keys))
            return
        if not result.usage_ok:
            try:
                self._transaction(
                    "usage_rewrite", lambda conn: self._rewrite_usage(conn, result.usage), allow=STATE_STARTING
                )
            except Exception as exc:  # noqa: BLE001 - never escapes start() (#789 L17, #814 item 1); a fenced or
                # corrupt file keeps its state
                _raise_if_unseen(exc)
                self._interrupt_if_passing("step4_usage_rewrite", exc)
                if self.state == STATE_STARTING:
                    self._fail_closed(f"step4_usage_rewrite:{type(exc).__name__}")
                return
            self._page("usage_mismatch_rewritten", self.stream)
        self._open_ids = result.open_audit_ids
        self._ledger.reconciled.update(result.reconciled_ids)
        self._ledger.units.update(result.usage)  # the mirror starts as the recomputed usage (5.2 step 1)

    def _start_failed(self, step: str, exc: Exception) -> None:
        """7.3: CORRUPT or NOTADB makes the file corrupt; any other error is a local-volume failure (#789 L17). A look
        at the path that failed ends the start without a marker (Eldon's item 16 of #934; steps 5 and 7 come here)."""
        _raise_if_unseen(exc)
        self._interrupt_if_passing(step, exc)  # only at start: a read of a serving file never comes here with one
        if is_corrupt(exc):  # card 6: with `.corrupt` on a running file (a read, a deferred step 7), none at start
            self._stop_damaged(f"{step}:{_classify(exc)}")
        else:
            self._fail_closed(f"{step}:{_classify(exc)}")

    def _interrupt_if_passing(self, step: str, exc: BaseException) -> None:
        """#1034 item 19, and for step 5, TX6 and the source key the partner's answer of 2026-12-25 09:41Z (Eldon's side
        yes): during a start of an old file, an error that only says SQLite could not read now (`_passing_cause`) ends
        the start as `StartInterrupted`: one page, no marker, and the next start checks the whole file again. Never
        later (a read or a deferred step 5 or 7 of a serving file keeps its own rule and its thread). Step 5 of a file
        this start created (#1063, the partner's answer of 2026-12-26 14:11Z): only once `_fresh_kept` holds (the store
        had no checkpoint, or its stop marker is written: the next start, seeing an old file, would apply F9 only to a
        checkpoint above 0), and then on its COMMIT too: that transaction writes nothing, so a COMMIT whose ROLLBACK
        took loses nothing."""
        fresh5 = self._created and step == "step5"
        if self.state != STATE_STARTING or (fresh5 and not self._fresh_kept):
            return
        cause = _passing_cause(exc, commit=fresh5)
        if cause is not None:
            raise StartInterrupted(f"{step}:{_classify(cause)}") from exc

    def _step6(self) -> None:
        for audit_id in self._open_ids:  # in seq order
            try:
                self._transaction(
                    "tx6",
                    lambda conn, a=audit_id: self._close_open_row(conn, a, self._recovery_outcome, recovery=True),
                    allow=STATE_STARTING,
                )
            except Exception as exc:  # noqa: BLE001 - never escapes start() (#814 item 1, review L4)
                _raise_if_unseen(exc)
                self._interrupt_if_passing("tx6", exc)  # rows closed by earlier TX6 commits stay closed
                if self.state not in (STATE_FAILED_CLOSED, STATE_FENCED, STATE_CORRUPT):
                    self._fail_closed(f"tx6_failed:{audit_id}:{type(exc).__name__}")
                return
        self._open_ids, self._ledger.unclosed = (), 0
        try:  # step 4 loaded the active key, so only the read can fail
            self._h0, _, key_id = self._head(self._conn)
            self._source_key = self._ring.derived(key_id)[1]
            self._active_key_id = key_id  # TX10's key (section 1); TX7 moves it on commit
        except Exception as exc:  # noqa: BLE001 - never escapes start() (#789 L17)
            self._start_failed("source_key", exc)

    @staticmethod
    def _recovery_outcome(intent: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "status": None, "error_code": None, "latency_ms": None, "upstream_correlation": None,
            "reason": UNKNOWN_AFTER_RESTART,
        }

    # ------------------------------------------------------------------ audit ids (Q-925, option (a))
    def issue_audit_id(self) -> str:
        """Q-925, option (a) (both founders 2026-12-20): the spool issues the ids itself and accepts only one that it
        issued in this run and that is not used yet. The wiring calls this once per request, on the file the request
        belongs to.

        Our readings, provisional (P, Q-938), not the founders': TX1, `begin_read`, TX3, TX12 and path R are the paths
        that check it, and each file has its own issued set. An id is used once its record commits (TX1, TX3, TX12),
        once it is buffered (path R) or once `begin_read` gives it a place; a call refused with nothing written leaves
        it unused, and a rollback gives it back. Issued ids are kept in memory only.

        Fix round 1, M1 (P): at most `ISSUED_UNUSED_CAP` ids issued and not used yet. Above it this raises
        `AuditIdsExhausted` (503 `audit_unavailable` for the request), adds 1 to `audit_ids_refused` and pages
        `audit_ids_exhausted` at most once per minute; no id is dropped. A request that ends without using its id
        (refused, given up, client gone) gives it back with `release_audit_id`, in its `finally`.
        """
        audit_id = uuid.uuid4().hex
        with self._ledger.mutex:
            if len(self._ledger.issued) < ISSUED_UNUSED_CAP:
                self._ledger.issued.add(audit_id)
                return audit_id
            self.audit_ids_refused += 1
            now, paged = time.monotonic_ns(), self._exhausted_paged_at
            page = paged is None or now - paged >= UNRECORDED_PAGE_NS
            if page:
                self._exhausted_paged_at = now
        if page:
            self._page("audit_ids_exhausted", f"{self.stream}: {ISSUED_UNUSED_CAP} ids issued and not used")
        raise AuditIdsExhausted(f"{self.stream}: {ISSUED_UNUSED_CAP} audit ids are issued and not used yet")

    def release_audit_id(self, audit_id: str) -> None:
        """Fix round 1, M1 (P, Q-938): give back an id that was issued and not used; it is refused from then on.
        Nothing happens for an id that is used, held by a read (`end_read` ends that) or unknown."""
        with self._ledger.mutex:
            self._ledger.issued.discard(audit_id)

    def issued_unused(self) -> int:
        """Q-925 (a): ids issued in this run and not used yet (a metric, bounded by `ISSUED_UNUSED_CAP`)."""
        with self._ledger.mutex:
            return len(self._ledger.issued)

    def _check_issued(self, audit_id: str) -> None:
        """Q-925 (a), before any work: refuses an id that this file did not issue in this run, or that is used."""
        with self._ledger.mutex:
            self._ledger.check_issued(audit_id)

    def _take_read_or_spend(self, audit_id: str, tenant_id: str) -> bool:
        """Inside TX3 or TX12, under the writer lock: take over the read that `begin_read` holds for this id and tenant
        (True), or spend an issued id (False); a rollback undoes either. Never decided before the lock (H2)."""
        with self._ledger.mutex:
            if self._ledger.take_read(audit_id, tenant_id):
                return True
            self._ledger.spend(audit_id)
            return False

    def _spend(self, audit_id: str) -> None:
        with self._ledger.mutex:
            self._ledger.spend(audit_id)

    # ------------------------------------------------------------------ writes
    def write_intent(self, audit_id: str, tenant_id: str, fields: Mapping[str, Any]) -> int:
        """TX1: commit the write-through intent and its open row before the handler. Returns its `seq`.

        Admission W (5.1) first: over a limit or the 5.3 guard nothing is written. Any exception means 503
        `audit_unavailable` and the handler is never called.
        """
        self._check_ids(audit_id, tenant_id)  # preauth is refused below, after these checks
        self._check_issued(audit_id)
        extra = rows.intent_fields(fields)

        def tx1(conn: sqlite3.Connection) -> int:
            self._spend(audit_id)  # Q-925 (a); given back if this rolls back
            self._admit(conn, "W", tenant_id, audit_id)
            self._audit_id_unused(conn, audit_id)  # #825 M1: TX3 or TX12 may already have written this id
            head_seq, head_chain, key_id = self._head(conn)
            seq = head_seq + 1
            intent = dict(extra, **self._spool_fields(seq, key_id, "intent", audit_id, tenant_id))
            body = self._encode(intent)
            # TX2 and TX6 copy fields from this intent; refuse now an intent whose outcome could exceed the ceiling
            # with every outcome field at its bound, the widest `seq` and the longest key id (M5, L1).
            self._outcome_body(intent, audit_id, tenant_id, RECOVERY_SEQ_BOUND, "k" * KEY_ID_MAX_BYTES,
                               rows.largest_outcome())
            k_chain, k_mac = self._ring.derived(key_id)
            chain = chain_next(k_chain, head_chain, body)
            self._insert_record(conn, seq, "intent", audit_id, tenant_id, key_id, chain, body)
            mac = open_row_mac(
                k_mac, instance_id=self.instance_id, stream=self.stream, audit_id=audit_id, tenant_id=tenant_id,
                seq=seq, key_id=key_id, reserved_units=OPEN_ROW_RESERVED_UNITS, chain=chain, intent_body=body,
            )
            conn.execute(
                "INSERT INTO open_intents (audit_id, seq, tenant_id, key_id, chain, intent_body, reserved_units, "
                "row_mac) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (audit_id, seq, tenant_id, key_id, chain, body, OPEN_ROW_RESERVED_UNITS, mac),
            )
            self._set_head(conn, seq, chain)
            self._usage_add(conn, tenant_id, "write_through", RECORD_UNITS + OPEN_ROW_UNITS)
            # TX10 builds a late outcome from this, never from the stopped file, whose row may be absent (F4).
            copied = {k: intent[k] for k in IDENTITY_FIELDS + ROUTE_FIELDS if k in intent}
            self._ledger.on_commit(lambda: self._intents.__setitem__(audit_id, copied))
            return seq

        if self.stream != "tenant":
            raise RecordRefused("preauth never has open_intents rows")
        return self._transaction("tx1", tx1)

    def write_outcome(self, audit_id: str, outcome: Mapping[str, Any]) -> int:
        """TX2: close the open row with the real outcome. Returns its `seq`.

        Identity, tenant and route fields come from the verified open row, never from the caller. An absent row,
        a bad `row_mac` or a broken binding fails the file closed (F4; `record_outcome` then takes the late path, TX10).
        One attempt, and any failure is raised: the wiring calls `record_outcome` (4.2), which keeps and retries. Refused for an id
        whose outcome `record_outcome` keeps, checked under the writer lock, so the two never both write.
        """
        self._check_audit_id(audit_id)
        fields = self._tx2_fields(outcome)

        def tx2(conn: sqlite3.Connection) -> int:
            with self._ledger.mutex:
                if audit_id in self._kept:
                    raise RecordRefused(f"an outcome for audit_id {audit_id!r} is already kept")
            return self._close_open_row(conn, audit_id, lambda intent: fields, recovery=False)

        return self._transaction("tx2", tx2)

    def _close_open_row(
        self,
        conn: sqlite3.Connection,
        audit_id: str,
        outcome_for: Callable[[Mapping[str, Any]], Mapping[str, Any]],
        *,
        recovery: bool,
        ts: str | None = None,
    ) -> int:
        """Shared by TX2 and TX6: verify the open row, append the outcome, delete the row, usage -1. `ts`: when a
        retried TX2 first began (4.2); else now. Q-910 (a): an outcome that names a security refusal is a `security`
        record; no admission S is taken (path O) and its unit stays in `write_through`, where the intent reserved it
        (fix round 1: never in R_s, `recovery.unit_class`)."""
        row = conn.execute(
            "SELECT audit_id, seq, tenant_id, key_id, chain, intent_body, reserved_units, row_mac "
            "FROM open_intents WHERE audit_id = ?",
            (audit_id,),
        ).fetchone()
        if row is None:
            raise _Fail(f"open_row_absent:{audit_id}")
        row = dict(zip(("audit_id", "seq", "tenant_id", "key_id", "chain", "intent_body", "reserved_units",
                        "row_mac"), row))
        # Key-free checks first (N7, review M3), then the key load and the MAC.
        intent = check_open_row_binding(row, self.instance_id, self.stream)
        retained = conn.execute("SELECT phase, body, chain FROM records WHERE seq = ?", (row["seq"],)).fetchone()
        if retained is not None and (retained[0] != "intent" or retained[1] != row["intent_body"]
                                     or retained[2] != row["chain"]):
            raise _Fail(f"open_row_differs_from_intent:{audit_id}")
        if conn.execute(
            "SELECT 1 FROM records WHERE audit_id = ? AND phase IN ('outcome', 'reconcile')", (audit_id,)
        ).fetchone():
            raise _Fail(f"open_row_has_outcome:{audit_id}")
        try:
            check_open_row_mac(self._ring, row, self.instance_id, self.stream)
        except KeyUnavailable as exc:
            # Step 4 loaded every open row's key into the ring, which evicts only a key with no committed row (TX7
            # rolled back, #814 Info I2; #825 L1), and TX1 writes only under the active key; so on a running file an
            # unloadable key here is tampering (M3). Revisit with eviction.
            raise _Fail(f"open_row_key_unavailable:{audit_id}") from exc

        head_seq, head_chain, key_id = self._head(conn)
        seq = head_seq + 1
        outcome = outcome_for(intent)
        audit_class = rows.closing_class(outcome)
        body = self._outcome_body(intent, audit_id, row["tenant_id"], seq, key_id, outcome, ts)
        k_chain, _ = self._ring.derived(key_id)
        chain = chain_next(k_chain, head_chain, body)
        self._insert_record(conn, seq, "outcome", audit_id, row["tenant_id"], key_id, chain, body, audit_class)
        conn.execute("DELETE FROM open_intents WHERE audit_id = ?", (audit_id,))
        self._set_head(conn, seq, chain)
        self._usage_add(conn, row["tenant_id"], "write_through", RECORD_UNITS - OPEN_ROW_UNITS)

        def settle() -> None:
            self._ledger.add_units(row["tenant_id"], "write_through", RECORD_UNITS - OPEN_ROW_UNITS)
            self._ledger.in_flight.pop(audit_id, None)  # 5.4: in flight until the outcome commits
            self._intents.pop(audit_id, None)

        self._ledger.on_commit(settle)
        return seq

    # ------------------------------------------------------------------ transactions
    _head = staticmethod(rows.head)
    _set_head = staticmethod(rows.set_head)
    _insert_record = staticmethod(rows.insert_record)
    _usage_add = staticmethod(rows.usage_add)
    _rewrite_usage = staticmethod(rows.rewrite_usage)
    _encode = staticmethod(rows.encode)

    def _transaction(self, name: str, fn: Callable[[sqlite3.Connection], Any], *, allow: str = STATE_SERVING) -> Any:
        """`BEGIN IMMEDIATE`, the look at the files again under the lock and the compare of `PRAGMA data_version`, then
        the epoch check, explicit `ROLLBACK` on any exception (section 3)."""
        with self._writer_lock, self._ledger:
            if self.state != allow or self._conn is None:
                raise SpoolNotServing(f"{self.stream} spool is {self.state}")
            conn = self._conn
            self._check_main_file(name)  # Q-927 (5): before every write, in this one place
            fail_reason = corrupt_reason = self._commit_carries = None
            began = False
            try:
                conn.execute("BEGIN IMMEDIATE")
                # Round 2 of #1180, the Medium: `BEGIN` may wait up to 5 s for an outside tool's lock (a restore, a
                # DELETE). Look again now that the lock is held, against what this writer's last write left, and only
                # then clear the record; before the epoch read, so an older copy is never taken for a take over.
                held = self._main_file_now()
                if held is not None:
                    raise _FoundUnderLock(held)
                # The gap left in #1180: an outside commit whose frames reached the -wal before a look recorded it
                # changes only the -shm, so no `stat` sees it. `PRAGMA data_version` moves for every other connection's
                # commit and not for this writer's own: compare it with the one read under the last own write's lock.
                version = self._version_under_lock()
                if self._version is not None and version != self._version:
                    raise _FoundUnderLock("wal rewritten")
                self._version = version
                self._seen = None  # README 20 (a): an own write from here; the look after COMMIT records again
                began = True
                epoch = conn.execute("SELECT epoch FROM owner WHERE one = 1").fetchone()
                if epoch is None or epoch[0] != self.epoch:
                    raise EpochFenced(f"owner.epoch is {epoch and epoch[0]}, this writer holds {self.epoch}")
                result = fn(conn)
                self._call_hook(f"{name}.before_commit")
            except BaseException as exc:
                self._rollback(conn)
                if began:  # a spilled cache may have put frames in the -wal; a failed `BEGIN` or look wrote nothing,
                    self._resee(name)  # so the record stays and the next look still compares (round 2 of #1180)
                if isinstance(exc, _FoundUnderLock):
                    self._stop_for(exc.how)
                    raise (EpochFenced if self.state == STATE_FENCED else SpoolCorrupt)(
                        f"{self.stream}: {name}: the file at the path is {exc.how}") from None
                if not began and isinstance(exc, MainFileUnseen) and not conn.in_transaction:  # the look under the
                    # lock: as the one before it; a ROLLBACK that did not take fails closed below (#1180 fix-check, Low)
                    self._unseen(exc, name)
                    raise
                if isinstance(exc, EpochFenced):
                    self._stop_writer(STATE_FENCED, str(exc))
                    raise
                if conn.in_transaction:  # the ROLLBACK did not take: a writer stuck in a transaction fails closed
                    # Checked before every other branch (#814 item 2); keeps what failed first (#814 Info I1).
                    fail_reason = f"{name}_rollback_failed:{_classify(exc)}"
                elif isinstance(exc, _Fail):
                    fail_reason = str(exc)
                elif isinstance(exc, KeyUnavailable):
                    raise SpoolError(f"key unavailable: {exc}") from exc
                elif isinstance(exc, sqlite3.Error) and is_corrupt(exc):
                    corrupt_reason = f"{name}:{getattr(exc, 'sqlite_errorname', '')}"
                elif isinstance(exc, sqlite3.Error) and is_full(exc):  # 7.2: rolled back, keep serving
                    raise SpoolFull(f"{name}: SQLITE_FULL") from exc
                elif isinstance(exc, sqlite3.Error):
                    raise SpoolError(f"{name}: {getattr(exc, 'sqlite_errorname', type(exc).__name__)}") from exc
                else:
                    raise
            if fail_reason is not None:
                self._fail_closed(fail_reason)
                raise SpoolFailedClosed(fail_reason)
            if corrupt_reason is not None:
                self._stop_damaged(corrupt_reason)
                raise SpoolCorrupt(corrupt_reason)
            commit_error: BaseException | None = None
            self._in_commit = name  # a stop from here on may follow a COMMIT that took (its pages say so)
            try:
                try:
                    conn.execute("COMMIT")
                except (sqlite3.Error, MemoryError) as exc:  # #1063 L2: SQLITE_NOMEM is a MemoryError
                    commit_error = exc
                if commit_error is not None:
                    self._commit_failed(name, conn, commit_error)  # raises
                # Review M1: the look after COMMIT runs before the ledger settles. A change between the look under the
                # lock and `COMMIT` (a rename or a write in place needs no SQLite lock; round 2 of #1180 moved the
                # earlier one under the lock) stops the writer and the call fails, though it committed in the file
                # opened first: the steps after COMMIT then never run, so `_stop_writer` finds the TX9 batch still
                # buffered (held, or counted as `preauth_unrecorded`) and `close()` finds TX4's counts still unwritten
                # (`refusal_counts_lost`); and `Ledger.__exit__` undoes the raises of a transaction that did commit (ids
                # back to `issued`, units back). Harmless only because the writer is stopped: no later write runs, and
                # the next run issues new ids. Settled only if the file still serves after the look, so no other error
                # can undo a commit that stands.
                self._check_main_file(name)
            except SpoolNotServing as exc:
                if commit_error is None:
                    exc.after_commit = True  # slice 2b-7: committed in the file opened at start; TX2 must not hold it
                raise
            except SpoolError:
                if commit_error is not None:
                    raise
                # not to be looked at: paged once (L3); the commit stands, the next write refuses
            finally:
                # Slice 2b-8 (open Low L6 of 2b-7): also when an interrupt lands right after COMMIT returned, so a
                # committed outcome is never left kept (TX10 would write it a second time).
                self._in_commit = None
                if commit_error is None and self.state == allow and self._conn is conn and not conn.in_transaction:
                    self._ledger.committed()
            self._call_hook(f"{name}.after_commit")
            return result

    def _commit_failed(self, name: str, conn: sqlite3.Connection, exc: BaseException) -> None:
        """Raises for an error raised by COMMIT (F7, 7.2, 7.3). `commit_unknown`: whether it took is not known."""
        was_open = conn.in_transaction  # #1114 F3: "did not take" needs a transaction that our ROLLBACK then ended
        self._resee(name)  # README 20 (a): what this failed COMMIT wrote is this writer's own (`late.py` looks again)
        if is_io_error(exc):  # F7: an I/O error raised by COMMIT itself fails the file closed at once
            self._fail_closed(f"{name}_commit_io_error")
            failed = SpoolFailedClosed(f"{name}: I/O error on COMMIT")
            failed.commit_unknown = True
            raise failed from exc
        self._rollback(conn)
        self._take_version(name)  # SQLite may reset its cache in that rollback, which moves the number (#1180 gap)
        if is_corrupt(exc):
            failed = SpoolCorrupt(f"{name}: COMMIT {getattr(exc, 'sqlite_errorname', '')}")
            if was_open and not conn.in_transaction:
                self._in_commit = None  # rolled back: it did not take
            else:  # #1114 F3: no transaction left (it may have committed), or the ROLLBACK failed: not known
                failed.commit_unknown = True
            self._stop_damaged(f"{name}_commit:{getattr(exc, 'sqlite_errorname', '')}")
            raise failed from exc
        if conn.in_transaction:  # the rollback did not take, so whether COMMIT took is unknown: fail closed
            self._fail_closed(f"{name}_commit_unresolved")
            failed = SpoolFailedClosed(f"{name}: COMMIT failed and ROLLBACK did not end the transaction")
            failed.commit_unknown = True
            raise failed from exc
        if is_full(exc):  # #789 L22: 7.2 says rolled back, 503, keep serving; 7.4 has no FULL trigger
            raise SpoolFull(f"{name}: COMMIT SQLITE_FULL") from exc
        failed = SpoolError(f"{name}: COMMIT {getattr(exc, 'sqlite_errorname', type(exc).__name__)}")
        failed.at_commit = True  # #1034 item 19: keeps its marker at start (not in step 5 of a new file, #1063)
        raise failed from exc

    def _admit(self, conn: sqlite3.Connection, path: str, tenant_id: str, audit_id: str | None = None,
               source: str | None = None) -> None:
        admit(conn, path, self.stream, tenant_id, self._guard, self._ledger, audit_id, source)

    def held_rows(self) -> int:
        """6.6: open rows, each holding the room of its outcome (4.3)."""
        with self._ledger.mutex:
            return self._ledger.held()

    def refusal_counts(self) -> dict[tuple[str, str, str], int]:
        """6.6: admission refusals since start, `(tenant, path, reason)`; in memory only, lost on a crash (5.2)."""
        with self._ledger.mutex:
            return dict(self._ledger.refused)

    @staticmethod
    def _rollback(conn: sqlite3.Connection) -> None:
        try:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
        except (sqlite3.Error, MemoryError):  # 2b-6i review M1: SQLITE_NOMEM on ROLLBACK too; callers look at
            pass  # `conn.in_transaction` afterwards, so a rollback that did not take keeps its marker

    def _outcome_body(
        self, intent: Mapping[str, Any], audit_id: str, tenant_id: str, seq: int, key_id: str,
        outcome: Mapping[str, Any], ts: str | None = None,
    ) -> bytes:
        """Outcome bytes for TX2, TX6 and TX10: identity and route fields from the intent, then the outcome fields; the
        class as `rows.closing_class` says (Q-910 (a))."""
        record = {k: intent[k] for k in IDENTITY_FIELDS + ROUTE_FIELDS if k in intent}
        record.update(outcome)
        record.update(self._spool_fields(seq, key_id, "outcome", audit_id, tenant_id, rows.closing_class(outcome)))
        if ts is not None:
            record["ts"] = ts
        return self._encode(record)

    def _spool_fields(self, seq: int, key_id: str, phase: str, audit_id: str | None, tenant_id: str,
                      audit_class: str = "write_through") -> dict[str, Any]:
        return {
            "instance_id": self.instance_id, "stream": self.stream, "seq": seq, "key_id": key_id, "phase": phase,
            "audit_id": audit_id, "tenant_id": tenant_id, "audit_class": audit_class, "ts": self._clock(),
        }

    # ------------------------------------------------------------------ state
    def _call_hook(self, point: str) -> None:
        if self._hook is not None:
            self._hook(point)

    def _page(self, event: str, detail: str) -> None:
        """A pager error never stops a state change (review M1)."""
        self.pages.append((event, detail))
        if self._pager is not None:
            try:
                self._pager(event, detail)
            except Exception as exc:  # noqa: BLE001 - recorded, never raised
                self.pages.append(("pager_failed", f"{event}: {type(exc).__name__}"))

    def _set_state(self, state: str, reason: str) -> None:
        with self._ledger.mutex:  # 5.2 step 1: flags change under both locks (`start()` has no other thread)
            self.state, self.reason = state, reason
        if state in (STATE_CORRUPT, STATE_FAILED_CLOSED, STATE_KEY_MISSING, STATE_FENCED):
            self._page(state, reason)

    def _stop_writer(self, state: str, reason: str, *, marker: bool = False,
                     suffix: str = FAILED_MARKER_SUFFIX) -> None:
        """Stop in this order (review M1): state set, connection closed, the marker (`.failed`, or `suffix`) written,
        then the page."""
        # Slice 2b-9 (N1 of the fix-check of #1112): a stop during a COMMIT (an I/O error on it, a ROLLBACK that did
        # not end it, or the look after it) may follow a COMMIT that took: never "in memory only" then. #1114 F2, F6:
        # only about what that COMMIT carries (TX9's batch; a kept outcome's TX2). F4: marked here, with the state,
        # so no page and no other thread's TX10 comes before the mark.
        name, carries = self._in_commit, self._commit_carries if self._in_commit else None
        with self._ledger.mutex:
            self.state, self.reason = state, reason
            tx9_maybe = name == "tx9" and isinstance(carries, int) and carries > 0
            tx2_maybe = name == "tx2" and isinstance(carries, str) and carries in self._kept
            if tx9_maybe:  # the batch stays first in the buffer, which no longer changes
                self._buffer_unknown = max(self._buffer_unknown, carries)
            if tx2_maybe:
                self._kept_unknown.add(carries)
            buffer_page = self._settle_buffer_of_stopped_file()
            held = len(self._kept)  # 4.2 F4: no longer retried; held for the late file (TX10, `late.py`)
        maybe = f"; the {name} COMMIT that stopped the file may have written" if name else ""
        if tx9_maybe and buffer_page is not None and buffer_page[0] == "buffered_records_held":
            buffer_page = (buffer_page[0], buffer_page[1].replace(" in memory only", " in memory") +
                           f"{maybe} up to one batch of them to the tenant file")
        conn, self._conn = self._conn, None
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass
        if marker:
            self._write_marker(suffix, reason)
        self._page(state, reason)
        if buffer_page is not None:
            self._page(*buffer_page)
        if held:
            how = f"{maybe} one of them to the tenant file" if tx2_maybe else " only"
            self._page("outcomes_held", f"{self.stream}: {held} outcomes in memory{how}")

    def _fail_closed(self, reason: str) -> None:
        self._stop_writer(STATE_FAILED_CLOSED, reason, marker=True)

    def _stop_damaged(self, reason: str) -> None:
        """Card 6 (Q-926 (6), built; partner's yes 2026-12-30): a running file that SQLite finds damaged stops
        as `corrupt` with `.corrupt`, so the next start does not serve it even if its own checks miss the damage.
        Written only while the lock file at the path is this writer's (`_write_marker`), and only for a file that has
        started: a start that fails refuses again at the next start by the same check (and a fresh file is removed)."""
        running = self.state in (STATE_SERVING, STATE_KEY_MISSING)
        self._stop_writer(STATE_CORRUPT, reason, marker=running, suffix=CORRUPT_MARKER_SUFFIX)

    def close(self) -> None:
        """Write the refusal counts (one TX4 per tenant; Q-915), flush what is buffered and retry the kept outcomes for
        30 s from now, and at least 25 s after the flusher's last operation and those counts (plus one attempt; #1114
        F1, N1), then the counts left (one TX4 per tenant) and TX10
        (4.1, 4.2): in a stopped file for everything held, in a serving file only if records are left in the buffer
        (then with the kept outcomes too, since the next start fails closed on the late file and never runs TX6). Then
        close. Only what is left after that is paged: records counted as dropped, outcomes as lost (their open rows
        stay for TX6 or the 7.4 drain).

        While this writer still holds the file lock, each marker that could not be written is tried once more; in a
        fenced file, which may be another writer's now (6.5), only that of a replaced main file (card 2). A serving file
        is checkpointed only if the check of every write passes (`_main_file_now`): else the checkpoint would empty the
        `-wal` into a file that has no name any more, and the next start would find nothing; the writer then stops as a
        write would. A marker still unwritten (the same ones), and a `-wal` so left alone, are paged after the locks
        are released, as the lost records are."""
        self._stop_flusher_and_drain()
        if not self.write_late(at_close=True) and self._late_failing and self._late_refused is None:
            # #1114 L1: once `close()` began, the flusher makes no TX10 try of its own, so a transient failure gets
            # its second try here. TX10 is outside the 30 s of the drain already; this adds one attempt at most.
            self.write_late(at_close=True)  # never raises; what it cannot write is paged below
        unwritten, main_file = {}, None
        with self._writer_lock:
            if self._lock_fd is not None:
                for suffix, reason in self._retriable_markers().items():
                    self._write_marker(suffix, reason)
            if self._conn is not None:
                try:
                    if self.state == STATE_SERVING:  # only a healthy file is checkpointed; others stay as found (M4)
                        version = self._carried_version("close")  # (`_checkpointed`)
                        how = self._main_file_now()
                        if how is None and version is not None:  # an outside commit since the last own write: the
                            how = self._checkpointed(version, "close")  # checkpoint does not run, the -wal stays
                        main_file = None if how is None else how + self._wal_left()
                        if how is None:
                            self._seen = None  # README 20 (a): an own write; the look after it records
                            self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
                            how = self._main_file_now()  # it changed in between: nothing can undo that (D10)
                            if how is not None:
                                main_file = f"{how} during the checkpoint, so the -wal may be in a file without a name"
                            else:
                                how = None if version is None else self._checkpointed(version, "close")
                                if how is not None:
                                    main_file = f"{how}: another connection committed while the checkpoint waited"
                        if how is not None:
                            self._stop_for(how)
                except SpoolError as exc:  # not to be looked at
                    main_file = f"{exc}{self._wal_left()}"
                except sqlite3.Error:
                    pass
                if self._conn is not None:
                    try:
                        self._conn.close()
                    except sqlite3.Error:
                        pass
                    self._conn = None
            self._close_late()
            if self._lock_fd is not None:
                os.close(self._lock_fd)  # releases the flock
            with self._ledger.mutex:
                if self.state in (STATE_SERVING, STATE_STARTING):
                    self.state = STATE_CLOSED
                lost = len(self._ledger.buffer) if self._lock_fd is not None else 0  # counted by the first close only
                self.audit_drop_count += lost
                counts = (self._ledger.refused - self._ledger.written).total() if self._lock_fd is not None else 0
                left = len(self._kept) if self._lock_fd is not None else 0  # 7.2: their rows stay open for TX6
                lost_main = min(lost, self._buffer_unknown)  # slice 2b-9: these may be in the tenant file
                left_main = len(self._kept_unknown) if left else 0
            if self._lock_fd is not None:  # in a fenced file the others are abandoned, not lost (card 2)
                unwritten = self._retriable_markers()
            self._lock_fd = None
        if lost:
            self._page("buffered_records_lost", f"{self.stream}: {lost} records were "
                                                f"{self._unconfirmed(lost_main) or 'never written'}")
        if counts:
            self._page("refusal_counts_lost", f"{self.stream}: {counts} refusals are in no aggregate")
        if left:
            rows_open = "; their rows stay open" + (", except where that COMMIT took" if left_main else "")
            self._page("outcomes_lost", f"{self.stream}: {left} outcomes were "
                                        f"{self._unconfirmed(left_main) or 'never written'}{rows_open}")
        for suffix, reason in unwritten.items():
            self._page("marker_unwritten_at_close", f"{self.stream}: {suffix[1:]}: {reason}")
        if main_file is not None:
            self._page("main_file_lost", f"{self.stream}: {main_file}")

    def _unconfirmed(self, in_main: int) -> str | None:
        """Words for rows still in memory that may be written after all; None if none can be. Review L2: after a late
        COMMIT whose result is not known, in the late file. Slice 2b-9 (N1): `in_main` of them after a TX2 or TX9
        COMMIT that took or may have taken, in the tenant file (also one that then left its path)."""
        if not in_main and not self._late_unresolved:
            return None
        words = "not confirmed written"
        if in_main:
            words += f"; {in_main} may be in the tenant file (their COMMIT took or may have taken)"
        if self._late_unresolved:
            words += "; some may be in spool-late.db"
        return words

    # ------------------------------------------------------------------ the file at the path (Q-927 (5))
    def _main_file_now(self) -> str | None:
        """With the writer lock held. None: the file at the path is the one opened at start (device and inode), and
        its size is at least one page and at least the largest size seen so far. Else what was found: `gone`,
        `replaced` or `cut`. A `SpoolError` if the path cannot be looked at.

        One `stat`, never an open: closing a descriptor of the file would end the locks of the writer's connection.
        Not `_find_main_file`, whose flag belongs to `_read_lock`, which is never taken after the writer lock.

        Why the size rule has no false alarm: in WAL mode only a checkpoint changes the main file's size, and only this
        writer's connection checkpoints (the read connection is read-only; the `flock` keeps other writers out), so
        always under the writer lock, where this runs. A checkpoint sets the size to the database's page count, which
        never falls: `auto_vacuum` is off (it reads 0) and the spool never runs `VACUUM`. README 12: choosing
        `auto_vacuum=INCREMENTAL` would end this rule.

        Then a second `stat`, of the `-wal`: `wal gone` or `wal replaced`. The connection keeps writing into the `-wal`
        it opened, so a new one at the path would never get those records, and a read would open the new one. Its size
        is not compared with the largest seen: a checkpoint cuts it. The `-shm` is not looked at: every connection of
        this process shares the mapping of the one opened first (probed: deleted, or a copy or garbage renamed over it,
        changes nothing here), and a start rebuilds it from the `-wal`.

        README 20 (a): then size and `st_mtime_ns` of both against what they were after this writer's own last write
        (`_seen`): `rewritten` or `wal rewritten`, a file written over in place. Only this writer changes them (as
        above; checkpoints, including the automatic one inside COMMIT, run inside its own writes), so each own write
        clears `_seen` before it begins and the first look after it records them again; a look that finds a change
        leaves `_seen` as it was. A TX clears it only once its `BEGIN` holds SQLite's lock, after one more look there
        (round 2 of #1180), so an outside change that lands while `BEGIN` waits for that lock is found. The gap left in
        #1180: an outside commit whose frames reached the `-wal` before a look recorded them (a restore during this
        writer's automatic checkpoint, its sync slow) changes only the `-shm` when it commits, which no `stat` sees. So
        a TX also compares `PRAGMA data_version` under its lock with the one read under the last own write's lock
        (`_version`, from TX0 on), and a checkpoint compares with that one (`_checkpointed`). Not found: another
        connection's commit between a rollback, a failed `COMMIT` or a failed checkpoint of this writer and the
        version read right after it (`_resee`), or before TX0 holds its lock. Eldon's answer D (comment 8235330844,
        "All four strict"): a time that went back by more than `FILE_TIME_ROUNDING_NS` at the same size (an older copy
        put back with its times kept) stops the writer as a file written over in place does; so does a tool that only
        set the time back, the cost Eldon was told. Which files went back, and by how much, is kept for `_stop_for`,
        which pages it as `file_time_set_back` after the stop. (P) A move of at most `FILE_TIME_ROUNDING_NS` either way
        at the same size (review finding 1 of #1180: a tool that puts times back rounds through a float or to a
        microsecond) is paged at most once a minute and not stopped: an older copy seldom carries a time within a
        microsecond of this writer's last own write (two writes inside one tick of a coarse file clock can; spec 3
        names that limit), a tool that rounds can. So an outside write of the same size that
        lands inside that microsecond is paged, not stopped (spec 3). The reason names the first file that fails (main
        file, then `-wal`)."""
        try:
            found = os.stat(self.path, follow_symlinks=False)  # #1034 item 3: a link in its place is `replaced`
        except FileNotFoundError:
            return "gone"
        except OSError as exc:
            raise MainFileUnseen.of("the database file", exc) from exc
        if (found.st_dev, found.st_ino) != self._main_file_id:
            return "replaced"
        if found.st_size < max(self._page_bytes, self._main_file_size):
            return "cut"
        self._main_file_size = found.st_size  # only from the file opened at start
        try:
            wal = os.stat(self.path + "-wal", follow_symlinks=False)  # a link in its place is `wal replaced`
        except FileNotFoundError:
            return "wal gone"
        except OSError as exc:
            raise MainFileUnseen.of("the -wal file", exc) from exc
        if (wal.st_dev, wal.st_ino) != self._wal_id:
            return "wal replaced"
        now, seen = (found.st_size, found.st_mtime_ns, wal.st_size, wal.st_mtime_ns), self._seen
        if seen is not None and now != seen:
            for how, i in (("rewritten", 0), ("wal rewritten", 2)):
                if now[i] != seen[i] or abs(now[i + 1] - seen[i + 1]) > FILE_TIME_ROUNDING_NS:
                    back = [f"{what} {(seen[j + 1] - now[j + 1]) / 1e9:g} s" for what, j in (("main file", 0),
                            ("-wal", 2)) if now[j] == seen[j] and seen[j + 1] - now[j + 1] > FILE_TIME_ROUNDING_NS]
                    self._set_back_found = ", ".join(back) or None  # Eldon's D: paged by `_stop_for`
                    return how
            self._page_set_back(now, seen)
        self._seen = now
        return None

    def _resee(self, name: str = "write") -> None:
        """README 20 (a): an own write that ended without the look after COMMIT (a rollback, a failed COMMIT, a failed
        checkpoint) may still have changed both files: record them now, the version first (an outside commit's frames
        come before its commit, so this order leaves the shorter span). SQLite may reset its cache after its own error,
        which moves `PRAGMA data_version` (probed: a spill on a full disk), so it is taken again too. Never raises; what
        else a look would find is found again by the next one."""
        self._take_version(name)
        self._seen = None
        try:
            self._main_file_now()
        except MainFileUnseen:
            pass

    def _data_version(self) -> int:
        """`PRAGMA data_version` of the writer's connection: it moves only when another connection commits to the file
        (not for this connection's own writes or checkpoints; probed on SQLite 3.45). A `sqlite3.Error` escapes."""
        return self._conn.execute("PRAGMA data_version").fetchone()[0]

    def _version_or_none(self, name: str) -> int | None:
        """`_data_version`, or None if it cannot be read (also SQLITE_NOMEM, a `MemoryError`). That is paged as a look
        that cannot `stat` (`main_file_unseen`, at most once a minute, not ready until a look passes), and what it would
        have been compared with is not compared (spec 3)."""
        try:
            return self._data_version()
        except (sqlite3.Error, MemoryError) as exc:
            self._unseen(MainFileUnseen(f"the data version: {_classify(exc)}"), name)
            return None

    def _take_version(self, name: str) -> None:
        """The version the next write compares under its lock; None (paged) if it cannot be read: that write records."""
        self._version = self._version_or_none(name)

    def _carried_version(self, name: str) -> int | None:
        """For a checkpoint: the version of the last own write (an outside commit since then is found), else one now."""
        return self._version if self._version is not None else self._version_or_none(name)

    def _version_under_lock(self) -> int:
        """Once `BEGIN` holds the lock. One that cannot be read refuses the write as a look under the lock that cannot
        `stat` (`MainFileUnseen`; the version carried stays, so the next write still compares); a corrupt file is
        corrupt."""
        try:
            return self._data_version()
        except sqlite3.Error as exc:
            if is_corrupt(exc):
                raise
            raise MainFileUnseen(f"the data version: {_classify(exc)}") from exc
        except MemoryError as exc:
            raise MainFileUnseen("the data version: MemoryError") from exc

    def _checkpointed(self, version: int, name: str) -> str | None:
        """Round 2 of #1180, the Medium at `close()` and the truncation: a checkpoint takes its lock inside SQLite, so
        no look can run once it holds it, and it may wait for an outside writer first (a restore, a DELETE) whose
        change it then takes in. `version` is the one carried from the last own write (`_carried_version`, the gap left
        in #1180); if it moved, another connection committed since then: `wal rewritten` (WAL mode: such a commit
        writes the `-wal`). `close()` compares before its checkpoint too, so the `-wal` stays; both compare after a
        checkpoint that raised nothing. A checkpoint that raised is not compared: SQLite may empty its cache after its
        own error, which moves the number too, and a full disk must not stop the file; the version is taken again
        (`_resee`). A version that cannot be read is paged and not compared (`_version_or_none`)."""
        now = self._version_or_none(name)  # as review finding 4 of #1180: `close()` must still let the lock go
        return None if now is None or now == version else "wal rewritten"

    def _page_set_back(self, now: tuple[int, int, int, int], seen: tuple[int, int, int, int]) -> None:
        """(P) README 20 (a): a time that moved at most `FILE_TIME_ROUNDING_NS` either way at the same size (a tool that
        rounds, which may do so at every write) pages at most once a minute, naming which file and by how much; the file
        serves on. A time that went back by more stops the writer (Eldon's D, `_main_file_now`)."""
        clock = time.monotonic_ns()
        if self._set_back_paged_at is not None and clock - self._set_back_paged_at < UNRECORDED_PAGE_NS:
            return
        self._set_back_paged_at = clock
        moves = [(what, now[i] - seen[i]) for what, i in (("main file", 1), ("-wal", 3)) if now[i] != seen[i]]
        which = ", ".join(f"{what} {abs(by) / 1e9:g} s {'later' if by > 0 else 'back'}" for what, by in moves)
        self._page("file_time_set_back", f"{self.stream}: same size, time moved inside the allowance, not stopped: "
                   f"{which}")

    def _wal_left(self) -> str:
        """Eldon's item 20 of #934: "the -wal is left as it is" only if there is something left in it: not when the
        `-wal` at the path is the writer's own and empty (a checkpoint or the truncation emptied it), and not when there is
        none (items 18 and 30 of #947, our L4)."""
        try:
            wal = os.stat(self.path + "-wal", follow_symlinks=False)
        except FileNotFoundError:
            return ""
        except OSError:
            return "; the -wal is left as it is"
        empty = (wal.st_dev, wal.st_ino) == self._wal_id and wal.st_size == 0
        return "" if empty else "; the -wal is left as it is"

    def _check_main_file(self, name: str) -> None:
        """Q-927 (5), the partner's answer of 2026-12-23 ("Security log file: A"): before `BEGIN` of every write, with
        the writer lock held, and again after its `COMMIT` (`_transaction` also looks once `BEGIN` holds the lock). A
        file that is not the one opened at start stops this writer at once, before anything is written: `fenced` if
        replaced, `corrupt` if gone or cut, and so if its `-wal` is gone or replaced. README 20 (a): a main file or
        `-wal` written over in place (its size or time not what this writer's own last write left, `_main_file_now`) is
        `corrupt` too (`main_file_rewritten`, `wal_rewritten`), or `fenced` without a marker if `owner.epoch` then reads
        higher (`_epoch_moved`). It pages once, naming what was found, and no later write runs.

        Review L3: a path that cannot be looked at (EACCES, EIO, ESTALE: anything but "not found") refuses the write
        with `MainFileUnseen`, the file still serving. Eldon's D14: `ready` says no until a look passes again, and
        `main_file_unseen` pages at most once a minute, also when looks that pass come in between."""
        try:
            how = self._main_file_now()
        except MainFileUnseen as exc:
            self._unseen(exc, name)
            raise
        self._main_file_unseen = False
        if how is not None:
            self._stop_for(how)
            raise (EpochFenced if self.state == STATE_FENCED else SpoolCorrupt)(
                f"{self.stream}: {name}: the file at the path is {how}")
        if self.state != STATE_STARTING:  # #1034 item 33: after the identity, and only in a start (a backup link made
            return  # while running passes)
        try:
            refused = self._hard_link_refused()
        except MainFileUnseen as exc:  # paged as any failing look here (after a COMMIT the start goes on, not ready)
            self._unseen(exc, name)
            raise
        if refused:
            raise SpoolCorrupt(f"{self.stream}: {name}: {self.reason}")

    def _epoch_moved(self) -> str | None:
        """README 20 (a): a file changed outside this writer's writes whose `owner.epoch` reads higher (each start
        raises it) is taken as another writer's take over (an assumption: a planted copy with a higher epoch reads the
        same): `fenced` without a marker, the reason `_transaction` gives it. Else None, also when it cannot be read
        (a SQLite error, no memory): a lower epoch is an older copy put back, which stays `corrupt` with its marker.
        What it reads depends on the page cache (review finding 3 of #1180): a warm cache may answer with this
        writer's own epoch, which leaves it `corrupt`, the safe side; a cold one reads the file, so a planted copy with
        a higher epoch ends `fenced`, its held outcome and buffer lost (`late_file_refused`, `buffered_records_lost`,
        `outcomes_lost`), and the next start serves that copy."""
        try:
            row = self._conn.execute("SELECT epoch FROM owner WHERE one = 1").fetchone()
        except (sqlite3.Error, AttributeError, MemoryError):  # review finding 4 of #1180: SQLITE_NOMEM
            return None
        if row is None or not isinstance(row[0], int) or row[0] <= self.epoch:
            return None
        return f"owner.epoch is {row[0]}, this writer holds {self.epoch}"

    def _hard_link_refused(self) -> bool:
        """#1034 item 33 (both founders' answer, 2026-12-24): a plain `-wal` or `-shm` with a second name refuses the
        start as `corrupt` (`wal_hard_link`, `shm_hard_link`), one page and no marker, so the next start serves once
        the other name is gone. By `lstat` only: nothing is opened. A hard link at the main file passes, as before."""
        for suffix, what in (("-wal", "the -wal file"), ("-shm", "the -shm file")):
            try:
                found = os.lstat(self.path + suffix)
            except FileNotFoundError:
                continue
            except OSError as exc:
                raise MainFileUnseen.of(what, exc) from exc
            if stat.S_ISREG(found.st_mode) and found.st_nlink > 1:
                self._stop_writer(STATE_CORRUPT, f"{suffix[1:]}_hard_link")
                return True
        return False

    def _unseen(self, exc: MainFileUnseen, name: str) -> None:
        """D14: `ready` says no, and `main_file_unseen` pages at most once a minute."""
        self._main_file_unseen = True
        now = time.monotonic_ns()
        if self._unseen_paged_at is None or now - self._unseen_paged_at >= UNRECORDED_PAGE_NS:
            self._unseen_paged_at = now
            self._page("main_file_unseen", f"{self.stream}: {name}: {exc}")

    def _stop_for(self, how: str) -> None:
        """A gone or cut file leaves `<name>.corrupt`, so the next start does not serve what is at the path then.
        Coordinator's choice under the partner's overnight delegation (2026-12-24), the partner's to confirm; Eldon's
        side's yes of 2026-12-24, on Eldon's general word, not his own reading (Q-927 (5)).
        Written only while the lock file at the path is the one this writer holds (round-1 review, trap (i)): else the
        file at the path may be a live writer's, and the marker would stop it (`_write_marker`). Card 2 (Q-927 (5),
        Eldon's item 54, built; the partner's yes 2026-12-30): a replaced main file stays `fenced` and leaves the
        same marker, reason `main_file_replaced`, behind the same check; not during the start (TX0 included), whose
        own swap check keeps none either: nothing of this run is in the file yet, and the next start checks whatever
        is at the path. A higher epoch (a take over) leaves none. Eldon's D: when the look found a time that went back
        (`_main_file_now`), `file_time_set_back` pages after the stop which files and by how much, so the on-call person
        can tell an older copy put back, or a tool that only changed the time, from a file written over."""
        back, self._set_back_found = self._set_back_found, None
        moved = self._epoch_moved() if how in ("rewritten", "wal rewritten") else None
        if how == "replaced":
            self._stop_writer(STATE_FENCED, MAIN_FILE_REPLACED, marker=self.state != STATE_STARTING,
                              suffix=CORRUPT_MARKER_SUFFIX)
        elif moved is not None:  # README 20 (a): a take over is `fenced`, as GLB-T08 has it
            self._stop_writer(STATE_FENCED, moved)
        else:
            reason = how.replace(" ", "_") if how.startswith("wal") else f"main_file_{how}"
            self._stop_writer(STATE_CORRUPT, reason, marker=True, suffix=CORRUPT_MARKER_SUFFIX)
        if back is not None:
            self._page("file_time_set_back",
                       f"{self.stream}: same size, time went back: {back}; stopped ({self.reason})")


def _raise_if_unseen(exc: BaseException) -> None:
    """Eldon's item 16 of #934: at start, a look at the path that failed (steps 4 to 7) is no proof of damage, so it
    ends the start as at TX0 (it raises; `main_file_unseen` has paged) and leaves no marker: the next start tries again.
    A real failure of the same steps keeps its marker."""
    if isinstance(exc, MainFileUnseen):
        raise exc


def _passing_cause(exc: BaseException, *, commit: bool = False) -> BaseException | None:
    """The error to name if `exc` is no proof of damage, else None. Passing: a full disk (`SpoolFull`: SQLITE_FULL or the
    volume floor, always after a ROLLBACK that took; #947), a `MemoryError` (#1063 L2; on COMMIT `_transaction` makes it
    an `at_commit` error first), a passing SQLite error (`is_passing_read`) raised directly (step 4, the reads of step 7,
    the source key) or by `_transaction` before COMMIT (its `BEGIN` and statements, rolled back). Never: an I/O error on
    COMMIT or a ROLLBACK that did not take (`_transaction` has failed the file closed already), any other error on
    COMMIT (`at_commit`; with `commit`, step 5 of a new file, the same codes and a `MemoryError` there pass), a failed
    check of the rows (`_Fail`), CORRUPT, NOTADB and the codes of `_NOT_PASSING`."""
    if isinstance(exc, (SpoolFull, MemoryError)):
        return exc.__cause__ or exc
    at_commit = getattr(exc, "at_commit", False)
    if type(exc) is SpoolError and (commit or not at_commit) and exc.__cause__ is not None:
        cause = exc.__cause__
        return cause if is_passing_read(cause) or (at_commit and isinstance(cause, MemoryError)) else None
    return exc if is_passing_read(exc) else None


def _classify(exc: BaseException) -> str:
    """What failed, for a marker or page: a tamper reason (it may name an audit or tenant id, #825 I3), a SQLite error
    name or a type name; never a refusal's text."""
    if isinstance(exc, _Fail):
        return str(exc)
    if isinstance(exc, sqlite3.Error):
        return getattr(exc, "sqlite_errorname", "") or type(exc).__name__
    return type(exc).__name__
