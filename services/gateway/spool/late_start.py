"""PLT-028 slice 3: the late file at start (gateway-audit-spool.md 4.4 step 2, 7.4, sections 1 and 2).

`spool-late.db` is read at the start of the `tenant` file, under its own `.lock`, before anything else reads it, and
never written, moved or deleted (7.4 step 1, preserve). Before SQLite opens it, it and each of its side files pass
`file_guard.why_not_ours` (by `lstat` only), and again before SQLite's first statement. What a start does (4.4 step 2):
- absent (no file and no side file): as before;
- rows: `failed_closed` (`late_file_present`, 7.4), every row checked and reported; nothing is merged or delivered here
  (that is the 7.4 drain, slice 4);
- no row that can be read: `failed_closed` (`late_file_empty`, or a reason that says more). Fix round 1 of #1116 (H1):
  an empty file cannot be told from one whose rows were lost (a `-wal` cut to 0 bytes or deleted after a graceful stop
  looks as a TX10 killed before its COMMIT), so "empty" is read as "not shown empty"; question 1 of slice 3;
- anything else is a refusal with its own reason: a marker (`late_file_*`) where the file may hold rows that cannot be
  trusted, no marker (`start_interrupted`) where the look itself failed or another process holds the lock.

A row is believed only if (section 1, late-row MAC; section 2): its columns equal its canonical body, `seq` is null,
`stream` is `tenant`, `instance_id` is this instance (the late table has no `owner` row: this binding and the MAC are
its owner check), its `key_id` is in the tenant file's `used_keys` and loads, and its `row_mac` verifies. Any other row
is counted by why, never used, and its text is never echoed. A believed row with a twin in the tenant file (same
`audit_id` and phase: a COMMIT that took and raised, F3 probe J) is one record only if the twin is the same result and
the twin's chain verifies against the row before it (`record_chain_holds`, the recommended answer (a) of 2b-9 question
2, asked, not decided); else it is reported.
"""
from __future__ import annotations

import contextlib
from dataclasses import dataclass, field
import errno
import fcntl
import hmac
import os
import sqlite3
import stat
from typing import Any, Callable, NamedTuple

from .constants import LATE_FILE_NAME, LATE_ROWS_CAP, LOCK_SUFFIX
from .crypto import KeyRing, KeyUnavailable, chain_next, key_id_ok, late_row_mac, parse_body
from .errors import MainFileUnseen, SpoolStartRefused, StartInterrupted, is_corrupt, is_passing_read, short_error
from .file_guard import changed, identity, look_all, ro_uri, wal_walk, why_not_ours
from .schema import LATE_DDL, SCHEMA_SQL, expected_schema

_RO = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOCTTY | os.O_CLOEXEC  # never blocks, never follows a link
_CLASSES = ("write_through", "security", "ordinary")  # TX10: held write outcomes (Q-910 (a)) and buffered records


class LateRefused(Exception):
    """The start may not pass step 2. `marker`: fail closed (`.failed`); else the start stops with a page only."""

    def __init__(self, reason: str, *, marker: bool) -> None:
        super().__init__(reason)
        self.reason, self.marker = reason, marker


class LateRow(NamedTuple):
    audit_id: str
    phase: str
    tenant_id: str
    key_id: str
    body: bytes
    raw: tuple = ()  # slice 4: the columns as read (with `row_mac`), for the 7.4 drain's keys


