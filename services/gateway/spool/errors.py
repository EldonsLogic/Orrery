"""PLT-028 slice 1: spool errors and the SQLite version check (section 1)."""
from __future__ import annotations

import errno
import sqlite3

from .constants import MIN_SQLITE_VERSION


class SpoolError(Exception):
    """A spool write failed; the request gets 503 `audit_unavailable` (TX1) or retries (TX2)."""

    code = "audit_unavailable"
    counted = False  # True if admission already added this refusal to the counters


class SpoolStartRefused(SpoolError):
    """Start refuses to serve (exit non-zero)."""


class SqliteTooOld(SpoolStartRefused):
    pass


class SpoolLocked(SpoolStartRefused):
    """Another process holds the file's `flock` (4.4 step 1, GLB-T08)."""


class SpoolNotServing(SpoolError):
    pass


class MainFileUnseen(SpoolError):
    """The file at the path cannot be looked at (`stat` fails with anything but "not found"): each write is refused, the
    file still serving (review L3). At start it ends the start without a marker, so the next start tries again
    (Eldon's item 16 of #934)."""

    @classmethod
    def of(cls, what: str, exc: OSError) -> "MainFileUnseen":
        """Item 9 of #947: names the errno (EIO, ELOOP, EMFILE), never `str(exc)`, which holds the path."""
        return cls(f"{what}: {error_name(exc)}")


class StartInterrupted(MainFileUnseen):
    """#1034 item 19 (both founders' answer, 2026-12-24; steps 5, TX6 and the source key: the partner's answer of
    2026-12-25 09:41Z, Eldon's side yes): an error at start that is no proof of damage (a passing SQLite error in steps
    4 to 7, the usage rewrite, TX6, the read of the source key or before TX0's COMMIT, a full disk, a `MemoryError`).
    The start stops without serving, pages `start_interrupted` once and writes no marker, so the next start checks the
    file again; in step 5 of a file this start created that the store answered for, the `store_mismatch` marker comes
    first (#1063). `create:<code>`: before the create of a new file committed; that file was removed (#1063 F1)."""


def error_name(exc: OSError) -> str:
    """The short name of an OS error (EIO, EACCES), never `str(exc)`, which holds the path (#1034 item 15)."""
    return errno.errorcode.get(exc.errno or 0, type(exc).__name__)


def short_error(exc: BaseException) -> str:
    """For a page: the type and, for an OS or SQLite error, its short code; never `str(exc)`, which may hold a path
    or another program's text (#1044 L5)."""
    code = _code(exc) or (_code(exc.__cause__) if exc.__cause__ is not None else None)  # `SpoolFull` from SQLITE_FULL
    return f"{type(exc).__name__}: {code}" if code else type(exc).__name__


def _code(exc: BaseException) -> str | None:
    return error_name(exc) if isinstance(exc, OSError) else getattr(exc, "sqlite_errorname", None)


class SpoolFailedClosed(SpoolNotServing):
    pass


class SpoolCorrupt(SpoolNotServing):
    """SQLite reported SQLITE_CORRUPT or SQLITE_NOTADB (7.3); the file is preserved and not ready."""


class EpochFenced(SpoolNotServing):
    """`owner.epoch` changed under this writer (TX0 fencing); the writer stops for good."""


class BodyTooLarge(SpoolError):
    """A body over 4,096 bytes is a write failure, never truncated (section 1, GLB-T50)."""


class AdmissionRefused(SpoolError):
    """A 5.1 limit would be passed: rolled back, nothing written, the file keeps serving (5.2 step 3)."""

    counted = True

    def __init__(self, path: str, reason: str) -> None:
        super().__init__(f"{path}: {reason}")
        self.path, self.reason = path, reason


class SpoolFull(SpoolError):
    """SQLITE_FULL or the 5.3 guard: rolled back, the file keeps serving (7.2); 7.4 makes only an I/O
    error on COMMIT fail closed. `counted`: the guard, whose refusals are counted; a real SQLITE_FULL is not."""

    def __init__(self, message: str, *, counted: bool = False) -> None:
        super().__init__(message)
        self.counted = counted


