"""PLT-028: 5.1 limits for W, T, X, R, G, K and S and the 5.3 physical guard (gateway-audit-spool.md revision 2.3).

W, T, X, G, K and S are checked inside their transaction (writer lock held, epoch checked) and read `usage` there, so
the number is exact. W, T and X add the buffered records to `ord`; W and T take an in-flight place (5.4). The check
and the raise of the in-memory mirror are one step under the buffer mutex, so path R, which reads only the mirror and
takes no writer lock, cannot pass a limit together with them. Path O (TX2, TX6) never comes here.

S was already checked once, with its buckets, before the writer lock (`security.py`).
"""
from __future__ import annotations

import os
import sqlite3
import time
from typing import Any, Callable

from .constants import (
    AGGREGATE_BAND_UNITS, AGGREGATE_CAP, BAND_UNITS, BUFFER_RECORDS, BUFFER_TENANT_RECORDS, FILE_CAP_BYTES,
    GUARD_REFRESH_SECONDS, INTENT_COST_UNITS, ORDINARY_FILE_UNITS, READ_FILE_UNITS, READ_TENANT_UNITS, RECORD_UNITS,
    SECURITY_RESERVE_UNITS, TENANT_SHARE_UNITS, UNIT_BYTES, USAGE_TOTAL, VOLUME_FLOOR_BYTES, WRITE_FILE_UNITS,
    WRITE_TENANT_UNITS,
)
from .errors import AdmissionRefused, RecordRefused, SpoolFull
from .ledger import Ledger

# The `usage` class each path adds to.
PATH_CLASS = {"W": "write_through", "T": "write_through", "X": "write_through", "G": "band", "K": "band"}


def admit(conn: sqlite3.Connection, path: str, stream: str, tenant_id: str, guard: "PhysicalGuard",
          ledger: Ledger, audit_id: str | None = None, source: str | None = None) -> None:
    """5.2 steps 2 to 4: `writes_ready` (W and T), the floor, the 5.1 row, the 5.4 cap, then the raise of the mirror
    (undone on `ROLLBACK`). A refusal adds 1 to `ledger.refused[(tenant, path, reason)]`."""
    stopped = path in ("W", "T") and bool(ledger.stop_reasons)  # changes only under the writer lock, held here
    full = None if stopped else guard.refusal(conn, path)
    with ledger.mutex:
        reason = "write_through_stopped" if stopped else (
            full or _over_limit(conn, path, stream, tenant_id, len(ledger.buffer)))
        if reason is None and path in ("W", "T"):
            reason = ledger.claim_in_transaction(audit_id, tenant_id, path)
        if reason is None:
            if audit_id in ledger.buffer_ids:  # S: the id of a record that TX9 has not written yet
                raise RecordRefused(f"audit_id {audit_id!r} is already in use")
            if path != "S":  # S took its unit before the writer lock
                ledger.raise_units(tenant_id, PATH_CLASS[path], INTENT_COST_UNITS if path == "W" else RECORD_UNITS)
            return
        ledger.count(tenant_id, path, reason, source)
    if full:
        raise SpoolFull(f"{path}: {reason}", counted=True)  # 7.2: the guard behaves as SQLITE_FULL
    raise AdmissionRefused(path, reason)


def ordinary_refusal(stream: str, tenant_id: str, guard: "PhysicalGuard", ledger: Ledger) -> str | None:
    """Path R, with the buffer mutex held: the cached guard reading, then the 5.1 row on the mirror. In `tenant` one
    tenant holds at most 204 of the 1,024 buffer places (Q-913 (a)); the `preauth` buffer stays shared."""
    reason = guard.cached_refusal(ledger.held(), "R")
    if reason is not None:
        return reason
    units, waiting = ledger.units, len(ledger.buffer)
    if waiting >= BUFFER_RECORDS:
        return "buffer_full"
    ordinary = units[(USAGE_TOTAL, "ordinary")] + waiting + RECORD_UNITS
    if ordinary > ORDINARY_FILE_UNITS[stream]:
        return "file_limit"
    if stream == "tenant":
        if ledger.buffered[tenant_id] >= BUFFER_TENANT_RECORDS:  # Q-913 (a): a full buffer for this tenant only
            return "buffer_full"
        if ordinary + units[(USAGE_TOTAL, "write_through")] > WRITE_FILE_UNITS:
            return "file_limit"
        if units[(tenant_id, "ordinary")] + ledger.buffered[tenant_id] + RECORD_UNITS > TENANT_SHARE_UNITS:
            return "tenant_limit"
    return None