@dataclass
class LateCheck:
    status: str  # "absent" or "rows"
    good: list[LateRow] = field(default_factory=list)
    bad: dict[str, int] = field(default_factory=dict)  # why: how many rows (never their text)
    same: list[str] = field(default_factory=list)  # also in the tenant file, same result, chain verified: one record
    differs: list[str] = field(default_factory=list)  # another result for the id in the tenant file
    unverified: list[str] = field(default_factory=list)  # a twin not ruled out, or one whose chain does not verify
    rows: int = 0  # rows in the late table (`count(*)`), also past the 7.4 bound
    wal_unread: int | None = 0  # bytes of the `-wal` after its last readable commit (M2); None: not walked
    wal_commit: bool = True  # the `-wal` holds a readable commit (a late file with rows and none was cut)
    tenant_unread: str = ""  # why the tenant file was not read (its keys and twins then unknown); "" if it was
    tenant_wal_unread: int | None = 0  # N1: bytes of the tenant `-wal` after its last readable commit; None: not walked
    tenant_wal_commit: bool = True  # N1: the tenant `-wal` holds a readable commit
    not_compared: int = 0  # believed rows not compared: the read of the tenant file failed half way (M1)
    bad_rows: list[tuple[str, tuple]] = field(default_factory=list)  # slice 4: (why, raw columns), for the 7.4 drain
    capped: bool = False  # slice 5: rows at or over the 7.4 bound (the writer stops at it: outcomes may never be in)
    tenant_sqlite: str = ""  # slice 4: SQLite's error name when the tenant file could not be read
    lock_fd: int | None = None
    pin: int | None = None

    def release(self) -> None:
        for name in ("pin", "lock_fd"):  # the pin before the lock, as `_close_late`
            fd = getattr(self, name)
            if fd is not None:
                with contextlib.suppress(OSError):
                    os.close(fd)
                setattr(self, name, None)

    def summary(self) -> str:
        """What was read and what is not known (M1, M2, L5): never a page that sounds complete when it is not."""
        bad = ", ".join(f"{n} {why}" for why, n in sorted(self.bad.items())) or "none"
        text = (f"{self.rows} rows in the file, {len(self.good)} verified ({len(self.same)} also in the tenant file with the "
                f"same result, {len(self.differs)} with another result, {len(self.unverified)} with a twin not ruled "
                f"out or whose chain does not verify); rows not believed: {bad}")
        if self.tenant_unread:
            text += f"; the tenant file was not read ({self.tenant_unread}), so no row could be believed"
        elif self.tenant_wal_unread is None:  # N1: twins (and used keys) in a commit SQLite could not read are not seen
            text += ("; the tenant -wal is too large to walk: twins and used keys after its last readable commit may be "
                     "missing")
        elif self.tenant_wal_unread:
            text += (f"; the tenant -wal holds {self.tenant_wal_unread} bytes after its last readable commit: twins and "
                     "used keys there may be missing")
        elif not self.tenant_wal_commit:
            text += ("; the tenant -wal holds no commit, so twins were looked for in its main file only (a log emptied "
                     "by a checkpoint and a log that was cut look the same)")
        if self.not_compared:
            text += (f"; the read of the tenant file failed half way: {self.not_compared} verified rows were not "
                     "compared with it")
        if self.wal_unread is None:
            text += "; the -wal is too large to walk: rows after its last readable commit may be missing"
        elif not self.wal_commit:
            text += "; the -wal holds no readable commit: rows written after the last checkpoint may be missing"
        elif self.wal_unread:
            text += (f"; the -wal holds {self.wal_unread} bytes after its last readable commit: rows there may be "
                     "missing")
        else:
            text += "; the -wal ends at a readable commit (a log cut exactly at a commit would not show)"
        return text + "; the file is kept for the 7.4 drain"


def _connect_ro(path: str, set_pragmas: Callable[[sqlite3.Connection], None],
                before_first: Callable[[], None], shm_ro: bool = False) -> sqlite3.Connection:
    """`before_first` looks again after the connect and before the first statement, where SQLite opens the side files
    (as `spool._hard_link_refused` does twice); it raises to refuse. `shm_ro` (slice 4, the 7.4 drain): the `-shm` is
    never written either (`file_guard.ro_uri`)."""
    conn = sqlite3.connect(ro_uri(path, shm_ro=shm_ro), uri=True, isolation_level=None, check_same_thread=False)
    try:
        before_first()
        conn.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
        set_pragmas(conn)
        conn.text_factory = bytes  # TEXT is decoded per row: one bad row never hides the others
    except BaseException:
        conn.close()
        raise
    return conn


