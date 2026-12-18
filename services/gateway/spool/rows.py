"""PLT-028: row helpers for the section 3 transactions (slice 1: TX1, TX2, TX6; slice 2a: TX7)."""
from __future__ import annotations

import sqlite3
from typing import Any, Mapping

from .constants import (
    BODY_MAX_BYTES, INTENT_FIELDS, INTENT_LIST_FIELDS, OUTCOME_FIELDS, OUTCOME_LATENCY_MS_MAX,
    OUTCOME_STATUS_RANGE, OUTCOME_STRING_MAX_BYTES, USAGE_TOTAL,
)
from .crypto import canonical_body, parse_body
from .errors import BodyTooLarge, RecordRefused
from .recovery import _Fail


def head(conn: sqlite3.Connection) -> tuple[int, bytes, str]:
    return conn.execute("SELECT head_seq, head_chain, active_key_id FROM checkpoint WHERE one = 1").fetchone()


def set_head(conn: sqlite3.Connection, seq: int, chain: bytes) -> None:
    conn.execute("UPDATE checkpoint SET head_seq = ?, head_chain = ? WHERE one = 1", (seq, chain))


def insert_record(conn, seq, phase, audit_id, tenant_id, key_id, chain, body, audit_class="write_through") -> None:
    conn.execute(
        "INSERT INTO records (seq, phase, audit_id, tenant_id, key_id, audit_class, chain, body) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (seq, phase, audit_id, tenant_id, key_id, audit_class, chain, body),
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


def _scalar(value: Any) -> bool:
    return value is None or isinstance(value, (str, int, float, bool))


def intent_fields(fields: Mapping[str, Any]) -> dict[str, Any]:
    """TX1: listed fields only; scalar values, `role_ids` a list of strings (review M6, Low 6)."""
    out = caller_fields(fields, allow=INTENT_FIELDS)
    for name, value in out.items():
        if name in INTENT_LIST_FIELDS and isinstance(value, list):
            if all(isinstance(item, str) for item in value):
                continue
        elif _scalar(value):
            continue
        raise RecordRefused(f"field {name!r} must be a scalar")
    return out


def _int_in(value: Any, low: int, high: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def outcome_fields(fields: Mapping[str, Any]) -> dict[str, Any]:
    """TX2: listed fields only, each within its bound (review M5)."""
    out = caller_fields(fields, allow=OUTCOME_FIELDS)
    if not _int_in(out.get("status"), *OUTCOME_STATUS_RANGE):
        raise RecordRefused("status must be an integer HTTP status")
    latency = out.get("latency_ms")
    if latency is not None and not _int_in(latency, 0, OUTCOME_LATENCY_MS_MAX):
        raise RecordRefused("latency_ms is out of range")
    for name, cap in OUTCOME_STRING_MAX_BYTES.items():
        value = out.get(name)
        if value is None:
            continue
        try:
            size = len(canonical_body([value])) - 2 if isinstance(value, str) else cap + 1
        except ValueError:  # not encodable as UTF-8, a lone surrogate for example
            size = cap + 1
        if size > cap:
            raise RecordRefused(f"{name} must be a string of at most {cap} encoded bytes")
    return out


def largest_outcome() -> dict[str, Any]:
    """The outcome fields at their bounds, for the TX1 reservation."""
    out: dict[str, Any] = {"status": OUTCOME_STATUS_RANGE[1], "latency_ms": OUTCOME_LATENCY_MS_MAX}
    out.update({name: "x" * (cap - 2) for name, cap in OUTCOME_STRING_MAX_BYTES.items()})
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