def _over_limit(conn: sqlite3.Connection, path: str, stream: str, tenant_id: str, buffered: int) -> str | None:
    if path in ("W", "T"):
        cost, file_limit, tenant_limit = (
            (INTENT_COST_UNITS, WRITE_FILE_UNITS, WRITE_TENANT_UNITS) if path == "W"
            else (RECORD_UNITS, READ_FILE_UNITS, READ_TENANT_UNITS))
        used = buffered + _units(conn, USAGE_TOTAL, "ordinary") + _units(conn, USAGE_TOTAL, "write_through")
        if used + cost > file_limit:
            return "file_limit"
        if _units(conn, tenant_id, "write_through") + cost > tenant_limit:
            return "tenant_limit"
        return None
    if path == "X":  # 5.1: no tenant limit and no in-flight place
        used = buffered + _units(conn, USAGE_TOTAL, "ordinary") + _units(conn, USAGE_TOTAL, "write_through")
        return "file_limit" if used + RECORD_UNITS > WRITE_FILE_UNITS else None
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

    The file cap counts this file's own held rows (`preauth`: none); the volume floor keeps the reservations of every
    file free, so `held_elsewhere` gives a `preauth` file the open rows of the `tenant` file.
    """

    def __init__(self, path: str, stream: str, held_elsewhere: Callable[[], int] = lambda: 0) -> None:
        self._path, self._cap, self._held_elsewhere = path, FILE_CAP_BYTES[stream], held_elsewhere
        self._read_at: float | None = None
        self._reading: tuple[int, int] | None = None

    def refusal(self, conn: sqlite3.Connection, path: str) -> str | None:
        now = _monotonic()
        if self._read_at is None or now - self._read_at >= GUARD_REFRESH_SECONDS:
            self._read_at, self._reading = now, _measure(self._path, conn)
        (held,) = conn.execute("SELECT count(*) FROM open_intents").fetchone()
        return self.cached_refusal(held, path)

    def cached_refusal(self, held: int, path: str) -> str | None:
        """Never measures: path R holds no writer lock, so it uses the last reading (TX9 keeps it fresh)."""
        if self._reading is None:  # unknown is refused; 7.4 does not list it as a reason to fail the file closed
            return "guard_unreadable"
        size, free = self._reading
        if size + UNIT_BYTES * held > self._cap:
            return "file_cap"
        if free < UNIT_BYTES * (held + self._held_elsewhere()) + VOLUME_FLOOR_BYTES[path]:
            return "volume_floor"
        return None


_monotonic = time.monotonic


def _measure(path: str, conn: sqlite3.Connection) -> tuple[int, int] | None:
    """The size the file cap counts and the bytes free to this user (`f_bavail`, so blocks kept for root do not count).

    README 12 (a): the main file counts only its pages in use, `page_count - freelist_count`, read on the writer's own
    connection, so the pages that TX5 frees count as room again (SQLite reuses them; the file never gets shorter, as
    condition 18 needs). The `-wal` counts its real size. A file or volume that cannot be read gives None.
    """
    try:
        try:
            size = os.stat(path + "-wal").st_size
        except FileNotFoundError:  # no WAL yet
            size = 0
        os.stat(path)
        volume: Any = os.statvfs(path)
    except OSError:
        return None
    (pages,), (free_pages,), (page_size,) = (
        conn.execute(f"PRAGMA {name}").fetchone() for name in ("page_count", "freelist_count", "page_size"))
    return size + (pages - free_pages) * page_size, volume.f_bavail * volume.f_frsize