class RecordRefused(SpoolError):
    """The caller's fields are not acceptable; nothing is written and the file keeps serving."""


def check_sqlite_version(version_info: tuple[int, ...] | None = None) -> None:
    found = tuple(sqlite3.sqlite_version_info if version_info is None else version_info)
    if found < MIN_SQLITE_VERSION:
        raise SqliteTooOld(f"SQLite {found} is older than {MIN_SQLITE_VERSION}")


def sqlite_primary(exc: BaseException) -> int | None:
    """The primary result code (extended code & 0xFF), so an extended code Python cannot name still counts (L3)."""
    code = getattr(exc, "sqlite_errorcode", None)
    if isinstance(code, int):
        return code & 0xFF
    name = str(getattr(exc, "sqlite_errorname", ""))
    for primary, prefix in ((sqlite3.SQLITE_IOERR, "SQLITE_IOERR"), (sqlite3.SQLITE_CORRUPT, "SQLITE_CORRUPT"),
                            (sqlite3.SQLITE_NOTADB, "SQLITE_NOTADB"), (sqlite3.SQLITE_FULL, "SQLITE_FULL")):
        if name.startswith(prefix):
            return primary
    return None


def is_io_error(exc: BaseException) -> bool:
    return sqlite_primary(exc) == sqlite3.SQLITE_IOERR


def is_full(exc: BaseException) -> bool:
    return sqlite_primary(exc) == sqlite3.SQLITE_FULL


# #1034 item 19: primary codes of an error that says another process, the rights, a full disk or a failing system call
# (IOERR: an fstat, a lock, the `-shm` map) did not let SQLite read now, not that the bytes are wrong. Anything else
# (CORRUPT, NOTADB, ERROR, CONSTRAINT, an error without a code) keeps today's rule.
_PASSING = frozenset({sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED, sqlite3.SQLITE_PERM, sqlite3.SQLITE_READONLY,
                      sqlite3.SQLITE_IOERR, sqlite3.SQLITE_FULL, sqlite3.SQLITE_CANTOPEN, sqlite3.SQLITE_PROTOCOL})
# Extended codes inside those primaries that are never passing (they keep today's marker rule, `.failed`):
# SHORT_READ (the file is shorter than SQLite expects) and DATA (a failed checksum) are possible damage.
# READONLY_DBMOVED (the file was moved or removed while open), READONLY_ROLLBACK (a hot rollback journal, which a
# WAL-mode file never has of its own) and CANTOPEN_SYMLINK (a link at the path) are signs of a moved or planted file
# (#1063 L1). CORRUPTFS, what a real disk error (EIO) on a read becomes in SQLite 3.45.1 (measured 2026-12-25 with
# `strace` fault injection: the early reads of the main file and of its `-wal`; later reads give SQLITE_CORRUPT), IS
# passing (the partner's answer of 2026-12-25 09:41Z, Eldon's side recommends it): the start is refused either way and
# the next one reads the whole file again (`quick_check` and step 4), so a damaged file is still found there, and only
# the page that failed decided before. The cost: a failing disk pages `start_interrupted` at each start instead of
# staying shut by a marker. On COMMIT it is an I/O error and fails closed as before (`_transaction`).
_NOT_PASSING = {"SQLITE_IOERR_SHORT_READ": 522, "SQLITE_IOERR_DATA": 8202,
                "SQLITE_READONLY_ROLLBACK": 776, "SQLITE_READONLY_DBMOVED": 1032, "SQLITE_CANTOPEN_SYMLINK": 1550}


def is_passing_read(exc: BaseException) -> bool:
    """#1034 item 19: a SQLite error whose primary code is in `_PASSING` and that is not one of `_NOT_PASSING`."""
    if not isinstance(exc, sqlite3.Error):
        return False
    if getattr(exc, "sqlite_errorcode", None) in _NOT_PASSING.values() \
            or getattr(exc, "sqlite_errorname", None) in _NOT_PASSING:
        return False
    return sqlite_primary(exc) in _PASSING


def is_corrupt(exc: BaseException) -> bool:
    """7.3: SQLITE_CORRUPT or SQLITE_NOTADB makes the file `corrupt` (review M2)."""
    return sqlite_primary(exc) in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB)
