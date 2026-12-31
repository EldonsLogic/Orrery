"""PLT-028: row helpers for the section 3 transactions (slice 1: TX1, TX2, TX6; slice 2a: TX3, TX4, TX7, TX12)."""
from __future__ import annotations

import re
import sqlite3
from typing import Any, Callable, Mapping

from .constants import (
    ADMISSION_PATHS, BODY_MAX_BYTES, IDEMPOTENCY_KEY_MAX_BYTES, INTENT_FIELDS, INTENT_LIST_FIELDS,
    MALFORMED_PLACEHOLDER, OUTCOME_FIELDS, OUTCOME_LATENCY_MS_MAX, OUTCOME_STATUS_RANGE, OUTCOME_STRING_MAX_BYTES,
    PLATFORM_ONLY_PATHS, READ_OUTCOME_FIELD, ROUTE_FIELDS, SECURITY_FIELDS, SECURITY_REASON_MAX_BYTES,
    SECURITY_REFUSALS, TENANT_ID_PATTERN, UNKNOWN_AFTER_RESTART, UNVERIFIED_SECURITY_FIELDS, USAGE_TOTAL,
    WRITE_STATUS_BYTES,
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


# #825 item 6: the `phase` condition makes the `records` half a search of the partial index `records_audit_phase`,
# not a scan of `records` under the writer lock.
AUDIT_ID_USED_SQL = ("SELECT 1 FROM records WHERE audit_id = ? AND phase IN ('intent','outcome') "
                     "UNION ALL SELECT 1 FROM open_intents WHERE audit_id = ?")


def audit_id_unused(conn: sqlite3.Connection, audit_id: str) -> None:
    """TX1, TX3 and TX12: an `audit_id` already in `records` or `open_intents` would make step 4 (or a later TX2) fail
    the file closed (#825 M1).

    Only `intent` and `outcome` rows are searched (the index's phases); `SpoolFile._audit_id_unused` adds the ids with a
    `reconcile` record. Pruning, which removes rows from both tables, must revisit this check (#825 item 6).
    """
    if conn.execute(AUDIT_ID_USED_SQL, (audit_id, audit_id)).fetchone():
        raise RecordRefused(f"audit_id {audit_id!r} is already in this file")


def check_tenant_id(tenant_id: Any, *, allow_empty: bool) -> None:
    """#825 items 16 and 20: a full match of `TENANT_ID_PATTERN`, or '' where the platform or an unprovisioned host
    may stand (`preauth`, TX4)."""
    if not isinstance(tenant_id, str) or not (
            (allow_empty and tenant_id == "") or re.fullmatch(TENANT_ID_PATTERN, tenant_id)):
        raise RecordRefused("tenant_id must match the tenant id pattern" + (" or be ''" if allow_empty else ""))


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
            value = out[name] = list(value)  # #864 L3: the buffer keeps it after the caller has it back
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
        if out.get(name) is not None and not string_within(out[name], cap):
            raise RecordRefused(f"{name} must be a string of at most {cap} encoded bytes")
    return out


def ordinary_fields(fields: Mapping[str, Any], outcome: Mapping[str, Any], *, verified: bool) -> dict[str, Any]:
    """Path R: the TX3 fields; without a verified caller, no identity or role field (#825 item 9). A security refusal is
    never buffered (3, A11). The requester picks `idempotency_key`, so a malformed or oversized one becomes the #825 M2
    placeholder: it must not keep a denial out of the audit."""
    if not verified:
        caller_fields(fields, allow=tuple(f for f in UNVERIFIED_SECURITY_FIELDS if f not in SECURITY_FIELDS))
    out = caller_fields(fields, allow=INTENT_FIELDS)
    _bound_idempotency_key(out)
    out = dict(intent_fields(out), **outcome_fields(outcome))
    if names_security_refusal(out):
        raise RecordRefused("a security refusal is recorded by TX12")
    if out.get("reason") == UNKNOWN_AFTER_RESTART:
        raise RecordRefused("unknown_after_restart is written by recovery only")
    return out


def closing_class(outcome: Mapping[str, Any]) -> str:
    """Q-910 (a): the record that closes a write's intent is `security` when its outcome names a security refusal
    (section 3: found after TX1 used the id), else `write_through`."""
    return "security" if names_security_refusal(outcome) else "write_through"


# Q-910 (a): which `outcome` and `reconcile` rows close a write. A `write_through` one that is not a read's (TX3), and
# a `security` one that carries `status`, which TX2 always writes and TX12 never can (its fields are an allow list
# without it). In a canonical body these bytes are the field itself: inside a string value each quote has a backslash.
# Such a `security` row's unit is in `write_through` (`recovery.unit_class`, fix round 1).
CLOSES_WRITE_SQL = ("((audit_class = 'write_through' AND instr(body, ?) = 0) "
                    "OR (audit_class = 'security' AND instr(body, ?) > 0))")
CLOSES_WRITE_ARGS = (f'"{READ_OUTCOME_FIELD}":true'.encode(), WRITE_STATUS_BYTES)


def names_security_refusal(outcome: Any) -> bool:
    """Also safe on fields that were not checked yet."""
    return isinstance(outcome, Mapping) and any(
        isinstance(outcome.get(name), str) and outcome[name] in SECURITY_REFUSALS for name in ("reason", "error_code"))


def _bound_idempotency_key(out: dict[str, Any]) -> None:
    key = out.get("idempotency_key")
    if key is not None and not string_within(key, IDEMPOTENCY_KEY_MAX_BYTES):
        out["idempotency_key"] = MALFORMED_PLACEHOLDER


def fit_texts(record: dict[str, Any], encode: Callable[[dict[str, Any]], Any], errors: tuple[type[Exception], ...],
              groups: tuple[tuple[str, ...], ...] = (ROUTE_FIELDS,)) -> bool:
    """TX12 and path R (#825 M2, #1178 L1): the requester shapes some route texts (`method`, for one). While `encode`
    raises one of `errors`, the longest text of the first group that still has one becomes the placeholder: nothing is
    cut short (1) and the record is still written. TX12 replaces route texts only; path R then the identity texts, so a
    requester's long route text always goes before the caller's identity. Returns whether a text was replaced; raises
    the last error when no text is left to replace. `record` is changed in place.

    #1178 N1: a text is replaced only when that makes the record smaller (its JSON value is longer than the
    placeholder's) or it cannot be written (not UTF-8, TX12). A text of a later group (path R: the caller's identity)
    is tried only once the first group has none left, longest first, and kept only if the record then fits; else every
    text of that group is put back and the error raised, so the record is only counted (fix-check of #1178, Low 1: a
    long `memberRef` beside a role list that fits alone is written with the placeholder again)."""
    replaced = False
    while True:
        try:
            encode(record)
            return replaced
        except errors as exc:
            name = _longest_text(record, groups[0])
            if name is None:
                first_error = exc
                break
            record[name] = MALFORMED_PLACEHOLDER
            replaced = True
    for group in groups[1:]:
        kept: dict[str, Any] = {}
        while (name := _longest_text(record, group)) is not None:
            kept[name], record[name] = record[name], MALFORMED_PLACEHOLDER
            try:
                encode(record)
                return True
            except errors:
                pass
        record.update(kept)
    raise first_error


def _longest_text(record: dict[str, Any], group: tuple[str, ...]) -> str | None:
    """The text of `group` with the longest JSON value, if replacing it makes the record smaller."""
    texts = {n: _json_size(record[n]) for n in group if isinstance(record.get(n), str)}
    texts = {n: size for n, size in texts.items() if size > _PLACEHOLDER_SIZE}
    return max(texts, key=texts.__getitem__) if texts else None


def _json_size(value: Any) -> float:
    """The bytes of a value in a record body; one that cannot be written counts as larger than any (a lone surrogate)."""
    try:
        return len(canonical_body([value])) - 2
    except (TypeError, ValueError):
        return float("inf")


_PLACEHOLDER_SIZE = _json_size(MALFORMED_PLACEHOLDER)


def string_within(value: Any, cap: int) -> bool:
    """A string whose encoded JSON value (quotes and escapes included) is at most `cap` bytes."""
    try:
        return isinstance(value, str) and len(canonical_body([value])) - 2 <= cap
    except ValueError:  # not encodable as UTF-8, a lone surrogate for example
        return False


def aggregate_counts(counts: Any, tenant_id: str) -> dict[str, dict[str, int]]:
    """TX4: `{path: {reason: count}}`, 5.1 paths, string reasons, integer counts >= 0; S counts platform only."""
    if not isinstance(counts, Mapping):
        raise RecordRefused("counts must be a mapping")
    out: dict[str, dict[str, int]] = {}
    for path, reasons in counts.items():
        if path not in ADMISSION_PATHS or (tenant_id and path in PLATFORM_ONLY_PATHS):
            raise RecordRefused(f"path {path!r} is not accepted here")
        if not isinstance(reasons, Mapping):
            raise RecordRefused("reasons must be a mapping")
        for reason, n in reasons.items():
            if not isinstance(reason, str) or not _int_in(n, 0, 2**63 - 1):
                raise RecordRefused("each count is a non-negative integer under a string reason")
        out[path] = dict(reasons)
    return out


def security_fields(fields: Mapping[str, Any], *, verified: bool) -> dict[str, Any]:
    """TX12: identity and role fields (verified callers only, #825 item 9), route and security fields; scalars as for
    TX1. A null `reason` is accepted, as in TX2 (#825 N3).

    #825 M2: `reason` is the gateway's and is refused over its cap; `named_tenant_id` and `idempotency_key` are the
    requester's, so a malformed or oversized one becomes a fixed placeholder and the record is still written.
    """
    allowed = INTENT_FIELDS + SECURITY_FIELDS if verified else UNVERIFIED_SECURITY_FIELDS
    out = caller_fields(fields, allow=allowed)
    if out.get("reason") is not None and not string_within(out["reason"], SECURITY_REASON_MAX_BYTES):
        raise RecordRefused(f"reason must be a string of at most {SECURITY_REASON_MAX_BYTES} encoded bytes")
    named = out.get("named_tenant_id")
    if named is not None and not (isinstance(named, str) and re.fullmatch(TENANT_ID_PATTERN, named)):
        out["named_tenant_id"] = MALFORMED_PLACEHOLDER
    _bound_idempotency_key(out)
    intent_fields({k: v for k, v in out.items() if k in INTENT_FIELDS})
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