def check_late_file(directory: str, tenant_path: str, ring: KeyRing, instance_id: str,
                    set_pragmas: Callable[[sqlite3.Connection], None], *, lock_held: bool = False,
                    shm_ro: bool = False) -> LateCheck:
    """Never writes, and holds nothing when it returns. Raises `LateRefused`, `MainFileUnseen` (a failing look) or
    `StartInterrupted`; returns "absent" or "rows". Slice 4, for the 7.4 drain: `lock_held`, the caller holds the late
    lock for its whole run (it is neither taken nor released here); `shm_ro`, no `-shm` is written either."""
    path = os.path.join(directory, LATE_FILE_NAME)
    main, sides = look_all(path, "the late file")
    if main is None and not any(sides.values()):
        return LateCheck("absent")
    check = LateCheck("rows")
    try:
        if not lock_held:
            check.lock_fd = _take_late_lock(path + LOCK_SUFFIX)
        main, sides = look_all(path, "the late file")  # again, now that no writer that respects the lock can change it
        if main is None and not any(sides.values()):
            return LateCheck("absent")
        if main is None:  # SQLite would take an orphan `-wal` for a new file's log, or a `-journal` as hot
            raise LateRefused("late_side_files_without_file", marker=True)
        why = why_not_ours(main, sides)  # H2: before anything opens the file or a side file
        if why is not None:
            raise LateRefused(f"late_{why}", marker=True)
        raw = _read_rows(path, main, sides, check, set_pragmas, shm_ro)
        check.release()  # the file and its `-wal` were read: the late lock is not needed to judge the rows
        _classify(raw, check, tenant_path, ring, instance_id, set_pragmas, shm_ro)
        return check
    except sqlite3.DatabaseError as exc:
        if is_corrupt(exc):
            raise LateRefused("late_file_corrupt", marker=True) from exc
        if is_passing_read(exc):
            raise StartInterrupted(f"late file: {short_error(exc)}") from exc
        raise LateRefused(f"late_file_sqlite:{getattr(exc, 'sqlite_errorname', type(exc).__name__)}",
                          marker=True) from exc
    except MemoryError as exc:
        raise StartInterrupted("late file: MemoryError") from exc
    except SpoolStartRefused as exc:  # a pragma reads back otherwise: TX10 sets every one, so not its file
        raise LateRefused("late_file_pragmas", marker=True) from exc
    except UnicodeDecodeError as exc:  # schema text that is not UTF-8
        raise LateRefused("late_file_schema", marker=True) from exc
    except OSError as exc:  # `fstat`, `pread`: a failing look
        raise MainFileUnseen.of("the late file", exc) from exc
    finally:
        check.release()


def _take_late_lock(lock_path: str) -> int:
    try:
        fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, 0o600)
    except OSError as exc:
        if exc.errno in (errno.ELOOP, errno.EISDIR, errno.ENXIO):
            raise LateRefused("late_lock_not_regular", marker=True) from None
        raise MainFileUnseen.of("the late lock file", exc) from exc
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):  # a pipe opens read-write without blocking on Linux
            raise LateRefused("late_lock_not_regular", marker=True)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        raise StartInterrupted("late file: locked by another process") from None
    except LateRefused:
        os.close(fd)
        raise
    except OSError as exc:
        os.close(fd)
        raise MainFileUnseen.of("the late lock file", exc) from exc
    return fd


