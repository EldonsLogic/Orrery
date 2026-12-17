"""PLT-028 slice 1: row helpers shared by TX1, TX2 and TX6 (sections 1 to 3)."""
from __future__ import annotations

import sqlite3
from typing import Any, Mapping

from .constants import BODY_MAX_BYTES, USAGE_TOTAL
from .crypto import canonical_body, parse_body
from .errors import BodyTooLarge, RecordRefused
from .recovery import _Fail


def head(conn: sqlite3.Connection) -> tuple[int, bytes, str]:
    return conn.execute("SELECT head_seq, head_chain, active_key_id FROM checkpoint WHERE one = 1").fetchone()


def set_head(conn: sqlite3.Connection, seq: int, chain: bytes) -> None:
    conn.execute("UPDATE checkpoint SET head_seq = ?, head_chain = ? WHERE one = 1", (seq, chain))


def insert_record(conn, seq, phase, audit_id, tenant_id, key_id, chain, body) -> None:
    conn.execute(
        "INSERT INTO records (seq, phase, audit_id, tenant_id, key_id, audit_class, chain, body) "
        "VALUES (?, ?, ?, ?, ?, 'write_through', ?, ?)",
        (seq, phase, audit_id, tenant_id, key_id, chain, body),
    )


def usage_add(conn: sqlite3.Connection, tenant_id: str, audit_class: str, delta: int) -> None:
    for tenant in (tenant_id, USAGE_TOTAL):
        row = conn.execute(
            "SELECT units FROM usage WHERE tenant_id = ? AND audit_class = ?", (tenant, audit_class)
        ).fetchone()
        units = (row[0] if row else 0) + delta
        if units < 0:
            raise _Fail(f"usage_negative:{tenant}:{audit_class}")
        if units == 0:
            conn.execute("DELETE FROM usage WHERE tenant_id = ? AND audit_class = ?", (tenant, audit_class))
        else:
            conn.execute(
                "INSERT INTO usage (tenant_id, audit_class, units) VALUES (?, ?, ?) "
                "ON CONFLICT (tenant_id, audit_class) DO UPDATE SET units = excluded.units",
                (tenant, audit_class, units),
            )


def rewrite_usage(conn: sqlite3.Connection, usage: Mapping[tuple[str, str], int]) -> None:
    conn.execute("DELETE FROM usage")
    conn.executemany(
        "INSERT INTO usage (tenant_id, audit_class, units) VALUES (?, ?, ?)",
        [(t, c, u) for (t, c), u in sorted(usage.items())],
    )


def caller_fields(fields: Mapping[str, Any], *, forbid: tuple[str, ...] = (), allow: tuple[str, ...] = ()):
    if not isinstance(fields, Mapping):
        raise RecordRefused("fields must be a mapping")
    out = dict(fields)
    for name in out:
        if not isinstance(name, str) or name in forbid or (allow and name not in allow):
            raise RecordRefused(f"field {name!r} is not accepted here")
    return out


def encode(record: Mapping[str, Any]) -> bytes:
    try:
        body = canonical_body(record)
    except (TypeError, ValueError) as exc:
        raise RecordRefused(f"record is not canonical JSON: {exc}") from exc
    if len(body) > BODY_MAX_BYTES:
        raise BodyTooLarge(f"record body is {len(body)} bytes, ceiling {BODY_MAX_BYTES}")
    if parse_body(body) is None:  # what is accepted now must pass the step 4 canonical check later
        raise RecordRefused("record does not round-trip as canonical JSON")
    return body
