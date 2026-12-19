"""PLT-028 slice 2b-1: 5.1 limits for W, T, G, K and S and the 5.3 physical guard (gateway-audit-spool.md revision 2.3).

Every check runs inside the path's transaction (writer lock held, epoch checked) and reads `usage` there, so a
`ROLLBACK` or a restart (4.4 step 4) leaves nothing to undo. Path O (TX2, TX6) never comes here.

Not built, and needed before the spool is wired (README.md lists every condition): the in-memory mirror of 5.2 step 1,
with which S is also checked before the writer lock, and the S buckets (3); R with the `buffered` part of `ord`; X; the
5.4 in-flight cap (a TX3 read counts from request start, which nothing reports yet); `writes_ready` (4.8).
"""
from __future__ import annotations

from collections import Counter
import os
import sqlite3
import time
from typing import Any

from .constants import (
    AGGREGATE_BAND_UNITS, AGGREGATE_CAP, BAND_UNITS, FILE_CAP_BYTES, GUARD_REFRESH_SECONDS, INTENT_COST_UNITS,
    READ_FILE_UNITS, READ_TENANT_UNITS, RECORD_UNITS, SECURITY_RESERVE_UNITS, UNIT_BYTES, USAGE_TOTAL,
    VOLUME_FLOOR_BYTES, WRITE_FILE_UNITS, WRITE_TENANT_UNITS,
)
from .errors import AdmissionRefused, SpoolFull


def admit(conn: sqlite3.Connection, path: str, stream: str, tenant_id: str, guard: "PhysicalGuard",
          refused: Counter) -> None:
    """5.2 steps 2 and 3: the floor, then the 5.1 row. A refusal adds 1 to `refused[(tenant, path, reason)]`."""
    reason = guard.refusal(conn, path)
    if reason is not None:
        refused[(tenant_id, path, reason)] += 1
        raise SpoolFull(f"{path}: {reason}")  # 7.2: the guard behaves as SQLITE_FULL
    reason = _over_limit(conn, path, stream, tenant_id)
    if reason is not None:
        refused[(tenant_id, path, reason)] += 1
        raise AdmissionRefused(path, reason)


def _over_limit(conn: sqlite3.Connection, path: str, stream: str, tenant_id: str) -> str | None:
    if path in ("W", "T"):
        cost, file_limit, tenant_limit = (
            (INTENT_COST_UNITS, WRITE_FILE_UNITS, WRITE_TENANT_UNITS) if path == "W"
            else (RECORD_UNITS, READ_FILE_UNITS, READ_TENANT_UNITS))
        used = _units(conn, USAGE_TOTAL, "ordinary") + _units(conn, USAGE_TOTAL, "write_through")
        if used + cost > file_limit:
            return "file_limit"
        if _units(conn, tenant_id, "write_through") + cost > tenant_limit:
            return "tenant_limit"
        return None
    if path == "S":
        used = _units(conn, USAGE_TOTAL, "security")
        return "file_limit" if used + RECORD_UNITS > SECURITY_RESERVE_UNITS[stream] else None
    band = _units(conn, USAGE_TOTAL, "band") + RECORD_UNITS
    if path == "K":
        return "file_limit" if band > BAND_UNITS[stream] else None
    if path != "G":
        raise ValueError(f"path {path!r} has no admission here")
    if band > AGGREGATE_BAND_UNITS[stream]:
        return "file_limit"
    (held,) = conn.execute(  # a retained row is an unforwarded one; served by the index `records_agg`
        "SELECT count(*) FROM records WHERE tenant_id = ? AND phase = 'aggregate'", (tenant_id,)).fetchone()
    return "tenant_limit" if held >= AGGREGATE_CAP[stream] else None


def _units(conn: sqlite3.Connection, tenant_id: str, audit_class: str) -> int:
    row = conn.execute(
        "SELECT units FROM usage WHERE tenant_id = ? AND audit_class = ?", (tenant_id, audit_class)).fetchone()
    return row[0] if row else 0


class PhysicalGuard:
    """5.3: the measured sizes are read at most once per second, under the writer lock; `H` is read live.

    The volume floor should keep the reservations of every file free, but a `preauth` file sees only its own (0), so
    its floor is short by 8 KiB for each open row of the `tenant` file (a wiring condition, README.md).
    """

    def __init__(self, path: str, stream: str) -> None:
        self._path, self._cap = path, FILE_CAP_BYTES[stream]
        self._read_at: float | None = None
        self._reading: tuple[int, int] | None = None

    def refusal(self, conn: sqlite3.Connection, path: str) -> str | None:
        now = _monotonic()
        if self._read_at is None or now - self._read_at >= GUARD_REFRESH_SECONDS:
            self._read_at, self._reading = now, _measure(self._path)
        if self._reading is None:  # unknown is refused; 7.4 does not list it as a reason to fail the file closed
            return "guard_unreadable"
        size, free = self._reading
        (held,) = conn.execute("SELECT count(*) FROM open_intents").fetchone()
        if size + UNIT_BYTES * held > self._cap:
            return "file_cap"
        if free < UNIT_BYTES * held + VOLUME_FLOOR_BYTES[path]:
            return "volume_floor"
        return None


_monotonic = time.monotonic


def _measure(path: str) -> tuple[int, int] | None:
    """`size(db) + size(wal)` and the bytes free to this user (`f_bavail`, so blocks kept for root do not count)."""
    try:
        size = os.stat(path).st_size
        try:
            size += os.stat(path + "-wal").st_size
        except FileNotFoundError:  # no WAL yet
            pass
        volume: Any = os.statvfs(path)
        return size, volume.f_bavail * volume.f_frsize
    except OSError:
        return None