def _read_rows(path: str, main: os.stat_result, sides: dict[str, Any], check: LateCheck,
               set_pragmas: Callable[[sqlite3.Connection], None], shm_ro: bool = False) -> list[tuple]:
    """The rows of the late file, read-only, after `why_not_ours` passed. No row that can be read is a refusal (H1)."""
    check.pin = os.open(path, _RO)  # a link put in after the look: ELOOP, a failing look (no marker)
    pinned = os.fstat(check.pin)
    if identity(pinned) != identity(main):  # swapped since the look
        raise LateRefused("late_file_replaced", marker=False)
    from .spool import _under_one_page  # noqa: PLC0415 - one rule, kept in one place
    if _under_one_page(check.pin):  # 0 bytes too: opening would empty its `-wal` (reads.py)
        raise LateRefused("late_file_under_one_page", marker=True)
    if sides["-wal"] is None:  # TX10 does not checkpoint on close, so its `-wal` stays; without it, rows may be gone
        raise LateRefused("late_wal_missing", marker=True)

    def before_first() -> None:  # also: the file SQLite opened is the one pinned and looked at
        why = changed(path, "the late file", main, sides)
        if why == "file_replaced":
            raise LateRefused("late_file_replaced", marker=False)
        if why is not None:
            raise LateRefused(f"late_{why}", marker=True)

    conn = _connect_ro(path, set_pragmas, before_first, shm_ro)
    try:
        if conn.execute("PRAGMA quick_check").fetchall() != [(b"ok",)]:
            raise LateRefused("late_file_corrupt", marker=True)
        schema = {tuple(v.decode() if isinstance(v, bytes) else v for v in row) for row in conn.execute(SCHEMA_SQL)}
        if schema and schema != expected_schema((LATE_DDL,)):
            raise LateRefused("late_file_schema", marker=True)
        if schema:
            (check.rows,) = conn.execute("SELECT count(*) FROM late NOT INDEXED").fetchone()  # #1145 N-1: the table,
            # never an index: an emptied one answered 0 and `capped` (7.4 item 4) said the bound was not reached
        raw = [] if not schema else conn.execute(  # 7.4 item 4: a planted file is not read past the bound
            "SELECT audit_id, phase, tenant_id, key_id, body, row_mac FROM late ORDER BY rowid LIMIT ?",
            (LATE_ROWS_CAP,)).fetchall()
    finally:
        conn.close()  # before the pin: closing a descriptor of the inode ends SQLite's locks
    wal = os.open(path + "-wal", _RO)  # M2: how much of the log SQLite could not read
    try:
        if identity(os.fstat(wal)) != identity(sides["-wal"]):
            raise LateRefused("late_file_replaced", marker=False)
        check.wal_unread, check.wal_commit = wal_walk(wal)  # never `older_frames_read`: TX10 never checkpoints (slice 4)
    finally:
        os.close(wal)
    if raw:
        return raw
    if schema:  # TX10 commits its table only with a row: rows were there, or the file was made by someone else
        raise LateRefused("late_file_no_rows", marker=True)
    if check.wal_unread != 0:  # SQLite skips frames after a bad header or checksum
        raise LateRefused("late_wal_unread", marker=True)
    raise LateRefused("late_file_empty", marker=True)  # H1: cannot be told from a file whose rows were lost


def _classify(raw: list[tuple], check: LateCheck, tenant_path: str, ring: KeyRing, instance_id: str,
              set_pragmas: Callable[[sqlite3.Connection], None], shm_ro: bool = False) -> None:
    """Two passes (M1): every row is judged first; only then are the believed rows compared with the tenant file, so a
    read that fails half way leaves each row counted, as not compared."""
    check.capped = check.rows >= LATE_ROWS_CAP  # `late.py` writes no row at `count >= LATE_ROWS_CAP`
    if check.rows > LATE_ROWS_CAP:  # 7.4 item 4 (L1): the true number past the bound
        check.bad["over_the_7_4_bound"] = check.rows - LATE_ROWS_CAP
    conn, check.tenant_unread = _tenant_view(tenant_path, set_pragmas, check, shm_ro)
    try:
        used = None if conn is None else _used_keys(conn)
        if conn is not None and used is None:
            check.tenant_unread = "its used_keys could not be read"
        for values in raw:
            why, row = _row_fault(values, used, ring, instance_id)
            if why is not None:
                check.bad[why] = check.bad.get(why, 0) + 1
                check.bad_rows.append((why, values))
            else:
                check.good.append(row)
        for done, row in enumerate(check.good):
            try:
                _pair(conn, ring, row, check)
            except sqlite3.Error:  # nothing more is believed about twins
                check.not_compared = len(check.good) - done
                check.unverified += [r.audit_id for r in check.good[done:]]
                break
    finally:
        if conn is not None:
            conn.close()


