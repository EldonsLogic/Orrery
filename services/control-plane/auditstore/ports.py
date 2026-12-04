"""Audit-store port (SEC-030): the interface the real store (SEC-008) must implement.

Standard library only. Deterministic: hashing and chain verification are plain code, never model output.

Contract for every implementation:
- Append-only. There is no update, delete or truncate operation; an event, once appended, never changes.
- Tenant-scoped. Each tenant has its own chain starting at seq 0 from `GENESIS_HASH`; the tenant id is inside
  every hash, so an event copied or moved to another tenant breaks both chains. A read returns one tenant only.
- Hash chain. `event_hash = sha256(domain | tenant_id | seq | prev_hash | payload_json)` (length-prefixed fields),
  where `payload_json` is the canonical JSON of the payload (sorted keys, no NaN or infinity, UTF-8).
- Head anchor. The store keeps the tenant's count and head hash apart from the event rows, so removing the
  newest event (which the chain alone cannot show) also fails verification.
- Fail closed. Bad input raises `AuditInputError`; a write that does not complete raises `AuditWriteError` and
  leaves nothing behind; a gap, reorder, rewrite, foreign event or anchor mismatch raises `AuditIntegrityError`
  from `verify`, `read` and `append` (no append onto a broken chain). Callers refuse the audited change on any
  `AuditStoreError`.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Protocol, Sequence

GENESIS_HASH = "0" * 64
MAX_PAYLOAD_BYTES = 64 * 1024
_DOMAIN = b"seshna.audit.v1"
_TENANT_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
_HASH_RE = re.compile(r"[0-9a-f]{64}")


class AuditStoreError(Exception):
    """Base of every audit-store error. `code` is internal; messages never carry payload content."""

    code = "AUD-000"

    def __init__(self, message: str):
        super().__init__(f"{self.code}: {message}")


class AuditInputError(AuditStoreError):
    code = "AUD-001"


class AuditWriteError(AuditStoreError):
    code = "AUD-002"


class AuditIntegrityError(AuditStoreError):
    code = "AUD-003"


@dataclass(frozen=True, slots=True)
class AuditEvent:
    tenant_id: str
    seq: int
    prev_hash: str
    payload_json: str
    event_hash: str

    def payload(self) -> dict:
        """A fresh copy of the payload; changing it never changes the stored event."""
        return json.loads(self.payload_json)


class AuditStore(Protocol):
    def append(self, tenant_id: str, payload: Mapping[str, Any]) -> AuditEvent:
        """Append one event at the tenant's head atomically and return it. Raise on any failure."""

    def read(self, tenant_id: str) -> tuple[AuditEvent, ...]:
        """All of the tenant's events in append order, after verifying the chain and the head anchor."""

    def verify(self, tenant_id: str) -> int:
        """Verify the tenant's chain from the first event against the head anchor; return the event count."""


def check_tenant_id(tenant_id: object) -> str:
    if type(tenant_id) is not str or not _TENANT_RE.fullmatch(tenant_id):
        raise AuditInputError("tenant id is missing or not in the allowed form")
    return tenant_id


def _check_json(value: Any, depth: int = 0) -> None:
    if depth > 32:
        raise AuditInputError("payload nests too deeply")
    if value is None or type(value) in (bool, int, str):
        return
    if type(value) is float:
        if not math.isfinite(value):
            raise AuditInputError("payload holds a non-finite number")
        return
    if type(value) in (list, tuple):
        for item in value:
            _check_json(item, depth + 1)
        return
    if type(value) is dict:
        for key, item in value.items():
            if type(key) is not str:
                raise AuditInputError("payload keys must be strings")
            _check_json(item, depth + 1)
        return
    raise AuditInputError("payload holds a value that is not plain JSON")


def canonical_payload(payload: object) -> str:
    """Canonical JSON text of a payload, or `AuditInputError`."""
    if not isinstance(payload, Mapping):
        raise AuditInputError("payload must be a mapping")
    payload = dict(payload)
    _check_json(payload)
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    if len(text.encode("utf-8")) > MAX_PAYLOAD_BYTES:
        raise AuditInputError("payload is too large")
    return text


def event_hash(tenant_id: str, seq: int, prev_hash: str, payload_json: str) -> str:
    h = hashlib.sha256()
    for part in (_DOMAIN, tenant_id.encode("utf-8"), str(seq).encode("ascii"), prev_hash.encode("ascii"),
                 payload_json.encode("utf-8")):
        h.update(len(part).to_bytes(8, "big"))
        h.update(part)
    return h.hexdigest()


def verify_chain(tenant_id: str, events: Sequence[AuditEvent], head: Optional[tuple[int, str]]) -> int:
    """Check a tenant's events from seq 0 against the head anchor `(count, head_hash)`; `None` means empty.

    Raise `AuditIntegrityError` on the first fault; return the count when the whole chain holds."""
    prev = GENESIS_HASH
    for expected_seq, ev in enumerate(events):
        if type(ev) is not AuditEvent:
            raise AuditIntegrityError(f"entry {expected_seq} is not an audit event")
        if ev.tenant_id != tenant_id:
            raise AuditIntegrityError(f"entry {expected_seq} belongs to another tenant")
        if type(ev.seq) is not int or ev.seq != expected_seq:
            raise AuditIntegrityError(f"gap or reorder at entry {expected_seq}")
        if ev.prev_hash != prev:
            raise AuditIntegrityError(f"broken link at seq {expected_seq}")
        if not isinstance(ev.event_hash, str) or not _HASH_RE.fullmatch(ev.event_hash):
            raise AuditIntegrityError(f"malformed hash at seq {expected_seq}")
        try:
            body_ok = canonical_payload(json.loads(ev.payload_json)) == ev.payload_json
        except (AuditInputError, ValueError, TypeError):
            body_ok = False
        if not body_ok or event_hash(tenant_id, ev.seq, ev.prev_hash, ev.payload_json) != ev.event_hash:
            raise AuditIntegrityError(f"content does not match its hash at seq {expected_seq}")
        prev = ev.event_hash
    count, head_hash = head if head is not None else (0, GENESIS_HASH)
    if len(events) != count or prev != head_hash:
        raise AuditIntegrityError("chain does not reach the recorded head")
    return count
