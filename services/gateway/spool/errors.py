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


def error_name(exc: OSError) -> str:
    """The short name of an OS error (EIO, EACCES), never `str(exc)`, which holds the path (#1034 item 15)."""
    return errno.errorcode.get(exc.errno or 0, type(exc).__name__)


def short_error(exc: BaseException) -> str:
    """For a page: the type and, for an OS or SQLite error, its short code; never `str(exc)`, which may hold a path
    or another program's text (#1034 L5)."""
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


def is_corrupt(exc: BaseException) -> bool:
    """7.3: SQLITE_CORRUPT or SQLITE_NOTADB makes the file `corrupt` (review M2)."""
    return sqlite_primary(exc) in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB)