def _row_fault(values: tuple, used: set[str] | None, ring: KeyRing, instance_id: str) -> tuple[str | None, Any]:
    try:
        audit_id, phase, tenant_id, key_id = (v.decode("utf-8") if isinstance(v, bytes) else v for v in values[:4])
    except UnicodeDecodeError:
        return "text_not_utf8", None
    body, row_mac = values[4], values[5]
    if phase != "outcome" or not isinstance(tenant_id, str) or not tenant_id or not key_id_ok(key_id):
        return "columns", None
    parsed = parse_body(body)
    if parsed is None:
        return "body_not_canonical", None
    expected = {"audit_id": audit_id, "phase": phase, "tenant_id": tenant_id, "key_id": key_id,
                "instance_id": instance_id, "stream": "tenant"}
    if any(type(parsed.get(k)) is not str or parsed[k] != v for k, v in expected.items()) \
            or "seq" not in parsed or parsed["seq"] is not None or parsed.get("audit_class") not in _CLASSES:
        return "binding", None
    if used is None:
        return "used_keys_unread", None
    if key_id not in used:  # a key that loads is not yet a key of this tenant file
        return "key_not_in_used_keys", None
    try:
        k_mac = ring.derived(key_id)[1]
    except KeyUnavailable:
        return "key_missing", None
    mac = late_row_mac(k_mac, instance_id=instance_id, audit_id=audit_id, phase=phase, tenant_id=tenant_id,
                       key_id=key_id, body=body)
    if not isinstance(row_mac, bytes) or not hmac.compare_digest(mac, row_mac):
        return "row_mac", None
    return None, LateRow(audit_id, phase, tenant_id, key_id, body, tuple(values))


def _tenant_view(path: str, set_pragmas: Callable[[sqlite3.Connection], None],
                 check: LateCheck, shm_ro: bool = False) -> tuple[sqlite3.Connection | None, str]:
    """The tenant file, read-only, and ""; or None and why it was not read (H3: twins and keys then stay unknown). It
    runs before the start's own guards of the tenant file (and after a `.failed` marker, instead of them), so it makes
    the same ones and more first: every file plain, one name, owner-only, no `-journal`, a `-wal` there; nothing is
    opened before they pass, and nothing that can block. Fix round 2 (N1): its `-wal` is walked as the late file's, in
    the same bound (`WAL_WALK_MAX_BYTES`, above it not walked and said), with an older log's frames counted as read."""
    from .spool import _under_one_page  # noqa: PLC0415
    try:
        main, sides = look_all(path, "the tenant file")
        why = "it is gone" if main is None else why_not_ours(main, sides)
        if why is None and sides["-wal"] is None:  # a read-only open could make one and hide that it was gone
            why = "its -wal is not there"
        if why is not None:
            return None, why.replace("_", " ")
        pin = os.open(path, _RO)
        try:
            if identity(os.fstat(pin)) != identity(main):
                return None, "file replaced"
            if _under_one_page(pin):
                return None, "it is under one page"
        finally:
            os.close(pin)  # before SQLite opens the file: closing it later would end SQLite's locks
        wal = os.open(path + "-wal", _RO)  # passed the checks above; `before_first` sees that SQLite reads this one
        try:
            if identity(os.fstat(wal)) != identity(sides["-wal"]):
                return None, "file replaced"
            check.tenant_wal_unread, check.tenant_wal_commit = wal_walk(wal, older_frames_read=True)
        finally:
            os.close(wal)

        def before_first() -> None:
            again = changed(path, "the tenant file", main, sides)
            if again is not None:
                raise _NotRead(again.replace("_", " "))

        return _connect_ro(path, set_pragmas, before_first, shm_ro), ""  # `before_first`: also the file SQLite opened
    except _NotRead as exc:
        return None, str(exc)
    except (OSError, sqlite3.Error, MemoryError, Exception) as exc:  # noqa: BLE001 - a pragma read back too
        check.tenant_sqlite = str(getattr(exc, "sqlite_errorname", ""))
        return None, type(exc).__name__


class _NotRead(Exception):
    pass


def _used_keys(conn: sqlite3.Connection) -> set[str] | None:
    try:
        return {k.decode("utf-8") if isinstance(k, bytes) else k
                for (k,) in conn.execute("SELECT key_id FROM used_keys")}
    except (sqlite3.Error, UnicodeDecodeError):
        return None


