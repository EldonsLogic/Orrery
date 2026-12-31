"""PLT-028 slice 1: recovery step 4 of docs/specs/gateway-audit-spool.md 4.4 (verification), read-only.

Order (N7): every key-free check first (column binding, key sequence, open rows against their intents, the keys in
`used_keys`, seq
contiguity and head, then `usage`), then the checks that need keys (chain, `row_mac`) under every key that
loads. A failure in either is a local-volume failure (`failed_closed`) even when another key is missing; only a
file whose sole fault is an unloadable key gets `key_missing`. A `usage` mismatch alone is reported for rewrite.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
import hmac
import sqlite3
import struct
from typing import Any

from .constants import (
    KEY_ROTATION_NEW_KEY_FIELD,
    OPEN_ROW_UNITS,
    RECORD_UNITS,
    USAGE_TOTAL,
    WRITE_STATUS_BYTES,
)
from .crypto import KeyRing, chain_next, open_row_mac, parse_body

VERIFY_OK = "ok"
VERIFY_FAILED = "failed"
VERIFY_KEY_MISSING = "key_missing"

# `seq` is a positive be64 that SQLite INTEGER can hold: 1 <= seq < 2**63.
SEQ_LIMIT = 2**63

BOUND_COLUMNS = ("seq", "phase", "audit_id", "tenant_id", "key_id", "audit_class")


@dataclass
class VerifyResult:
    status: str
    reason: str = ""
    missing_keys: tuple[str, ...] = ()
    usage_ok: bool = True
    usage: dict[tuple[str, str], int] = field(default_factory=dict)
    open_audit_ids: tuple[str, ...] = ()
    reconciled_ids: frozenset[str] = frozenset()


class _Fail(Exception):
    pass


def strict_text(value: bytes) -> str:
    """`text_factory` of the writer connection: invalid UTF-8 in a TEXT column is tampering (review M3)."""
    try:
        return value.decode("utf-8")
    except UnicodeDecodeError:
        raise _Fail("text_not_utf8") from None


def unit_class(audit_class: Any, body: Any) -> Any:
    """The `usage` class a row's unit is in: its `audit_class`, except a write's own outcome routed as `security`
    (Q-910 (a), fix round 1): that unit stays on the tenant's write share, where the intent reserved it, so it never
    takes room from R_s. Only TX2 writes `status` into a `security` row."""
    if audit_class == "security" and isinstance(body, bytes) and WRITE_STATUS_BYTES in body:
        return "write_through"
    return audit_class


def recompute_usage(records: list[dict[str, Any]], open_rows: list[dict[str, Any]]) -> dict[tuple[str, str], int]:
    """`count(records)` per tenant and unit class (`unit_class`) plus `2 * count(open_intents)` (write_through), with
    `'*'` totals."""
    usage: Counter[tuple[str, str]] = Counter()
    for row in records:
        for tenant in (row["tenant_id"], USAGE_TOTAL):
            usage[(tenant, unit_class(row["audit_class"], row.get("body")))] += RECORD_UNITS
    for row in open_rows:
        for tenant in (row["tenant_id"], USAGE_TOTAL):
            usage[(tenant, "write_through")] += OPEN_ROW_UNITS
    return {k: v for k, v in usage.items() if v}


def read_file(conn: sqlite3.Connection) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], dict]:
    cp = conn.execute(
        "SELECT head_seq, head_chain, pruned_through, pruned_chain, active_key_id FROM checkpoint WHERE one = 1"
    ).fetchone()
    if cp is None:
        raise _Fail("checkpoint_missing")
    checkpoint = dict(zip(("head_seq", "head_chain", "pruned_through", "pruned_chain", "active_key_id"), cp))
    records = [
        dict(zip(("seq",) + BOUND_COLUMNS[1:] + ("chain", "body"), r))
        for r in conn.execute(
            "SELECT seq, phase, audit_id, tenant_id, key_id, audit_class, chain, body FROM records ORDER BY seq"
        )
    ]
    open_rows = [
        dict(zip(("audit_id", "seq", "tenant_id", "key_id", "chain", "intent_body", "reserved_units", "row_mac"), r))
        for r in conn.execute(
            "SELECT audit_id, seq, tenant_id, key_id, chain, intent_body, reserved_units, row_mac "
            "FROM open_intents ORDER BY seq"
        )
    ]
    usage = {(t, c): u for t, c, u in conn.execute("SELECT tenant_id, audit_class, units FROM usage")}
    return checkpoint, records, open_rows, usage


def check_open_row_binding(row: dict[str, Any], instance_id: str, stream: str) -> dict[str, Any]:
    """Key-free: an open row's columns equal its `intent_body` (section 1, column binding). Returns the body.

    `open_intents.seq` has no CHECK, so its range is checked here, before any key is needed (#814 item 9): a bad seq
    under an unloadable key is tampering (`failed_closed`), not `key_missing`.
    """
    seq = row["seq"]
    if type(seq) is not int or not 1 <= seq < SEQ_LIMIT:
        raise _Fail(f"open_row_seq:{row['audit_id']}")
    body = parse_body(row["intent_body"])
    if body is None:
        raise _Fail(f"open_row_body_not_canonical:{row['audit_id']}")
    expected = {
        "audit_id": row["audit_id"], "tenant_id": row["tenant_id"], "seq": row["seq"], "key_id": row["key_id"],
        "phase": "intent", "audit_class": "write_through", "instance_id": instance_id, "stream": stream,
    }
    for name, value in expected.items():
        if name not in body or body[name] != value or type(body[name]) is not type(value):
            raise _Fail(f"open_row_binding:{row['audit_id']}:{name}")
    return body


def check_open_row_mac(ring: KeyRing, row: dict[str, Any], instance_id: str, stream: str) -> None:
    _, k_mac = ring.derived(row["key_id"])
    try:  # backstop for check_open_row_binding's seq check: a value outside be64 is tampering, not a crash
        expected = open_row_mac(
            k_mac, instance_id=instance_id, stream=stream, audit_id=row["audit_id"], tenant_id=row["tenant_id"],
            seq=row["seq"], key_id=row["key_id"], reserved_units=row["reserved_units"], chain=row["chain"],
            intent_body=row["intent_body"],
        )
    except (struct.error, OverflowError, TypeError) as exc:
        raise _Fail(f"open_row_seq:{row['audit_id']}") from exc
    if not hmac.compare_digest(expected, row["row_mac"]):
        raise _Fail(f"open_row_mac:{row['audit_id']}")


def _check_record_binding(row: dict[str, Any], instance_id: str, stream: str) -> dict[str, Any]:
    body = parse_body(row["body"])
    if body is None:
        raise _Fail(f"record_body_not_canonical:{row['seq']}")
    if "chain" in body:
        raise _Fail(f"record_body_has_chain:{row['seq']}")
    for name in BOUND_COLUMNS:
        value = row[name]
        if name not in body or body[name] != value or type(body[name]) is not type(value):
            raise _Fail(f"record_binding:{row['seq']}:{name}")
    if body.get("instance_id") != instance_id or body.get("stream") != stream:
        raise _Fail(f"record_binding:{row['seq']}:instance_or_stream")
    return body


def verify_file(conn: sqlite3.Connection, ring: KeyRing, instance_id: str, stream: str) -> VerifyResult:
    try:
        return _verify(conn, ring, instance_id, stream)
    except _Fail as exc:
        return VerifyResult(VERIFY_FAILED, str(exc))


def _verify(conn: sqlite3.Connection, ring: KeyRing, instance_id: str, stream: str) -> VerifyResult:
    checkpoint, records, open_rows, usage = read_file(conn)
    pruned_through, head_seq = checkpoint["pruned_through"], checkpoint["head_seq"]

    # --- Key-free checks (N7) ---
    bodies = {row["seq"]: _check_record_binding(row, instance_id, stream) for row in records}
    if stream == "preauth" and open_rows:
        raise _Fail("preauth_has_open_rows")
    if stream == "preauth":  # section 2 and 5.1: classes ordinary, security and band only
        for row in records:
            if row["audit_class"] == "write_through":
                raise _Fail(f"preauth_has_write_through:{row['seq']}")

    # Contiguity and head: retained rows are exactly (pruned_through, head_seq].
    seqs = [row["seq"] for row in records]
    if seqs != list(range(pruned_through + 1, head_seq + 1)):
        raise _Fail("seq_not_contiguous_with_checkpoint")
    last_chain = records[-1]["chain"] if records else checkpoint["pruned_chain"]
    if not hmac.compare_digest(last_chain, checkpoint["head_chain"]):
        raise _Fail("head_chain_mismatch")

    # Key sequence (P, 4.4 step 4).
    expected_key = None
    for row in records:
        if expected_key is not None and row["key_id"] != expected_key:
            raise _Fail(f"key_sequence:{row['seq']}")
        expected_key = row["key_id"]
        if row["phase"] == "key_rotation":
            named = bodies[row["seq"]].get(KEY_ROTATION_NEW_KEY_FIELD)
            if not isinstance(named, str) or not named:
                raise _Fail(f"key_rotation_names_no_key:{row['seq']}")
            expected_key = named
    if expected_key is not None and checkpoint["active_key_id"] != expected_key:
        raise _Fail("active_key_sequence")

    # Open rows: binding, their retained intent, no outcome yet.
    by_seq = {row["seq"]: row for row in records}
    outcome_ids = {row["audit_id"] for row in records if row["phase"] in ("outcome", "reconcile")}
    open_ids = set()
    for row in open_rows:
        check_open_row_binding(row, instance_id, stream)
        open_ids.add(row["audit_id"])
        if row["audit_id"] in outcome_ids:
            raise _Fail(f"open_row_has_outcome:{row['audit_id']}")
        intent = by_seq.get(row["seq"])
        if intent is None:
            if row["seq"] > pruned_through:
                raise _Fail(f"open_row_intent_missing:{row['audit_id']}")
            continue
        if (
            intent["phase"] != "intent"
            or intent["audit_id"] != row["audit_id"]
            or intent["key_id"] != row["key_id"]
            or intent["tenant_id"] != row["tenant_id"]
            or intent["body"] != row["intent_body"]
            or not hmac.compare_digest(intent["chain"], row["chain"])
        ):
            raise _Fail(f"open_row_differs_from_intent:{row['audit_id']}")
    # A retained write-through intent with no outcome must still have its open row (7.4: a missing open row).
    for row in records:
        if row["phase"] == "intent" and row["audit_id"] not in outcome_ids and row["audit_id"] not in open_ids:
            raise _Fail(f"open_row_missing:{row['audit_id']}")

    # Q-925, option (a), this check (P, Q-938): every key a row or the checkpoint names was recorded as used when it
    # became active, and a `key_rotation` record names one too. A key missing there could be made active again once
    # its rows are pruned.
    used = {key_id for (key_id,) in conn.execute("SELECT key_id FROM used_keys")}
    named = {row["key_id"] for row in records} | {row["key_id"] for row in open_rows} | {checkpoint["active_key_id"]}
    named |= {bodies[row["seq"]][KEY_ROTATION_NEW_KEY_FIELD] for row in records if row["phase"] == "key_rotation"}
    if not named <= used:
        raise _Fail("key_not_in_used_keys")

    recomputed = recompute_usage(records, open_rows)
    usage_ok = recomputed == usage

    # --- Checks under every key that loads ---
    key_ids = {row["key_id"] for row in records} | {row["key_id"] for row in open_rows}
    key_ids.add(checkpoint["active_key_id"])
    missing = tuple(sorted(k for k in key_ids if not ring.loads(k)))

    prev = checkpoint["pruned_chain"]
    for row in records:
        if row["key_id"] not in missing:
            k_chain, _ = ring.derived(row["key_id"])
            if not hmac.compare_digest(chain_next(k_chain, prev, row["body"]), row["chain"]):
                raise _Fail(f"chain:{row['seq']}")
        prev = row["chain"]
    for row in open_rows:
        if row["key_id"] not in missing:
            check_open_row_mac(ring, row, instance_id, stream)

    status = VERIFY_KEY_MISSING if missing else VERIFY_OK
    return VerifyResult(
        status, "key_missing" if missing else "", missing, usage_ok, recomputed,
        tuple(row["audit_id"] for row in open_rows),
        frozenset(row["audit_id"] for row in records if row["phase"] == "reconcile"),
    )
