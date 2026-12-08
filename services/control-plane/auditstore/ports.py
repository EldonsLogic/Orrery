"""Audit-store port (SEC-030): the interface the real store (SEC-008) must implement.

Standard library only. Deterministic: hashing and chain verification are plain code, never model output.

Contract for every implementation:
- Append-only. There is no update, delete or truncate operation; an event, once appended, never changes.
- Tenant-scoped. Each tenant has its own chain starting at seq 0 from `GENESIS_HASH`; the tenant id is inside
  every hash, so an event copied or moved to another tenant breaks both chains. A read returns one tenant only.
- Tenant ids match ADR-0099 1.1 (`t_[a-z0-9][a-z0-9_]{1,59}[a-z0-9]`, whole string) and are exact: no case
  folding, trimming or normalisation; an id outside the pattern (upper case included) is refused, never rewritten.
- Hash chain, format `seshna.audit.v1` (provisional until the founders settle it in an ADR before SEC-008):
  `event_hash = sha256(len8|domain, len8|tenant_id, len8|seq, len8|prev_hash, len8|payload_json)`, each field
  prefixed by its byte length as 8 bytes big-endian; domain `seshna.audit.v1`; tenant_id and payload_json
  UTF-8; seq as ASCII decimal; prev_hash as 64 lowercase hex. `payload_json` is Python
  `json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)`: keys sorted by
  code point, no whitespace, non-ASCII kept as UTF-8. Floats, finite or not, are refused (ADR-0092 2.2): amounts are decimal strings or integer
  minor units. This is not RFC 8785
  (JCS). `conformance.KNOWN_ANSWERS` pins the bytes; an off-box verifier must reproduce them.
- Head anchor. The store keeps the tenant's count and head hash apart from the event rows, so removing the
  newest event (which the chain alone cannot show) also fails verification.
- Fail closed. Bad input raises `AuditInputError`; a write that does not complete raises `AuditWriteError` and
  leaves nothing behind; a gap, reorder, rewrite, foreign event or anchor mismatch raises `AuditIntegrityError`
  from `verify`, `read` and `append` (no append onto a broken chain). Callers refuse the audited change on any
  `AuditStoreError`.

Known limits (for SEC-008): the anchor only stops a writer who cannot also rewrite the anchor; the service role
or break-glass can rewrite both, so real evidence needs SEC-008's off-box signed head (a `head()` seam on this
port). An append whose commit outcome is unknown (timeout after the write) is not covered yet; SEC-008 should
add an idempotency key as `packpublish/ports.py` does. `read` is unpaged and `append` verifies the full chain,
both O(n) per tenant: fine for the fake, not for a lifetime log.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Protocol, Sequence

GENESIS_HASH = "0" * 64
MAX_PAYLOAD_BYTES = 64 * 1024
MAX_INT_BITS = 64 * 8  # integers wider than this are refused on every Python version
_DOMAIN = b"seshna.audit.v1"
# ADR-0099 1.1 (ADR-0092 3.2): applied with fullmatch, nothing normalised first; anything else is refused.
_TENANT_RE = re.compile(r"t_[a-z0-9][a-z0-9_]{1,59}[a-z0-9]")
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
    if value is None or type(value) in (bool, str):
        return
    if type(value) is int:
        if value.bit_length() > MAX_INT_BITS:
            raise AuditInputError("payload holds an integer that is too large")
        return
    if isinstance(value, float):  # also float subclasses; ADR-0092 2.2: finite or not, never accepted
        raise AuditInputError("payload holds a float; write amounts as decimal strings or integer minor units")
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
    try:
        payload = dict(payload)  # a hostile Mapping may raise anything here; refuse it as input
    except Exception as err:
        raise AuditInputError("payload cannot be read as a mapping") from err
    _check_json(payload)
    try:
        text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
        size = len(text.encode("utf-8"))  # a lone surrogate raises UnicodeEncodeError here
    except (ValueError, TypeError, RecursionError) as err:  # UnicodeEncodeError is a ValueError
        raise AuditInputError("payload cannot be encoded as canonical JSON") from err
    if size > MAX_PAYLOAD_BYTES:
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
        except (AuditInputError, ValueError, TypeError, RecursionError):  # stored rows are untrusted
            body_ok = False
        if not body_ok or event_hash(tenant_id, ev.seq, ev.prev_hash, ev.payload_json) != ev.event_hash:
            raise AuditIntegrityError(f"content does not match its hash at seq {expected_seq}")
        prev = ev.event_hash
    if head is not None and not (type(head) is tuple and len(head) == 2 and type(head[0]) is int
                                 and isinstance(head[1], str) and _HASH_RE.fullmatch(head[1])):
        raise AuditIntegrityError("the recorded head is malformed")  # the anchor is stored below the port: untrusted too
    count, head_hash = head if head is not None else (0, GENESIS_HASH)
    if len(events) != count or prev != head_hash:
        raise AuditIntegrityError("chain does not reach the recorded head")
    return count