def _pair(conn: sqlite3.Connection, ring: KeyRing, row: LateRow, check: LateCheck) -> None:
    from .late import _same_row  # noqa: PLC0415 - the one rule for "the same result"
    found = conn.execute("SELECT seq, key_id, chain, body FROM records WHERE audit_id = ? AND phase = ?",
                         (row.audit_id, row.phase)).fetchone()
    if found is None:
        return  # the normal F4 case: the late row is the only one
    seq, key_id, chain, body = found
    if not _same_row(body, row.body):
        check.differs.append(row.audit_id)
    elif record_chain_holds(conn, ring, seq, key_id, chain, body):
        check.same.append(row.audit_id)
    else:
        check.unverified.append(row.audit_id)


def record_chain_holds(conn: sqlite3.Connection, ring: KeyRing, seq: Any, key_id: Any, chain: Any, body: Any) -> bool:
    """2b-9 question 2, recommended answer (a) (asked, not decided): a record found in a stopped tenant file is believed
    only if its chain verifies against the row before it (or the pruned anchor), under its own key. One row read and
    one HMAC; the rest of the chain is not checked here (the 7.4 drain verifies it from the anchor)."""
    if type(seq) is not int or seq < 1 or not isinstance(chain, bytes) or not isinstance(body, bytes):
        return False
    if isinstance(key_id, bytes):
        try:
            key_id = key_id.decode("utf-8")
        except UnicodeDecodeError:
            return False
    if not key_id_ok(key_id) or conn.execute("SELECT 1 FROM used_keys WHERE key_id = ?", (key_id,)).fetchone() is None:
        return False  # a planted key id never reaches the secret store
    try:
        k_chain = ring.derived(key_id)[0]
    except KeyUnavailable:
        return False
    prev = conn.execute("SELECT chain FROM records WHERE seq = ?", (seq - 1,)).fetchone()
    if prev is None:
        anchor = conn.execute("SELECT pruned_through, pruned_chain FROM checkpoint WHERE one = 1").fetchone()
        if anchor is None or anchor[0] != seq - 1:
            return False
        prev = (anchor[1],)
    return isinstance(prev[0], bytes) and hmac.compare_digest(chain_next(k_chain, prev[0], body), chain)


class LateStart:
    """Mixed into `SpoolFile`: 4.4 step 2 for the late file. `late_check` keeps what was found, for the 7.4 drain."""

    late_check: LateCheck | None = None

    def _late_at_start(self, *, report_only: bool) -> bool:
        """True if the start stopped here. `report_only` (a `.failed` marker already stopped it): pages, never raises."""
        if self.stream != "tenant":
            return False
        try:
            check = check_late_file(self.directory, self.path, self._ring, self.instance_id, self._set_pragmas)
        except Exception as exc:  # noqa: BLE001 - after a `.failed` marker, only a page; else as below
            reason = exc.reason if isinstance(exc, LateRefused) else f"{type(exc).__name__}: {exc}"
            if report_only:
                self._page("late_file_unchecked", f"{self.stream}: {reason}")
                return True
            if isinstance(exc, LateRefused) and exc.marker:
                self._fail_closed(reason)
                return True
            if isinstance(exc, LateRefused):
                raise StartInterrupted(f"late file: {reason}") from exc
            if isinstance(exc, MainFileUnseen):
                raise
            raise StartInterrupted(f"late file: {type(exc).__name__}") from exc  # no marker; the next start looks
        self.late_check = check
        if check.status == "absent":
            return False
        if not report_only:
            self._fail_closed("late_file_present")  # 4.4 step 2, 7.4: terminal for this instance
        self._page("late_file_checked", f"{self.stream}: {check.summary()}")
        if check.differs:
            self._page("late_row_differs_from_tenant_file",
                       f"{self.stream}: {len(check.differs)} ids have one result in spool-late.db and another in the "
                       f"tenant file: {', '.join(check.differs[:16])}; the 7.4 drain must hand both to the store")
        return True
